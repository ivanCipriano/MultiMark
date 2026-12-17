"""Names channel (§3.6 and §4.3 of ``PIPELINE_metodo.md``, the specification of the method).

The module was created in phase P0 of the development plan with only the common rule that says
**which variables are sites** (§3.6.1), used by the inventory (``n_vars``). Normalization,
reading of V1/V1b/V2/V2b, proposers and renaming came in phase P1 (``StaticProposer``) and phase
P3 (``NeuralProposer`` in ``names_neural.py``).

Rule of §3.6.1: a site is a name ``n`` that, in the function ``f`` (a unit of §3.2, so nested
functions included):

(a) has at least one binding as a local variable (``Assign``, ``AugAssign``, ``AnnAssign``,
    target of ``For``, ``with ... as``, ``NamedExpr``; comprehensions **excluded**);
(b) is not a parameter of ``f`` (unless ``include_params=True``: then the parameters count as
    bindings);
(c) has ``len(n) ≥ 2`` and is not ``_`` nor starts with ``_``. With the option
    ``names.single_letter`` (version 1.2.6 of the specification; §3.11, §4.2 point 9)
    ``len(n) ≥ 2`` holds only for ``exclude``: ``extend_all`` also admits one-letter names,
    ``extend_except_loop`` admits them except those that in the unit are the target of a
    ``for`` or of a comprehension (even once). With the styles channel (V1/V1b; deviation MD20
    from the MCSS paper, listed in ``docs/mcss_deviations.md``) the name is a site only if the
    required forms (``styles_of_variant``) are distinct and each one reads back in its style
    and with the same normalized name (``style_writable``); this excludes for example
    ``count_3``, ``X_1``, ``tR``, ``c_k``;
(d) is not declared ``global``/``nonlocal`` (anywhere in the module, as attack T1.4 of the
    benchmark does);
(e) does not appear as a keyword argument in a call (``g(n=…)``) nor as an attribute (``.n``)
    (anywhere in the module, as T1.4);
(f) ``f`` does not use ``locals``, ``vars``, ``eval``, ``exec``;
(g) ``n`` is not ``self`` or ``cls``.

Outside the functions (``MODULE``) the name sites exist only with ``module_level=True``
(option ``names.module_level``, version 1.2; rules (h)–(i) in ``name_sites``).

Alignment with T1.4 of the benchmark (``attacks/t1/rename.py``, which accepts only groups "made
of names and parameters"): a name that in the function also has a binding that is not a
variable (``import``, ``def``, ``class``, ``except ... as``, patterns of ``match``) is not a
site.

Non-interference with ``list_comp`` (§3.3.2 point 3): the loop target of a ``list_comp`` site
in form 0 does not count as a binding (in form 1 it is the variable of a comprehension, excluded
by (a)); the ``id`` of those nodes come in ``excluded_binding_ids``.

Rank: visit order of the **first** binding occurrence of the name in the function (§3.4).

Attributes:
    NAME_VARIANTS: Variants of the names channel (``names.variant``).
    SINGLE_LETTER_MODES: Values of ``names.single_letter`` (§3.11, version 1.2.6).
    BITS_PER_NAME: Values of ``names.bits_per_name`` (§3.11, §6.3, version 1.3.1; MD27): 2 only
        with V2.
    STYLES: Styles of V1 (§4.3); the index is the 2-bit value.
    SUFFIXES: Suffixes of the static proposer.
    PREFIXES: Prefixes of the static proposer.
    EXTRA_SUFFIXES: Additional suffixes, used only when more than ``BASE_CANDIDATES``
        candidates are requested (that is, when none of the first ones has the right bit; the
        embedding then asks for ``MAX_CANDIDATES``). List of §3.6.4, version 1.2.3 (no suffix
        that indicates a type).
    TYPE_SUFFIXES: Type suffixes (§4.2 point 4), in the order of ``type_suffix``.
    RETRY_SUFFIXES: Suffixes tried in order (MD20), after the type suffix, when the required
        form is not writable in its context (conflict with a name, reserved word, builtin) in
        the styles channel.
    BASE_CANDIDATES: Number of candidates requested first.
    MAX_CANDIDATES: Number of candidates requested when none of the first ones fits.
    SUFFIX_BY_TYPE_MODES: Values of ``names.suffix_by_type`` (§3.11, version 1.3.9, MD30).
    NEUTRAL_SUFFIXES: Suffixes allowed for every type, unknown type included.
    TYPED_SUFFIXES: Additional suffixes allowed for each deduced type (``deduce_type``).
    TYPE_WORDS: Type words: if the normalized name contains one, only the neutral suffixes are
        allowed.
    EXCLUDED_PREFIX: Prefix excluded with ``names.suffix_by_type = on``.
"""

from __future__ import annotations

import ast
import builtins
import json
import keyword
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Optional, Protocol

from multimark._astindex import FUNCTION_TYPES, AstIndex, FunctionUnit, iter_preorder
from multimark.prf import prf, prf_bit, prf_int

NAME_VARIANTS = ("V0", "V1", "V1b", "V2", "V2b")
SINGLE_LETTER_MODES = ("exclude", "extend_except_loop", "extend_all")
BITS_PER_NAME = (1, 2)
_DYNAMIC_SCOPE = frozenset({"locals", "vars", "eval", "exec"})
_EXCLUDED_NAMES = frozenset({"self", "cls"})


