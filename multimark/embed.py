"""Embedding of the watermark (§3.9 of ``PIPELINE_metodo.md``, the specification of the method).

Steps:

1. reading (``ast``) of the code: structural sites, variables that are sites, layout of the
   bits (``layout.build_layout``); ``N`` = potential votes;
2. **names**: for each variable, the name that carries the requested bits (V2: the bit of
   ``prf_bit(K, "name", norm(n))``, or the 2 bits of ``names.name_bits`` with
   ``names.bits_per_name = 2``, deviation MD27 from the MCSS paper, listed in
   ``docs/mcss_deviations.md``; V1/V1b: the style; V2b: a candidate with ``cw[phi] == bit``);
   the renaming is written with LibCST (``ScopeProvider``). With ``names.suffix_by_type = on``
   (MD30) the candidates are filtered with the deduced type (``names.filter_by_type``); if none
   has the right bits, the full list without ``the_`` is used, counted in
   ``n_names_type_fallback``. With ``names.proposer = neural`` (MD31) the candidates are the 16
   names of the model; if none has the right bits, the static candidates are used for that
   name, counted in ``n_names_neural_fallback``;
3. **structural sites**, on the already renamed code (with ``canonical="paper"`` the canonical
   form depends on the names): form ``cw[phi(s)] XOR mask(s)``, written with LibCST;
4. full re-reading (§3.3.3): a structural site whose value differs from the requested one is
   undone (it stays in its original form) and counted in ``skipped_sites``; a variable that
   does not read back the chosen name keeps its original name. The embedding starts again from
   the original code with these exclusions, up to ``MAX_ATTEMPTS`` times; if the re-reading
   still does not match, ``FAILED`` with reason ``rewrite_mismatch``.

Statuses (§3.9): ``OK`` if ``N ≥ B``; ``PARTIAL`` if ``0 < N < B``; ``FAILED`` if ``N = 0``
(``no_sites``), on a syntax error (``syntax_error``), on ``rewrite_mismatch`` or on an
exception.

Attributes:
    EMBED_STATUSES: Possible statuses of an embedding.
    MAX_ATTEMPTS: Largest number of attempts of writing and re-reading.
"""

from __future__ import annotations

import ast
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Optional, Union

from multimark import __version__
from multimark._astindex import AstIndex
from multimark.channels import CHANNELS
from multimark.codec import encode
from multimark.config import Config
from multimark.layout import Layout, Slot, build_layout, name_value
from multimark.names import (
    BASE_CANDIDATES,
    MAX_CANDIDATES,
    RETRY_SUFFIXES,
    NameSite,
    Proposer,
    StaticProposer,
    deduce_type,
    filter_by_type,
    first_binding_value,
    identifiers_in,
    name_bit,
    name_bits,
    name_slot,
    read_style,
    read_style_v1b,
    render_style,
    segments,
    style_forms_ok,
    styles_of_variant,
    type_suffix,
    valid_new_name,
    without_excluded_prefix,
)
from multimark.names_neural import NeuralProposer, shared_proposer
from multimark.rewrite import RewriteError, WriteRequest, rename_variables, write_structural

EMBED_STATUSES = ("OK", "PARTIAL", "FAILED")
MAX_ATTEMPTS = 4


@dataclass
class EmbedResult:
    """Outcome of an embedding.

    Attributes:
        code: Marked code; the original code when the status is ``FAILED``.
        status: ``OK``, ``PARTIAL`` or ``FAILED``.
        reason: Reason of a failure (``no_sites``, ``syntax_error``, ``rewrite_mismatch``), or
            ``None``.
        extra: Fields of ``extra`` for the benchmark: site counts, codeword length, library
            version, and the counters of skipped sites and names.
    """

    code: str
    status: str
    reason: Optional[str] = None
    extra: dict[str, Any] = field(default_factory=dict)


def message_to_bits(message: Union[str, Sequence[int]], n: int) -> list[int]:
    """Converts a message into a list of bits.

    Args:
        message: Bits, or the string of ``0`` and ``1`` used by the benchmark.
        n: Expected number of bits.

    Returns:
        The bits as integers.

    Raises:
        ValueError: If the message does not have ``n`` bits, or a value is not 0 or 1.
    """
    bits = [int(c) for c in message] if isinstance(message, str) else [int(b) for b in message]
    if len(bits) != n or any(b not in (0, 1) for b in bits):
        raise ValueError(f"message must be {n} bits of 0/1")
    return bits


