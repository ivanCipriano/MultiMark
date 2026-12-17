"""Read-only check of the renaming between an original code and its marked version.

It checks that every variable of every scope of the original corresponds to exactly one
variable of the marked code and vice versa (a bijection between variables, not between texts).

Only the ``ast`` of the standard library is used (§0.1 of ``PIPELINE_metodo.md``, the
specification of the method). Steps:

1. on each side, every name occurrence (``Name`` in any context, ``arg`` parameters) is
   resolved to its variable with the rules of Python (``multimark.scopes``, plus ``global`` and
   ``nonlocal`` per scope and the targets of ``NamedExpr``): the identity is (scope, name), or
   ``<free>`` for builtins and undefined names;
2. the occurrences of the two sides are paired by walking the two trees in parallel: nodes of
   the same type are paired field by field; lists of different lengths are aligned with
   ``difflib`` on the shape of the nodes with the names masked: equal blocks at least 2 long,
   or between equal blocks, are certain; the other equal blocks and the replaced blocks of the
   same length are tentative and are used only if consistent with the certain pairs; the
   subtrees rewritten by the structural channels (different types) stay unpaired. A comparison
   or a commutative operation with swapped operands (channels ``compare_dir``,
   ``equality_dir``, ``operand_order``) is paired in the swapped order; if both orders are
   possible (for example ``a == b`` against ``b == a``) the pairing is ambiguous and is decided
   with the certain pairs, or skipped;
3. from the pairs: a variable of the original that corresponds to two variables of the marked
   code (or vice versa) is a violation.

The variables that appear only in rewritten subtrees are not checked: the result counts them
(``n_unpaired_original``, ``n_unpaired_marked``).

Attributes:
    Identity: Identity of a variable: (visit position of its scope, name); the position is -1
        for free names.
"""

from __future__ import annotations

import ast
import difflib
from dataclasses import dataclass, field
from typing import Optional, Union

from multimark._astindex import AstIndex
from multimark.scopes import ScopeResolver, _Scope

Identity = tuple[int, str]
_Pair = tuple[Identity, Identity]

_MIRROR = {
    ast.Lt: ast.Gt, ast.Gt: ast.Lt, ast.LtE: ast.GtE, ast.GtE: ast.LtE,
    ast.Eq: ast.Eq, ast.NotEq: ast.NotEq, ast.Is: ast.Is, ast.IsNot: ast.IsNot,
}  # fmt: skip
_COMMUTATIVE = (ast.Add, ast.Mult, ast.BitAnd, ast.BitOr, ast.BitXor)
_FREE = -1


