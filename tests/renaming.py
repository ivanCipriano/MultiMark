"""Consistent renaming of all the variables, for the property tests of name independence.

Used for ``canonical.same_kind = binding_order`` (deviation MD28 from the MCSS paper, listed in
``docs/mcss_deviations.md``).

A variable is a group of bindings with the same name in the same LibCST scope (module, function,
``lambda``, comprehension), with all its accesses. Two modes:

- ``split_scopes=False`` (by name): every variable name becomes ``zq<k>`` in all the variables
  that carry it, so two variables with the same name keep the same name; a name is renamed only
  if all its variables can be renamed;
- ``split_scopes=True`` (by variable): every variable gets a name of its own, even if it has the
  same name as a variable of another scope.

``k`` follows a random order given by ``seed``. Left out: class attributes (class scope; with
``split_scopes=False`` also the variables with the same name), names of functions, classes and
``import`` (and, by name, the variables with the same name), ``global``/``nonlocal`` names, names
that shadow a builtin, names that start with ``__``.

Attributes:
    _BUILTINS: Names of the builtins, never renamed.
"""

from __future__ import annotations

import ast
import builtins
import random
from typing import Any, Optional

import libcst as cst
from libcst.metadata import ClassScope, MetadataWrapper, ScopeProvider

from multimark.names import identifiers_in

_BUILTINS = frozenset(builtins.__dict__)


class _Rename(cst.CSTTransformer):
    """LibCST transformer that gives new names to chosen ``Name`` nodes.

    Attributes:
        names: New name of each node, by ``id`` of the original node.
    """
    def __init__(self, names: dict[int, str]) -> None:
        """Initializes the transformer.

        Args:
            names: New name of each node, by ``id`` of the original node.
        """
        super().__init__()
        self.names = names

    def leave_Name(self, original_node: cst.Name, updated_node: cst.Name) -> Any:
        """Renames a ``Name`` node if it has a new name.

        Args:
            original_node: Node of the original tree, used to look up the new name.
            updated_node: Node after the transformation of its children.

        Returns:
            ``updated_node`` with the new name, or unchanged.
        """
        new = self.names.get(id(original_node))
        return updated_node.with_changes(value=new) if new is not None else updated_node


def _declared(tree: ast.AST) -> set[str]:
    """Returns the names declared ``global`` or ``nonlocal`` anywhere in a tree.

    Args:
        tree: Parsed module.

    Returns:
        The declared names.
    """
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Global, ast.Nonlocal)):
            out.update(node.names)
    return out


def _group(scope: Any, name: str) -> Optional[list[cst.Name]]:
    """Returns the ``Name`` nodes of a variable: bindings and accesses.

    Args:
        scope: LibCST scope of the variable.
        name: Name of the variable.

    Returns:
        The nodes, or ``None`` if the variable cannot be renamed (a binding or an access that is
        not a plain ``Name``).
    """
    nodes: list[cst.Name] = []
    for assignment in scope.assignments[name]:
        node = getattr(assignment, "node", None)
        if isinstance(node, cst.Param):
            node = node.name
        if not isinstance(node, cst.Name):
            return None
        nodes.append(node)
        for access in assignment.references:
            if not isinstance(access.node, cst.Name):
                return None
            nodes.append(access.node)
    return nodes


def rename_all_variables(code: str, seed: int, split_scopes: bool = True) -> tuple[str, int]:
    """Renames all the variables of a program.

    Args:
        code: Source code.
        seed: Seed of the random order of the new names ``zq<k>``.
        split_scopes: ``True`` to give every variable a name of its own, ``False`` to rename by name
            (see the module docstring).

    Returns:
        The renamed code and the number of new names used.
    """
    tree = ast.parse(code)
    skip = _declared(tree) | _BUILTINS
    existing = identifiers_in(tree)
    wrapper = MetadataWrapper(cst.parse_module(code))
    scopes = {id(s): s for s in wrapper.resolve(ScopeProvider).values() if s is not None}
    groups: dict[tuple, list[cst.Name]] = {}
    blocked: set[str] = set()
    for sid, scope in scopes.items():
        names = sorted({a.name for a in scope.assignments})
        for name in names:
            if name in skip or name.startswith("__"):
                continue
            nodes = None if isinstance(scope, ClassScope) else _group(scope, name)
            if nodes is None:
                blocked.add(name)
            elif nodes:
                groups[(name, sid)] = nodes
    if split_scopes:
        units = [[g] for g in groups.values()]
    else:
        by_name: dict[str, list[list[cst.Name]]] = {}
        for (name, _), nodes in groups.items():
            if name not in blocked:
                by_name.setdefault(name, []).append(nodes)
        units = [by_name[n] for n in sorted(by_name)]
    order = list(range(len(units)))
    random.Random(seed).shuffle(order)
    targets: dict[int, str] = {}
    for k, unit in zip(order, units):
        new = f"zq{k}"
        assert new not in existing
        for nodes in unit:
            for node in nodes:
                targets[id(node)] = new
    return wrapper.module.visit(_Rename(targets)).code, len(units)