@dataclass(frozen=True)
class NameSite:
    """Variable that is a site of the names channel.

    Attributes:
        unit: Function unit of the variable.
        name: Name of the variable.
        rank: Rank in the unit, by visit order of the first binding.
        lineno: Line of the first binding.
        col_offset: Column of the first binding.
        position: Visit position of the first binding (``AstIndex.order``); -1 if unknown.
    """

    unit: FunctionUnit
    name: str
    rank: int
    lineno: int
    col_offset: int
    position: int = -1

    @property
    def key(self) -> tuple[str, int, str, int]:
        """Key ``(fid_name, n_params, "names", rank)`` used to compare detections."""
        return (self.unit.name, self.unit.n_params, "names", self.rank)

    @property
    def dup_index(self) -> int:
        """Position of the function among those with the same ``fid``; for diagnostics only."""
        return self.unit.dup_index

    @property
    def uid(self) -> tuple:
        """``key`` plus ``dup_index``.

        It identifies the site even among functions with the same ``fid``; it is used only for the
        internal bookkeeping of embedding, while comparisons use ``key``.
        """
        return (*self.key, self.unit.dup_index)


def _target_names(target: ast.AST) -> Iterable[ast.Name]:
    """Lists the ``Name`` nodes bound by an assignment target.

    Args:
        target: The target; tuples, lists and starred targets are unpacked.

    Yields:
        The ``Name`` nodes, left to right.
    """
    if isinstance(target, ast.Name):
        yield target
    elif isinstance(target, (ast.Tuple, ast.List)):
        for elt in target.elts:
            yield from _target_names(elt)
    elif isinstance(target, ast.Starred):
        yield from _target_names(target.value)


def _variable_bindings(node: ast.AST) -> Iterable[ast.Name]:
    """Lists the variable bindings allowed by rule (a) that a node introduces directly.

    Args:
        node: The node.

    Yields:
        The bound ``Name`` nodes of an assignment, augmented or annotated assignment, ``for``,
        ``with ... as`` item or ``NamedExpr``.
    """
    if isinstance(node, ast.Assign):
        for target in node.targets:
            yield from _target_names(target)
    elif isinstance(node, (ast.AugAssign, ast.AnnAssign)):
        yield from _target_names(node.target)
    elif isinstance(node, (ast.For, ast.AsyncFor)):
        yield from _target_names(node.target)
    elif isinstance(node, ast.withitem) and node.optional_vars is not None:
        yield from _target_names(node.optional_vars)
    elif isinstance(node, ast.NamedExpr):
        yield from _target_names(node.target)


def _other_bindings(node: ast.AST) -> Iterable[str]:
    """Lists the bindings of a node that are not variables.

    Args:
        node: The node.

    Yields:
        The names bound by ``def``, ``class``, ``import``, ``except ... as`` and ``match``
        patterns.
    """
    if isinstance(node, (*FUNCTION_TYPES, ast.ClassDef)):
        yield node.name
    elif isinstance(node, ast.alias):
        yield node.asname or node.name.split(".")[0]
    elif isinstance(node, ast.ExceptHandler) and node.name:
        yield node.name
    elif type(node).__name__.startswith("Match"):
        for attr in ("name", "rest"):
            value = getattr(node, attr, None)
            if isinstance(value, str):
                yield value


def _module_exclusions(tree: ast.AST) -> set[str]:
    """Collects the names excluded in the whole module by rules (d) and (e).

    Args:
        tree: The module.

    Returns:
        The names declared ``global``/``nonlocal``, used as keyword arguments or as attributes.
    """
    out: set[str] = set()
    for node in iter_preorder(tree):
        if isinstance(node, (ast.Global, ast.Nonlocal)):
            out.update(node.names)
        elif isinstance(node, ast.keyword) and node.arg:
            out.add(node.arg)
        elif isinstance(node, ast.Attribute):
            out.add(node.attr)
    return out


def _param_args(fn: ast.AST) -> list[ast.arg]:
    """Lists all the parameters of a function.

    Args:
        fn: A function node.

    Returns:
        Positional-only, regular and keyword-only parameters, then ``*args`` and ``**kwargs``.
    """
    assert isinstance(fn, FUNCTION_TYPES)
    a = fn.args
    out = [*a.posonlyargs, *a.args, *a.kwonlyargs]
    if a.vararg is not None:
        out.append(a.vararg)
    if a.kwarg is not None:
        out.append(a.kwarg)
    return out


_MODULE_DYNAMIC_SCOPE = _DYNAMIC_SCOPE | {"globals"}
_SCOPE_TYPES = (*FUNCTION_TYPES, ast.Lambda, ast.ClassDef)


def _module_scope_nodes(tree: ast.AST) -> list[ast.AST]:
    """Lists the nodes of the module scope, in visit order.

    The content of functions, ``lambda`` and classes is skipped (class bodies are a scope of their
    own: their names are attributes); the skipped nodes themselves are listed.

    Args:
        tree: The module.

    Returns:
        The nodes of the module scope.
    """
    out: list[ast.AST] = []
    stack = [tree]
    while stack:
        node = stack.pop()
        out.append(node)
        if node is not tree and isinstance(node, _SCOPE_TYPES):
            continue
        stack.extend(reversed(list(ast.iter_child_nodes(node))))
    return out