class _Resolver(ScopeResolver):
    """``ScopeResolver`` that also resolves names that are stored or deleted, and more.

    It resolves ``Name`` nodes in ``Store``/``Del`` context, the parameters and the targets of
    ``NamedExpr``, with ``global``/``nonlocal`` declared per scope.
    """

    def __init__(self, index: AstIndex) -> None:
        """Resolves the scopes of a module.

        Args:
            index: Index of the module.
        """
        self._where: dict[int, _Scope] = {}
        self._args: dict[int, _Scope] = {}
        self._decl: dict[int, dict[str, str]] = {}
        super().__init__(index)

    def _arguments(self, args: ast.arguments, outer: _Scope, inner: _Scope) -> list:
        """Records the scope of each parameter, then binds them as ``ScopeResolver`` does.

        Args:
            args: Arguments of the function.
            outer: Scope that contains the function.
            inner: Scope of the function.

        Returns:
            The annotations and default values, each with the outer scope.
        """
        params = [*args.posonlyargs, *args.args, *args.kwonlyargs]
        params += [a for a in (args.vararg, args.kwarg) if a is not None]
        for a in params:
            self._args[id(a)] = inner
        return super()._arguments(args, outer, inner)

    def _enter(self, node: ast.AST, scope: _Scope) -> list[tuple[ast.AST, _Scope]]:
        """Records the scope of names, ``NamedExpr`` targets and declarations, then visits.

        The target of a ``NamedExpr`` belongs to the nearest scope that is not a comprehension.

        Args:
            node: The node to visit.
            scope: Scope of the node.

        Returns:
            The children to visit, each with its scope.
        """
        if isinstance(node, ast.Name):
            self._where[id(node)] = scope
        elif isinstance(node, ast.NamedExpr) and isinstance(node.target, ast.Name):
            target = scope
            while target.kind == "comprehension" and target.parent is not None:
                target = target.parent
            self._where[id(node.target)] = target
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            kind = "global" if isinstance(node, ast.Global) else "nonlocal"
            for n in node.names:
                self._decl.setdefault(id(scope), {})[n] = kind
        return super()._enter(node, scope)

    def _declared(self, scope: _Scope, name: str) -> Optional[str]:
        """Returns how a name is declared in a scope.

        Args:
            scope: The scope.
            name: The name.

        Returns:
            ``"global"``, ``"nonlocal"``, or ``None``.
        """
        return self._decl.get(id(scope), {}).get(name)

    def _nonlocal_owner(self, scope: _Scope, name: str) -> Optional[_Scope]:
        """Finds the scope of a ``nonlocal`` name.

        Args:
            scope: Scope that declares the name ``nonlocal``.
            name: The name.

        Returns:
            The nearest enclosing function scope (class bodies skipped) that binds the name without
            declaring it, the module if one declares it ``global``, or ``None``.
        """
        current = scope.parent
        while current is not None and current.kind != "module":
            if current.kind != "class":
                decl = self._declared(current, name)
                if decl == "global":
                    return self.module
                if decl is None and name in current.bindings:
                    return current
            current = current.parent
        return None

    def _owner(self, scope: _Scope, name: str, store: bool) -> Optional[_Scope]:
        """Finds the scope that owns a name occurrence.

        Args:
            scope: Scope of the occurrence.
            name: The name.
            store: ``True`` for a binding occurrence, which belongs to its own scope unless
                declared.

        Returns:
            The owner scope, or ``None`` for a free name.
        """
        current: Optional[_Scope] = scope
        while current is not None:
            if current.kind == "class" and current is not scope:
                current = current.parent
                continue
            decl = self._declared(current, name)
            if decl == "global":
                return self.module
            if decl == "nonlocal":
                return self._nonlocal_owner(current, name)
            if store or name in current.bindings:
                return current
            current = current.parent
        return None

    def identity(self, node: Union[ast.Name, ast.arg]) -> Identity:
        """Returns the identity of the variable of a name occurrence.

        Args:
            node: A ``Name`` or ``arg`` node.

        Returns:
            ``(scope position, name)``, or ``(-1, name)`` for a free name.
        """
        if isinstance(node, ast.arg):
            return (self._args[id(node)].position, node.arg)
        scope = self._where[id(node)]
        owner = self._owner(scope, node.id, not isinstance(node.ctx, ast.Load))
        return (_FREE, node.id) if owner is None else (owner.position, node.id)

    def label(self, ident: Identity) -> str:
        """Returns a readable label of a variable.

        Args:
            ident: Identity of the variable.

        Returns:
            ``scope:name``, for example ``<module>:x``, ``f:x``, ``f.<lambda@3>:x``; ``<free>:name``
            for a free name.
        """
        pos, name = ident
        if pos == _FREE:
            return f"<free>:{name}"
        return f"{self._scope_label(pos)}:{name}"

    def _scope_label(self, position: int) -> str:
        """Returns the readable path of a scope.

        Args:
            position: Visit position of the scope.

        Returns:
            Function and class names, and ``<kind@line>`` for the other scopes, joined with dots;
            ``<module>`` for the module.
        """
        scopes = {s.position: s for s in self._all_scopes()}
        parts = []
        current: Optional[_Scope] = scopes[position]
        while current is not None and current.kind != "module":
            node = current.node
            line = getattr(node, "lineno", 0)
            if current.kind in ("function", "class"):
                parts.append(getattr(node, "name", "?"))
            else:
                parts.append(f"<{current.kind}@{line}>")
            current = current.parent
        return ".".join(reversed(parts)) or "<module>"

    def _all_scopes(self) -> list[_Scope]:
        """Lists all the scopes met, with their ancestors.

        Returns:
            The scopes, without duplicates.
        """
        out = {id(s): s for s in [*self._where.values(), *self._args.values(), self.module]}
        for s in list(out.values()):
            p = s.parent
            while p is not None:
                out[id(p)] = p
                p = p.parent
        return list(out.values())


