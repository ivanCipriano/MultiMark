"""Layout of the votes: for each site, the positions of the codeword it reads, and its mask.

Reference: §3.4–3.6 and §4.1 of ``PIPELINE_metodo.md`` (the specification of the method). The
layout is the same in embedding and detection, because it depends only on the ``ast`` of the
code, on the key and on the configuration.

A ``Slot`` is either a structural site (1 bit, with a mask if ``mask=on``) or a variable of the
names channel (1 bit with V1b, V2 and V2b, 2 consecutive bits with V1 and with V2 at
``names.bits_per_name = 2``; never a mask).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from multimark._astindex import AstIndex
from multimark.channels import ReadOptions
from multimark.config import Config
from multimark.linking import mask as site_mask
from multimark.linking import offset, phi_function, phi_positional, phi_single_run
from multimark.names import (
    NameSite,
    name_bits,
    name_sites,
    name_slot,
    read_style,
    read_style_v1b,
    styles_of_variant,
)
from multimark.sites import Site, find_sites, loop_form_targets


@dataclass(frozen=True)
class Slot:
    """A site with its bit positions and its mask.

    Attributes:
        channel: Name of the channel; ``"names"`` for a variable.
        indices: Positions of the codeword read by the site (one, or two for 2-bit names).
        mask: Mask bit; always 0 for the names.
        site: The structural site, or ``None`` for a variable.
        name: The variable of the names channel, or ``None`` for a structural site.
    """

    channel: str
    indices: tuple[int, ...]
    mask: int = 0
    site: Optional[Site] = None
    name: Optional[NameSite] = None

    @property
    def is_name(self) -> bool:
        """``True`` if the slot is a variable of the names channel."""
        return self.name is not None

    @property
    def key(self) -> tuple:
        """Key of the site or of the variable, used to compare detections."""
        if self.site is not None:
            return self.site.key
        assert self.name is not None
        return self.name.key

    @property
    def uid(self) -> tuple:
        """Unique key even with duplicate ``fid`` (``Site.uid``, ``NameSite.uid``)."""
        if self.site is not None:
            return self.site.uid
        assert self.name is not None
        return self.name.uid


@dataclass(frozen=True)
class Vote:
    """Vote of a site on one position of the codeword.

    Attributes:
        index: Position of the codeword.
        value: Voted bit, already unmasked.
        weight: Weight of the vote (weight of the channel, 1.0 by default).
        slot: Slot that casts the vote.
        value_read: Value read from the code before unmasking (for a 2-bit name, both bits).
    """

    index: int
    value: int
    weight: float
    slot: Slot
    value_read: Optional[int]


@dataclass
class Layout:
    """Slots of a code and length of the codeword.

    Attributes:
        slots: All the slots, in the order of the linking mode.
        b: Codeword length ``B``.
    """
    slots: list[Slot]
    b: int

    @property
    def structural(self) -> list[Slot]:
        """Slots of the structural sites."""
        return [s for s in self.slots if not s.is_name]

    @property
    def names(self) -> list[Slot]:
        """Slots of the variables of the names channel."""
        return [s for s in self.slots if s.is_name]

    @property
    def n_bits(self) -> int:
        """``N`` of §3.9: potential votes (2 per variable with V1 and with 2 bits per name)."""
        return sum(len(s.indices) for s in self.slots)


def name_width(cfg: Config) -> int:
    """Returns the number of bit positions per variable.

    Args:
        cfg: Configuration.

    Returns:
        2 with V1 (style) and with V2 at 2 bits per name (deviation MD27 from the MCSS paper, in
        ``docs/mcss_deviations.md``), otherwise 1.
    """
    if cfg.names_variant == "V1":
        return 2
    return cfg.names_bits_per_name if cfg.names_variant == "V2" else 1


def read_options(cfg: Config) -> ReadOptions:
    """Returns the reading options of a configuration (``Config.read_options``).

    Args:
        cfg: Configuration.

    Returns:
        The reading options.
    """
    return cfg.read_options


def build_layout(index: AstIndex, cfg: Config, key: int) -> Layout:
    """Finds the sites of a code and their bit positions according to ``cfg.linking``.

    See §3.4 and §4.1 of the specification. With ``positional`` (``mcss``) the pool is first all
    the variables, then the structural sites, each in visit order; with ``function_single_run``
    the names follow the structural sites in the single rank of their function; with
    ``function_channel`` (the base of ``multimark``) each channel of each function has its own
    offset. With V2b a variable takes the position given by ``names.name_slot``.

    Args:
        index: Index of the module.
        cfg: Configuration.
        key: Secret key of the watermark.

    Returns:
        The layout of the code.
    """
    b = cfg.codeword_length
    sites = find_sites(index, read_options(cfg))
    names: list[NameSite] = []
    if cfg.names_variant != "V0":
        names = name_sites(
            index,
            include_params=cfg.names_include_params,
            excluded_binding_ids=loop_form_targets(sites, index),
            module_level=cfg.names_module_level,
            single_letter=cfg.names_single_letter,
            styles=styles_of_variant(cfg.names_variant),
        )
    width = name_width(cfg)
    use_mask = cfg.mask == "on"

    def smask(site: Site) -> int:
        """Returns the mask bit of a structural site, or 0 with ``mask=off``."""
        if not use_mask:
            return 0
        return site_mask(key, site.unit.name, site.unit.n_params, site.channel, site.rank)

    slots: list[Slot] = []
    if cfg.linking == "positional":
        pool_names = sorted(names, key=lambda n: n.position)
        pool_sites = sorted(sites, key=lambda s: index.position[id(s.node)])
        n_name_slots = 0 if cfg.names_variant == "V2b" else width * len(pool_names)
        phi = phi_positional(key, n_name_slots + len(pool_sites), b)
        i = 0
        for ns in pool_names:
            if cfg.names_variant == "V2b":
                slots.append(Slot("names", (name_slot(key, ns.name, b),), name=ns))
                continue
            slots.append(Slot("names", tuple(phi[i : i + width]), name=ns))
            i += width
        for s in pool_sites:
            slots.append(Slot(s.channel, (phi[i],), smask(s), site=s))
            i += 1
        return Layout(slots, b)
    if cfg.linking == "function_single_run":
        run: dict[int, int] = {}
        for s in sites:
            r = run.get(s.unit.index, 0)
            run[s.unit.index] = r + 1
            idx = phi_single_run(key, s.unit.name, s.unit.n_params, r, b)
            slots.append(Slot(s.channel, (idx,), smask(s), site=s))
        for ns in names:
            r = run.get(ns.unit.index, 0)
            run[ns.unit.index] = r + width
            if cfg.names_variant == "V2b":
                indices: tuple[int, ...] = (name_slot(key, ns.name, b),)
            else:
                indices = tuple(
                    phi_single_run(key, ns.unit.name, ns.unit.n_params, r + j, b)
                    for j in range(width)
                )
            slots.append(Slot("names", indices, name=ns))
        return Layout(slots, b)
    for s in sites:
        idx = phi_function(key, s.unit.name, s.unit.n_params, s.channel, s.rank, b)
        slots.append(Slot(s.channel, (idx,), smask(s), site=s))
    for ns in names:
        if cfg.names_variant == "V2b":
            indices = (name_slot(key, ns.name, b),)
        else:
            off = offset(key, ns.unit.name, ns.unit.n_params, "names", b)
            indices = tuple((off + width * ns.rank + j) % b for j in range(width))
        slots.append(Slot("names", indices, name=ns))
    return Layout(slots, b)


def name_value(slot: Slot, key: int, cfg: Config) -> Optional[int]:
    """Reads the value of a variable of the names channel.

    Args:
        slot: Slot of a variable.
        key: Secret key of the watermark.
        cfg: Configuration.

    Returns:
        The bit (V1b, V2, V2b), the 2-bit style (V1) or the 2 PRF bits (V2 with
        ``names.bits_per_name = 2``); ``None`` if the style cannot be read.
    """
    assert slot.name is not None
    name = slot.name.name
    if cfg.names_variant in ("V2", "V2b"):
        return name_bits(key, name, len(slot.indices))
    if cfg.names_variant == "V1":
        return read_style(name)
    return read_style_v1b(name)


def read_votes(
    layout: Layout, key: int, cfg: Config, weights: Optional[dict[str, float]] = None
) -> list[Vote]:
    """Reads the votes of all the sites (§3.10).

    Args:
        layout: Layout of the code.
        key: Secret key of the watermark.
        cfg: Configuration.
        weights: Weight of each channel; 1.0 for a channel that is missing, or for all if ``None``.

    Returns:
        The votes: ``b(s) XOR mask(s)`` for the structural sites, the bit or the style of the
        variable for the names (a 2-bit value gives two votes, high bit first). Values that cannot
        be read do not vote.
    """
    votes: list[Vote] = []
    for slot in layout.slots:
        w = (weights or {}).get(slot.channel, 1.0)
        if slot.site is not None:
            v = slot.site.value
            votes.append(Vote(slot.indices[0], v ^ slot.mask, w, slot, v))
            continue
        value = name_value(slot, key, cfg)
        if value is None:
            continue
        if len(slot.indices) == 2:
            votes.append(Vote(slot.indices[0], value >> 1, w, slot, value))
            votes.append(Vote(slot.indices[1], value & 1, w, slot, value))
        else:
            votes.append(Vote(slot.indices[0], value, w, slot, value))
    return votes
