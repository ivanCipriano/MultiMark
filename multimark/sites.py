"""Search of the structural sites on the ``ast``.

Reference: §3.2–3.4 of ``PIPELINE_metodo.md`` (the specification of the method).

Steps, identical in embedding and detection:

1. explicit pre-order traversal of the module; for each node, the candidates of all the
   channels (``channels.recognize``);
2. overlaps (§3.3.2 point 3): an ``ast`` node belongs to at most one site; the candidates are
   accepted channel by channel, from the lowest number to the highest and, within a channel, in
   visit order; a candidate that contains a node already assigned is discarded;
3. rank (§3.4): index of the site among the sites of the same channel in the same function
   unit, in visit order (0-based);
4. output order (§3.9): functions in visit order, then ``MODULE``; within a unit, channels by
   increasing number; within a channel, rank.

Functions with the same ``fid`` (decision of Ivan, 13 November 2026). The rank is per function
unit (object), as in the pseudocode of §3.9: two functions with the same ``fid`` (for example
methods with the same name in different classes) have sites with the same key ``(fid, channel,
rank)``, hence the same ``phi`` and the same mask. This is intended: the votes go to the same
bits with the same mask and do not contradict each other, and any disambiguation (name of the
class, ordinal in the file) would break the invariance to extraction and reordering. For
diagnostics only (flip rate) every site carries ``dup_index`` (position of the function among
those with the same ``fid``, in file order), which enters neither ``phi`` nor the mask nor
``key``.

Attributes:
    SiteKey: Type of the key of a site: ``(fid_name, n_params, channel, rank)``.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from typing import Optional

from multimark._astindex import AstIndex, FunctionUnit
from multimark.channels import CHANNEL_NUMBER, CHANNELS, Match, ReadContext, ReadOptions, recognize

SiteKey = tuple[str, int, str, int]


@dataclass(frozen=True)
class Site:
    """Structural site found in a module.

    Attributes:
        unit: Function unit that contains the site.
        channel: Name of the channel.
        rank: Index of the site among the sites of the same channel and unit, in visit order.
        value: Value read from the code, ``0`` or ``1``.
        lineno: Line of the root node, to find it again in the CST (§3.3.3).
        col_offset: Column of the root node, to find it again in the CST.
        node: Root node of the site; not used in comparison and hashing.
        owned: ``id`` of all the ``ast`` nodes that belong to the site; not used in comparison and
            hashing.
    """

    unit: FunctionUnit
    channel: str
    rank: int
    value: int
    lineno: int
    col_offset: int
    node: ast.AST = field(compare=False, repr=False, hash=False)
    owned: frozenset[int] = field(default=frozenset(), compare=False, repr=False, hash=False)

    @property
    def key(self) -> SiteKey:
        """Key ``(fid_name, n_params, channel, rank)`` used to compare sites between detections."""
        return (self.unit.name, self.unit.n_params, self.channel, self.rank)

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


def _resolve_overlaps(candidates: list[Match], index: AstIndex) -> list[Match]:
    """Resolves overlapping candidates: the lowest channel number wins, then visit order.

    Args:
        candidates: Candidates of all the channels.
        index: Index of the module.

    Returns:
        The accepted candidates, in the order in which they were accepted.
    """
    ordered = sorted(
        candidates,
        key=lambda m: (CHANNEL_NUMBER[m.channel], index.position[id(m.node)]),
    )
    claimed: set[int] = set()
    accepted: list[Match] = []
    for match in ordered:
        if match.owned & claimed:
            continue
        claimed |= match.owned
        accepted.append(match)
    return accepted


def find_sites(
    index: AstIndex, options: Optional[ReadOptions] = None, ctx: Optional[ReadContext] = None
) -> list[Site]:
    """Finds the structural sites of a module, in the order of §3.9.

    Args:
        index: Index of the module.
        options: Reading options; the defaults of ``ReadOptions`` if ``None``.
        ctx: Reading context, built from ``index`` and ``options`` if ``None``.

    Returns:
        The sites, sorted by function unit, channel number and rank.
    """
    ctx = ctx or ReadContext(index, options or ReadOptions())
    candidates: list[Match] = []
    for node in index.order:
        candidates.extend(recognize(node, ctx))
    accepted = _resolve_overlaps(candidates, index)
    accepted.sort(key=lambda m: index.position[id(m.node)])
    ranks: dict[tuple[int, str], int] = {}
    sites: list[Site] = []
    for match in accepted:
        unit = index.unit_of(match.node)
        rank = ranks.get((unit.index, match.channel), 0)
        ranks[(unit.index, match.channel)] = rank + 1
        sites.append(
            Site(
                unit=unit,
                channel=match.channel,
                rank=rank,
                value=match.value,
                lineno=getattr(match.node, "lineno", 0),
                col_offset=getattr(match.node, "col_offset", 0),
                node=match.node,
                owned=match.owned,
            )
        )
    sites.sort(key=lambda s: (s.unit.order_key, CHANNEL_NUMBER[s.channel], s.rank))
    return sites


def find_sites_in_code(code: str, options: Optional[ReadOptions] = None) -> list[Site]:
    """Finds the structural sites of a source code, like ``find_sites``.

    Args:
        code: Python source code.
        options: Reading options; the defaults of ``ReadOptions`` if ``None``.

    Returns:
        The sites in the order of §3.9.

    Raises:
        SyntaxError: If the code does not parse.
    """
    return find_sites(AstIndex.from_code(code), options)


def loop_form_targets(sites: list[Site], index: AstIndex) -> frozenset[int]:
    """Returns the loop targets of the ``list_comp`` sites in form 0.

    By the non-interference rule these targets ``x`` are not bindings of the names channel
    (``names.name_sites``).

    Args:
        sites: Structural sites of the module.
        index: Index of the module.

    Returns:
        The ``id`` of the target of the ``for`` loop that follows each ``list_comp`` site with
        value 0.
    """
    out: set[int] = set()
    for site in sites:
        if site.channel == "list_comp" and site.value == 0:
            loop = index.next_sibling(site.node)
            if isinstance(loop, ast.For):
                out.add(id(loop.target))
    return frozenset(out)


def count_by_channel(sites: list[Site]) -> dict[str, int]:
    """Counts the sites of each channel.

    Args:
        sites: Structural sites.

    Returns:
        The number of sites per channel, for all the channels, including those with none.
    """
    counts = {c: 0 for c in CHANNELS}
    for site in sites:
        counts[site.channel] += 1
    return counts
