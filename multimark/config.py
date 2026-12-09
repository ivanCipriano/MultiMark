"""Opzioni di configurazione (PIPELINE_metodo.md §3.11), con i due profili ``multimark`` e ``mcss``.

I nomi coincidono 1:1 con quelli del protocollo. ``message_bits`` lo fissa l'adapter (24).
``registry_seed`` è il ``global_seed`` del benchmark e non entra nel ``config_hash``.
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
#: [P8] Massimo di ``parity_bits`` (le liste ordinate di ``dmin4``/``maxdist`` si enumerano).
PARITY_BITS_MAX = 16
MASK_MODES = ("on", "off")
PROPOSERS = ("static", "neural")
VOTING_MODES = ("simple", "weighted", "weighted_erasure")


@dataclass(frozen=True)
class Config:
    """Configurazione completa di inserimento e rilevazione.

    [P8] ``parity_bits``: con ``None`` i bit di controllo sono ``4t`` e il comportamento è quello di
    P6; se indicato **prevale su ``t``** (``t`` resta validato ma non conta più per il codice) e
    la matrice ``code_matrix`` deve essere costruibile con ``message_bits`` righe e
    ``parity_bits`` colonne (``dmin4``: ``2^(p−1) − p ≥ message_bits``)."""

    t: int = 2
    # [P8] bit di controllo del codice compatto: ``None`` = ``4t`` (comportamento di P6, nessun
    # controllo nuovo); un intero fra 0 e 16 prevale su ``t``, che resta validato su T_VALUES
    parity_bits: Optional[int] = None
    message_bits: int = 24
    linking: str = "function_channel"
    mask: str = "on"
    canonical: str = "kind"
    names_variant: str = "V2"
    names_proposer: str = "static"  # ``neural`` da P3 (§3.11)
    names_include_params: bool = False
    # [v1.2] variabili di modulo nel canale dei nomi: decisione O di §7, chiusa in v1.3.1 con
    # ``true`` per la base (``mcss`` ha ``true`` da sempre, MD14)
    names_module_level: bool = True
    # [v1.2.6] variabili di una lettera (§4.2 punto 9): ``exclude`` per la base (decisione R di §7,
    # in P5), ``extend_except_loop`` per ``mcss`` (esito v1.2.7)
    names_single_letter: str = "exclude"
    # [v1.3.2] bit per nome con V2 (MD27): 1 per la base e per ``mcss``; 2 solo nell'ablazione
    names_bits_per_name: int = 1
    # [v1.3.2] confronti fra due ``Name`` nei canali 2 e 3 (MD28): ``off`` per la base e per
    # ``mcss``; ``binding_order`` solo nell'ablazione (con ``canonical=kind``)
    canonical_same_kind: str = "off"
    # [v1.3.9] nessun sito con un operando costante (MD29): ``off`` per la base e per ``mcss``;
    # ``const_left`` e ``const_left_zero`` solo nel giro 4 (con ``canonical=kind``)
    canonical_natural_forms: str = "off"
    # [v1.3.9] suffissi dei candidati filtrati per tipo (MD30): ``off`` per la base e per ``mcss``
    names_suffix_by_type: str = "off"
    # [v1.2] canali strutturali: ``extended`` (1–14, base) o ``mcss8`` (1–8)
    channels: str = "extended"
    # [v1.2.2] matrice del codice compatto (§3.8, MD18): ``dmin4`` per la base (ha passato il
    # controllo di §3.8, log P1_codec_matrices.txt), ``random`` per ``mcss``
    code_matrix: str = "dmin4"
    voting: str = "simple"
    channel_weights: Optional[str] = None
    registry_seed: Optional[int] = None

    def __post_init__(self) -> None:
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
            # 2 bit per nome solo con V2 (§6.3 [v1.3.1], MD27; confermato da Ivan il 18 novembre).
            raise ValueError("names.bits_per_name=2 requires names.variant=V2")
        if self.canonical_same_kind != "off" and self.canonical != "kind":
            raise ValueError("canonical.same_kind=binding_order requires canonical=kind")
        # MD29, MD30: opzioni solo di multimark, mai con il profilo mcss (canonical=paper)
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
        """Bit di controllo: ``4t``, o ``parity_bits`` se indicato (prevale su ``t``)."""
        return n_parity(self.t, self.parity_bits)

    @property
    def codeword_length(self) -> int:
        """``B = message_bits + 4t`` (o ``message_bits + parity_bits``)."""
        return self.message_bits + self.n_parity

    @property
    def read_options(self) -> ReadOptions:
        return ReadOptions(
            canonical=self.canonical,
            channels=self.channels,
            visit_order=self.linking == "positional",
            same_kind=self.canonical_same_kind,
            natural_forms=self.canonical_natural_forms,
        )

    def with_(self, **changes: object) -> Config:
        return replace(self, **changes)  # type: ignore[arg-type]


def multimark_base() -> Config:
    """Configurazione di base di ``multimark`` (§0.1, §3.11; proponente statico fino a P2)."""
    return Config()


def mcss_profile() -> Config:
    """Profilo ``mcss`` (§3.11, §4)."""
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