def _shape(node: ast.AST) -> str:
    """Returns the shape of a node without the names of the variables.

    It is used to align lists and to decide the swaps of operands.

    Args:
        node: The node.

    Returns:
        A string with the node types, constants and string fields; names and parameters are
        masked.
    """
    if isinstance(node, ast.Name):
        return "N"
    if isinstance(node, ast.arg):
        return "A"
    if isinstance(node, ast.Constant):
        return f"C({node.value!r})"
    parts = [type(node).__name__]
    for _, value in ast.iter_fields(node):
        if isinstance(value, ast.AST):
            parts.append(_shape(value))
        elif isinstance(value, list):
            parts.append("[" + ",".join(_shape(v) for v in value if isinstance(v, ast.AST)) + "]")
        elif isinstance(value, str):
            parts.append(repr(value))
    return "(" + " ".join(parts) + ")"


class _Pairer:
    """Pairs the name occurrences of the original and marked trees.

    Attributes:
        orig: Resolver of the original code.
        marked: Resolver of the marked code.
        pairs: Certain pairs: (identity pair, original name, marked name).
        ambiguous: For each ambiguous swap, the two alternative lists of pairs.
        tentative: Tentative pairs (replaced blocks of several statements); they are used only if
            consistent with the certain ones.
    """
    def __init__(self, orig: _Resolver, marked: _Resolver) -> None:
        """Initializes empty lists of pairs.

        Args:
            orig: Resolver of the original code.
            marked: Resolver of the marked code.
        """
        self.orig = orig
        self.marked = marked
        self.pairs: list[tuple[_Pair, str, str]] = []
        self.ambiguous: list[list[list[tuple[_Pair, str, str]]]] = []
        self.tentative: list[list[tuple[_Pair, str, str]]] = []

    def _record(self, o: Union[ast.Name, ast.arg], m: Union[ast.Name, ast.arg]) -> None:
        """Records the pair of two name occurrences.

        Args:
            o: Occurrence in the original.
            m: Occurrence in the marked code.
        """
        on = o.id if isinstance(o, ast.Name) else o.arg
        mn = m.id if isinstance(m, ast.Name) else m.arg
        self.pairs.append(((self.orig.identity(o), self.marked.identity(m)), on, mn))

    def _sub(self, pairs: list[tuple[ast.AST, ast.AST]]) -> list[tuple[_Pair, str, str]]:
        """Pairs some nodes into a separate list of pairs.

        Args:
            pairs: Pairs of nodes to walk.

        Returns:
            The pairs found; the ambiguous swaps found are added to ``ambiguous``.
        """
        saved_pairs, saved_amb = self.pairs, self.ambiguous
        self.pairs, self.ambiguous = [], []
        for o, m in pairs:
            self.pair(o, m)
        out = self.pairs
        self.pairs, self.ambiguous = saved_pairs, saved_amb + self.ambiguous
        return out

    def _swappable(
        self, ol: ast.AST, orr: ast.AST, ml: ast.AST, mr: ast.AST, direct_ok: bool, swap_ok: bool
    ) -> bool:
        """Pairs two operands directly or swapped.

        Args:
            ol: Left operand of the original.
            orr: Right operand of the original.
            ml: Left operand of the marked code.
            mr: Right operand of the marked code.
            direct_ok: Whether the direct order is allowed by the operators.
            swap_ok: Whether the swapped order is allowed by the operators.

        Returns:
            ``False`` if neither order is possible; ``True`` after pairing (an ambiguous case, with
            both orders matching the shapes, is recorded in ``ambiguous``).
        """
        direct = direct_ok and _shape(ol) == _shape(ml) and _shape(orr) == _shape(mr)
        swapped = swap_ok and _shape(ol) == _shape(mr) and _shape(orr) == _shape(ml)
        if direct and swapped:
            self.ambiguous.append(
                [self._sub([(ol, ml), (orr, mr)]), self._sub([(ol, mr), (orr, ml)])]
            )
        elif swapped:
            self.pair(ol, mr)
            self.pair(orr, ml)
        elif direct or direct_ok:
            self.pair(ol, ml)
            self.pair(orr, mr)
        else:
            return False
        return True

    def pair(self, o: ast.AST, m: ast.AST) -> None:
        """Pairs two subtrees.

        Nodes of different types are not paired. Comparisons with one operator and binary
        operations with the same operator may be paired with swapped operands; the other nodes are
        walked field by field.

        Args:
            o: Node of the original.
            m: Node of the marked code.
        """
        if type(o) is not type(m):
            return
        if isinstance(o, ast.Name):
            self._record(o, m)  # type: ignore[arg-type]
            return
        if isinstance(o, ast.arg):
            self._record(o, m)  # type: ignore[arg-type]
            if o.annotation is not None and m.annotation is not None:  # type: ignore[attr-defined]
                self.pair(o.annotation, m.annotation)  # type: ignore[attr-defined]
            return
        if isinstance(o, ast.Compare) and isinstance(m, ast.Compare):
            if len(o.ops) == len(m.ops) == 1:
                oop, mop = type(o.ops[0]), type(m.ops[0])
                if self._swappable(
                    o.left, o.comparators[0], m.left, m.comparators[0],
                    oop is mop, _MIRROR.get(oop) is mop,
                ):  # fmt: skip
                    return
        if isinstance(o, ast.BinOp) and isinstance(m, ast.BinOp):
            if type(o.op) is type(m.op):
                self._swappable(
                    o.left, o.right, m.left, m.right, True, isinstance(o.op, _COMMUTATIVE)
                )
            return
        for (_, ov), (_, mv) in zip(ast.iter_fields(o), ast.iter_fields(m)):
            if isinstance(ov, ast.AST) and isinstance(mv, ast.AST):
                self.pair(ov, mv)
            elif isinstance(ov, list) and isinstance(mv, list):
                self._pair_lists(ov, mv)

    def _pair_lists(self, ov: list, mv: list) -> None:
        """Pairs two lists of nodes.

        Lists of the same length are paired element by element. Otherwise they are aligned on
        the shape with the names masked: statements that were only renamed coincide, rewritten
        ones (for example ``list_comp``: 1 statement against 2) stay unpaired. Next to a rewriting
        that changes the number of statements, a short block can pair different statements with
        the same shape (``h = []`` and ``seen = []``), so those pairs are tentative.

        Args:
            ov: List of the original.
            mv: List of the marked code.
        """
        ov = [x for x in ov if isinstance(x, ast.AST)]
        mv = [x for x in mv if isinstance(x, ast.AST)]
        if len(ov) == len(mv):
            for a, b in zip(ov, mv):
                self.pair(a, b)
            return
        sm = difflib.SequenceMatcher(
            None, [_shape(x) for x in ov], [_shape(x) for x in mv], autojunk=False
        )
        ops = sm.get_opcodes()
        for k, (tag, i1, i2, j1, j2) in enumerate(ops):
            if tag not in ("equal", "replace") or i2 - i1 != j2 - j1:
                continue
            pairs = list(zip(ov[i1:i2], mv[j1:j2]))
            near = [ops[x][0] for x in (k - 1, k + 1) if 0 <= x < len(ops)]
            if tag == "equal" and (i2 - i1 >= 2 or all(n == "equal" for n in near)):
                for a, b in pairs:
                    self.pair(a, b)
            else:
                self.tentative.append(self._sub(pairs))