def _class_body_ids(tree: ast.AST) -> set[int]:
    """Collects the nodes whose innermost scope is a class body (not its methods).

    Their names are class attributes, not variables (as for T1.4, which uses the scopes of LibCST).

    Args:
        tree: The module.

    Returns:
        The ``id`` of those nodes.
    """
    out: set[int] = set()
    stack: list[tuple[ast.AST, bool]] = [(tree, False)]
    while stack:
        node, in_class = stack.pop()
        if in_class:
            out.add(id(node))
        if isinstance(node, ast.ClassDef):
            child_flag = True
        elif isinstance(node, (*FUNCTION_TYPES, ast.Lambda)):
            child_flag = False
        else:
            child_flag = in_class
        for child in ast.iter_child_nodes(node):
            stack.append((child, child_flag))
    return out


def _dunder_all(tree: ast.Module) -> set[str]:
    """Collects the names listed in ``__all__``.

    Args:
        tree: The module.

    Returns:
        The strings of the lists or tuples assigned, augmented or annotated to ``__all__`` at the
        top level of the module.
    """
    out: set[str] = set()
    for node in tree.body:
        targets: list[ast.AST] = []
        value: Optional[ast.AST] = None
        if isinstance(node, ast.Assign):
            targets, value = list(node.targets), node.value
        elif isinstance(node, (ast.AugAssign, ast.AnnAssign)):
            targets, value = [node.target], node.value
        if value is None or not any(isinstance(t, ast.Name) and t.id == "__all__" for t in targets):
            continue
        if isinstance(value, (ast.List, ast.Tuple)):
            out.update(
                e.value
                for e in value.elts
                if isinstance(e, ast.Constant) and isinstance(e.value, str)
            )
    return out


def _uses_dynamic_scope(nodes: Iterable[ast.AST], names: frozenset[str]) -> bool:
    """Checks whether some nodes read one of the given names.

    Args:
        nodes: The nodes.
        names: Names of the functions that use the dynamic scope.

    Returns:
        ``True`` if a ``Name`` in ``Load`` context has one of the names.
    """
    return any(
        isinstance(n, ast.Name) and n.id in names and isinstance(n.ctx, ast.Load) for n in nodes
    )


def _first_bindings(
    nodes: Iterable[ast.AST], index: AstIndex, excluded_binding_ids: frozenset[int]
) -> tuple[dict[str, tuple[int, int, int]], set[str]]:
    """Finds the first variable binding of each name, and the names with other bindings.

    Args:
        nodes: Nodes of a unit or scope.
        index: Index of the module.
        excluded_binding_ids: ``id`` of the ``Name`` nodes that do not count as bindings.

    Returns:
        For each name, ``(visit position, line, column)`` of its first variable binding; and the
        set of names with a binding that is not a variable.
    """
    first: dict[str, tuple[int, int, int]] = {}
    other: set[str] = set()
    for node in nodes:
        other.update(_other_bindings(node))
        for name in _variable_bindings(node):
            if id(name) in excluded_binding_ids:
                continue
            pos = index.position[id(name)]
            prev = first.get(name.id)
            if prev is None or pos < prev[0]:
                first[name.id] = (pos, name.lineno, name.col_offset)
    return first, other


def _loop_targets(nodes: Iterable[ast.AST]) -> frozenset[str]:
    """Collects the names bound as targets of a ``for`` or of a comprehension.

    Args:
        nodes: The nodes to inspect.

    Returns:
        The set of target names.
    """
    out: set[str] = set()
    for node in nodes:
        if isinstance(node, (ast.For, ast.AsyncFor, ast.comprehension)):
            out.update(n.id for n in _target_names(node.target))
    return frozenset(out)


def _length_rule(n: str, single_letter: str, loop_targets: frozenset[str]) -> bool:
    """Applies the length part of rule (c), according to ``names.single_letter``.

    Args:
        n: The name.
        single_letter: Value of ``names.single_letter``.
        loop_targets: Loop targets of the unit.

    Returns:
        ``True`` if the name is long enough, or is admitted as a one-letter name.
    """
    if len(n) >= 2:
        return True
    if single_letter == "extend_all":
        return True
    return single_letter == "extend_except_loop" and n not in loop_targets


def _common_rules(
    n: str,
    excluded: set[str],
    other: set[str],
    single_letter: str = "exclude",
    loop_targets: frozenset[str] = frozenset(),
    styles: tuple[int, ...] = (),
) -> bool:
    """Applies rules (c), (d), (e), (g) and the exclusion of bindings that are not variables.

    Args:
        n: The name.
        excluded: Names excluded in the whole module (rules (d) and (e)).
        other: Names with a binding that is not a variable.
        single_letter: Value of ``names.single_letter``.
        loop_targets: Loop targets of the unit.
        styles: Styles that the channel must be able to write (MD20); empty for V2/V2b.

    Returns:
        ``True`` if the name passes all the rules.
    """
    return (
        _length_rule(n, single_letter, loop_targets)
        and (not styles or style_writable(n, styles))
        and not n.startswith("_")
        and n not in _EXCLUDED_NAMES
        and n not in excluded
        and n not in other
    )


