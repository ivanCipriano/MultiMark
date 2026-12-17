"""Configuration options, with the two profiles ``multimark`` and ``mcss``.

The options are those of §3.11 of ``PIPELINE_metodo.md`` (the specification of the method), and
their names match the names of the protocol one to one. ``message_bits`` is set by the adapter
of the benchmark (24). ``registry_seed`` is the ``global_seed`` of the benchmark and does not
enter the ``config_hash``.

Attributes:
    T_VALUES: Allowed values of ``t``.
    PARITY_BITS_MAX: Largest value of ``parity_bits`` (added for phase P8 of the benchmark, the
        experiments on message lengths from 4 to 24 bits): up to this size the sorted lists of
        ``dmin4`` and ``maxdist`` can be enumerated.
    MASK_MODES: Allowed values of ``mask``.
    PROPOSERS: Allowed values of ``names.proposer``.
    VOTING_MODES: Allowed values of ``voting``.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Optional

from multimark.channels import (
    CANONICAL_MODES,
    CHANNEL_SET_NAMES,
    NATURAL_FORMS_MODES,
    SAME_KIND_MODES,
    ReadOptions,
)
from multimark.codec import ALL_MATRICES, check_matrix, n_parity
from multimark.linking import LINKING_MODES
from multimark.names import (
    BITS_PER_NAME,
    NAME_VARIANTS,
    SINGLE_LETTER_MODES,
    SUFFIX_BY_TYPE_MODES,
)

T_VALUES = (0, 2, 4, 8)
PARITY_BITS_MAX = 16
MASK_MODES = ("on", "off")
PROPOSERS = ("static", "neural")
VOTING_MODES = ("simple", "weighted", "weighted_erasure")


@dataclass(frozen=True)
class Config:
    """Complete configuration of embedding and detection.

    The versions are those of the specification that introduced an option; ``MDn`` are the
    deviations from the MCSS paper listed in ``docs/mcss_deviations.md``.

    Attributes:
        t: Parameter ``t`` of the compact code: ``4t`` parity bits unless ``parity_bits`` is set.
        parity_bits: Parity bits of the compact code (phase P8). ``None`` means ``4t``: the
            behaviour of phase P6, with no new check. An integer from 0 to 16 takes precedence over
            ``t``, which is still validated against ``T_VALUES`` but no longer counts for the code;
            the matrix ``code_matrix`` must then be buildable with ``message_bits`` rows and
            ``parity_bits`` columns (``dmin4``: ``2^(p−1) − p ≥ message_bits``).
        message_bits: Length of the message in bits.
        linking: How the sites are linked to the bits of the codeword (``linking.LINKING_MODES``).
        mask: ``"on"`` to mask the bits with the key.
        canonical: Canonical forms of channels 2 and 3: ``"kind"`` (``multimark``) or ``"paper"``
            (``mcss``).
        names_variant: Variant of the names channel (``names.NAME_VARIANTS``).
        names_proposer: Proposer of the new names: ``"static"``, or ``"neural"`` since phase P3
            (§3.11).
        names_include_params: Whether function parameters are sites of the names channel.
        names_module_level: Whether module variables are sites of the names channel (version 1.2).
            It was decision O of §7 of the specification, closed in version 1.3.1 with ``True`` for
            the base configuration; ``mcss`` has always had ``True`` (deviation MD14).
        names_single_letter: Treatment of one-letter variables (version 1.2.6, §4.2 point 9):
            ``"exclude"`` for the base configuration (decision R of §7, in phase P5),
            ``"extend_except_loop"`` for ``mcss`` (outcome of version 1.2.7).
        names_bits_per_name: Bits per name with variant V2 (version 1.3.2, MD27): 1 for the base
            configuration and for ``mcss``; 2 only in the ablation.
        canonical_same_kind: Comparisons between two ``Name`` nodes in channels 2 and 3 (version
            1.3.2, MD28): ``"off"`` for the base configuration and for ``mcss``;
            ``"binding_order"`` only in the ablation (with ``canonical="kind"``).
        canonical_natural_forms: No site when an operand is a constant (version 1.3.9, MD29):
            ``"off"`` for the base configuration and for ``mcss``; ``"const_left"`` and
            ``"const_left_zero"`` only in round 4 of the selection (with ``canonical="kind"``).
        names_suffix_by_type: Suffixes of the candidate names filtered by type (version 1.3.9,
            MD30): ``"off"`` for the base configuration and for ``mcss``.
        channels: Structural channels (version 1.2): ``"extended"`` (channels 1–14, base
            configuration) or ``"mcss8"`` (channels 1–8).
        code_matrix: Matrix of the compact code (version 1.2.2, §3.8, MD18): ``"dmin4"`` for the
            base configuration (it passed the check of §3.8, log
            ``docs/milestone_logs/P1_codec_matrices.txt``), ``"random"`` for ``mcss``.
        voting: Vote of the bits: ``"simple"``, ``"weighted"`` or ``"weighted_erasure"``.
        channel_weights: Path of the JSON file with the weights of the channels; required when
            ``voting`` is not ``"simple"``.
        registry_seed: Default global seed of the benchmark for the decoys of the registry, used by
            detection when no seed is passed to it.
    """

    t: int = 2
    parity_bits: Optional[int] = None
    message_bits: int = 24
    linking: str = "function_channel"
    mask: str = "on"
    canonical: str = "kind"
    names_variant: str = "V2"
    names_proposer: str = "static"
    names_include_params: bool = False
    names_module_level: bool = True
    names_single_letter: str = "exclude"
    names_bits_per_name: int = 1
    canonical_same_kind: str = "off"
    canonical_natural_forms: str = "off"
    names_suffix_by_type: str = "off"
    channels: str = "extended"
    code_matrix: str = "dmin4"
    voting: str = "simple"
    channel_weights: Optional[str] = None
    registry_seed: Optional[int] = None

    def __post_init__(self) -> None:
        """Validates the options.

        Raises:
            ValueError: If an option has a value that is not allowed; if
                ``names_bits_per_name`` is 2 without variant V2 (§6.3 of the specification,
                version 1.3.1, MD27; confirmed by Ivan on 18 November); if
                ``canonical_same_kind`` is set without ``canonical="kind"``; if
                ``canonical_natural_forms`` or ``names_suffix_by_type`` is set with the
                ``mcss`` profile (``canonical="paper"``), since MD29 and MD30 are options of
                ``multimark`` only; if ``message_bits`` is not positive; if a weighted vote has
                no ``channel_weights``; if ``parity_bits`` is not an integer in ``[0, 16]`` or
                its matrix cannot be built.
        """
        checks = (
            ("t", self.t, T_VALUES),
            ("linking", self.linking, LINKING_MODES),
            ("mask", self.mask, MASK_MODES),
            ("canonical", self.canonical, CANONICAL_MODES),
            ("names.variant", self.names_variant, NAME_VARIANTS),
            ("names.proposer", self.names_proposer, PROPOSERS),
            ("names.single_letter", self.names_single_letter, SINGLE_LETTER_MODES),
            ("names.bits_per_name", self.names_bits_per_name, BITS_PER_NAME),
            ("canonical.same_kind", self.canonical_same_kind, SAME_KIND_MODES),
            ("canonical.natural_forms", self.canonical_natural_forms, NATURAL_FORMS_MODES),
            ("names.suffix_by_type", self.names_suffix_by_type, SUFFIX_BY_TYPE_MODES),
            ("voting", self.voting, VOTING_MODES),
            ("channels", self.channels, CHANNEL_SET_NAMES),
            ("code.matrix", self.code_matrix, ALL_MATRICES),
        )
        for name, value, allowed in checks:
            if value not in allowed:
                raise ValueError(f"{name} must be one of {allowed}: {value!r}")
        if self.names_bits_per_name != 1 and self.names_variant != "V2":
            raise ValueError("names.bits_per_name=2 requires names.variant=V2")
        if self.canonical_same_kind != "off" and self.canonical != "kind":
            raise ValueError("canonical.same_kind=binding_order requires canonical=kind")
        if self.canonical_natural_forms != "off" and self.canonical == "paper":
            raise ValueError("canonical.natural_forms requires canonical=kind (not with mcss)")
        if self.names_suffix_by_type != "off" and self.canonical == "paper":
            raise ValueError("names.suffix_by_type is not available with canonical=paper (mcss)")
        if self.message_bits <= 0:
            raise ValueError("message_bits must be positive")
        if self.voting != "simple" and self.channel_weights is None:
            raise ValueError("channel_weights is required with weighted voting")
        if self.parity_bits is not None:
            p = self.parity_bits
            if isinstance(p, bool) or not isinstance(p, int) or not 0 <= p <= PARITY_BITS_MAX:
                raise ValueError(f"parity_bits must be an integer in [0, {PARITY_BITS_MAX}]: {p!r}")
            check_matrix(self.message_bits, p, self.code_matrix)

    @property
    def n_parity(self) -> int:
        """Number of parity bits: ``4t``, or ``parity_bits`` when set."""
        return n_parity(self.t, self.parity_bits)

    @property
    def codeword_length(self) -> int:
        """Codeword length ``B``: ``message_bits`` plus the parity bits."""
        return self.message_bits + self.n_parity

    @property
    def read_options(self) -> ReadOptions:
        """Options for reading the sites, derived from this configuration.

        ``visit_order`` is ``True`` with ``linking="positional"``.
        """
        return ReadOptions(
            canonical=self.canonical,
            channels=self.channels,
            visit_order=self.linking == "positional",
            same_kind=self.canonical_same_kind,
            natural_forms=self.canonical_natural_forms,
        )

    def with_(self, **changes: object) -> Config:
        """Returns a copy of the configuration with some options changed.

        Args:
            **changes: New values of the options, by field name.

        Returns:
            The new configuration, validated again.
        """
        return replace(self, **changes)  # type: ignore[arg-type]


def multimark_base() -> Config:
    """Returns the base configuration of ``multimark``.

    See §0.1 and §3.11 of the specification; the proposer stayed static up to phase P2.

    Returns:
        ``Config()`` with its default values.
    """
    return Config()


def mcss_profile() -> Config:
    """Returns the configuration of the ``mcss`` profile (§3.11 and §4 of the specification).

    Returns:
        Positional linking, no mask, canonical forms of the paper, names variant V1 with parameters,
        module variables and one-letter variables (except loop variables), channels 1–8 and the
        random matrix.
    """
    return Config(
        linking="positional",
        mask="off",
        canonical="paper",
        names_variant="V1",
        names_include_params=True,
        names_module_level=True,
        names_single_letter="extend_except_loop",
        channels="mcss8",
        code_matrix="random",
    )