def default_proposer(cfg: Config) -> Proposer:
    """Returns the proposer of ``names.proposer``.

    Args:
        cfg: Configuration.

    Returns:
        A ``StaticProposer`` for ``static``; for ``neural`` (MD31) the shared ``NeuralProposer`` of
        the default model, loaded once per process. The benchmark can pass its own
        ``NeuralProposer`` to ``embed``.
    """
    if cfg.names_proposer == "static":
        return StaticProposer()
    return shared_proposer()


@dataclass
class _NameChoice:
    """Name chosen for a variable.

    Attributes:
        new: New name, or ``None`` when the original name already carries the requested bits or
            no name fits.
        reason: ``"ok"``, ``"no_candidate"`` or ``"unwritable"``.
        type_fallback: MD30 rule (a): no candidate filtered by type fitted, so the name was chosen
            from the full list.
        neural_fallback: MD31: no neural candidate had the right bits, so the name was chosen among
            the static candidates.
    """
    new: Optional[str]
    reason: str = "ok"
    type_fallback: bool = False
    neural_fallback: bool = False


_STATIC = StaticProposer()


def _choose_static(
    site: NameSite,
    good: Callable[[str], bool],
    cfg: Config,
    code: str,
    typ: Optional[str],
    used: set[str],
    proposer: Proposer,
) -> _NameChoice:
    """Chooses a name among the candidates of a proposer, in steps (§3.6.4).

    First the first 8 candidates; if none has the right bits, up to 32. One-letter names
    (``names.single_letter``) follow the same rule. With ``names.suffix_by_type = on`` (MD30) the
    candidates are filtered by type, without the prefix ``the_``; if none fits, the full list
    without ``the_`` is tried (rule (a)), which does not change reading, since the bit comes from
    the name.

    Args:
        site: The variable.
        good: Whether a candidate carries the requested bits.
        cfg: Configuration.
        code: The source code.
        typ: Deduced type of the variable, or ``None``.
        used: Names in conflict in the scope of the variable.
        proposer: The proposer.

    Returns:
        The choice; ``no_candidate`` if no candidate fits.
    """
    name, func = site.name, site.unit.name
    by_type = cfg.names_suffix_by_type == "on"
    for k in (BASE_CANDIDATES, MAX_CANDIDATES):
        cands = proposer.propose(code, func, name, k=k)
        if by_type:
            cands = filter_by_type(cands, name, typ)
        for cand in cands:
            if valid_new_name(cand, name, used) and good(cand):
                return _NameChoice(cand)
    if by_type:
        for cand in without_excluded_prefix(proposer.propose(code, func, name, k=MAX_CANDIDATES)):
            if valid_new_name(cand, name, used) and good(cand):
                return _NameChoice(cand, type_fallback=True)
    return _NameChoice(None, "no_candidate")