def name_sites(
    index: AstIndex,
    include_params: bool = False,
    excluded_binding_ids: frozenset[int] = frozenset(),
    module_level: bool = False,
    single_letter: str = "exclude",
    styles: tuple[int, ...] = (),
) -> list[NameSite]:
    """Finds the sites of the names channel (§3.6.1).

    Module variables (``names.module_level``, version 1.2): names bound in the module scope
    (outside functions, ``lambda`` and class bodies), with rules (c)–(g) plus (h) the name does not
    appear in a ``global`` statement of the module (already in (d)), is not in ``__all__``, and is
    not the name of a function, class or ``import`` of the module; (i) the module does not use
    ``locals``, ``vars``, ``eval``, ``exec``, ``globals`` in its own scope. Parameters do not
    concern the module.

    Args:
        index: Index of the module.
        include_params: Whether the parameters count as bindings (rule (b)).
        excluded_binding_ids: ``id`` of the ``Name`` nodes that do not count as bindings (loop
            targets of the ``list_comp`` sites in form 0).
        module_level: Whether module variables are sites.
        single_letter: Value of ``names.single_letter`` (version 1.2.6): see rule (c) in the module
            docstring; for module variables the targets of ``for`` and comprehensions are those of
            the module scope.
        styles: Styles that the channel must be able to write (``styles_of_variant``; empty for
            V2/V2b, which read the normalized name); see MD20 in rule (c).

    Returns:
        The sites: functions in visit order (a function that uses the dynamic scope has none, rule
        (f)), then, with ``module_level=True``, the module variables; within a unit, by rank.

    Raises:
        ValueError: If ``single_letter`` is not allowed.
    """
    if single_letter not in SINGLE_LETTER_MODES:
        raise ValueError(f"names.single_letter must be one of {SINGLE_LETTER_MODES}")
    excluded = _module_exclusions(index.tree)
    in_class_body = _class_body_ids(index.tree)
    nodes_by_unit: dict[int, list[ast.AST]] = {}
    for node in index.order:
        unit = index.unit_of(node)
        if not unit.is_module and id(node) not in in_class_body:
            nodes_by_unit.setdefault(unit.index, []).append(node)
    out: list[NameSite] = []
    for unit in index.functions:
        nodes = nodes_by_unit.get(unit.index, [])
        if _uses_dynamic_scope(nodes, _DYNAMIC_SCOPE):
            continue
        assert unit.node is not None
        params = {a.arg for a in _param_args(unit.node)}
        first, other = _first_bindings(nodes, index, excluded_binding_ids)
        loops = _loop_targets(nodes)
        if include_params:
            for a in _param_args(unit.node):
                pos = index.position[id(a)]
                if a.arg not in first or pos < first[a.arg][0]:
                    first[a.arg] = (pos, a.lineno, a.col_offset)
        chosen = [
            (pos, n, line, col)
            for n, (pos, line, col) in first.items()
            if _common_rules(n, excluded, other, single_letter, loops, styles)
            and (include_params or n not in params)
        ]
        for rank, (pos, n, line, col) in enumerate(sorted(chosen)):
            out.append(NameSite(unit, n, rank, line, col, pos))
    if module_level:
        out.extend(_module_name_sites(index, excluded, excluded_binding_ids, single_letter, styles))
    return out


def _module_name_sites(
    index: AstIndex,
    excluded: set[str],
    excluded_binding_ids: frozenset[int],
    single_letter: str = "exclude",
    styles: tuple[int, ...] = (),
) -> list[NameSite]:
    """Finds the module variables that are sites (see ``name_sites``).

    Args:
        index: Index of the module.
        excluded: Names excluded in the whole module (rules (d) and (e)).
        excluded_binding_ids: ``id`` of the ``Name`` nodes that do not count as bindings.
        single_letter: Value of ``names.single_letter``.
        styles: Styles that the channel must be able to write.

    Returns:
        The sites of the ``MODULE`` unit by rank; none if the module scope uses the dynamic scope
        (rule (i)). Rule (h) blocks the names of functions, classes and imports of the whole module
        and the names of ``__all__``.
    """
    tree = index.tree
    assert isinstance(tree, ast.Module)
    scope = _module_scope_nodes(tree)
    if _uses_dynamic_scope(scope, _MODULE_DYNAMIC_SCOPE):
        return []
    first, _ = _first_bindings(scope, index, excluded_binding_ids)
    defined = {name for node in index.order for name in _other_bindings(node)}
    blocked = defined | _dunder_all(tree)
    loops = _loop_targets(scope)
    chosen = [
        (pos, n, line, col)
        for n, (pos, line, col) in first.items()
        if _common_rules(n, excluded, set(), single_letter, loops, styles) and n not in blocked
    ]
    unit = index.unit_of(tree)
    return [
        NameSite(unit, n, rank, line, col, pos)
        for rank, (pos, n, line, col) in enumerate(sorted(chosen))
    ]


_SEGMENT = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z0-9]+|[A-Z]+[0-9]*|[0-9]+")

