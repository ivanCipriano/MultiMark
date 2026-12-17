"""Inventory of the candidate channels (step P0-bis of the development plan, before phase P1).

For each sample it counts, **on the ``ast`` and without transforming anything**, the
occurrences of 23 patterns that could become channels (many come from the transformations of
Zottarelli, with codes ``T<n>``). Each pattern has a short name and one counter per form
(``cand_<name>_f<i>``). The count is used only to decide which channels are worth studying:
**no pattern here is a channel**. The semantic conditions (types, purity, equivalence) are not
checked, except where stated.

Limits due to reading on the ``ast`` (fixed rule: no channel that depends on spaces, line
breaks or comments):

- ``i`` (``elif`` / ``else: if``, T9): the two writings give the **same** ``ast``
  (``orelse = [If]``); only the occurrence is counted, with a single counter. It cannot be a
  channel.
- ``r`` (constants): ``0.5``/``.5`` and ``1e3``/``1000.0`` give the same ``Constant``; only
  ``c1 ** c2`` between constants is counted (``10**3``), whose other form (``1000``) cannot be
  recognized.
- ``p.f1`` and ``w.f1`` coincide with ``e.f1`` (truth test ``a`` / ``not a`` in a condition),
  and ``w.f2`` is the subset ``len(x) == 0`` of ``e.f0``: they are counters repeated for
  readability.
- The patterns overlap (for example ``range(n)`` of ``k.f1`` is also inside ``b.f0``; ``h.f0``
  is also ``a.f0``): adding up the counters gives an **upper bound**.

**Capacity estimate: three variants** (decisions of Ivan, 13 November 2026).

- ``prudent``: only the forms of ``Pattern.site_forms``, that is those that can be turned into
  the other one without knowing the types. Left out: ``e.f1`` (``if a:`` as a form of
  ``len(a) > 0``), ``g.f0`` (``s.split()`` with ``s`` of unknown type), ``h.f2``
  (``return c``), the patterns ``p`` and ``w``, and ``u`` (already the channel
  ``aug_assign``).
- ``all_forms``: all the forms, ``p`` and ``w`` included (without the repeated counters).
- ``no_overlap``: the forms of the prudent variant, without double counting. Each occurrence
  "owns" the nodes that the transformation would rewrite (like the ``owned`` sets of the
  channels). Priority: first the sites of the eight existing channels (an occurrence that
  touches a node that is already a site does not count), then the patterns in decreasing order
  of frequency; a node counted by a pattern does not count for the following ones. The
  frequency of the ranking is that of the occurrences that do not touch existing sites.

``i`` and ``r`` cannot be channels (the two writings give the same ``ast``) and ``u`` is
already a channel: they are counted only as a note and stay out of all the estimates.

Attributes:
    PATTERNS: The 23 candidate patterns, by letter.
    PATTERNS_BY_NAME: Each pattern by its short name.
    COUNTERS: Names of all the counters, in the order of the patterns and their forms.
    STR_PRODUCERS: Functions whose result is always a ``str`` (guard of ``g.f0_guarded``,
        channel 15 of §3.3.1b of ``PIPELINE_metodo.md``), if not redefined in the module.
    STR_METHODS: Methods of ``str`` counted by ``g`` (T39); list confirmed by Ivan (13
        November 2026).
    ESTIMATE_KS: Numbers of top patterns of the ranking used by the estimate.
    ESTIMATE_THRESHOLDS: Site thresholds of the estimate.
    VARIANTS: Variants of the capacity estimate.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from typing import Optional

from multimark._astindex import (
    AstIndex,
    is_numeric_constant,
    is_pure,
    iter_preorder,
    module_bindings,
)


@dataclass(frozen=True)
class Pattern:
    """Candidate pattern.

    Attributes:
        letter: Letter of the pattern in the original request.
        name: Short name, used in the counters.
        forms: Description of each form.
        source: Code of the transformation of Zottarelli it comes from (``T<n>``), or ``""``.
        site_forms: Forms used by the prudent estimate.
        note: Remark on the pattern.
        form_ids: Identifiers of the forms (by default ``f0``, ``f1``, ...); ``g`` also has
            ``f0_guarded``.
    """

    letter: str
    name: str
    forms: tuple[str, ...]
    source: str = ""
    site_forms: tuple[int, ...] = ()
    note: str = ""
    form_ids: tuple[str, ...] = ()

    def form_id(self, form: int) -> str:
        """Returns the identifier of a form.

        Args:
            form: Index of the form.

        Returns:
            ``form_ids[form]``, or ``f<form>`` when ``form_ids`` is empty.
        """
        return self.form_ids[form] if self.form_ids else f"f{form}"

    def counter(self, form: int) -> str:
        """Returns the name of the counter of a form.

        Args:
            form: Index of the form.

        Returns:
            ``cand_<name>_<form id>``.
        """
        return f"cand_{self.name}_{self.form_id(form)}"

    @property
    def counters(self) -> tuple[str, ...]:
        """Names of the counters of all the forms, in order."""
        return tuple(self.counter(i) for i in range(len(self.forms)))


PATTERNS: tuple[Pattern, ...] = (
    Pattern("a", "else_return", ("if c: return X / else: return Y",
            "if c: return X / return Y (senza else)"), "T16", (0, 1)),
    Pattern("b", "range_len", ("for i in range(len(a)) con a[i] nel corpo",
            "for i, x in enumerate(a)"), "T38", (0, 1)),
    Pattern("c", "square", ("x * x (x puro)", "x ** 2"), "T7", (0, 1)),
    Pattern("d", "not_eq", ("not a == b", "a != b"), "", (0, 1)),
    Pattern("e", "len_test", ("len(a) == 0 / len(a) > 0, != 0, >= 1",
            "a / not a in una condizione"), "",
            (0,), "semantica da verificare (tipo di a)"),
    Pattern("f", "slice_bound", ("a[0:n] / a[i:len(a)]", "a[:n] / a[i:]"), "T2", (0, 1)),
    Pattern("g", "str_method", ("s.split(...), s.join(...), s.strip(...) ecc.",
            "str.split(s, ...) ecc.",
            "s.m(...) con s stringa garantita: letterale, f-string, input/str/repr/format(...) "
            "(sottoinsieme di f0)"),
            "T39", (1, 2), "tipo di s ignoto nella forma 0 senza guardia",
            ("f0", "f1", "f0_guarded")),
    Pattern("h", "bool_return", ("if c: return True / else: return False", "return bool(c)",
            "return <Compare|BoolOp|not>"), "", (0, 1)),
    Pattern("i", "elif", ("elif / else: if (stesso ast)",), "T9", (),
            "le due scritture non si distinguono sull'ast"),
    Pattern("j", "nested_if", ("if a: if b: (senza else)", "if a and b: (senza else)"), "T17",
            (0, 1)),
    Pattern("k", "range_zero", ("range(0, n)", "range(n)"), "", (0, 1)),
    Pattern("l", "or_eq", ("a == b or a == c", "a in (b, c)"), "T6", (0, 1),
            "a valutato una o più volte"),
    Pattern("m", "identity_comp", ("[x for x in a]", "list(a)"), "T31", (0, 1)),
    Pattern("n", "sorted_rev", ("sorted(a)[::-1]", "sorted(a, reverse=True)"), "", (0, 1),
            "ordine degli elementi uguali da verificare (stabilità)"),
    Pattern("o", "str_build", ("f-string", "'...'.format(...)", "concatenazione + con str()"),
            "", (0, 1, 2)),
    Pattern("p", "bool_cmp", ("a == True / a == False / a is True / a is False",
            "a / not a in una condizione (= e.f1)"), "", (), "non equivalenti senza tipi"),
    Pattern("q", "while_break", ("while True: con un solo if ...: break in testa",
            "while not cond:"), "", (0, 1)),
    Pattern("r", "const_pow", ("c1 ** c2 fra costanti numeriche (10**3)",), "", (),
            "1000 / 1e3 / 1000.0 non si distinguono sull'ast"),
    Pattern("s", "get_none", ("d.get(k, None)", "d.get(k)"), "", (0, 1)),
    Pattern("t", "return_none", ("return None", "return"), "", (0, 1)),
    Pattern("u", "aug_inc", ("x = x ± c", "x ±= c"), "", (),
            "già coperto da aug_assign: solo per confronto"),
    Pattern("v", "max_ternary", ("max(a, b)", "a if a > b else b"), "", (0, 1),
            "con pareggi max restituisce il primo argomento"),
    Pattern("w", "empty_str", ('s == ""', "not s / s in una condizione (= e.f1)",
            "len(s) == 0 (sottoinsieme di e.f0)"), "", (), "non equivalenti senza tipi"),
)  # fmt: skip

PATTERNS_BY_NAME = {p.name: p for p in PATTERNS}
COUNTERS: tuple[str, ...] = tuple(c for p in PATTERNS for c in p.counters)

STR_PRODUCERS = frozenset({"input", "str", "repr", "format"})

STR_METHODS = frozenset(
    {"split", "join", "strip", "lstrip", "rstrip", "lower", "upper", "replace", "startswith",
     "endswith"}
)  # fmt: skip

_LOOPS = (ast.For, ast.AsyncFor, ast.While)
_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)


def _same(a: ast.AST, b: ast.AST) -> bool:
    """Checks whether two subtrees are equal (``ast.dump`` without positions).

    Args:
        a: First subtree.
        b: Second subtree.

    Returns:
        ``True`` if they are equal.
    """
    return ast.dump(a) == ast.dump(b)


def _simple(e: ast.AST) -> bool:
    """Checks whether an expression is a ``Name``, ``Attribute`` or ``Subscript``.

    Args:
        e: The expression.

    Returns:
        ``True`` for those node types.
    """
    return isinstance(e, (ast.Name, ast.Attribute, ast.Subscript))


def _call_to(node: ast.AST, name: str, n_args: Optional[int] = None) -> bool:
    """Checks whether a node is a call ``name(...)`` without ``*args``.

    Args:
        node: The node.
        name: Name of the called function.
        n_args: Required number of positional arguments, or ``None`` for any.

    Returns:
        ``True`` for such a call.
    """
    if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)):
        return False
    if node.func.id != name or any(isinstance(a, ast.Starred) for a in node.args):
        return False
    return n_args is None or len(node.args) == n_args


def _const(e: ast.AST, value: object) -> bool:
    """Checks whether an expression is a constant equal to a value of the same type.

    ``0`` is not ``False``.

    Args:
        e: The expression.
        value: The value.

    Returns:
        ``True`` for a ``Constant`` of the same type and value.
    """
    return isinstance(e, ast.Constant) and type(e.value) is type(value) and e.value == value


def _single_return(body: list) -> bool:
    """Checks whether a body is a single ``return`` statement.

    Args:
        body: List of statements.

    Returns:
        ``True`` if so.
    """
    return len(body) == 1 and isinstance(body[0], ast.Return)


def _single_compare(node: ast.AST, ops: tuple) -> bool:
    """Checks whether a node is a comparison with a single operator of some types.

    Args:
        node: The node.
        ops: Allowed operator types.

    Returns:
        ``True`` if so.
    """
    return isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], ops)


def _is_len_of(e: ast.AST) -> bool:
    """Checks whether an expression is ``len(x)`` with one argument and no keywords.

    Args:
        e: The expression.

    Returns:
        ``True`` if so.
    """
    return _call_to(e, "len", 1) and not e.keywords  # type: ignore[attr-defined]


def _condition_atoms(e: ast.AST) -> list:
    """Splits a condition into the operands of its boolean operations.

    Args:
        e: The condition.

    Returns:
        The atoms, left to right; the condition itself if it is not a ``BoolOp``.
    """
    if isinstance(e, ast.BoolOp):
        return [a for v in e.values for a in _condition_atoms(v)]
    return [e]


def _breaks_in(stmts: list) -> int:
    """Counts the ``break`` statements that belong to a loop.

    Nested loops and functions are excluded; a ``break`` in the ``else`` of a nested loop belongs
    to the outer loop and is counted.

    Args:
        stmts: Body of the loop.

    Returns:
        The number of ``break`` statements.
    """
    n = 0
    stack = list(stmts)
    while stack:
        node = stack.pop()
        if isinstance(node, ast.Break):
            n += 1
        elif not isinstance(node, (*_LOOPS, *_SCOPES)):
            stack.extend(ast.iter_child_nodes(node))
        elif isinstance(node, _LOOPS):
            stack.extend(node.orelse)
    return n


def _str_call(e: ast.AST) -> bool:
    """Checks whether an expression is a call to ``str``.

    Args:
        e: The expression.

    Returns:
        ``True`` if so.
    """
    return _call_to(e, "str")


def _add_chain(e: ast.AST) -> list:
    """Splits a chain of ``+`` into its operands.

    Args:
        e: The expression.

    Returns:
        The operands, left to right.
    """
    if isinstance(e, ast.BinOp) and isinstance(e.op, ast.Add):
        return _add_chain(e.left) + _add_chain(e.right)
    return [e]


class _Counter:
    """Occurrences of the patterns in a module.

    Attributes:
        bound: Names with a binding in the module (redefined builtins).
        counts: Number of occurrences of each counter.
        hits: Occurrences as (counter, node, ``id`` of the owned nodes), in visit order.
    """
    def __init__(self, bound: frozenset[str] = frozenset()) -> None:
        """Initializes all the counters to zero.

        Args:
            bound: Names with a binding in the module.
        """
        self.bound = bound
        self.counts = {c: 0 for c in COUNTERS}
        self.hits: list[tuple[str, ast.AST, frozenset[int]]] = []

    def add(self, name: str, form: int, node: ast.AST, *owned: ast.AST) -> None:
        """Records an occurrence.

        Args:
            name: Short name of the pattern.
            form: Index of the form.
            node: Root node of the occurrence.
            *owned: Nodes, besides ``node``, that the transformation would rewrite (used by the
                estimate without overlaps).
        """
        key = PATTERNS_BY_NAME[name].counter(form)
        self.counts[key] += 1
        self.hits.append((key, node, frozenset(id(n) for n in (node, *owned))))


def _visit_if(
    node: ast.AST, index: AstIndex, out: _Counter, parent: Optional[ast.AST]
) -> None:
    """Counts the patterns rooted in an ``If``: ``a``, ``h``, ``i`` and ``j``.

    ``a`` and ``h``: a ``return`` in both branches, or a ``return`` after the ``if``; ``i``: an
    ``orelse`` made of a single ``If``; ``j``: nested ``if`` statements without ``else``, or
    ``if a and b``.

    Args:
        node: The visited node.
        index: Index of the module.
        out: Counter that records the occurrences.
        parent: Parent of ``node``.
    """
    if isinstance(node, ast.If):
        if _single_return(node.body):
            if node.orelse and _single_return(node.orelse):
                out.add("else_return", 0, node)
                r0, r1 = node.body[0], node.orelse[0]
                assert isinstance(r0, ast.Return) and isinstance(r1, ast.Return)
                if r0.value is not None and r1.value is not None:
                    if _const(r0.value, True) and _const(r1.value, False):
                        out.add("bool_return", 0, node, r0, r1)
            elif not node.orelse and isinstance(index.next_sibling(node), ast.Return):
                out.add("else_return", 1, node)
        if len(node.orelse) == 1 and isinstance(node.orelse[0], ast.If):
            out.add("elif", 0, node)
        if not node.orelse:
            inner = node.body[0] if len(node.body) == 1 else None
            if isinstance(inner, ast.If) and not inner.orelse:
                out.add("nested_if", 0, node, inner)
            if isinstance(node.test, ast.BoolOp) and isinstance(node.test.op, ast.And):
                out.add("nested_if", 1, node, node.test)


def _visit_condition(
    node: ast.AST, index: AstIndex, out: _Counter, parent: Optional[ast.AST]
) -> None:
    """Counts the truth tests in a condition: ``e.f1``, ``p.f1`` and ``w.f1``.

    The atoms of the test of an ``If``, ``While``, ``IfExp`` or ``Assert`` that are a name, an
    attribute or a subscript, possibly under ``not``.

    Args:
        node: The visited node.
        index: Index of the module.
        out: Counter that records the occurrences.
        parent: Parent of ``node``.
    """
    if isinstance(node, (ast.If, ast.While, ast.IfExp, ast.Assert)):
        for atom in _condition_atoms(node.test):
            if _simple(atom) or (
                isinstance(atom, ast.UnaryOp)
                and isinstance(atom.op, ast.Not)
                and _simple(atom.operand)
            ):
                for name in ("len_test", "bool_cmp", "empty_str"):
                    out.add(name, 1, atom, *ast.iter_child_nodes(atom))


def _visit_for(
    node: ast.AST, index: AstIndex, out: _Counter, parent: Optional[ast.AST]
) -> None:
    """Counts pattern ``b``: ``range(len(a))`` with ``a[i]`` in the body, or ``enumerate(a)``.

    Args:
        node: The visited node.
        index: Index of the module.
        out: Counter that records the occurrences.
        parent: Parent of ``node``.
    """
    if type(node) is ast.For:
        it, target = node.iter, node.target
        if (
            isinstance(target, ast.Name) and _call_to(it, "range", 1) and _is_len_of(it.args[0])  # type: ignore[attr-defined]
        ):
            seq = it.args[0].args[0]  # type: ignore[attr-defined]
            if any(
                isinstance(n, ast.Subscript)
                and _same(n.value, seq)
                and isinstance(n.slice, ast.Name)
                and n.slice.id == target.id
                for stmt in node.body
                for n in iter_preorder(stmt)
            ):
                out.add("range_len", 0, node, target, it, it.args[0])  # type: ignore[attr-defined]
        if (
            isinstance(target, ast.Tuple)
            and len(target.elts) == 2
            and all(isinstance(e, ast.Name) for e in target.elts)
            and _call_to(it, "enumerate", 1)
            and not it.keywords  # type: ignore[attr-defined]
        ):
            out.add("range_len", 1, node, target, it)


def _visit_binop(
    node: ast.AST, index: AstIndex, out: _Counter, parent: Optional[ast.AST]
) -> None:
    """Counts the patterns rooted in a ``BinOp``: ``c``, ``r`` and ``o.f2``.

    ``c``: ``x * x`` (``x`` pure) and ``x ** 2``; ``r``: constant ``**`` constant; ``o.f2``:
    the outermost chain of ``+`` that contains ``str(...)``.

    Args:
        node: The visited node.
        index: Index of the module.
        out: Counter that records the occurrences.
        parent: Parent of ``node``.
    """
    if isinstance(node, ast.BinOp):
        if isinstance(node.op, ast.Mult) and _same(node.left, node.right) and is_pure(node.left):
            out.add("square", 0, node)
        if isinstance(node.op, ast.Pow) and _const(node.right, 2):
            out.add("square", 1, node)
        if (
            isinstance(node.op, ast.Pow)
            and is_numeric_constant(node.left)
            and is_numeric_constant(node.right)
        ):
            out.add("const_pow", 0, node)
        if isinstance(node.op, ast.Add) and not (
            isinstance(parent, ast.BinOp) and isinstance(parent.op, ast.Add)
        ):
            if any(_str_call(e) for e in _add_chain(node)):
                out.add("str_build", 2, node)


def _visit_not(
    node: ast.AST, index: AstIndex, out: _Counter, parent: Optional[ast.AST]
) -> None:
    """Counts pattern ``d.f0``: ``not a == b``.

    Args:
        node: The visited node.
        index: Index of the module.
        out: Counter that records the occurrences.
        parent: Parent of ``node``.
    """
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        if _single_compare(node.operand, (ast.Eq,)):
            out.add("not_eq", 0, node, node.operand)


def _visit_compare(
    node: ast.AST, index: AstIndex, out: _Counter, parent: Optional[ast.AST]
) -> None:
    """Counts the patterns rooted in a comparison with one operator.

    ``d.f1``: ``a != b``; ``e.f0``: ``len(a) == 0``, ``len(a) > 0``, ``len(a) != 0``,
    ``len(a) >= 1``; ``w.f2``: ``len(s) == 0``; ``p.f0``: comparisons with ``True``/``False``;
    ``w.f0``: ``s == ""``; ``l.f1``: ``a in (b, c)``.

    Args:
        node: The visited node.
        index: Index of the module.
        out: Counter that records the occurrences.
        parent: Parent of ``node``.
    """
    if isinstance(node, ast.Compare) and len(node.ops) == 1:
        op, left, right = node.ops[0], node.left, node.comparators[0]
        if isinstance(op, ast.NotEq):
            out.add("not_eq", 1, node)
        if _is_len_of(left) and (
            (_const(right, 0) and isinstance(op, (ast.Eq, ast.Gt, ast.NotEq)))
            or (_const(right, 1) and isinstance(op, ast.GtE))
        ):
            out.add("len_test", 0, node, left)
        if _is_len_of(left) and _const(right, 0) and isinstance(op, ast.Eq):
            out.add("empty_str", 2, node, left)
        if isinstance(op, (ast.Eq, ast.Is)) and any(
            _const(e, True) or _const(e, False) for e in (left, right)
        ):
            out.add("bool_cmp", 0, node)
        if isinstance(op, ast.Eq) and (_const(left, "") or _const(right, "")):
            out.add("empty_str", 0, node)
        if isinstance(op, ast.In) and isinstance(right, (ast.Tuple, ast.List, ast.Set)):
            out.add("or_eq", 1, node, right)


def _visit_slice(
    node: ast.AST, index: AstIndex, out: _Counter, parent: Optional[ast.AST]
) -> None:
    """Counts the patterns rooted in a slice: ``f`` and ``n.f0``.

    ``f``: superfluous bounds (``a[0:n]``, ``a[i:len(a)]``) or a single bound; ``n.f0``:
    ``sorted(a)[::-1]``.

    Args:
        node: The visited node.
        index: Index of the module.
        out: Counter that records the occurrences.
        parent: Parent of ``node``.
    """
    if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Slice):
        sl = node.slice
        if sl.step is None:
            explicit = (sl.lower is not None and _const(sl.lower, 0) and sl.upper is not None) or (
                sl.lower is not None
                and sl.upper is not None
                and _is_len_of(sl.upper)
                and _same(sl.upper.args[0], node.value)  # type: ignore[attr-defined]
            )
            if explicit:
                out.add("slice_bound", 0, node, sl)
            elif (sl.lower is None) != (sl.upper is None):
                out.add("slice_bound", 1, node, sl)
        step = sl.step
        minus_one = _const(step, -1) if step is not None else False
        if (
            step is not None
            and isinstance(step, ast.UnaryOp)
            and isinstance(step.op, ast.USub)
            and _const(step.operand, 1)
        ):
            minus_one = True
        if minus_one and sl.lower is None and sl.upper is None and _call_to(node.value, "sorted"):
            out.add("sorted_rev", 0, node, sl, node.value)


def _visit_call(
    node: ast.AST, index: AstIndex, out: _Counter, parent: Optional[ast.AST]
) -> None:
    """Counts the patterns rooted in a call.

    ``g``: methods of ``str``; ``k``: ``range(0, n)`` / ``range(n)``; ``m.f1``: ``list(a)``;
    ``n.f1``: ``sorted(a, reverse=True)``; ``o.f1``: ``'...'.format(...)``; ``s``:
    ``d.get(k, None)`` / ``d.get(k)``; ``v.f0``: ``max(a, b)``.

    Args:
        node: The visited node.
        index: Index of the module.
        out: Counter that records the occurrences.
        parent: Parent of ``node``.
    """
    if isinstance(node, ast.Call):
        func = node.func
        if isinstance(func, ast.Attribute) and func.attr in STR_METHODS:
            is_type_call = isinstance(func.value, ast.Name) and func.value.id == "str"
            out.add("str_method", 1 if is_type_call else 0, node, func)
            if not is_type_call and _str_receiver(func.value, out.bound):
                out.add("str_method", 2, node, func)
        if _call_to(node, "range") and not node.keywords:
            if len(node.args) == 2 and _const(node.args[0], 0):
                out.add("range_zero", 0, node)
            elif len(node.args) == 1:
                out.add("range_zero", 1, node)
        if _call_to(node, "list", 1) and not node.keywords:
            out.add("identity_comp", 1, node)
        if _call_to(node, "sorted") and any(
            k.arg == "reverse" and _const(k.value, True) for k in node.keywords
        ):
            out.add("sorted_rev", 1, node)
        if (
            isinstance(func, ast.Attribute)
            and func.attr == "format"
            and isinstance(func.value, ast.Constant)
            and isinstance(func.value.value, str)
        ):
            out.add("str_build", 1, node, func)
        if isinstance(func, ast.Attribute) and func.attr == "get" and not node.keywords:
            if len(node.args) == 2 and _const(node.args[1], None):
                out.add("get_none", 0, node)
            elif len(node.args) == 1:
                out.add("get_none", 1, node)
        if _call_to(node, "max", 2) and not node.keywords:
            out.add("max_ternary", 0, node)


def _visit_return(
    node: ast.AST, index: AstIndex, out: _Counter, parent: Optional[ast.AST]
) -> None:
    """Counts the patterns rooted in a ``return``: ``h.f1``, ``h.f2`` and ``t``.

    Args:
        node: The visited node.
        index: Index of the module.
        out: Counter that records the occurrences.
        parent: Parent of ``node``.
    """
    if isinstance(node, ast.Return):
        value = node.value
        if value is None:
            out.add("return_none", 1, node)
        else:
            if _const(value, None):
                out.add("return_none", 0, node)
            if _call_to(value, "bool", 1) and not value.keywords:  # type: ignore[attr-defined]
                out.add("bool_return", 1, node, value)
            if isinstance(value, (ast.Compare, ast.BoolOp)) or (
                isinstance(value, ast.UnaryOp) and isinstance(value.op, ast.Not)
            ):
                out.add("bool_return", 2, node)


def _visit_or(
    node: ast.AST, index: AstIndex, out: _Counter, parent: Optional[ast.AST]
) -> None:
    """Counts pattern ``l.f0``: ``a == b or a == c``.

    Args:
        node: The visited node.
        index: Index of the module.
        out: Counter that records the occurrences.
        parent: Parent of ``node``.
    """
    if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or):
        values = node.values
        if (
            all(_single_compare(v, (ast.Eq,)) for v in values)
            and all(
                _same(v.left, values[0].left)  # type: ignore[attr-defined]
                for v in values[1:]
            )
        ):
            out.add("or_eq", 0, node, *values)


def _visit_list_comp(
    node: ast.AST, index: AstIndex, out: _Counter, parent: Optional[ast.AST]
) -> None:
    """Counts pattern ``m.f0``: ``[x for x in a]``.

    Args:
        node: The visited node.
        index: Index of the module.
        out: Counter that records the occurrences.
        parent: Parent of ``node``.
    """
    if isinstance(node, ast.ListComp) and len(node.generators) == 1:
        gen = node.generators[0]
        if (
            not gen.ifs
            and not gen.is_async
            and isinstance(gen.target, ast.Name)
            and isinstance(node.elt, ast.Name)
            and node.elt.id == gen.target.id
        ):
            out.add("identity_comp", 0, node, gen)


def _visit_fstring(
    node: ast.AST, index: AstIndex, out: _Counter, parent: Optional[ast.AST]
) -> None:
    """Counts pattern ``o.f0``: an f-string, not the nested format specs.

    Args:
        node: The visited node.
        index: Index of the module.
        out: Counter that records the occurrences.
        parent: Parent of ``node``.
    """
    if isinstance(node, ast.JoinedStr) and not isinstance(parent, ast.FormattedValue):
        out.add("str_build", 0, node)


def _visit_while(
    node: ast.AST, index: AstIndex, out: _Counter, parent: Optional[ast.AST]
) -> None:
    """Counts pattern ``q``: ``while True:`` with a leading ``if ...: break``, or ``while not``.

    Args:
        node: The visited node.
        index: Index of the module.
        out: Counter that records the occurrences.
        parent: Parent of ``node``.
    """
    if isinstance(node, ast.While):
        first = node.body[0]
        if (
            _const(node.test, True)
            and isinstance(first, ast.If)
            and len(first.body) == 1
            and isinstance(first.body[0], ast.Break)
            and not first.orelse
            and _breaks_in(node.body) == 1
        ):
            out.add("while_break", 0, node, first, first.body[0])
        if isinstance(node.test, ast.UnaryOp) and isinstance(node.test.op, ast.Not):
            out.add("while_break", 1, node, node.test)


def _visit_ifexp(
    node: ast.AST, index: AstIndex, out: _Counter, parent: Optional[ast.AST]
) -> None:
    """Counts pattern ``v.f1``: ``a if a > b else b`` (or ``b if a < b else a``).

    Args:
        node: The visited node.
        index: Index of the module.
        out: Counter that records the occurrences.
        parent: Parent of ``node``.
    """
    if isinstance(node, ast.IfExp) and _single_compare(
        node.test, (ast.Gt, ast.GtE, ast.Lt, ast.LtE)
    ):
        test = node.test
        assert isinstance(test, ast.Compare)
        a, b = test.left, test.comparators[0]
        if isinstance(test.ops[0], (ast.Gt, ast.GtE)):
            hit = _same(node.body, a) and _same(node.orelse, b)
        else:
            hit = _same(node.body, b) and _same(node.orelse, a)
        if hit:
            out.add("max_ternary", 1, node, test)


def _visit_aug_inc(
    node: ast.AST, index: AstIndex, out: _Counter, parent: Optional[ast.AST]
) -> None:
    """Counts pattern ``u``: ``x = x ± c`` / ``x ±= c`` (comparison with ``aug_assign``).

    Args:
        node: The visited node.
        index: Index of the module.
        out: Counter that records the occurrences.
        parent: Parent of ``node``.
    """
    if isinstance(node, ast.Assign) and len(node.targets) == 1:
        t, v = node.targets[0], node.value
        if (
            isinstance(t, ast.Name)
            and isinstance(v, ast.BinOp)
            and isinstance(v.op, (ast.Add, ast.Sub))
            and isinstance(v.left, ast.Name)
            and v.left.id == t.id
            and is_numeric_constant(v.right)
        ):
            out.add("aug_inc", 0, node, v)
    if (
        isinstance(node, ast.AugAssign)
        and isinstance(node.target, ast.Name)
        and isinstance(node.op, (ast.Add, ast.Sub))
        and is_numeric_constant(node.value)
    ):
        out.add("aug_inc", 1, node)


_VISITORS = (
    _visit_if,
    _visit_condition,
    _visit_for,
    _visit_binop,
    _visit_not,
    _visit_compare,
    _visit_slice,
    _visit_call,
    _visit_return,
    _visit_or,
    _visit_list_comp,
    _visit_fstring,
    _visit_while,
    _visit_ifexp,
    _visit_aug_inc,
)


def _visit(node: ast.AST, index: AstIndex, out: _Counter) -> None:
    """Counts all the patterns rooted in a node.

    The functions of ``_VISITORS`` are called in a fixed order, which fixes the order of the
    occurrences.

    Args:
        node: The visited node.
        index: Index of the module.
        out: Counter that records the occurrences.
    """
    parent = index.parent_of(node)
    for visit in _VISITORS:
        visit(node, index, out, parent)


def _str_receiver(recv: ast.AST, bound: frozenset[str]) -> bool:
    """Checks whether the receiver of a method is certainly a ``str``.

    Args:
        recv: The receiver.
        bound: Names with a binding in the module.

    Returns:
        ``True`` for a string literal, an f-string, or a call to ``input``/``str``/``repr``/
        ``format`` that are not redefined; always ``False`` if ``str`` itself is redefined (form 1
        writes ``str.m(...)``).
    """
    if "str" in bound:
        return False
    if isinstance(recv, ast.Constant) and isinstance(recv.value, str):
        return True
    if isinstance(recv, ast.JoinedStr):
        return True
    return (
        isinstance(recv, ast.Call)
        and isinstance(recv.func, ast.Name)
        and recv.func.id in STR_PRODUCERS
        and recv.func.id not in bound
    )


def scan(index: AstIndex) -> _Counter:
    """Counts the patterns of a module.

    Args:
        index: Index of the module.

    Returns:
        The counter, with the occurrences in visit order.
    """
    out = _Counter(frozenset(module_bindings(index.tree)))
    for node in index.order:
        _visit(node, index, out)
    return out


def count_candidates(code: str) -> Optional[dict[str, int]]:
    """Returns the counters ``cand_<name>_f<i>`` of a sample.

    Args:
        code: Python source code.

    Returns:
        The counters, or ``None`` if ``ast.parse`` fails.
    """
    try:
        index = AstIndex.from_code(code)
    except (SyntaxError, ValueError):
        return None
    return scan(index).counts


def candidate_hits(code: str) -> list[tuple[str, int, int, str]]:
    """Lists the occurrences of a sample, for the reports.

    Args:
        code: Python source code.

    Returns:
        ``(counter, line, column, text)`` tuples sorted by position and counter, where ``text`` is
        the first line of the source segment of the node.
    """
    out = []
    for key, node, _ in scan(AstIndex.from_code(code)).hits:
        lines = (ast.get_source_segment(code, node) or "").splitlines()
        text = lines[0].strip() if lines else ""
        out.append((key, getattr(node, "lineno", 0), getattr(node, "col_offset", 0), text))
    return sorted(out, key=lambda h: (h[1], h[2], COUNTERS.index(h[0])))


ESTIMATE_KS = (3, 5, 8)
ESTIMATE_THRESHOLDS = (8, 13)


VARIANTS = ("prudent", "all_forms", "no_overlap")


def sample_row(code: str) -> dict:
    """Builds the row of a sample.

    The row has the counters, ``parse_ok``, ``n_sites_total`` of the inventory and, for the
    ``no_overlap`` variant, the occurrences with their owned nodes (``_hits``) and the nodes of the
    structural sites (``_site_owned``), as visit positions. In step P0-bis the candidates are
    estimated on top of the eight channels of MCSS (``channels="mcss8"``).

    Args:
        code: Python source code.

    Returns:
        The row; only ``{"parse_ok": False}`` if the code does not parse.
    """
    from multimark.channels import ReadOptions
    from multimark.inventory import inventory_code
    from multimark.sites import find_sites

    try:
        index = AstIndex.from_code(code)
    except (SyntaxError, ValueError):
        return {"parse_ok": False}
    result = scan(index)
    pos = index.position
    sites = find_sites(index, ReadOptions(channels="mcss8"))
    site_owned = frozenset(pos[i] for site in sites for i in site.owned)
    hits = [(key, frozenset(pos[i] for i in owned)) for key, _, owned in result.hits]
    inv = inventory_code(code, channels="mcss8")
    return {
        "parse_ok": True,
        "n_sites_total": inv["n_sites_total"],
        **result.counts,
        "_hits": hits,
        "_site_owned": site_owned,
    }


def _duplicate_counter(pattern: Pattern, form: int) -> bool:
    """Checks whether a counter repeats one of another pattern (``p.f1``, ``w.f1``, ``w.f2``).

    Args:
        pattern: The pattern.
        form: Index of the form.

    Returns:
        ``True`` for a repeated counter.
    """
    return (pattern.name, form) in {("bool_cmp", 1), ("empty_str", 1), ("empty_str", 2)}


def estimate_counters(pattern: Pattern, all_forms: bool = False) -> tuple[str, ...]:
    """Returns the counters of a pattern that enter the estimate.

    ``u`` (already ``aug_assign``), ``i`` and ``r`` (same ``ast``) never enter, nor do the
    repeated counters (``p.f1``, ``w.f1``, ``w.f2``); with all the forms, the subset counters do
    not enter either.

    Args:
        pattern: The pattern.
        all_forms: ``True`` for all the forms, ``False`` for ``site_forms`` (prudent).

    Returns:
        The names of the counters.
    """
    if pattern.name in ("aug_inc", "elif", "const_pow"):
        return ()
    forms = range(len(pattern.forms)) if all_forms else pattern.site_forms
    return tuple(
        pattern.counter(i)
        for i in forms
        if not _duplicate_counter(pattern, i) and not (all_forms and _subset_counter(pattern, i))
    )


def _subset_counter(pattern: Pattern, form: int) -> bool:
    """Checks whether a counter is a subset of another form of the same pattern.

    ``g.f0_guarded`` is a subset of ``g.f0``: in the ``all_forms`` variant they are not added up.

    Args:
        pattern: The pattern.
        form: Index of the form.

    Returns:
        ``True`` for ``f0_guarded``.
    """
    return pattern.form_id(form) == "f0_guarded"


def summarize_candidates(rows: list) -> dict:
    """Summarizes the counters over a dataset.

    Args:
        rows: Rows of the samples.

    Returns:
        The number of samples and of parsed samples, and for each counter its total, its mean per
        sample and the fraction of samples with at least one occurrence (NaN with no parsed
        sample).
    """
    ok = [r for r in rows if r.get("parse_ok")]
    n = len(ok)
    out: dict = {"n_samples": len(rows), "n_parsed": n, "counters": {}}
    for counter in COUNTERS:
        total = sum(r[counter] for r in ok)
        out["counters"][counter] = {
            "total": total,
            "mean": total / n if n else float("nan"),
            "frac_ge_1": sum(1 for r in ok if r[counter] > 0) / n if n else float("nan"),
        }
    return out


def _free_hits(row: dict, pattern: Pattern) -> int:
    """Counts the occurrences (prudent forms) of a pattern that do not touch existing sites.

    Args:
        row: Row of a sample.
        pattern: The pattern.

    Returns:
        The number of occurrences.
    """
    counters = estimate_counters(pattern)
    return sum(
        1 for key, owned in row["_hits"] if key in counters and not owned & row["_site_owned"]
    )


def rank_patterns(rows: list, variant: str = "prudent") -> list[tuple[str, int]]:
    """Ranks the patterns by decreasing frequency, ties broken by letter.

    Patterns without estimate counters are excluded. For ``no_overlap`` the frequency counts only
    the occurrences that do not touch existing sites.

    Args:
        rows: Rows of the samples.
        variant: One of ``VARIANTS``.

    Returns:
        ``(name, total)`` pairs.

    Raises:
        ValueError: If ``variant`` is unknown.
    """
    if variant not in VARIANTS:
        raise ValueError(f"variant must be one of {VARIANTS}: {variant!r}")
    ok = [r for r in rows if r.get("parse_ok")]
    scored = []
    for pattern in PATTERNS:
        counters = estimate_counters(pattern, all_forms=variant == "all_forms")
        if not counters:
            continue
        if variant == "no_overlap":
            total = sum(_free_hits(r, pattern) for r in ok)
        else:
            total = sum(r[c] for r in ok for c in counters)
        scored.append((pattern.name, total, pattern.letter))
    scored.sort(key=lambda x: (-x[1], x[2]))
    return [(name, total) for name, total, _ in scored]


def added_sites(row: dict, names: list, variant: str = "prudent") -> int:
    """Counts the extra sites of a sample if some patterns became channels.

    ``prudent`` and ``all_forms`` add up the counters (an upper bound). ``no_overlap`` assigns
    each node to at most one site: first to the existing structural sites, then to the patterns in
    the given order, and within a pattern in visit order.

    Args:
        row: Row of a sample.
        names: Names of the patterns, in priority order.
        variant: One of ``VARIANTS``.

    Returns:
        The number of extra sites.
    """
    if variant == "no_overlap":
        claimed = set(row["_site_owned"])
        total = 0
        for name in names:
            counters = estimate_counters(PATTERNS_BY_NAME[name])
            for key, owned in row["_hits"]:
                if key in counters and not owned & claimed:
                    total += 1
                    claimed |= owned
        return total
    all_forms = variant == "all_forms"
    return sum(
        row[c] for name in names for c in estimate_counters(PATTERNS_BY_NAME[name], all_forms)
    )


def estimate(
    rows: list,
    ranking: list,
    ks: tuple = ESTIMATE_KS,
    thresholds: tuple = ESTIMATE_THRESHOLDS,
    variant: str = "prudent",
) -> dict:
    """Estimates the fraction of samples that reach the site thresholds.

    Args:
        rows: Rows of the samples.
        ranking: Ranking of the patterns (``rank_patterns``).
        ks: Numbers of top patterns of the ranking to add; ``k = 0`` (current sites) is always
            included.
        thresholds: Site thresholds.
        variant: One of ``VARIANTS``.

    Returns:
        For each ``k``, the names of the patterns and, for each threshold, the fraction of samples
        with ``n_sites_total`` plus the added sites at or above it.
    """
    ok = [r for r in rows if r.get("parse_ok")]
    out: dict = {}
    for k in (0, *ks):
        names = [name for name, _ in ranking[:k]]
        totals = [r["n_sites_total"] + added_sites(r, names, variant) for r in ok]
        out[k] = {
            "patterns": names,
            **{
                f"frac_ge_{th}": (sum(1 for t in totals if t >= th) / len(totals))
                if totals
                else float("nan")
                for th in thresholds
            },
        }
    return out