def _choose_name(
    slot: Slot,
    cw: list[int],
    key: int,
    cfg: Config,
    code: str,
    index: AstIndex,
    used: set[str],
    proposer: Proposer,
) -> _NameChoice:
    """Chooses the name of a variable for the codeword.

    With V2 and V2b the name must carry the bits of its positions (1 or 2 with
    ``names.bits_per_name``, MD27: all the bits of the name must match the codeword). With the
    neural proposer (MD31) there is a single neural list of ``n_candidates`` names in the order of
    the model; if none has the right bits, the static candidates are used for this name. With V1
    (2 style bits) and V1b (snake/camel) the name is rendered in the requested style; if that
    rendering cannot be used in its context (conflict with a name, reserved word, builtin), the
    following suffixes are tried before giving up (MD20).

    Args:
        slot: Slot of the variable.
        cw: The codeword.
        key: Secret key of the watermark.
        cfg: Configuration.
        code: The source code.
        index: Index of the module.
        used: Names in conflict in the scope of the variable.
        proposer: The proposer.

    Returns:
        The choice; with V1/V1b, ``unwritable`` if no rendering fits.
    """
    assert slot.name is not None
    site = slot.name
    name = site.name
    variant = cfg.names_variant
    if variant in ("V2", "V2b"):

        def good(n: str) -> bool:
            """Checks whether a candidate name carries the requested bits."""
            if variant == "V2":
                want = 0
                for i in slot.indices:
                    want = 2 * want + cw[i]
                return name_bits(key, n, len(slot.indices)) == want
            return cw[name_slot(key, n, cfg.codeword_length)] == name_bit(key, n)

        if good(name):
            return _NameChoice(None)
        func = site.unit.name
        by_type = cfg.names_suffix_by_type == "on"
        typ = deduce_type(index, site) if by_type else None
        if isinstance(proposer, NeuralProposer):
            cands = proposer.propose(code, func, name, k=proposer.n_candidates)
            if by_type:
                cands = filter_by_type(cands, name, typ)
            for cand in cands:
                if valid_new_name(cand, name, used) and good(cand):
                    return _NameChoice(cand)
            fallback = _choose_static(site, good, cfg, code, typ, used, _STATIC)
            return replace(fallback, neural_fallback=True)
        return _choose_static(site, good, cfg, code, typ, used, proposer)
    if variant == "V1":
        want = 2 * cw[slot.indices[0]] + cw[slot.indices[1]]
        reader = read_style
    else:
        want = cw[slot.indices[0]]
        reader = read_style_v1b
    if reader(name) == want:
        return _NameChoice(None)
    styles = styles_of_variant(variant)
    segs = segments(name)
    first = segs if len(segs) >= 2 else [*segs, type_suffix(first_binding_value(index, site))]
    last = segs[-1].lower() if segs else ""
    tries = [first] + [
        [*segs, sfx] for sfx in RETRY_SUFFIXES if sfx != last and [*segs, sfx] != first
    ]
    for parts in tries:
        new = render_style(parts, want)
        if new == name:
            return _NameChoice(None)
        if (
            valid_new_name(new, name, used, snake=False)
            and reader(new) == want
            and style_forms_ok(parts, styles)
        ):
            return _NameChoice(new)
    return _NameChoice(None, "unwritable")


def _structural_keys(layout: Layout) -> list[tuple]:
    """Returns the keys (``uid``) of the structural slots of a layout, in order.

    Args:
        layout: The layout.

    Returns:
        The keys.
    """
    return [s.uid for s in layout.structural]


def _name_keys(layout: Layout) -> list[tuple]:
    """Returns the keys (``uid``) of the name slots of a layout, in order.

    Args:
        layout: The layout.

    Returns:
        The keys.
    """
    return [s.uid for s in layout.names]


def embed(
    code: str,
    message: Union[str, Sequence[int]],
    key: int,
    cfg: Config,
    proposer: Optional[Proposer] = None,
) -> EmbedResult:
    """Marks a code with a message and a key.

    Args:
        code: Python source code.
        message: Bits of the message (``cfg.message_bits``, 24 in the benchmark), or the string of
            ``0`` and ``1``.
        key: Secret key of the watermark.
        cfg: Configuration.
        proposer: Proposer of the names; ``default_proposer(cfg)`` if ``None``.

    Returns:
        The outcome; ``FAILED`` with ``syntax_error`` if the code does not parse or contains null
        bytes.

    Raises:
        ValueError: If the message is not valid, or for another value error of the embedding.
    """
    try:
        bits = message_to_bits(message, cfg.message_bits)
        return _embed(code, bits, key, cfg, proposer or default_proposer(cfg))
    except (SyntaxError, ValueError) as exc:
        if isinstance(exc, SyntaxError) or "null bytes" in str(exc):
            return EmbedResult(code, "FAILED", "syntax_error", {"library_version": __version__})
        raise