STYLES = ("snake", "camel", "pascal", "caps")


def segments(name: str) -> list[str]:
    """Splits a name into segments.

    The name is split on ``_``, on lower-to-upper case changes and on runs of capitals followed by
    a lowercase letter. Digits stay with the lowercase letters before them (``item2Count`` gives
    ``item2``, ``Count``); the specification says nothing about digits.

    Args:
        name: The name.

    Returns:
        The segments, in order.
    """
    out: list[str] = []
    for part in name.split("_"):
        out.extend(_SEGMENT.findall(part))
    return out


def normalize_name(name: str) -> str:
    """Normalizes a name: ``norm(n)`` of §3.6.2.

    Args:
        name: The name.

    Returns:
        The segments in lowercase joined with ``_``.
    """
    return "_".join(s.lower() for s in segments(name))


def _cap(seg: str) -> str:
    """Capitalizes a segment: first character uppercase, the rest lowercase.

    Args:
        seg: The segment.

    Returns:
        The capitalized segment.
    """
    return seg[:1].upper() + seg[1:].lower()


def render_style(segs: Sequence[str], style: int) -> str:
    """Writes a name in a style from its segments.

    Args:
        segs: Segments of the name.
        style: 0 snake, 1 camel, 2 Pascal, 3 ALL_CAPS.

    Returns:
        The name in that style.

    Raises:
        ValueError: If ``style`` is not in ``0..3``.
    """
    low = [s.lower() for s in segs]
    if style == 0:
        return "_".join(low)
    if style == 1:
        return low[0] + "".join(_cap(s) for s in low[1:])
    if style == 2:
        return "".join(_cap(s) for s in low)
    if style == 3:
        return "_".join(s.upper() for s in low)
    raise ValueError(f"style must be 0..3: {style}")


def read_style(name: str) -> Optional[int]:
    """Reads the 2-bit style of a name (V1, §4.3).

    Args:
        name: The name.

    Returns:
        The style, only for names with at least 2 segments; ``None`` otherwise, or if the name is
        not exactly a rendering of its segments.
    """
    segs = segments(name)
    if len(segs) < 2:
        return None
    for style in range(4):
        if render_style(segs, style) == name:
            return style
    return None


def read_style_v1b(name: str) -> Optional[int]:
    """Reads the style bit of a name (V1b).

    Args:
        name: The name.

    Returns:
        0 for snake, 1 for camel, ``None`` for the other styles or for an unreadable name.
    """
    style = read_style(name)
    return style if style in (0, 1) else None


_PROBE_SUFFIX = "val"


def styles_of_variant(variant: str) -> tuple[int, ...]:
    """Returns the styles that the names channel must be able to write.

    Args:
        variant: Variant of the names channel.

    Returns:
        All 4 styles for V1, snake and camel for V1b, none for the other variants.
    """
    return {"V1": (0, 1, 2, 3), "V1b": (0, 1)}.get(variant, ())


def style_forms_ok(segs: Sequence[str], styles: Sequence[int]) -> bool:
    """Checks the renderings of some segments in some styles.

    Args:
        segs: Segments of a name.
        styles: Styles to check.

    Returns:
        ``True`` if the renderings are distinct and each one reads back in its style with the same
        segments (same normalized name).
    """
    norm = "_".join(s.lower() for s in segs)
    forms = [render_style(segs, k) for k in styles]
    if len(set(forms)) != len(forms):
        return False
    return all(read_style(f) == k and normalize_name(f) == norm for k, f in zip(styles, forms))


def style_writable(name: str, styles: Sequence[int] = (0, 1, 2, 3)) -> bool:
    """Checks that the styles channel can give a name every value and read it back (MD20).

    A one-segment name is judged as extended with a suffix (§4.2 point 4); the probe suffix is
    ``"val"``, and since the real suffixes (``type_suffix``, ``RETRY_SUFFIXES``) are all lowercase
    words the outcome does not depend on which one is used. The check depends only on the name, so
    it gives the same result on the original code and on the marked code (the renderings have the
    same segments).

    Args:
        name: The name.
        styles: Styles that must be writable.

    Returns:
        ``True`` if the name is writable in all the styles; ``False`` for a name with no segments.
    """
    segs = segments(name)
    if not segs:
        return False
    if len(segs) < 2:
        segs = [*segs, _PROBE_SUFFIX]
    return style_forms_ok(segs, styles)


def name_bit(key: int, name: str) -> int:
    """Reads the bit of a name with V2 (and V2b): ``prf_bit(K, "name", norm(n))``.

    Args:
        key: Secret key of the watermark.
        name: The name.

    Returns:
        ``0`` or ``1``.
    """
    return prf_bit(key, "name", normalize_name(name))


