"""Index of the ``ast`` shared by reading, embedding and detection.

Everything that decides which sites exist and which value they carry is computed here, on the
``ast`` of the standard library: whitespace, line breaks, comments and redundant parentheses do
not exist at this level.

Contents:

- ``parse``: ``ast.parse(code, type_comments=False)``;
- explicit depth-first pre-order traversal (``iter_child_nodes``), never ``ast.walk``;
- function unit: the outermost ``FunctionDef``/``AsyncFunctionDef`` that contains the
  node, or the dummy unit ``MODULE``;
- position of every node in the list of its parent (for pairs of consecutive statements);
- the predicates ``kind``, ``is_pure`` and ``is_numeric_constant``, used by the conditions
  of the channels.

Attributes:
    FUNCTION_TYPES: Node types that open a function unit.
    MODULE_INDEX: Index of the ``MODULE`` unit; it comes after all the functions in the output
        order of the sites.
    MODULE_UNIT: The ``MODULE`` unit, which holds the nodes outside every function.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Optional

FUNCTION_TYPES = (ast.FunctionDef, ast.AsyncFunctionDef)

MODULE_INDEX = -1


def parse(code: str) -> ast.Module:
    """Parses code for reading.

    Args:
        code: Python source code.

    Returns:
        The module tree, without type comments.

    Raises:
        SyntaxError: If the code does not parse.
        ValueError: If the code contains null bytes.
    """
    return ast.parse(code, type_comments=False)


def iter_preorder(root: ast.AST) -> Iterator[ast.AST]:
    """Traverses a tree depth-first in pre-order.

    Args:
        root: Root of the subtree.

    Yields:
        ``root`` and its descendants, each node before its children, the children in the order of
        ``ast.iter_child_nodes``.
    """
    stack = [root]
    while stack:
        node = stack.pop()
        yield node
        stack.extend(reversed(list(ast.iter_child_nodes(node))))


def count_params(fn: ast.AST) -> int:
    """Counts the parameters of a function: ``n_params`` in its ``fid``.

    Args:
        fn: A ``FunctionDef`` or ``AsyncFunctionDef`` node.

    Returns:
        ``len(posonlyargs) + len(args) + len(kwonlyargs)``.
    """
    assert isinstance(fn, FUNCTION_TYPES)
    a = fn.args
    return len(a.posonlyargs) + len(a.args) + len(a.kwonlyargs)


@dataclass(frozen=True)
class FunctionUnit:
    """Function unit: an outermost function with all its content, or ``MODULE``.

    Its ``fid`` is the pair (name, number of parameters); the name of the class is left out, so that
    a method extracted from its class keeps the same ``fid``.

    Functions with the same ``fid`` share the keys ``(fid, channel, rank)`` of their sites, and
    hence the same bits and the same mask (decided on 13 November 2026): their votes do not
    contradict each other, and any disambiguation would break the invariance to the extraction and
    reordering of functions.

    Attributes:
        index: Visit order of the function, or ``MODULE_INDEX`` for ``MODULE``.
        name: Name of the function; ``""`` for ``MODULE``.
        n_params: Number of parameters (``count_params``); 0 for ``MODULE``.
        node: The function node, or ``None`` for ``MODULE``; it does not take part in comparison
            and hashing.
        dup_index: Position of the function among those with the same ``fid``, in file order (0 if
            the ``fid`` is unique, 0 for ``MODULE``). It is used **only** for diagnostics (flip
            rate): it enters neither ``phi`` nor the mask, nor comparison.
    """

    index: int
    name: str
    n_params: int
    node: Optional[ast.AST] = field(default=None, compare=False, repr=False, hash=False)
    dup_index: int = field(default=0, compare=False)

    @property
    def fid(self) -> tuple[str, int]:
        """Function identifier ``(name, n_params)``; ``("", 0)`` for ``MODULE``."""
        return (self.name, self.n_params)

    @property
    def is_module(self) -> bool:
        """``True`` for the ``MODULE`` unit."""
        return self.index == MODULE_INDEX

    @property
    def order_key(self) -> tuple[int, int]:
        """Sort key: functions in visit order, then ``MODULE``."""
        return (1, 0) if self.is_module else (0, self.index)


MODULE_UNIT = FunctionUnit(MODULE_INDEX, "", 0, None)


@dataclass(frozen=True)
class Slot:
    """Place of a node in its parent: the field and, if the field is a list, the index.

    Attributes:
        parent: Parent node, or ``None`` for the root.
        field: Name of the field of the parent that holds the node; ``""`` for the root.
        index: Index in the list of the field, or ``None`` if the field is not a list.
    """

    parent: Optional[ast.AST]
    field: str
    index: Optional[int]


class AstIndex:
    """Index of a module: visit order, parents and function units.

    Attributes:
        tree: The indexed module.
        order: All the nodes in pre-order.
        position: Position in ``order`` of each node, by ``id`` of the node.
        slots: ``Slot`` of each node, by ``id`` of the node.
        units: Function unit of each node, by ``id`` of the node.
        functions: Outermost functions, in visit order.
    """

    def __init__(self, tree: ast.Module) -> None:
        """Builds the index with one pre-order traversal of the tree.

        A function opens a new unit only when it is not nested in another function.

        Args:
            tree: Module to index.
        """
        self.tree = tree
        self.order: list[ast.AST] = []
        self.position: dict[int, int] = {}
        self.slots: dict[int, Slot] = {}
        self.units: dict[int, FunctionUnit] = {}
        self.functions: list[FunctionUnit] = []
        seen_fids: dict[tuple[str, int], int] = {}
        stack: list[tuple[ast.AST, Slot, FunctionUnit]] = [
            (tree, Slot(None, "", None), MODULE_UNIT)
        ]
        while stack:
            node, slot, unit = stack.pop()
            if unit.is_module and isinstance(node, FUNCTION_TYPES):
                fid = (node.name, count_params(node))
                dup = seen_fids.get(fid, 0)
                seen_fids[fid] = dup + 1
                unit = FunctionUnit(len(self.functions), fid[0], fid[1], node, dup)
                self.functions.append(unit)
            self.position[id(node)] = len(self.order)
            self.order.append(node)
            self.slots[id(node)] = slot
            self.units[id(node)] = unit
            children: list[tuple[ast.AST, Slot, FunctionUnit]] = []
            for name, value in ast.iter_fields(node):
                if isinstance(value, ast.AST):
                    children.append((value, Slot(node, name, None), unit))
                elif isinstance(value, list):
                    for i, item in enumerate(value):
                        if isinstance(item, ast.AST):
                            children.append((item, Slot(node, name, i), unit))
            stack.extend(reversed(children))

    @classmethod
    def from_code(cls, code: str) -> AstIndex:
        """Parses code with ``parse`` and indexes it.

        Args:
            code: Python source code.

        Returns:
            The index of the module.
        """
        return cls(parse(code))

    def unit_of(self, node: ast.AST) -> FunctionUnit:
        """Returns the function unit of a node: its outermost function, or ``MODULE``.

        Args:
            node: A node of the indexed tree.

        Returns:
            The outermost function that contains the node, or ``MODULE_UNIT``.
        """
        return self.units[id(node)]

    def slot_of(self, node: ast.AST) -> Slot:
        """Returns the place of a node in its parent.

        Args:
            node: A node of the indexed tree.

        Returns:
            Its ``Slot``.
        """
        return self.slots[id(node)]

    def parent_of(self, node: ast.AST) -> Optional[ast.AST]:
        """Returns the parent of a node.

        Args:
            node: A node of the indexed tree.

        Returns:
            The parent, or ``None`` for the root.
        """
        return self.slots[id(node)].parent

    def next_sibling(self, node: ast.AST) -> Optional[ast.AST]:
        """Returns the next element of the same list of the parent (the next statement).

        Args:
            node: A node of the indexed tree.

        Returns:
            The next node, or ``None`` if the node is the last one or does not belong to a list.
        """
        slot = self.slots[id(node)]
        if slot.parent is None or slot.index is None:
            return None
        items = getattr(slot.parent, slot.field)
        if slot.index + 1 < len(items):
            nxt = items[slot.index + 1]
            return nxt if isinstance(nxt, ast.AST) else None
        return None

    def nodes_of_unit(self, unit: FunctionUnit) -> Iterator[ast.AST]:
        """Lists the nodes of a function unit.

        Args:
            unit: A unit of this index.

        Yields:
            The nodes of the unit, in visit order.
        """
        for node in self.order:
            if self.units[id(node)] == unit:
                yield node

    @property
    def n_duplicate_fids(self) -> int:
        """Number of distinct ``fid`` shared by at least two functions."""
        counts: dict[tuple[str, int], int] = {}
        for unit in self.functions:
            counts[unit.fid] = counts.get(unit.fid, 0) + 1
        return sum(1 for n in counts.values() if n > 1)

    @property
    def all_units(self) -> list[FunctionUnit]:
        """Functions in visit order, then ``MODULE``."""
        return [*self.functions, MODULE_UNIT]


_IMPURE_TYPES: tuple[type, ...] = (
    ast.Call,
    ast.Await,
    ast.Yield,
    ast.YieldFrom,
    ast.NamedExpr,
    ast.ListComp,
    ast.SetComp,
    ast.DictComp,
    ast.GeneratorExp,
)


def kind(expr: ast.AST) -> int:
    """Returns the syntactic class of an operand.

    Args:
        expr: The operand.

    Returns:
        Constant 0, Name 1, Attribute 2, Subscript 3, Call 4, BinOp or UnaryOp 5, anything else 6.
    """
    if isinstance(expr, ast.Constant):
        return 0
    if isinstance(expr, ast.Name):
        return 1
    if isinstance(expr, ast.Attribute):
        return 2
    if isinstance(expr, ast.Subscript):
        return 3
    if isinstance(expr, ast.Call):
        return 4
    if isinstance(expr, (ast.BinOp, ast.UnaryOp)):
        return 5
    return 6


def is_pure(expr: ast.AST, pure_calls: frozenset[str] = frozenset()) -> bool:
    """Checks whether an expression is pure.

    An expression is pure when it contains no ``Call``, ``Await``, ``Yield``, ``YieldFrom``,
    ``NamedExpr`` or comprehension.

    Args:
        expr: The expression.
        pure_calls: Names of functions whose calls **without arguments** count as pure. The
            channels pass ``list`` and ``dict`` when they are not redefined: ``list()`` and
            ``dict()`` are form 1 of ``empty_coll`` and must not change the purity of the
            expression that contains them (deviation MD17 from the MCSS paper, listed in
            ``docs/mcss_deviations.md``).

    Returns:
        ``True`` if the expression is pure.
    """
    for n in iter_preorder(expr):
        if isinstance(n, ast.Call) and _empty_call_to(n, pure_calls):
            continue
        if isinstance(n, _IMPURE_TYPES):
            return False
    return True


def _empty_call_to(node: ast.Call, names: frozenset[str]) -> bool:
    """Checks whether a call is ``name()`` with no arguments, for a name of a set.

    Args:
        node: The call.
        names: Allowed names of the called function.

    Returns:
        ``True`` if the function is a ``Name`` in ``names`` and there are no arguments.
    """
    return (
        isinstance(node.func, ast.Name)
        and node.func.id in names
        and not node.args
        and not node.keywords
    )


def is_numeric_constant(expr: ast.AST) -> bool:
    """Checks whether an expression is an ``int`` or ``float`` constant.

    Args:
        expr: The expression.

    Returns:
        ``True`` for an ``int`` or ``float`` ``Constant``; ``bool`` and complex values do not count.
    """
    return (
        isinstance(expr, ast.Constant)
        and isinstance(expr.value, (int, float))
        and not isinstance(expr.value, bool)
    )


def is_none(expr: ast.AST) -> bool:
    """Checks whether an expression is the constant ``None``.

    Args:
        expr: The expression.

    Returns:
        ``True`` if ``expr`` is ``Constant(None)``.
    """
    return isinstance(expr, ast.Constant) and expr.value is None


def names_in(expr: ast.AST) -> set[str]:
    """Returns the identifiers of the ``Name`` nodes of an expression.

    Args:
        expr: The expression.

    Returns:
        The set of identifiers.
    """
    return {n.id for n in iter_preorder(expr) if isinstance(n, ast.Name)}


def end_key(node: ast.AST) -> tuple[int, int]:
    """Returns the end position of a node as a comparable pair.

    Args:
        node: The node.

    Returns:
        ``(end_lineno, end_col_offset)``, with 0 for a missing or ``None`` value.
    """
    return (getattr(node, "end_lineno", 0) or 0, getattr(node, "end_col_offset", 0) or 0)


def start_key(node: ast.AST) -> tuple[int, int]:
    """Returns the start position of a node as a comparable pair.

    Args:
        node: The node.

    Returns:
        ``(lineno, col_offset)``, with 0 for a missing attribute.
    """
    return (getattr(node, "lineno", 0), getattr(node, "col_offset", 0))


def module_bindings(tree: ast.AST) -> set[str]:
    """Collects the names with at least one binding in the module, in any scope.

    Bindings are assignments and ``del``, parameters, ``def`` and ``class``, ``import``,
    ``except ... as``, ``global`` and ``nonlocal``, and the patterns of ``match`` (Python 3.10 and
    later: ``name`` of ``MatchAs`` and ``MatchStar``, ``rest`` of ``MatchMapping``).

    Args:
        tree: The module.

    Returns:
        The set of bound names; for ``import a.b`` the name is ``a``.
    """
    out: set[str] = set()
    for node in iter_preorder(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            out.add(node.id)
        elif isinstance(node, ast.arg):
            out.add(node.arg)
        elif isinstance(node, (*FUNCTION_TYPES, ast.ClassDef)):
            out.add(node.name)
        elif isinstance(node, ast.alias):
            out.add(node.asname or node.name.split(".")[0])
        elif isinstance(node, ast.ExceptHandler) and node.name:
            out.add(node.name)
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            out.update(node.names)
        else:
            for attr in ("name", "rest"):
                if type(node).__name__.startswith("Match"):
                    value = getattr(node, attr, None)
                    if isinstance(value, str):
                        out.add(value)
    return out