def _embed(code: str, bits: list[int], key: int, cfg: Config, proposer: Proposer) -> EmbedResult:
    """Embeds a codeword into a parsed code, with up to ``MAX_ATTEMPTS`` attempts.

    In each attempt the names are chosen and renamed, then the structural sites are written on the
    renamed code, and the result is read again. Renaming must not change the structural sites.
    Sites and names that do not read back become exclusions (excluded sites are written in their
    original form, excluded names keep their name) and the next attempt starts from the original
    code. The attempt succeeds when no new site or name fails; it fails with ``rewrite_mismatch``
    if the trees do not match, if the sites change after writing without new exclusions, or if
    the last attempt still does not read back.

    Args:
        code: Python source code.
        bits: Bits of the message.
        key: Secret key of the watermark.
        cfg: Configuration.
        proposer: Proposer of the names.

    Returns:
        The outcome, with the counters in ``extra``. ``n_names_type_fallback`` is present only
        with ``names.suffix_by_type = on`` and ``n_names_neural_fallback`` only with the neural
        proposer, so that the log of the other configurations does not change.

    Raises:
        SyntaxError: If the code does not parse.
    """
    tree = ast.parse(code, type_comments=False)
    index0 = AstIndex(tree)
    layout0 = build_layout(index0, cfg, key)
    cw = encode(bits, cfg.t, cfg.code_matrix, parity_bits=cfg.parity_bits)
    b = cfg.codeword_length
    n_bits = layout0.n_bits
    by_channel = {c: 0 for c in CHANNELS}
    by_channel["names"] = 0
    for slot in layout0.slots:
        by_channel[slot.channel] += 1
    extra: dict[str, Any] = {
        "n_sites": n_bits,
        "n_structural_sites": len(layout0.structural),
        "n_name_sites": len(layout0.names),
        "n_sites_by_channel": by_channel,
        "codeword_length": b,
        "library_version": __version__,
    }
    if n_bits == 0:
        extra.update(skipped_sites=0, n_renamed=0, n_names_no_candidate=0, n_names_unwritable=0)
        if cfg.names_suffix_by_type == "on":
            extra["n_names_type_fallback"] = 0
        if isinstance(proposer, NeuralProposer):
            extra["n_names_neural_fallback"] = 0
        return EmbedResult(code, "FAILED", "no_sites", extra)

    excluded_sites: set[tuple] = set()
    excluded_names: set[tuple] = set()
    for _attempt in range(MAX_ATTEMPTS):
        scope_names = _ScopeNames(index0)
        renames = []
        no_candidate = unwritable_names = type_fallback = neural_fallback = 0
        chosen: dict[tuple, str] = {}
        for slot in layout0.names:
            assert slot.name is not None
            original = slot.name.name
            chosen[slot.uid] = original
            if slot.uid in excluded_names:
                continue
            pool = scope_names.for_slot(slot)
            choice = _choose_name(slot, cw, key, cfg, code, index0, pool, proposer)
            if choice.reason == "no_candidate":
                no_candidate += 1
            if choice.neural_fallback:
                neural_fallback += 1
            if choice.type_fallback:
                type_fallback += 1
            elif choice.reason == "unwritable":
                unwritable_names += 1
            if choice.new is not None:
                scope_names.add(slot, choice.new)
                renames.append((slot.name, choice.new))
                chosen[slot.uid] = choice.new
        try:
            code1, failed_renames = rename_variables(code, index0, renames)
            for k in failed_renames:
                chosen[k] = next(s.name.name for s in layout0.names if s.uid == k and s.name)
            unwritable_names += len(failed_renames)
            index1 = AstIndex.from_code(code1)
            layout1 = build_layout(index1, cfg, key)
            if _structural_keys(layout1) != _structural_keys(layout0):
                raise RewriteError("renaming changed the structural sites")
            requests = []
            planned: dict[tuple, int] = {}
            for slot in layout1.structural:
                assert slot.site is not None
                target = cw[slot.indices[0]] ^ slot.mask
                if slot.uid in excluded_sites:
                    target = slot.site.value
                planned[slot.uid] = target
                requests.append(WriteRequest(slot.site, target))
            code2, unwritable = write_structural(code1, index1, requests)
            for k in unwritable:
                planned[k] = next(s.site.value for s in layout1.structural if s.uid == k and s.site)
            layout2 = build_layout(AstIndex.from_code(code2), cfg, key)
        except (RewriteError, SyntaxError) as exc:
            extra["error"] = str(exc)
            return EmbedResult(code, "FAILED", "rewrite_mismatch", extra)
        bad_sites: set[tuple] = set()
        bad_names: set[tuple] = set()
        keys2 = _structural_keys(layout2)
        if keys2 != _structural_keys(layout0):
            missing = set(_structural_keys(layout0)) - set(keys2)
            if not missing - excluded_sites:
                extra["error"] = "structural sites changed after writing"
                return EmbedResult(code, "FAILED", "rewrite_mismatch", extra)
            bad_sites |= missing
        else:
            for slot in layout2.structural:
                assert slot.site is not None
                if slot.site.value != planned[slot.uid]:
                    bad_sites.add(slot.uid)
        if _name_keys(layout2) != _name_keys(layout0):
            bad_names |= {k for k, v in chosen.items() if v != _original_name(layout0, k)}
            if not bad_names - excluded_names:
                extra["error"] = "name sites changed after writing"
                return EmbedResult(code, "FAILED", "rewrite_mismatch", extra)
        else:
            for slot in layout2.names:
                assert slot.name is not None
                if slot.name.name != chosen[slot.uid]:
                    bad_names.add(slot.uid)
        new_bad = (bad_sites - excluded_sites) | (bad_names - excluded_names)
        if not new_bad:
            if bad_sites or bad_names:
                extra["error"] = "rewrite does not read back"
                return EmbedResult(code, "FAILED", "rewrite_mismatch", extra)
            skipped = len(excluded_sites | set(unwritable))
            renamed = sum(1 for slot in layout0.names if slot.name and
                          chosen[slot.uid] != slot.name.name)  # fmt: skip
            extra.update(
                skipped_sites=skipped,
                n_renamed=renamed,
                n_names_no_candidate=no_candidate,
                n_names_unwritable=unwritable_names + len(excluded_names),
                n_names_wrong=_wrong_names(layout2, cw, key, cfg),
                n_names_unread=sum(1 for s in layout2.names if name_value(s, key, cfg) is None),
            )
            if cfg.names_suffix_by_type == "on":
                extra["n_names_type_fallback"] = type_fallback
            if isinstance(proposer, NeuralProposer):
                extra["n_names_neural_fallback"] = neural_fallback
            status = "OK" if n_bits >= b else "PARTIAL"
            return EmbedResult(code2, status, None, extra)
        excluded_sites |= bad_sites
        excluded_names |= bad_names
    extra["error"] = f"rewrite does not read back after {MAX_ATTEMPTS} attempts"
    return EmbedResult(code, "FAILED", "rewrite_mismatch", extra)