def name_bits(key: int, name: str, n: int = 1) -> int:
    """Reads the value of a name with V2 and ``names.bits_per_name = n`` (MD27).

    The value has ``n`` bits taken from the last byte of ``prf(K, "name", norm(n))``. With
    ``n = 1`` it is ``name_bit``; with ``n = 2`` the high bit (first position of the name) is
    ``name_bit`` and the low bit (second position) is the next bit of the same byte: the two least
    significant bits, so that the first position reads the same bit as V2 at 1 bit (choice
    confirmed by Ivan on 18 November).

    Args:
        key: Secret key of the watermark.
        name: The name.
        n: Number of bits.

    Returns:
        The value, in ``[0, 2**n)``.

    Raises:
        ValueError: If ``n`` is not in ``BITS_PER_NAME``.
    """
    if n not in BITS_PER_NAME:
        raise ValueError(f"names.bits_per_name must be one of {BITS_PER_NAME}: {n}")
    byte = prf(key, "name", normalize_name(name))[-1]
    if n == 1:
        return byte & 1
    return ((byte & 1) << 1) | ((byte >> 1) & 1)


def name_slot(key: int, name: str, b: int) -> int:
    """Returns the address of a name with V2b: ``prf_int(K, "name-slot", norm(n)) mod B``.

    Args:
        key: Secret key of the watermark.
        name: The name.
        b: Codeword length ``B``.

    Returns:
        A position in ``[0, B)``.
    """
    return prf_int(key, "name-slot", normalize_name(name)) % b


def type_suffix(value: Optional[ast.AST]) -> str:
    """Returns the suffix to extend a one-word name (V1, §4.2 point 4).

    Args:
        value: Value of the first binding, or ``None``.

    Returns:
        From a literal or a constructor: ``int`` gives ``count``, ``float`` gives ``val``,
        ``str`` gives ``str``, ``list`` gives ``list``, ``dict`` gives ``map``, ``bool`` gives
        ``flag``; anything else gives ``val``.
    """
    if isinstance(value, ast.Constant):
        v = value.value
        if isinstance(v, bool):
            return "flag"
        if isinstance(v, int):
            return "count"
        if isinstance(v, float):
            return "val"
        if isinstance(v, str):
            return "str"
        return "val"
    if isinstance(value, (ast.List, ast.ListComp)):
        return "list"
    if isinstance(value, (ast.Dict, ast.DictComp)):
        return "map"
    if isinstance(value, ast.Call) and isinstance(value.func, ast.Name):
        return {"int": "count", "float": "val", "str": "str", "list": "list", "dict": "map",
                "bool": "flag"}.get(value.func.id, "val")  # fmt: skip
    return "val"


def first_binding_value(index: AstIndex, site: NameSite) -> Optional[ast.AST]:
    """Returns the value assigned by the first binding of a variable.

    Args:
        index: Index of the module.
        site: The variable.

    Returns:
        The value of the ``Assign``, ``AnnAssign`` or ``NamedExpr`` whose target is the first
        binding; ``None`` otherwise or if the position is unknown.
    """
    if site.position < 0:
        return None
    node = index.order[site.position]
    parent = index.parent_of(node)
    if isinstance(parent, (ast.Assign, ast.AnnAssign, ast.NamedExpr)):
        return parent.value
    return None