@dataclass
class RenameCheck:
    """Outcome of the check.

    Attributes:
        ok: ``True`` if there are no violations and both codes parse.
        violations: Descriptions of the violations.
        n_pairs: Number of certain pairs.
        n_ambiguous_skipped: Ambiguous pairings skipped (both orders consistent with the certain
            pairs).
        n_tentative_dropped: Tentative blocks dropped because inconsistent with the certain pairs.
        n_variables_original: Variables of the original (free names excluded).
        n_variables_marked: Variables of the marked code (free names excluded).
        n_unpaired_original: Variables of the original never paired (they appear only in rewritten
            subtrees): not checked.
        n_unpaired_marked: Variables of the marked code never paired: not checked.
        error: Error of the parsing, if a code does not parse.
    """

    ok: bool
    violations: list[str] = field(default_factory=list)
    n_pairs: int = 0
    n_ambiguous_skipped: int = 0
    n_tentative_dropped: int = 0
    n_variables_original: int = 0
    n_variables_marked: int = 0
    n_unpaired_original: int = 0
    n_unpaired_marked: int = 0
    error: Optional[str] = None


def _identities(res: _Resolver, tree: ast.AST) -> set[Identity]:
    """Collects the identities of the variables of a tree.

    Args:
        res: Resolver of the tree.
        tree: The tree.

    Returns:
        The identities of the resolved occurrences, free names excluded.
    """
    out: set[Identity] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Name, ast.arg)) and (
            id(node) in res._where or id(node) in res._args
        ):
            ident = res.identity(node)
            if ident[0] != _FREE:
                out.add(ident)
    return out