def _original_name(layout: Layout, key: tuple) -> str:
    """Returns the original name of a variable of a layout.

    Args:
        layout: The layout.
        key: Key (``uid``) of the variable.

    Returns:
        The name.

    Raises:
        KeyError: If no variable has that key.
    """
    for slot in layout.names:
        if slot.uid == key and slot.name is not None:
            return slot.name.name
    raise KeyError(key)


def _wrong_names(layout: Layout, cw: list[int], key: int, cfg: Config) -> int:
    """Counts the wrong votes of the names channel.

    They come from variables with no candidate or that cannot be written. With V1 and with V2 at 2
    bits per name a variable carries two votes. Variables that cannot be read do not vote and are
    not counted here.

    Args:
        layout: Layout of the marked code.
        cw: The codeword.
        key: Secret key of the watermark.
        cfg: Configuration.

    Returns:
        The number of wrong votes.
    """
    wrong = 0
    for slot in layout.names:
        value = name_value(slot, key, cfg)
        if value is None:
            continue
        if len(slot.indices) == 2:
            wrong += int(value >> 1 != cw[slot.indices[0]]) + int(value & 1 != cw[slot.indices[1]])
        else:
            wrong += int(value != cw[slot.indices[0]])
    return wrong


class _ScopeNames:
    """Names in conflict for a renaming (§3.6.4, version 1.2.1; MD16; V1, V1b, V2, V2b).

    For a local variable: the names bound or read in its function (the unit, with its nested
    functions, which are its enclosing scopes other than the module; the module names that the
    function reads are among them), the new names already chosen in the same unit and the new names
    of the module variables that the unit reads. In addition, so that the renamed variable stays a
    site (rules (d)–(e) of §3.6.1), the attributes, the keyword arguments and the names in
    ``global``/``nonlocal`` of the whole module. For a module variable: all the identifiers of the
    module, the new names already chosen for the module and those chosen in the units that
    **read** the variable (name present in the unit and not bound there: MD20; before, the names
    chosen in all the units were counted, and a one-letter module name found ``a_val`` already
    taken by a parameter with the same name of a function that does not read it). Two different
    functions can therefore receive the same new name.

    Attributes:
        all: All the identifiers of the module.
        by_unit: Identifiers of each unit.
        bound_by_unit: Identifiers bound in each unit.
        shared: Attributes, keyword arguments and ``global``/``nonlocal`` names of the module.
        chosen_by_unit: New names already chosen in each unit.
        module_renames: New name of each renamed module variable, by original name.
    """

    def __init__(self, index: AstIndex) -> None:
        """Collects the identifiers of the module, unit by unit.

        Args:
            index: Index of the module.
        """
        self.all = identifiers_in(index.tree)
        self.by_unit: dict[int, set[str]] = {}
        self.bound_by_unit: dict[int, set[str]] = {}
        shared: set[str] = set()
        for node in index.order:
            unit = index.unit_of(node)
            for name in _node_identifiers(node):
                self.by_unit.setdefault(unit.index, set()).add(name)
            if _binds(node):
                self.bound_by_unit.setdefault(unit.index, set()).update(_node_identifiers(node))
            if isinstance(node, ast.Attribute):
                shared.add(node.attr)
            elif isinstance(node, ast.keyword) and node.arg:
                shared.add(node.arg)
            elif isinstance(node, (ast.Global, ast.Nonlocal)):
                shared.update(node.names)
        self.shared = shared
        self.chosen_by_unit: dict[int, set[str]] = {}
        self.module_renames: dict[str, str] = {}

    def for_slot(self, slot: Slot) -> set[str]:
        """Returns the names in conflict for the renaming of a variable.

        Args:
            slot: Slot of the variable.

        Returns:
            The set of names that the new name must avoid.
        """
        assert slot.name is not None
        unit = slot.name.unit
        if unit.is_module:
            readers = {
                i for i in self.chosen_by_unit if i == unit.index or slot.name.name in self._free(i)
            }
            chosen = set().union(*(self.chosen_by_unit[i] for i in readers)) if readers else set()
            return self.all | chosen
        own = self.by_unit.get(unit.index, set())
        free = self._free(unit.index)
        read_module = {new for old, new in self.module_renames.items() if old in free}
        return own | self.shared | self.chosen_by_unit.get(unit.index, set()) | read_module

    def _free(self, unit_index: int) -> set[str]:
        """Returns the names present in a unit and not bound there (read from an outer scope).

        Args:
            unit_index: Index of the unit.

        Returns:
            The free names of the unit.
        """
        own = self.by_unit.get(unit_index, set())
        return own - self.bound_by_unit.get(unit_index, set())

    def add(self, slot: Slot, name: str) -> None:
        """Records a new name chosen for a variable.

        Args:
            slot: Slot of the variable.
            name: The new name.
        """
        assert slot.name is not None
        unit = slot.name.unit
        self.chosen_by_unit.setdefault(unit.index, set()).add(name)
        if unit.is_module:
            self.module_renames[slot.name.name] = name


def _binds(node: ast.AST) -> bool:
    """Checks whether a node binds its identifier in the scope of its unit.

    Args:
        node: The node.

    Returns:
        ``True`` for a ``Name`` not in ``Load`` context, a parameter, a ``def``/``class`` or an
        imported name.
    """
    if isinstance(node, ast.Name):
        return not isinstance(node.ctx, ast.Load)
    return isinstance(
        node, (ast.arg, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.alias)
    )


def _node_identifiers(node: ast.AST) -> list[str]:
    """Returns the identifier that a node carries.

    Args:
        node: The node.

    Returns:
        The name of a ``Name``, parameter, ``def``/``class`` or imported name; an empty list for
        other nodes.
    """
    if isinstance(node, ast.Name):
        return [node.id]
    if isinstance(node, ast.arg):
        return [node.arg]
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return [node.name]
    if isinstance(node, ast.alias):
        return [node.asname or node.name.split(".")[0]]
    return []
