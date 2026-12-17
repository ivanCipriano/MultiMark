"""Resolution of the scopes on the ``ast``, for ``canonical.same_kind = binding_order``.

Reference: §3.11 of ``PIPELINE_metodo.md`` (the specification of the method), version 1.3.2,
and deviation MD28 from the MCSS paper in ``docs/mcss_deviations.md``.

For each ``Name`` that is read, it tells which variable the name refers to, with the rules of
Python, and where the first binding of that variable is in its scope:

- scopes: module, function, ``lambda``, class body, comprehension (``ListComp``, ``SetComp``,
  ``DictComp``, ``GeneratorExp``);
- in a function or a ``lambda``: decorators, default values and annotations belong to the outer
  scope, the parameters to the inner one; the first iterable of a comprehension belongs to the
  outer scope, the rest (targets, conditions, other iterables, element) to the comprehension;
  the target of a ``NamedExpr`` belongs to the nearest scope that is not a comprehension
  (PEP 572);
- a name bound in a scope is local in the whole scope; the lookup goes up through the outer
  scopes, skipping class bodies (which are visible only from inside);
- bindings: ``Name`` in ``Store`` (assignments, ``for``, ``with``, comprehension targets),
  parameters, ``NamedExpr``; ``del`` makes the name local but is not a first binding;
  ``import``, ``def``, ``class``, ``except ... as`` and the patterns of ``match`` are bindings
  that are not variables.

Only the ``ast`` of the standard library is used (§0.1); the positions are those of the visit
order of ``AstIndex``.

Attributes:
    BINDING_HOWS: Kinds of binding: ``param`` (parameter), ``store`` (``Name`` in ``Store``),
        ``walrus`` (target of ``NamedExpr``), ``del``, ``other`` (a binding that is not a
        variable).
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from typing import Optional

from multimark._astindex import FUNCTION_TYPES, AstIndex

_COMPREHENSIONS = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)

BINDING_HOWS = ("param", "store", "walrus", "del", "other")


@dataclass(frozen=True)
class Binding:
    """Variable to which a ``Name`` refers: scope, name and first binding.

    Attributes:
        scope_kind: Kind of the scope: ``module``, ``function``, ``lambda``, ``class`` or
            ``comprehension``.
        scope_position: Visit position of the node that opens the scope.
        name: Identifier of the variable.
        first: Visit position of the first binding, ``del`` excluded.
        first_how: Kind of the first binding (see ``BINDING_HOWS``).
        variable: ``False`` if the name has, in the scope, a binding that is not a variable.
    """

    scope_kind: str
    scope_position: int
    name: str
    first: int
    first_how: str
    variable: bool

    @property
    def identity(self) -> tuple[int, str]:
        """Identity of the variable: same scope and same name mean the same variable."""
        return (self.scope_position, self.name)


@dataclass
class _Scope:
    """A scope during the resolution.

    Attributes:
        node: Node that opens the scope (the module for the module scope).
        parent: Enclosing scope, ``None`` for the module.
        kind: ``module``, ``function``, ``lambda``, ``class`` or ``comprehension``.
        position: Visit position of ``node``.
        bindings: For each name, its bindings in the scope as ``(position, how)`` pairs.
    """
    node: ast.AST
    parent: Optional[_Scope]
    kind: str
    position: int
    bindings: dict[str, list[tuple[int, str]]] = field(default_factory=dict)

    def bind(self, name: str, position: int, how: str) -> None:
        """Records a binding of a name in the scope.

        Args:
            name: Bound identifier.
            position: Visit position of the binding node.
            how: Kind of binding (see ``BINDING_HOWS``).
        """
        self.bindings.setdefault(name, []).append((position, how))


class ScopeResolver:
    """Scopes of all the ``Name`` nodes read in a module, and bindings of the variables.

    Attributes:
        index: Index of the module.
        declared: Names declared ``global`` or ``nonlocal`` anywhere in the module.
        module: The module scope.
    """

    def __init__(self, index: AstIndex) -> None:
        """Resolves the scopes of the whole module.

        Args:
            index: Index of the module.
        """
        self.index = index
        self._loads: dict[int, _Scope] = {}
        self.declared: set[str] = set()
        self.module = _Scope(index.tree, None, "module", 0)
        stack: list[tuple[ast.AST, _Scope]] = [(index.tree, self.module)]
        while stack:
            node, scope = stack.pop()
            stack.extend(self._enter(node, scope))

    def _pos(self, node: ast.AST) -> int:
        """Returns the visit position of a node.

        Args:
            node: A node of the indexed tree.

        Returns:
            Its position in ``AstIndex.order``.
        """
        return self.index.position[id(node)]

    def _new(self, node: ast.AST, parent: _Scope, kind: str) -> _Scope:
        """Opens a new scope.

        Args:
            node: Node that opens the scope.
            parent: Enclosing scope.
            kind: Kind of the new scope.

        Returns:
            The new scope, with no bindings.
        """
        return _Scope(node, parent, kind, self._pos(node))

    def _arguments(self, args: ast.arguments, outer: _Scope, inner: _Scope) -> list:
        """Binds the parameters of a function or ``lambda``.

        Args:
            args: Arguments of the function.
            outer: Scope that contains the function.
            inner: Scope of the function.

        Returns:
            The annotations and default values, each with the outer scope, to be visited
            later.
        """
        out: list[tuple[ast.AST, _Scope]] = []
        params = [*args.posonlyargs, *args.args, *args.kwonlyargs]
        params += [a for a in (args.vararg, args.kwarg) if a is not None]
        for a in params:
            inner.bind(a.arg, self._pos(a), "param")
            if a.annotation is not None:
                out.append((a.annotation, outer))
        out += [(d, outer) for d in (*args.defaults, *args.kw_defaults) if d is not None]
        return out

    def _enter(self, node: ast.AST, scope: _Scope) -> list[tuple[ast.AST, _Scope]]:
        """Records the bindings introduced by a node.

        Args:
            node: The node to visit.
            scope: Scope of the node.

        Returns:
            The children to visit, each with its scope. Their order does not matter: the
            positions come from ``AstIndex``.
        """
        if isinstance(node, ast.Name):
            if isinstance(node.ctx, ast.Load):
                self._loads[id(node)] = scope
            else:
                how = "store" if isinstance(node.ctx, ast.Store) else "del"
                scope.bind(node.id, self._pos(node), how)
            return []
        if isinstance(node, FUNCTION_TYPES):
            scope.bind(node.name, self._pos(node), "other")
            inner = self._new(node, scope, "function")
            out: list[tuple[ast.AST, _Scope]] = [(d, scope) for d in node.decorator_list]
            out += self._arguments(node.args, scope, inner)
            if node.returns is not None:
                out.append((node.returns, scope))
            return out + [(s, inner) for s in node.body]
        if isinstance(node, ast.Lambda):
            inner = self._new(node, scope, "lambda")
            return [*self._arguments(node.args, scope, inner), (node.body, inner)]
        if isinstance(node, ast.ClassDef):
            scope.bind(node.name, self._pos(node), "other")
            inner = self._new(node, scope, "class")
            outer = [*node.decorator_list, *node.bases, *node.keywords]
            return [(c, scope) for c in outer] + [(s, inner) for s in node.body]
        if isinstance(node, _COMPREHENSIONS):
            inner = self._new(node, scope, "comprehension")
            gens = node.generators
            out = [(gens[0].iter, scope)]
            for i, gen in enumerate(gens):
                out.append((gen.target, inner))
                if i:
                    out.append((gen.iter, inner))
                out += [(c, inner) for c in gen.ifs]
            elts = (node.key, node.value) if isinstance(node, ast.DictComp) else (node.elt,)
            return out + [(e, inner) for e in elts]
        if isinstance(node, ast.NamedExpr):
            target_scope = scope
            while target_scope.kind == "comprehension" and target_scope.parent is not None:
                target_scope = target_scope.parent
            if isinstance(node.target, ast.Name):
                target_scope.bind(node.target.id, self._pos(node.target), "walrus")
            return [(node.value, scope)]
        if isinstance(node, (ast.Global, ast.Nonlocal)):
            self.declared.update(node.names)
            return []
        if isinstance(node, ast.alias):
            scope.bind(node.asname or node.name.split(".")[0], self._pos(node), "other")
            return []
        if isinstance(node, ast.ExceptHandler) and node.name:
            scope.bind(node.name, self._pos(node), "other")
        elif type(node).__name__.startswith("Match"):
            for attr in ("name", "rest"):
                value = getattr(node, attr, None)
                if isinstance(value, str):
                    scope.bind(value, self._pos(node), "other")
        return [(c, scope) for c in ast.iter_child_nodes(node)]

    def binding(self, name: ast.Name) -> Optional[Binding]:
        """Returns the variable of a ``Name`` that is read.

        Args:
            name: The ``Name`` node.

        Returns:
            The binding of the variable, or ``None`` if the name has no binding in any visible
            scope (a builtin or an undefined name), if it is declared ``global`` or ``nonlocal``
            in the module, if it has only ``del`` bindings, or if ``name`` is not a ``Name`` that
            is read.
        """
        scope = self._loads.get(id(name))
        if scope is None or name.id in self.declared:
            return None
        current: Optional[_Scope] = scope
        while current is not None:
            if current.kind == "class" and current is not scope:
                current = current.parent
                continue
            entries = current.bindings.get(name.id)
            if entries:
                return _binding_of(current, name.id, entries)
            current = current.parent
        return None


def _binding_of(scope: _Scope, name: str, entries: list[tuple[int, str]]) -> Optional[Binding]:
    """Builds the ``Binding`` of a name from its entries in a scope.

    Args:
        scope: Scope where the name is bound.
        name: Bound identifier.
        entries: Bindings of the name in the scope, as ``(position, how)`` pairs.

    Returns:
        The binding with the first entry that is not ``del``, or ``None`` if there is none.
    """
    real = sorted(e for e in entries if e[1] != "del")
    if not real:
        return None
    first, how = real[0]
    variable = all(h != "other" for _, h in entries)
    return Binding(scope.kind, scope.position, name, first, how, variable)
