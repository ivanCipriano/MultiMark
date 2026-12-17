"""The structural channels: recognition of the sites and reading of their values.

Reference: §3.3 of ``PIPELINE_metodo.md`` (the specification of the method); channels 1–8 follow
the numbering of Table 2 of the MCSS paper (Choi, Gao, Duan, *Multi-Channel Spread-Spectrum*,
arXiv 2607.06009v1, p. 5).

For each channel: recognition of the site on the ``ast`` and reading of its value (form 0 or
form 1). The forms are written with LibCST in ``multimark/rewrite.py``.

| # | channel         | form 0                          | form 1                          |
|---|-----------------|---------------------------------|---------------------------------|
| 1 | ``aug_assign``  | ``x = x op e``                  | ``x op= e``                     |
| 2 | ``compare_dir`` | operand of lower ``kind`` left  | operand of lower ``kind`` right |
| 3 | ``equality_dir``| as 2 (``==``, ``!=``)           | as 2                            |
| 4 | ``list_comp``   | ``L = []`` + loop with append   | ``L = [expr for x in it]``      |
| 5 | ``ternary``     | ``if/else``                     | ``x = a if t else b``           |
| 6 | ``operand_order``| numeric constant on the right  | numeric constant on the left    |
| 7 | ``empty_coll``  | ``[]``, ``{}``                  | ``list()``, ``dict()``          |
| 8 | ``none_check``  | ``is None`` / ``is not None``   | ``== None`` / ``!= None``       |
| 9 | ``range_zero``  | ``range(0, n)``                 | ``range(n)``                    |
| 10| ``slice_lower`` | ``a[0:n]``, ``a[0:]``           | ``a[:n]``, ``a[:]``             |
| 11| ``else_return`` | ``if c: …return`` + ``else: Y`` | ``if c: …return`` + ``Y`` after |
| 12| ``nested_if``   | ``if a: if b:``                 | ``if a and b:``                 |
| 13| ``square``      | ``x * x``                       | ``x ** 2``                      |
| 14| ``return_none`` | ``return None``                 | ``return``                      |

Channels 9–14 (§3.3.1b, version 1.2 of the specification) belong to ``multimark`` only
(``channels="extended"``); ``mcss`` uses 1–8 (``channels="mcss8"``). By the rule "the channel
with the lower number wins", the channels of MCSS always take precedence over the new ones.

**Conditions.** The conditions of §3.3.1 apply when ``ReadOptions.guards`` is true (the
default). With ``guards=False`` (only for the inventory, ``--no-guards``, §4.2 point 6) only the
*semantic* conditions are dropped (purity, set of operators and type of the operand of
``aug_assign``, ``kind`` of the other operand of ``operand_order``, conditions on ``L`` and
``x`` of ``list_comp``, redefinition of ``list``/``dict``); the conditions needed for the two
forms to be defined remain, and so do the non-interference conditions below (scope confirmed by
Ivan, 13 November 2026).

**Comparisons between two ``Name`` nodes** (version 1.3.2; ``ReadOptions.same_kind =
"binding_order"``, option ``canonical.same_kind``, deviation MD28 from the MCSS paper, listed in
``docs/mcss_deviations.md``): in channels 2 and 3 they are sites, with the canonical form given
by the order of the first bindings (``_binding_direction``, scopes from
``multimark/scopes.py``). With ``"off"`` (base configuration) reading is unchanged; with
``canonical="paper"`` the option is not allowed.

**Natural forms** (version 1.3.9; ``ReadOptions.natural_forms``, option
``canonical.natural_forms``, MD29): with ``const_left``, in channels 2, 3 and 6 a node with a
constant operand (``is_constant_expr``) is not a site; with ``const_left_zero``, in addition,
there are no sites in channels 9 and 10. The condition looks only at the operands, which the
swap does not change: the set of sites is the same in both forms.

**Non-interference (§3.3.2 point 3).** Besides the rule "a node belongs to at most one site, the
channel with the lower number wins" (applied in ``sites.py`` with the ``owned`` sets), some
conditions are written so that they hold **in both forms**, so that changing the form of a site
neither creates nor destroys sites of other channels:

- ``operand_order``: the ``BinOp`` value of ``x = …`` is not a site if in one of the two forms
  it would be ``x = x op e`` of ``aug_assign`` (``x = 1 + x`` ↔ ``x = x + 1``);
- ``ternary``: not a site if a branch ``x = a`` would be a site of ``aug_assign`` (with either
  orientation of the operands), if ``a`` or ``b`` is an ``IfExp`` (form 0 would create a second
  ``ternary`` site), or if the statement is the only element of the ``orelse`` of an ``If``
  (``elif``: the condition is checked on form 1 too, because form 0 would be an ``elif``);
- ``empty_coll``: the ``list()`` of ``L = list()`` followed by a loop that, with ``L = []``,
  would be a ``list_comp`` site, is not a site;
- (names channel, ``names.py``) the loop target of a ``list_comp`` site in form 0 is not a
  binding, like the variable of a comprehension.

These rules apply §3.3.2 and are confirmed by Ivan (13 November 2026; MD10).

Attributes:
    CHANNELS: Names of the 14 structural channels, in number order.
    CHANNEL_NUMBER: Number (1–14) of each channel.
    CHANNEL_SETS: Channel sets of the ``channels`` option (§3.11, version 1.2): ``mcss8`` =
        1–8 (MCSS), ``extended`` = 1–14 (base of ``multimark``).
    CHANNEL_SET_NAMES: Allowed values of ``channels``; ``extended+str`` (channel 15, decision P
        of §7 of the specification) is not implemented yet.
    CANONICAL_MODES: Allowed values of ``canonical``.
    SAME_KIND_MODES: Values of ``canonical.same_kind`` (§3.11, version 1.3.2, MD28).
    NATURAL_FORMS_MODES: Values of ``canonical.natural_forms`` (§3.11, version 1.3.9, MD29).
    Recognizer: Type of a recognizer: node and reading context to an optional match.
    RECOGNIZERS: Recognizer of each channel.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from typing import Callable, Optional

from multimark._astindex import (
    AstIndex,
    is_none,
    is_numeric_constant,
    is_pure,
    iter_preorder,
    kind,
    module_bindings,
    names_in,
)
from multimark.scopes import ScopeResolver

CHANNELS: tuple[str, ...] = (
    "aug_assign",
    "compare_dir",
    "equality_dir",
    "list_comp",
    "ternary",
    "operand_order",
    "empty_coll",
    "none_check",
    "range_zero",
    "slice_lower",
    "else_return",
    "nested_if",
    "square",
    "return_none",
)
CHANNEL_NUMBER: dict[str, int] = {c: i + 1 for i, c in enumerate(CHANNELS)}

CHANNEL_SETS: dict[str, tuple[str, ...]] = {"mcss8": CHANNELS[:8], "extended": CHANNELS}
CHANNEL_SET_NAMES = ("mcss8", "extended", "extended+str")

CANONICAL_MODES = ("kind", "paper")
SAME_KIND_MODES = ("off", "binding_order")
NATURAL_FORMS_MODES = ("off", "const_left", "const_left_zero")


@dataclass(frozen=True)
class ReadOptions:
    """Options for reading the sites.

    Attributes:
        canonical: ``"kind"`` (2D, base of ``multimark``: if ``kind(left) = kind(right)`` the node
            is not a site) or ``"paper"`` (``mcss``, §4.2 point 3: with equal ``kind``,
            lexicographic order of the ``ast.unparse`` text of the operands; equal texts give no
            site).
        guards: Whether the semantic conditions of §3.3.1 apply (see the module docstring).
        channels: ``"extended"`` (channels 1–14, base of ``multimark``) or ``"mcss8"`` (1–8).
        visit_order: The positions of the sites follow the visit order of all the channels
            (``linking=positional``, ``mcss``); used by condition MD23 of ``list_comp``.
        same_kind: ``canonical.same_kind`` (version 1.3.2, MD28): ``"off"`` (base) or
            ``"binding_order"``: in channels 2 and 3 a comparison between two ``Name`` nodes is a
            site, with the canonical form given by the order of the first bindings
            (``_binding_direction``). Only with ``canonical="kind"``.
        natural_forms: ``canonical.natural_forms`` (version 1.3.9, MD29): ``"off"`` (base),
            ``"const_left"`` (in channels 2, 3 and 6 no site if an operand is a constant
            expression, ``is_constant_expr``, since one of the two forms would put it on the left)
            or ``"const_left_zero"`` (in addition, no ``range_zero`` or ``slice_lower`` site). Only
            with ``canonical="kind"``.
    """

    canonical: str = "kind"
    guards: bool = True
    channels: str = "extended"
    visit_order: bool = False
    same_kind: str = "off"
    natural_forms: str = "off"

    def __post_init__(self) -> None:
        """Validates the options.

        Raises:
            ValueError: If a value is not allowed, or if ``same_kind`` or ``natural_forms`` is set
                without ``canonical="kind"`` (for ``binding_order``: MD28, confirmed by Ivan on 18
                November).
            NotImplementedError: For ``channels="extended+str"``: channel 15 (``str_method`` with a
                guard) waits for decision P of §7 of the specification.

        Todo:
            * Implement channel 15 (``str_method`` with a guard, option
              ``channels="extended+str"``) after decision P of §7 of the specification.
        """
        if self.canonical not in CANONICAL_MODES:
            raise ValueError(f"canonical must be one of {CANONICAL_MODES}: {self.canonical!r}")
        if self.same_kind not in SAME_KIND_MODES:
            raise ValueError(f"same_kind must be one of {SAME_KIND_MODES}: {self.same_kind!r}")
        if self.same_kind != "off" and self.canonical != "kind":
            raise ValueError("canonical.same_kind=binding_order requires canonical=kind")
        if self.natural_forms not in NATURAL_FORMS_MODES:
            raise ValueError(
                f"natural_forms must be one of {NATURAL_FORMS_MODES}: {self.natural_forms!r}"
            )
        if self.natural_forms != "off" and self.canonical != "kind":
            raise ValueError("canonical.natural_forms requires canonical=kind")
        if self.channels not in CHANNEL_SET_NAMES:
            raise ValueError(f"channels must be one of {CHANNEL_SET_NAMES}: {self.channels!r}")
        if self.channels not in CHANNEL_SETS:
            raise NotImplementedError("channels=extended+str: channel 15 is not implemented yet")

    @property
    def active(self) -> tuple[str, ...]:
        """Names of the active channels."""
        return CHANNEL_SETS[self.channels]

    @property
    def no_const_operand(self) -> bool:
        """MD29: no site with a constant operand in channels 2, 3 and 6."""
        return self.natural_forms != "off"

    @property
    def no_explicit_zero(self) -> bool:
        """MD29 with ``const_left_zero``: no ``range_zero`` or ``slice_lower`` site."""
        return self.natural_forms == "const_left_zero"


@dataclass(frozen=True)
class Match:
    """A recognized site.

    Attributes:
        channel: Name of the channel.
        node: Root node of the site.
        value: Form read, ``0`` or ``1``.
        owned: ``id`` of the ``ast`` nodes that belong to the site.
    """

    channel: str
    node: ast.AST
    value: int
    owned: frozenset[int]


class ReadContext:
    """Data of a module computed once for reading.

    Attributes:
        index: Index of the module.
        options: Reading options.
        bound: Names with a binding anywhere in the module.
        pure_calls: ``list`` and ``dict`` when they are not bound in the module: their calls
            without arguments count as pure.
        references: For each (unit index, name), the ``id`` of the ``Name`` nodes that are not
            bindings (``Load``, ``Del``); used by the condition on ``x`` of ``list_comp``.
        in_fstring: ``id`` of the nodes inside an f-string. They are never sites (§3.1: "a node
            inside a string is never a site"); moreover, ``ast`` positions inside f-strings are not
            reliable before Python 3.12, and writing finds the nodes by position.
        scopes: Scopes of the names, only for ``canonical.same_kind=binding_order`` (MD28);
            ``None`` otherwise.
    """

    def __init__(self, index: AstIndex, options: ReadOptions) -> None:
        """Computes the data of the module.

        Args:
            index: Index of the module.
            options: Reading options.
        """
        self.index = index
        self.options = options
        self.bound = module_bindings(index.tree)
        self.pure_calls = frozenset({"list", "dict"} - self.bound)
        self.references: dict[tuple[int, str], list[int]] = {}
        for node in index.order:
            if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Load, ast.Del)):
                key = (index.unit_of(node).index, node.id)
                self.references.setdefault(key, []).append(id(node))
        self.in_fstring: set[int] = set()
        for node in index.order:
            if isinstance(node, ast.JoinedStr):
                self.in_fstring.update(id(n) for n in iter_preorder(node))
        self.scopes: Optional[ScopeResolver] = (
            ScopeResolver(index) if options.same_kind == "binding_order" else None
        )

    @property
    def guards(self) -> bool:
        """Whether the semantic conditions of §3.3.1 apply."""
        return self.options.guards

    def pure(self, expr: ast.AST) -> bool:
        """Checks purity as in §3.3.1, with ``list()`` and ``dict()`` (not redefined) as pure.

        Args:
            expr: The expression.

        Returns:
            ``True`` if the expression is pure.
        """
        return is_pure(expr, self.pure_calls)


def _ids(*nodes: ast.AST) -> frozenset[int]:
    """Returns the ``id`` of some nodes.

    Args:
        *nodes: The nodes.

    Returns:
        The set of their ``id``.
    """
    return frozenset(id(n) for n in nodes)


_AUG_GUARDED_CONST_OPS = (ast.Add, ast.Sub)
_AUG_GUARDED_PURE_OPS = (ast.Div, ast.FloorDiv, ast.Mod, ast.Pow)


def _aug_condition(op: ast.operator, e: ast.AST, ctx: ReadContext) -> bool:
    """Checks the condition of ``aug_assign`` on the operator and the operand.

    Args:
        op: Binary operator.
        e: Operand that is not the target.
        ctx: Reading context of the module.

    Returns:
        ``True`` for ``op`` in ``{+, -}`` with ``e`` a numeric constant, or ``op`` in
        ``{/, //, %, **}`` with ``e`` pure. Without guards: any operator and any ``e``.
    """
    if not ctx.guards:
        return True
    if isinstance(op, _AUG_GUARDED_CONST_OPS):
        return is_numeric_constant(e)
    if isinstance(op, _AUG_GUARDED_PURE_OPS):
        return ctx.pure(e)
    return False


def _would_be_aug(target: str, value: ast.AST, ctx: ReadContext) -> bool:
    """Checks whether ``x = value`` is, or would be, an ``aug_assign`` site.

    ``value`` would be a site after swapping its operands as ``operand_order`` does.

    Args:
        target: Name ``x`` of the target.
        value: Assigned value.
        ctx: Reading context of the module.

    Returns:
        ``True`` if ``value`` is ``x op e`` meeting the condition, or ``c op x`` with ``op`` in
        ``{+, *}`` and ``c`` a numeric constant meeting it.
    """
    if not isinstance(value, ast.BinOp):
        return False
    left, right = value.left, value.right
    if isinstance(left, ast.Name) and left.id == target and _aug_condition(value.op, right, ctx):
        return True
    return (
        isinstance(value.op, (ast.Add, ast.Mult))
        and isinstance(right, ast.Name)
        and right.id == target
        and is_numeric_constant(left)
        and _aug_condition(value.op, left, ctx)
    )


def _single_name_target(node: ast.Assign) -> Optional[ast.Name]:
    """Returns the target of an assignment with a single ``Name`` target.

    Args:
        node: The assignment.

    Returns:
        The ``Name``, or ``None`` if there are several targets or the target is not a name.
    """
    if len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
        return node.targets[0]
    return None


def recognize_aug_assign(node: ast.AST, ctx: ReadContext) -> Optional[Match]:
    """Channel 1: ``x = x op e`` (form 0) or ``x op= e`` (form 1).

    Args:
        node: Candidate root node.
        ctx: Reading context of the module.

    Returns:
        The match, or ``None`` if the node is not a site of the channel.
    """
    if isinstance(node, ast.Assign):
        target = _single_name_target(node)
        value = node.value
        if (
            target is not None
            and isinstance(value, ast.BinOp)
            and isinstance(value.left, ast.Name)
            and value.left.id == target.id
            and _aug_condition(value.op, value.right, ctx)
        ):
            return Match("aug_assign", node, 0, _ids(node, target, value, value.left))
    elif isinstance(node, ast.AugAssign):
        if isinstance(node.target, ast.Name) and _aug_condition(node.op, node.value, ctx):
            return Match("aug_assign", node, 1, _ids(node, node.target))
    return None


_ORDER_OPS = (ast.Lt, ast.LtE, ast.Gt, ast.GtE)
_EQUALITY_OPS = (ast.Eq, ast.NotEq)


def is_constant_expr(expr: ast.AST) -> bool:
    """Checks whether an expression is a constant expression (MD29).

    Args:
        expr: The expression.

    Returns:
        ``True`` for ``Constant`` nodes and ``UnaryOp``, ``BinOp`` and ``Tuple`` of constants (for
        example ``0``, ``-1``, ``10**9 + 7``, ``"a"``, ``(1, 2)``).
    """
    if isinstance(expr, ast.Constant):
        return True
    if isinstance(expr, ast.UnaryOp):
        return is_constant_expr(expr.operand)
    if isinstance(expr, ast.BinOp):
        return is_constant_expr(expr.left) and is_constant_expr(expr.right)
    if isinstance(expr, ast.Tuple):
        return all(is_constant_expr(e) for e in expr.elts)
    return False


def _is_none_or_bool(expr: ast.AST) -> bool:
    """Checks whether an expression is the constant ``None``, ``True`` or ``False``.

    Args:
        expr: The expression.

    Returns:
        ``True`` for those constants.
    """
    return isinstance(expr, ast.Constant) and (expr.value is None or isinstance(expr.value, bool))


def _direction(left: ast.AST, right: ast.AST, ctx: ReadContext) -> Optional[int]:
    """Reads the direction of a comparison.

    With different ``kind`` the operand of lower ``kind`` is the lesser one. With equal ``kind``:
    two names use ``_binding_direction`` when ``same_kind`` is active; with ``canonical="kind"``
    there is no canonical form; with ``canonical="paper"`` the ``ast.unparse`` texts are compared,
    unless an operand contains a candidate site (MD22: writing a site inside an operand changes its
    text, and hence the direction).

    Args:
        left: Left operand.
        right: Right operand.
        ctx: Reading context of the module.

    Returns:
        0 if the lesser operand is on the left, 1 if it is on the right, ``None`` if there is no
        canonical form.
    """
    kl, kr = kind(left), kind(right)
    if kl != kr:
        return 0 if kl < kr else 1
    if ctx.scopes is not None and isinstance(left, ast.Name) and isinstance(right, ast.Name):
        return _binding_direction(left, right, ctx)
    if ctx.options.canonical == "kind":
        return None
    tl, tr = ast.unparse(left), ast.unparse(right)
    if tl == tr:
        return None
    if _contains_candidate(left, ctx) or _contains_candidate(right, ctx):
        return None
    return 0 if tl < tr else 1


def _binding_direction(left: ast.Name, right: ast.Name, ctx: ReadContext) -> Optional[int]:
    """Reads the direction of a comparison of two names from their first bindings.

    This is ``canonical.same_kind = binding_order`` (§3.11, version 1.3.2, MD28). The lesser
    operand is the one whose first binding in the function (or in the module, for the code outside
    the functions) comes first in visit order; parameters come before local variables, even
    across scopes (the parameter of a ``lambda`` or of a nested function comes before a variable of
    the outer function). It is not a site (``None``) if:

    - one of the two names has no binding in the scope of the unit (builtin, undefined name, module
      name read in a function, ``global``/``nonlocal`` name), has a binding that is not a variable
      (``import``, ``def``, ``class``, ``except ... as``, ``match``) or is a class attribute;
    - the two names are the same variable;
    - a name is the variable of a comprehension, or the target of a ``for`` whose only statement
      ``L.append(...)`` contains the comparison (the two forms of ``list_comp``: in form 1 the
      variable belongs to the comprehension);
    - the first binding of a name is a ``NamedExpr`` (the forms of ``ternary`` and ``list_comp``
      move the expressions with respect to the targets).

    So the order depends only on the positions of the bindings, which no writing of the channels
    and no consistent renaming of the variables changes.

    Args:
        left: Left operand.
        right: Right operand.
        ctx: Reading context of the module, with ``scopes``.

    Returns:
        0 if the lesser operand is on the left, 1 if it is on the right, ``None`` if it is not a
        site.
    """
    assert ctx.scopes is not None
    in_module = ctx.index.unit_of(left).is_module
    keys: list[tuple[int, int]] = []
    identities = []
    for name in (left, right):
        b = ctx.scopes.binding(name)
        if b is None or not b.variable or b.scope_kind in ("comprehension", "class"):
            return None
        if b.scope_kind == "module" and not in_module:
            return None
        if b.first_how == "walrus" or _append_loop_target(name, ctx):
            return None
        keys.append((0 if b.first_how == "param" else 1, b.first))
        identities.append(b.identity)
    if identities[0] == identities[1]:
        return None
    return 0 if keys[0] < keys[1] else 1


def _append_loop_target(name: ast.Name, ctx: ReadContext) -> bool:
    """Checks whether a name is in the body of an append loop on that same name.

    Args:
        name: The ``Name`` node.
        ctx: Reading context of the module.

    Returns:
        ``True`` if ``name`` is in the body of a ``for`` that has ``name`` as target and as body
        only ``L.append(expr)`` (form 0 of ``list_comp``, apart from the other conditions).
    """
    child: ast.AST = name
    parent = ctx.index.parent_of(name)
    while parent is not None:
        if (
            type(parent) is ast.For
            and ctx.index.slot_of(child).field == "body"
            and isinstance(parent.target, ast.Name)
            and parent.target.id == name.id
            and _is_append_loop(parent)
        ):
            return True
        child, parent = parent, ctx.index.parent_of(parent)
    return False


def _is_append_loop(loop: ast.For) -> bool:
    """Checks whether a loop has as body only ``L.append(expr)``, with ``L`` a name.

    Args:
        loop: The loop.

    Returns:
        ``True`` if ``_loop_append`` accepts the loop for that list name.
    """
    body = loop.body[0] if len(loop.body) == 1 else None
    if not (isinstance(body, ast.Expr) and isinstance(body.value, ast.Call)):
        return False
    func = body.value.func
    if not (isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name)):
        return False
    return _loop_append(loop, func.value.id) is not None


def _contains_candidate(expr: ast.AST, ctx: ReadContext) -> bool:
    """Checks whether an expression contains a candidate of an active channel.

    Args:
        expr: The expression; its root counts too.
        ctx: Reading context of the module.

    Returns:
        ``True`` if there is at least one candidate.
    """
    return bool(_candidate_channels(expr, ctx))


def _candidate_channels(expr: ast.AST, ctx: ReadContext) -> set[str]:
    """Returns the channels of the candidates contained in an expression.

    Args:
        expr: The expression; its root counts too.
        ctx: Reading context of the module.

    Returns:
        The set of channel names.
    """
    return {m.channel for n in iter_preorder(expr) for m in recognize(n, ctx)}


def _recognize_compare(
    node: ast.AST, ctx: ReadContext, channel: str, ops: tuple[type, ...]
) -> Optional[Match]:
    """Recognizes a comparison site of channel 2 or 3.

    The comparison has a single operator of ``ops`` and no nested comparison; in channel 3 neither
    operand is ``None``, ``True`` or ``False``; with guards at least one operand is pure; with
    natural forms no operand is a constant expression (MD29: one of the two forms would put the
    constant on the left).

    Args:
        node: Candidate root node.
        ctx: Reading context of the module.
        channel: ``"compare_dir"`` or ``"equality_dir"``.
        ops: Allowed operator types.

    Returns:
        The match with the direction as value, or ``None``.
    """
    if not (isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], ops)):
        return None
    left, right = node.left, node.comparators[0]
    if isinstance(left, ast.Compare) or isinstance(right, ast.Compare):
        return None
    if channel == "equality_dir" and (_is_none_or_bool(left) or _is_none_or_bool(right)):
        return None
    if ctx.guards and not (ctx.pure(left) or ctx.pure(right)):
        return None
    if ctx.options.no_const_operand and (is_constant_expr(left) or is_constant_expr(right)):
        return None
    value = _direction(left, right, ctx)
    if value is None:
        return None
    return Match(channel, node, value, _ids(node))


def recognize_compare_dir(node: ast.AST, ctx: ReadContext) -> Optional[Match]:
    """Channel 2: ``Compare`` with a single operator in ``{<, <=, >, >=}``.

    Args:
        node: Candidate root node.
        ctx: Reading context of the module.

    Returns:
        The match, or ``None`` if the node is not a site of the channel.
    """
    return _recognize_compare(node, ctx, "compare_dir", _ORDER_OPS)


def recognize_equality_dir(node: ast.AST, ctx: ReadContext) -> Optional[Match]:
    """Channel 3: ``Compare`` with a single operator in ``{==, !=}``.

    Neither operand is ``None``, ``True`` or ``False``.

    Args:
        node: Candidate root node.
        ctx: Reading context of the module.

    Returns:
        The match, or ``None`` if the node is not a site of the channel.
    """
    return _recognize_compare(node, ctx, "equality_dir", _EQUALITY_OPS)


def _is_empty_list(expr: ast.AST) -> bool:
    """Checks whether an expression is an empty list literal ``[]`` that is read.

    Args:
        expr: The expression.

    Returns:
        ``True`` for ``[]`` in ``Load`` context.
    """
    return isinstance(expr, ast.List) and not expr.elts and isinstance(expr.ctx, ast.Load)


def _is_empty_call(expr: ast.AST, name: str) -> bool:
    """Checks whether an expression is a call ``name()`` with no arguments.

    Args:
        expr: The expression.
        name: Name of the called function.

    Returns:
        ``True`` for that call.
    """
    return (
        isinstance(expr, ast.Call)
        and isinstance(expr.func, ast.Name)
        and expr.func.id == name
        and not expr.args
        and not expr.keywords
    )


def _loop_append(loop: ast.AST, list_name: str) -> Optional[tuple[ast.Name, ast.AST, ast.Expr]]:
    """Matches ``for x in it: L.append(expr)``, with a single statement and no ``else``.

    Args:
        loop: Candidate loop.
        list_name: Name ``L`` of the list.

    Returns:
        ``(x, expr, stmt)``, with ``stmt`` the append statement, or ``None``.
    """
    if type(loop) is not ast.For or loop.orelse or len(loop.body) != 1:
        return None
    if not isinstance(loop.target, ast.Name):
        return None
    stmt = loop.body[0]
    if not isinstance(stmt, ast.Expr):
        return None
    call = stmt.value
    if not (
        isinstance(call, ast.Call)
        and isinstance(call.func, ast.Attribute)
        and call.func.attr == "append"
        and isinstance(call.func.value, ast.Name)
        and call.func.value.id == list_name
        and len(call.args) == 1
        and not isinstance(call.args[0], ast.Starred)
        and not call.keywords
    ):
        return None
    return loop.target, call.args[0], stmt


def _list_comp_conditions(
    list_name: str,
    var: str,
    expr: ast.AST,
    it: ast.AST,
    site_stmts: tuple[ast.AST, ...],
    ctx: ReadContext,
) -> bool:
    """Checks the conditions of §3.3.1 row 4 on ``L``, ``x``, ``expr`` and ``it``.

    They follow the decisions of Ivan of 13 November 2026 (MD12):

    - "``expr`` and ``it`` pure with respect to ``L``" means exactly "``L`` does not appear in
      ``expr`` nor in ``it``"; there is no purity requirement (``range(n)`` is fine);
    - ``x`` does not appear in ``it``;
    - "``x`` not read after the loop", in the strict form: in the function ``x`` has **no**
      reference (read or ``del``) outside the statements of the site, neither before nor after nor
      in outer loops; only other bindings of ``x`` as a target are allowed. A read "before" inside
      an outer loop is a read later in time, and in the comprehension form ``x`` would not be
      defined.

    MD23 applies first, also without guards: between the two forms ``expr`` moves from after ``it``
    to before ``it`` in visit order. With positional linking the order of all the sites counts, so
    ``expr`` and ``it`` cannot both contain candidates; with linking per function and channel (and
    the single run, sorted by channel) only the order of the sites of the same channel counts,
    because it fixes the rank, so they cannot share a channel.

    Args:
        list_name: Name ``L`` of the list.
        var: Name ``x`` of the loop variable.
        expr: Appended expression.
        it: Iterable.
        site_stmts: Statements of the site (the assignment, and the loop in form 0).
        ctx: Reading context of the module.

    Returns:
        ``True`` if the conditions hold; ``x`` equal to ``L`` is never allowed.
    """
    if var == list_name:
        return False
    in_expr = _candidate_channels(expr, ctx)
    if in_expr:
        in_it = _candidate_channels(it, ctx)
        if (in_it and ctx.options.visit_order) or in_expr & in_it:
            return False
    if not ctx.guards:
        return True
    if var in names_in(it) or list_name in names_in(expr) or list_name in names_in(it):
        return False
    unit = ctx.index.unit_of(site_stmts[0])
    inside = {id(n) for stmt in site_stmts for n in iter_preorder(stmt)}
    return all(ref in inside for ref in ctx.references.get((unit.index, var), []))


def list_comp_loop_form(
    assign: ast.AST, ctx: ReadContext, allow_list_call: bool = False
) -> Optional[Match]:
    """Recognizes form 0 of ``list_comp`` rooted in an assignment.

    Form 0 is the pair ``L = []``; ``for x in it: L.append(expr)``.

    Args:
        assign: Candidate assignment ``L = []``.
        ctx: Reading context of the module.
        allow_list_call: Also accept ``L = list()``; used only by the non-interference rule of
            ``empty_coll``.

    Returns:
        The match in form 0, or ``None``.
    """
    if not isinstance(assign, ast.Assign):
        return None
    target = _single_name_target(assign)
    if target is None:
        return None
    if not (
        _is_empty_list(assign.value) or (allow_list_call and _is_empty_call(assign.value, "list"))
    ):
        return None
    loop = ctx.index.next_sibling(assign)
    if loop is None:
        return None
    found = _loop_append(loop, target.id)
    if found is None:
        return None
    var, expr, stmt = found
    assert isinstance(loop, ast.For)
    if not _list_comp_conditions(target.id, var.id, expr, loop.iter, (assign, loop), ctx):
        return None
    call = stmt.value
    assert isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
    owned = _ids(assign, target, assign.value, loop, var, stmt, call, call.func, call.func.value)
    return Match("list_comp", assign, 0, owned)


def recognize_list_comp(node: ast.AST, ctx: ReadContext) -> Optional[Match]:
    """Channel 4: ``L = []`` and an append loop (form 0) or ``L = [expr for x in it]`` (form 1).

    Form 1 has a single clause and no ``if``; both forms must be alone on their lines (MD25).

    Args:
        node: Candidate root node.
        ctx: Reading context of the module.

    Returns:
        The match, or ``None`` if the node is not a site of the channel.
    """
    if not isinstance(node, ast.Assign) or not _alone_on_line(node, ctx):
        return None
    loop_form = list_comp_loop_form(node, ctx)
    if loop_form is not None:
        return loop_form
    target = _single_name_target(node)
    comp = node.value
    if target is None or not isinstance(comp, ast.ListComp) or len(comp.generators) != 1:
        return None
    gen = comp.generators[0]
    if gen.ifs or gen.is_async or not isinstance(gen.target, ast.Name):
        return None
    if not _list_comp_conditions(target.id, gen.target.id, comp.elt, gen.iter, (node,), ctx):
        return None
    return Match("list_comp", node, 1, _ids(node, target, comp, gen, gen.target))


def _is_elif_position(stmt: ast.AST, ctx: ReadContext) -> bool:
    """Checks whether a statement is the only element of the ``orelse`` of an ``If``.

    Args:
        stmt: The statement.
        ctx: Reading context of the module.

    Returns:
        ``True`` for an ``elif`` or an ``else: if``.
    """
    slot = ctx.index.slot_of(stmt)
    parent = slot.parent
    return isinstance(parent, ast.If) and slot.field == "orelse" and len(parent.orelse) == 1


def _ternary_ok(var: str, a: ast.AST, b: ast.AST, ctx: ReadContext) -> bool:
    """Checks the conditions of a ``ternary`` site on its two values.

    Args:
        var: Name of the assigned variable.
        a: Value of the first branch.
        b: Value of the second branch.
        ctx: Reading context of the module.

    Returns:
        ``False`` if a value is an ``IfExp`` or would make an ``aug_assign`` site; otherwise, with
        guards, ``True`` only if both values are pure.
    """
    if isinstance(a, ast.IfExp) or isinstance(b, ast.IfExp):
        return False
    if _would_be_aug(var, a, ctx) or _would_be_aug(var, b, ctx):
        return False
    return not ctx.guards or (ctx.pure(a) and ctx.pure(b))


def recognize_ternary(node: ast.AST, ctx: ReadContext) -> Optional[Match]:
    """Channel 5: ``if t: x = a else: x = b`` (form 0) or ``x = a if t else b`` (form 1).

    Args:
        node: Candidate root node.
        ctx: Reading context of the module.

    Returns:
        The match, or ``None`` if the node is not a site of the channel.
    """
    if isinstance(node, ast.If):
        if len(node.body) != 1 or len(node.orelse) != 1:
            return None
        s0, s1 = node.body[0], node.orelse[0]
        if not (isinstance(s0, ast.Assign) and isinstance(s1, ast.Assign)):
            return None
        t0, t1 = _single_name_target(s0), _single_name_target(s1)
        if t0 is None or t1 is None or t0.id != t1.id or _is_elif_position(node, ctx):
            return None
        if not _ternary_ok(t0.id, s0.value, s1.value, ctx):
            return None
        return Match("ternary", node, 0, _ids(node, s0, s1, t0, t1))
    if isinstance(node, ast.Assign) and isinstance(node.value, ast.IfExp):
        target = _single_name_target(node)
        if target is None or _is_elif_position(node, ctx) or not _alone_on_line(node, ctx):
            return None
        exp = node.value
        if not _ternary_ok(target.id, exp.body, exp.orelse, ctx):
            return None
        return Match("ternary", node, 1, _ids(node, target, exp))
    return None


def recognize_operand_order(node: ast.AST, ctx: ReadContext) -> Optional[Match]:
    """Channel 6: ``BinOp`` with ``+`` or ``*``, a numeric constant and another operand.

    Form 0 has the constant on the right. With guards the other operand is a ``Name``,
    ``Attribute`` or ``Subscript``; without guards it is anything but a constant or a ``BinOp``
    with the same operator. The node is not a site inside a ``BinOp`` with the same operator, or as
    the value of ``x = …`` that would be an ``aug_assign`` site. With natural forms it is never a
    site (MD29, the same rule as the comparisons: every site of this channel has a numeric constant
    on one side, so with the option on the channel stays empty).

    Args:
        node: Candidate root node.
        ctx: Reading context of the module.

    Returns:
        The match, or ``None`` if the node is not a site of the channel.
    """
    if not (isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mult))):
        return None
    lc, rc = is_numeric_constant(node.left), is_numeric_constant(node.right)
    if lc == rc:
        return None
    if ctx.options.no_const_operand and (
        is_constant_expr(node.left) or is_constant_expr(node.right)
    ):
        return None
    other = node.left if rc else node.right
    if ctx.guards:
        if kind(other) not in (1, 2, 3):
            return None
    elif isinstance(other, ast.Constant) or (
        isinstance(other, ast.BinOp) and type(other.op) is type(node.op)
    ):
        return None
    parent = ctx.index.parent_of(node)
    if isinstance(parent, ast.BinOp) and type(parent.op) is type(node.op):
        return None
    if isinstance(parent, ast.Assign) and parent.value is node:
        target = _single_name_target(parent)
        if target is not None and _would_be_aug(target.id, node, ctx):
            return None
    return Match("operand_order", node, 0 if rc else 1, _ids(node))


def recognize_empty_coll(node: ast.AST, ctx: ReadContext) -> Optional[Match]:
    """Channel 7: ``[]``/``{}`` (form 0) or ``list()``/``dict()`` (form 1).

    With guards, if ``list``/``dict`` is bound in the module form 1 is not a site, and so neither is
    form 0 (MD21: writing would make the site disappear). ``L = list()`` followed by an append loop
    is not a site (non-interference with ``list_comp``).

    Args:
        node: Candidate root node.
        ctx: Reading context of the module.

    Returns:
        The match, or ``None`` if the node is not a site of the channel.
    """
    if _is_empty_list(node) or (isinstance(node, ast.Dict) and not node.keys):
        name = "list" if isinstance(node, ast.List) else "dict"
        if ctx.guards and name in ctx.bound:
            return None
        return Match("empty_coll", node, 0, _ids(node))
    for name in ("list", "dict"):
        if _is_empty_call(node, name):
            if ctx.guards and name in ctx.bound:
                return None
            parent = ctx.index.parent_of(node)
            if (
                name == "list"
                and isinstance(parent, ast.Assign)
                and parent.value is node
                and list_comp_loop_form(parent, ctx, allow_list_call=True) is not None
            ):
                return None
            assert isinstance(node, ast.Call)
            return Match("empty_coll", node, 1, _ids(node, node.func))
    return None


_NONE_OPS = (ast.Eq, ast.NotEq, ast.Is, ast.IsNot)


def recognize_none_check(node: ast.AST, ctx: ReadContext) -> Optional[Match]:
    """Channel 8: ``is None``, ``is not None`` (form 0) or ``== None``, ``!= None`` (form 1).

    With guards the left operand must be pure.

    Args:
        node: Candidate root node.
        ctx: Reading context of the module.

    Returns:
        The match, or ``None`` if the node is not a site of the channel.
    """
    if not (
        isinstance(node, ast.Compare)
        and len(node.ops) == 1
        and isinstance(node.ops[0], _NONE_OPS)
        and is_none(node.comparators[0])
    ):
        return None
    if ctx.guards and not ctx.pure(node.left):
        return None
    value = 0 if isinstance(node.ops[0], (ast.Is, ast.IsNot)) else 1
    return Match("none_check", node, value, _ids(node))


def _int_const(expr: ast.AST, value: int) -> bool:
    """Checks whether an expression is a given ``int`` constant (``bool`` excluded).

    Args:
        expr: The expression.
        value: Expected value.

    Returns:
        ``True`` if ``expr`` is a ``Constant`` of type exactly ``int`` equal to ``value``.
    """
    return (
        isinstance(expr, ast.Constant)
        and type(expr.value) is int
        and expr.value == value
    )


def recognize_range_zero(node: ast.AST, ctx: ReadContext) -> Optional[Match]:
    """Channel 9: ``range(0, n)`` (form 0) or ``range(n)`` (form 1), §3.3.1b.

    With guards, not a site if ``range`` is bound in the module; never a site with
    ``natural_forms=const_left_zero`` (MD29).

    Args:
        node: Candidate root node.
        ctx: Reading context of the module.

    Returns:
        The match, or ``None`` if the node is not a site of the channel.
    """
    if ctx.options.no_explicit_zero:
        return None
    if not (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "range"
        and not node.keywords
        and 1 <= len(node.args) <= 2
        and not any(isinstance(a, ast.Starred) for a in node.args)
    ):
        return None
    if ctx.guards and "range" in ctx.bound:
        return None
    if len(node.args) == 2:
        if not _int_const(node.args[0], 0):
            return None
        return Match("range_zero", node, 0, _ids(node, node.func, node.args[0]))
    return Match("range_zero", node, 1, _ids(node, node.func))


def recognize_slice_lower(node: ast.AST, ctx: ReadContext) -> Optional[Match]:
    """Channel 10: ``a[0:n]``, ``a[0:]`` (form 0) or ``a[:n]``, ``a[:]`` (form 1), §3.3.1b.

    Slices with a step are not sites; never a site with ``natural_forms=const_left_zero`` (MD29).

    Args:
        node: Candidate root node.
        ctx: Reading context of the module.

    Returns:
        The match, or ``None`` if the node is not a site of the channel.
    """
    if ctx.options.no_explicit_zero:
        return None
    if not (isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Slice)):
        return None
    sl = node.slice
    if sl.step is not None:
        return None
    if sl.lower is None:
        return Match("slice_lower", node, 1, _ids(node, sl))
    if _int_const(sl.lower, 0):
        return Match("slice_lower", node, 0, _ids(node, sl, sl.lower))
    return None


_TERMINATORS = (ast.Return, ast.Raise, ast.Continue, ast.Break)


def _block_of(stmt: ast.AST, ctx: ReadContext) -> Optional[tuple[list, int]]:
    """Returns the list of statements that contains a statement, and its position.

    Args:
        stmt: The statement.
        ctx: Reading context of the module.

    Returns:
        ``(statements, index)``, or ``None`` if the statement is not in a list of statements.
    """
    slot = ctx.index.slot_of(stmt)
    if slot.parent is None or slot.index is None:
        return None
    items = getattr(slot.parent, slot.field)
    if not isinstance(items, list) or not all(isinstance(x, ast.stmt) for x in items):
        return None
    return items, slot.index


def _alone_on_line(stmt: ast.stmt, ctx: ReadContext) -> bool:
    """Checks that a statement does not share its lines (MD25).

    The forms that become several statements (``list_comp``, ``ternary``) cannot be written on a
    shared line.

    Args:
        stmt: The statement.
        ctx: Reading context of the module.

    Returns:
        ``False`` if the statement shares its lines with another statement (``a = 1; b = 2``) or
        with the header of the enclosing block (``def f(): b = 2``), or is not in a block.
    """
    where = _block_of(stmt, ctx)
    if where is None:
        return False
    items, i = where
    start, end = stmt.lineno, stmt.end_lineno or stmt.lineno
    if i > 0 and (items[i - 1].end_lineno or items[i - 1].lineno) >= start:
        return False
    if i + 1 < len(items) and items[i + 1].lineno <= end:
        return False
    parent = ctx.index.slot_of(stmt).parent
    return not (isinstance(parent, ast.stmt) and getattr(parent, "lineno", -1) == start)


def _is_assign_ifexp(stmt: ast.AST) -> bool:
    """Checks whether a statement is an assignment of an ``IfExp``.

    Args:
        stmt: The statement.

    Returns:
        ``True`` for ``x = a if t else b`` (any targets).
    """
    return isinstance(stmt, ast.Assign) and isinstance(stmt.value, ast.IfExp)


def _ifish(stmt: ast.AST) -> bool:
    """Checks whether a statement is an ``If`` or an assignment of an ``IfExp``.

    These are the two forms of a ``ternary`` site. In the conditions of channels 11 and 12 they
    count the same, so that changing the form of a ternary neither creates nor destroys
    ``else_return``/``nested_if`` sites (§3.3.2 point 3, MD15).

    Args:
        stmt: The statement.

    Returns:
        ``True`` for either form.
    """
    return isinstance(stmt, ast.If) or _is_assign_ifexp(stmt)


def _single_ifish(body: list) -> bool:
    """Checks whether a body is a single ``If`` or assignment of an ``IfExp``.

    Args:
        body: List of statements.

    Returns:
        ``True`` if it has one statement and ``_ifish`` accepts it.
    """
    return len(body) == 1 and _ifish(body[0])


def _else_return_form1_shape(node: ast.If, body: list, ctx: ReadContext) -> bool:
    """Checks whether an ``If`` would have form 1 of ``else_return``.

    Args:
        node: The ``If``, considered without ``orelse``.
        body: Its body (for ``nested_if``, the body of the merged form).
        ctx: Reading context of the module.

    Returns:
        ``True`` if the body ends with a terminator, the ``If`` is not an ``elif``, it is not the
        last statement of its block, the next statement is not ``_ifish``, and the following
        statements are not a single assignment of an ``IfExp``.
    """
    if not body or not isinstance(body[-1], _TERMINATORS) or _is_elif_position(node, ctx):
        return False
    where = _block_of(node, ctx)
    if where is None:
        return False
    items, i = where
    if i == len(items) - 1 or _ifish(items[i + 1]):
        return False
    moved = items[i + 1 :]
    return not (len(moved) == 1 and _is_assign_ifexp(moved[0]))


def _changes_enclosing_if(node: ast.If, i: int, rest: list, ctx: ReadContext) -> bool:
    """Checks whether the forms of ``else_return`` would change an enclosing ``If`` (MD24).

    With ``node`` in the block of an outer ``If``, the two forms of ``else_return`` change the
    number of statements of that block (1 against more than 1, if ``node`` is the first) and the
    last statement of the body (``node`` against the last of the moved statements). ``nested_if``,
    ``else_return`` and the ``elif`` position of the outer ``If`` depend on these: the site is
    excluded if ``node`` is the first statement of the block, or if it is in the body and the
    moved statements end with ``return``/``raise``/``continue``/``break``. Index and moved
    statements are the same in the two forms.

    Args:
        node: The inner ``If``.
        i: Its index in its block.
        rest: Moved statements (its ``orelse``, or the statements after it).
        ctx: Reading context of the module.

    Returns:
        ``True`` if the site must be excluded.
    """
    slot = ctx.index.slot_of(node)
    if not isinstance(slot.parent, ast.If) or slot.field not in ("body", "orelse"):
        return False
    if i == 0:
        return True
    return slot.field == "body" and bool(rest) and isinstance(rest[-1], _TERMINATORS)


def recognize_else_return(node: ast.AST, ctx: ReadContext) -> Optional[Match]:
    """Channel 11: ``if c: …; return X`` with ``else: Y…`` (form 0) or ``Y…`` after it (form 1).

    In form 1 the statements ``Y…`` follow the ``if`` in the same block (§3.3.1b). Besides the
    conditions of the specification (body that ends with ``return``/``raise``/``continue``/
    ``break``; form 0: ``orelse[0]`` is not an ``If``; form 1: the ``if`` is not the last statement
    and the next one is not an ``If``), for non-interference (§3.3.2 point 3, MD15):

    - "``If``" also covers an assignment of an ``IfExp`` (``_ifish``): they are the two forms of a
      ternary, and writing one of them must not make the site appear or disappear;
    - form 0: the ``if`` is the **last** statement of its block, so that the two writings are the
      inverse of each other (1→0 moves *all* the following statements into ``else``) and no
      ``list_comp`` pairs arise between the end of the ``else`` and what follows;
    - the moved statements are not a single assignment of an ``IfExp`` (alone in the ``else`` it
      would be in ``elif`` position and the ``ternary`` site would disappear);
    - the ``if`` is not itself an ``elif``;
    - ``_changes_enclosing_if`` is false (MD24).

    Args:
        node: Candidate root node.
        ctx: Reading context of the module.

    Returns:
        The match, or ``None`` if the node is not a site of the channel.
    """
    if not isinstance(node, ast.If) or _is_elif_position(node, ctx):
        return None
    if not node.body or not isinstance(node.body[-1], _TERMINATORS):
        return None
    where = _block_of(node, ctx)
    if where is None:
        return None
    items, i = where
    rest = node.orelse if node.orelse else items[i + 1 :]
    if _changes_enclosing_if(node, i, rest, ctx):
        return None
    if node.orelse:
        if _ifish(node.orelse[0]) or i != len(items) - 1:
            return None
        if len(node.orelse) == 1 and _is_assign_ifexp(node.orelse[0]):
            return None
        return Match("else_return", node, 0, _ids(node))
    if not _else_return_form1_shape(node, node.body, ctx):
        return None
    return Match("else_return", node, 1, _ids(node))


def _sole_body_of_if_without_else(stmt: ast.AST, ctx: ReadContext) -> bool:
    """Checks whether a statement is the whole body of an ``If`` with no ``else``.

    Args:
        stmt: The statement.
        ctx: Reading context of the module.

    Returns:
        ``True`` if so: the statement is then the inner ``if`` of a ``nested_if`` site.
    """
    slot = ctx.index.slot_of(stmt)
    parent = slot.parent
    return (
        isinstance(parent, ast.If)
        and slot.field == "body"
        and len(parent.body) == 1
        and not parent.orelse
    )


def _single_if(body: list) -> bool:
    """Checks whether a body is a single ``If``.

    Args:
        body: List of statements.

    Returns:
        ``True`` if it has one statement and it is an ``If``.
    """
    return len(body) == 1 and isinstance(body[0], ast.If)


def recognize_nested_if(node: ast.AST, ctx: ReadContext) -> Optional[Match]:
    """Channel 12: ``if a: if b: body`` (form 0) or ``if a and b: body`` (form 1) (§3.3.1b).

    For non-interference (§3.3.2 point 3, MD15) the site is also excluded when, in form 1, the
    ``if`` would be an ``else_return`` site (body that ends with ``return`` and the like, and
    statements after the ``if``): ``else_return`` (11) wins over ``nested_if`` (12) only in that
    form. Neither ``if`` has an ``else``, the inner body is not a single ``_ifish`` statement, and
    the outer ``if`` is not itself the whole body of an ``if`` without ``else``.

    Args:
        node: Candidate root node.
        ctx: Reading context of the module.

    Returns:
        The match, or ``None`` if the node is not a site of the channel.
    """
    if not isinstance(node, ast.If) or node.orelse:
        return None
    if _sole_body_of_if_without_else(node, ctx):
        return None
    if _single_if(node.body):
        inner = node.body[0]
        assert isinstance(inner, ast.If)
        if inner.orelse or _single_ifish(inner.body):
            return None
        body, value, owned = inner.body, 0, _ids(node, inner)
    elif (
        isinstance(node.test, ast.BoolOp)
        and isinstance(node.test.op, ast.And)
        and not _single_ifish(node.body)
    ):
        body, value, owned = node.body, 1, _ids(node, node.test)
    else:
        return None
    if _else_return_form1_shape(node, body, ctx):
        return None
    return Match("nested_if", node, value, owned)


def recognize_square(node: ast.AST, ctx: ReadContext) -> Optional[Match]:
    """Channel 13: ``x * x`` (form 0) or ``x ** 2`` (form 1), §3.3.1b.

    ``x`` is a pure ``Name`` or ``Attribute``; the ``BinOp`` is not a child of a ``BinOp(Mult)``.
    For non-interference (MD15) the value of ``x = x * x`` / ``x = x ** 2`` is not a site (the
    ``**`` form would be an ``aug_assign`` site).

    Args:
        node: Candidate root node.
        ctx: Reading context of the module.

    Returns:
        The match, or ``None`` if the node is not a site of the channel.
    """
    if not isinstance(node, ast.BinOp):
        return None
    base = node.left
    if not isinstance(base, (ast.Name, ast.Attribute)) or not ctx.pure(base):
        return None
    if isinstance(node.op, ast.Mult) and ast.dump(node.right) == ast.dump(base):
        value = 0
    elif isinstance(node.op, ast.Pow) and _int_const(node.right, 2):
        value = 1
    else:
        return None
    parent = ctx.index.parent_of(node)
    if isinstance(parent, ast.BinOp) and isinstance(parent.op, ast.Mult):
        return None
    if isinstance(parent, ast.Assign) and parent.value is node and isinstance(base, ast.Name):
        target = _single_name_target(parent)
        if target is not None and target.id == base.id:
            return None
    return Match("square", node, value, _ids(node))


def recognize_return_none(node: ast.AST, ctx: ReadContext) -> Optional[Match]:
    """Channel 14: ``return None`` (form 0) or ``return`` (form 1), §3.3.1b.

    Args:
        node: Candidate root node.
        ctx: Reading context of the module.

    Returns:
        The match, or ``None`` if the node is not a site of the channel.
    """
    if not isinstance(node, ast.Return):
        return None
    if node.value is None:
        return Match("return_none", node, 1, _ids(node))
    if is_none(node.value):
        return Match("return_none", node, 0, _ids(node, node.value))
    return None


Recognizer = Callable[[ast.AST, ReadContext], Optional[Match]]

RECOGNIZERS: dict[str, Recognizer] = {
    "aug_assign": recognize_aug_assign,
    "compare_dir": recognize_compare_dir,
    "equality_dir": recognize_equality_dir,
    "list_comp": recognize_list_comp,
    "ternary": recognize_ternary,
    "operand_order": recognize_operand_order,
    "empty_coll": recognize_empty_coll,
    "none_check": recognize_none_check,
    "range_zero": recognize_range_zero,
    "slice_lower": recognize_slice_lower,
    "else_return": recognize_else_return,
    "nested_if": recognize_nested_if,
    "square": recognize_square,
    "return_none": recognize_return_none,
}


def recognize(node: ast.AST, ctx: ReadContext) -> list[Match]:
    """Returns the candidates of the active channels rooted in a node.

    The candidates are in channel order.

    Args:
        node: Candidate root node.
        ctx: Reading context of the module.

    Returns:
        The matches; none for a node inside an f-string.
    """
    if id(node) in ctx.in_fstring:
        return []
    out: list[Match] = []
    for channel in ctx.options.active:
        match = RECOGNIZERS[channel](node, ctx)
        if match is not None:
            out.append(match)
    return out


def write_form(code: str, matches: list[Match], forms: dict[int, int]) -> str:
    """Placeholder from phase P0 for writing the forms with LibCST (§3.3.3).

    Writing is implemented in ``multimark/rewrite.py``; this function is not used.

    Args:
        code: Python source code.
        matches: Sites to write.
        forms: Requested form of each site.

    Raises:
        NotImplementedError: Always.
    """
    raise NotImplementedError("P1: scrittura dei canali con LibCST (§3.3.3)")