def _consistent(
    pairs: list[tuple[_Pair, str, str]],
    fwd: dict[Identity, set[Identity]],
    bwd: dict[Identity, set[Identity]],
) -> bool:
    """Checks whether some pairs agree with the pairs accepted so far.

    Args:
        pairs: Candidate pairs.
        fwd: Accepted pairs, from the original to the marked code.
        bwd: Accepted pairs, from the marked code to the original.

    Returns:
        ``True`` if no pair contradicts an accepted one.
    """
    for (o, m), _, _ in pairs:
        if (o in fwd and fwd[o] != {m}) or (m in bwd and bwd[m] != {o}):
            return False
    return True


def check_renaming(original: str, marked: str) -> RenameCheck:
    """Checks that the renaming from ``original`` to ``marked`` is a bijection.

    The bijection is between the variables of the two codes, scope by scope (see the module
    docstring). Nothing is modified. The ambiguous pairings are resolved repeatedly: one consistent
    alternative is accepted; with none, the first alternative is accepted; with two, the pairing
    stays pending and is counted as skipped. A free name that changes is also a violation.

    Args:
        original: Original code.
        marked: Marked code.

    Returns:
        The outcome; ``ok=False`` with ``error`` if one of the two codes does not parse.
    """
    try:
        oi, mi = AstIndex.from_code(original), AstIndex.from_code(marked)
    except (SyntaxError, ValueError) as exc:
        return RenameCheck(ok=False, error=f"{type(exc).__name__}: {exc}")
    orig, mark = _Resolver(oi), _Resolver(mi)
    pairer = _Pairer(orig, mark)
    pairer.pair(oi.tree, mi.tree)
    fwd: dict[Identity, set[Identity]] = {}
    bwd: dict[Identity, set[Identity]] = {}
    names: dict[_Pair, tuple[str, str]] = {}

    def add(pairs: list[tuple[_Pair, str, str]]) -> None:
        """Accepts some pairs."""
        for (o, m), on, mn in pairs:
            fwd.setdefault(o, set()).add(m)
            bwd.setdefault(m, set()).add(o)
            names.setdefault((o, m), (on, mn))

    add(pairer.pairs)
    pending = list(pairer.ambiguous)
    changed = True
    while pending and changed:
        changed = False
        rest = []
        for alternatives in pending:
            good = [alt for alt in alternatives if _consistent(alt, fwd, bwd)]
            if len(good) == 1:
                add(good[0])
                changed = True
            elif not good:
                add(alternatives[0])
                changed = True
            else:
                rest.append(alternatives)
        pending = rest
    dropped = 0
    for group in pairer.tentative:
        if _consistent(group, fwd, bwd):
            add(group)
        else:
            dropped += 1
    violations = []
    for o, ms in sorted(fwd.items()):
        if len(ms) > 1:
            got = ", ".join(sorted(mark.label(m) for m in ms))
            violations.append(f"original {orig.label(o)} -> marked {got}")
    for m, os_ in sorted(bwd.items()):
        if len(os_) > 1:
            got = ", ".join(sorted(orig.label(o) for o in os_))
            violations.append(f"marked {mark.label(m)} <- original {got}")
    for (o, m), (on, mn) in sorted(names.items()):
        if (o[0] == _FREE or m[0] == _FREE) and on != mn:
            violations.append(f"free name changed: {orig.label(o)} -> {mark.label(m)}")
    vo, vm = _identities(orig, oi.tree), _identities(mark, mi.tree)
    return RenameCheck(
        ok=not violations,
        violations=violations,
        n_pairs=len(pairer.pairs),
        n_ambiguous_skipped=len(pending),
        n_tentative_dropped=dropped,
        n_variables_original=len(vo),
        n_variables_marked=len(vm),
        n_unpaired_original=len(vo - set(fwd)),
        n_unpaired_marked=len(vm - set(bwd)),
    )