_SNAKE = re.compile(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*")
_RESERVED = frozenset(keyword.kwlist) | frozenset({"match", "case", "type", "_"})
_BUILTINS = frozenset(builtins.__dict__)


def identifiers_in(tree: ast.AST) -> set[str]:
    """Collects all the identifiers of a tree.

    Args:
        tree: The tree.

    Returns:
        Names, parameters, attributes, ``def``/``class`` names, imported names (with every part of
        a dotted name), keyword arguments, ``global``/``nonlocal`` names.
    """
    out: set[str] = set()
    for node in iter_preorder(tree):
        if isinstance(node, ast.Name):
            out.add(node.id)
        elif isinstance(node, ast.arg):
            out.add(node.arg)
        elif isinstance(node, ast.Attribute):
            out.add(node.attr)
        elif isinstance(node, (*FUNCTION_TYPES, ast.ClassDef)):
            out.add(node.name)
        elif isinstance(node, ast.alias):
            out.add(node.asname or node.name.split(".")[0])
            out.update(node.name.split("."))
        elif isinstance(node, ast.keyword) and node.arg:
            out.add(node.arg)
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            out.update(node.names)
    return out


def valid_new_name(candidate: str, original: str, used: set[str], snake: bool = True) -> bool:
    """Checks the validity of a new name (§3.6.4).

    Args:
        candidate: The new name.
        original: The current name of the variable.
        used: Names in conflict in the scope of the variable (§3.6.4, version 1.2.1; computed by
            ``embed._ScopeNames``).
        snake: Whether the name must be ``snake_case`` (only V2/V2b).

    Returns:
        ``True`` if the candidate is an identifier, in ``snake_case`` when required, at least 2
        characters long, not a reserved word (soft keywords ``match``, ``case``, ``type`` and
        ``_`` are fixed by hand, because ``keyword.softkwlist`` does not exist in Python 3.9 and
        validity must not depend on the interpreter), not a builtin, not in ``used``, different
        from the original, does not start or end with ``_``, and is not ``self``/``cls`` (which
        stay sites of the names).
    """
    return (
        candidate.isidentifier()
        and (not snake or _SNAKE.fullmatch(candidate) is not None)
        and len(candidate) >= 2
        and candidate not in _RESERVED
        and candidate not in _BUILTINS
        and candidate not in used
        and candidate != original
        and not candidate.endswith("_")
        and not candidate.startswith("_")
        and candidate not in _EXCLUDED_NAMES
    )


def _scope_identifiers(tree: ast.Module, function_name: str) -> set[str]:
    """Collects the identifiers of the functions with a given name.

    Args:
        tree: The module.
        function_name: Name of the functions (top-level functions and methods alike).

    Returns:
        The identifiers of all the functions with that name; those of the whole module if
        ``function_name`` is empty or no function has it.
    """
    if not function_name:
        return identifiers_in(tree)
    out: set[str] = set()
    found = False
    for node in iter_preorder(tree):
        if isinstance(node, FUNCTION_TYPES) and node.name == function_name:
            found = True
            out |= identifiers_in(node)
    return out if found else identifiers_in(tree)


@lru_cache(maxsize=256)
def _scope_identifiers_of(code: str, function_name: str) -> frozenset[str]:
    """Returns ``_scope_identifiers`` of a source code, with a cache.

    The embedding asks for candidates for many variables of the same code; the cache saves time
    only, the result is the same.

    Args:
        code: Python source code.
        function_name: Name of the functions.

    Returns:
        The identifiers.
    """
    return frozenset(_scope_identifiers(ast.parse(code), function_name))


class Proposer(Protocol):
    """Deterministic proposer of alternative names (§3.6.4)."""

    def propose(self, code: str, function_name: str, var_name: str, k: int = 8) -> list[str]:
        """Proposes new names for a variable.

        Args:
            code: Python source code.
            function_name: Name of the function of the variable; ``""`` for a module variable.
            var_name: Current name of the variable.
            k: Number of candidates requested.

        Returns:
            At most ``k`` candidates, in order of preference.
        """
        ...


SUFFIXES = ("value", "val", "item", "list", "count", "idx", "tmp", "res")
PREFIXES = ("cur_", "new_", "the_")
EXTRA_SUFFIXES = (
    "data", "num", "obj", "out", "buf", "acc", "elem", "key", "ref", "part", "size", "info",
    "entry", "seq", "base", "step", "last", "orig", "var", "cur", "next", "prev", "total", "new",
)  # fmt: skip
TYPE_SUFFIXES = ("count", "val", "str", "list", "map", "flag")
RETRY_SUFFIXES = tuple(dict.fromkeys((*TYPE_SUFFIXES, *SUFFIXES, *EXTRA_SUFFIXES)))
BASE_CANDIDATES = 8
MAX_CANDIDATES = 32


@lru_cache(maxsize=1)
def synonyms() -> dict[str, tuple[str, ...]]:
    """Loads the fixed dictionary ``multimark/data/name_synonyms.json``.

    Returns:
        For each normalized name, its synonyms; keys that start with ``_`` are skipped.
    """
    path = Path(__file__).with_name("data") / "name_synonyms.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return {k: tuple(v) for k, v in data.items() if not k.startswith("_")}


class StaticProposer:
    """Non-neural fallback proposer (§3.6.4).

    The candidates, in this order: (1) synonyms of ``norm(n)`` from the fixed dictionary; (2)
    ``norm(n) + "_" + suffix``; (3) prefix + ``norm(n)``; (4) only with ``k > BASE_CANDIDATES``,
    ``norm(n) + "_" + suffix`` with ``EXTRA_SUFFIXES``.
    """

    def propose(self, code: str, function_name: str, var_name: str, k: int = 8) -> list[str]:
        """Proposes new names for a variable.

        Validity (§3.6.4) is checked against the names of the functions ``function_name`` of
        the code (for ``function_name == ""``, a module variable: all the names of the module);
        the embedding repeats the full scope check.

        Args:
            code: Python source code.
            function_name: Name of the function of the variable; ``""`` for a module variable.
            var_name: Current name of the variable.
            k: Number of candidates requested.

        Returns:
            The first ``k`` valid candidates, without duplicates.
        """
        base = normalize_name(var_name)
        raw = [*synonyms().get(base, ()), *(f"{base}_{s}" for s in SUFFIXES),
               *(f"{p}{base}" for p in PREFIXES)]  # fmt: skip
        if k > BASE_CANDIDATES:
            raw += [f"{base}_{s}" for s in EXTRA_SUFFIXES]
        used = set(_scope_identifiers_of(code, function_name))
        out: list[str] = []
        for cand in raw:
            if cand not in out and valid_new_name(cand, var_name, used):
                out.append(cand)
            if len(out) == k:
                break
        return out


SUFFIX_BY_TYPE_MODES = ("off", "on")
NEUTRAL_SUFFIXES = frozenset(
    ("value", "val", "res", "tmp", "var", "ref", "cur", "new", "prev", "next", "last", "orig",
     "out")
)  # fmt: skip
TYPED_SUFFIXES: dict[str, frozenset[str]] = {
    "int": frozenset(("count", "num", "size", "total", "step", "acc")),
    "index": frozenset(("idx", "count", "num", "step")),
    "float": frozenset(("num", "total", "acc", "step")),
    "str": frozenset(("key", "part", "info")),
    "list": frozenset(("list", "seq", "buf", "data", "acc", "part")),
    "dict": frozenset(("data", "info")),
    "set": frozenset(("data",)),
    "element": frozenset(("item", "elem", "entry", "key")),
    "bool": frozenset(),
}
TYPE_WORDS = frozenset(
    ("count", "list", "str", "map", "flag", "idx", "num", "size", "total", "dict", "set", "len",
     "cnt", "arr", "lst")
)  # fmt: skip
_INT_CALLS = frozenset(("len", "int", "sum", "abs", "ord"))
_NAMED_CALL_TYPES = {"float": "float", "str": "str", "input": "str", "list": "list",
                     "sorted": "list", "dict": "dict", "set": "set", "bool": "bool"}  # fmt: skip
_STR_METHODS = frozenset(("strip", "rstrip", "lstrip", "lower", "upper", "join", "replace",
                          "format"))  # fmt: skip
EXCLUDED_PREFIX = "the_"


def value_type(value: Optional[ast.AST]) -> Optional[str]:
    """Deduces the type of a value from the code alone (MD30).

    Args:
        value: The value, or ``None``.

    Returns:
        ``"int"``, ``"float"``, ``"str"``, ``"bool"``, ``"list"``, ``"dict"`` or ``"set"`` from
        literals, comprehensions, ``not`` and comparisons, and known calls and methods; ``None``
        if it cannot be deduced.
    """
    if isinstance(value, ast.Constant):
        v = value.value
        if isinstance(v, bool):
            return "bool"
        if isinstance(v, int):
            return "int"
        if isinstance(v, float):
            return "float"
        if isinstance(v, str):
            return "str"
        return None
    if isinstance(value, (ast.List, ast.ListComp)):
        return "list"
    if isinstance(value, (ast.Dict, ast.DictComp)):
        return "dict"
    if isinstance(value, (ast.Set, ast.SetComp)):
        return "set"
    if isinstance(value, (ast.Compare, ast.BoolOp)) or (
        isinstance(value, ast.UnaryOp) and isinstance(value.op, ast.Not)
    ):
        return "bool"
    if isinstance(value, ast.Call):
        func = value.func
        if isinstance(func, ast.Name):
            if func.id in _INT_CALLS:
                return "int"
            return _NAMED_CALL_TYPES.get(func.id)
        if isinstance(func, ast.Attribute):
            if func.attr == "split":
                return "list"
            if func.attr in _STR_METHODS:
                return "str"
    return None


def deduce_type(index: AstIndex, site: NameSite) -> Optional[str]:
    """Deduces the type of a variable that is a site (MD30).

    Args:
        index: Index of the module.
        site: The variable.

    Returns:
        ``"index"`` for the target of ``for … in range(…)``, ``"element"`` for the target of
        another ``for``, otherwise the type of the value of the first binding (``value_type``);
        ``None`` (unknown) if it cannot be deduced.
    """
    if site.position >= 0:
        node = index.order[site.position]
        parent = index.parent_of(node)
        if isinstance(parent, (ast.For, ast.AsyncFor)) and parent.target is node:
            it = parent.iter
            if isinstance(it, ast.Call) and isinstance(it.func, ast.Name) and it.func.id == "range":
                return "index"
            return "element"
    return value_type(first_binding_value(index, site))


def allowed_suffixes(var_name: str, typ: Optional[str]) -> frozenset[str]:
    """Returns the suffixes allowed for a variable and its type (MD30).

    Args:
        var_name: Name of the variable.
        typ: Deduced type, or ``None``.

    Returns:
        The neutral suffixes, plus those of the type when the type is known and the normalized
        name does not already contain a type word.
    """
    words = set(normalize_name(var_name).split("_"))
    if typ is None or words & TYPE_WORDS:
        return NEUTRAL_SUFFIXES
    return NEUTRAL_SUFFIXES | TYPED_SUFFIXES.get(typ, frozenset())


def filter_by_type(candidates: Sequence[str], var_name: str, typ: Optional[str]) -> list[str]:
    """Keeps the candidates allowed by ``names.suffix_by_type = on`` (MD30), in the same order.

    Args:
        candidates: Candidate names.
        var_name: Name of the variable.
        typ: Deduced type, or ``None``.

    Returns:
        A candidate ``norm(n) + "_" + suffix`` stays only if the suffix is in
        ``allowed_suffixes``; a candidate with the prefix ``the_`` never stays; the others
        (synonyms, ``cur_``, ``new_``) stay.
    """
    base = normalize_name(var_name)
    ok = allowed_suffixes(var_name, typ)
    out = []
    for cand in candidates:
        if cand.startswith(EXCLUDED_PREFIX):
            continue
        if cand.startswith(base + "_"):
            suffix = cand[len(base) + 1 :]
            if suffix in _ALL_SUFFIXES and suffix not in ok:
                continue
        out.append(cand)
    return out


def without_excluded_prefix(candidates: Sequence[str]) -> list[str]:
    """Returns the full fallback list with ``names.suffix_by_type = on`` (MD30, rule (a)).

    Args:
        candidates: Candidate names.

    Returns:
        The usual candidates without those with the prefix ``the_`` (rule (b)).
    """
    return [c for c in candidates if not c.startswith(EXCLUDED_PREFIX)]


_ALL_SUFFIXES = frozenset((*SUFFIXES, *EXTRA_SUFFIXES))
