"""Detection of the watermark (§3.10 of ``PIPELINE_metodo.md``, the specification of the method).

Two modes on the same votes:

- **comparison with the registry** (1A): for ``N_reg ∈ {1, 16, 1024}``, the candidate of the
  registry (expected message plus ``N_reg - 1`` decoys, §3.10.1) with the highest agreement
  ``A`` and the score ``-log10 P[Bin(N, 1/2) ≥ A]`` (exact with ``math.comb``; with non-uniform
  weights, normal approximation). The main score is the one with ``N_reg = 1``.
- **open decoding**: majority vote per bit (a tie or no vote gives an erasure), erasure
  decoding (§3.8), ``bits_correct`` on the decided bits of the message (decision L of §7 of the
  specification: with an ambiguous or inconsistent decoding, the bits decided by the vote
  count).

``native_decision`` (diagnostics, §3.10.2): for ``multimark``, ``P · N_reg ≤ 0.01`` with
``N_reg = 1``; for ``mcss``, decoding succeeded and equals the expected message (§4.2 point 5).

Attributes:
    DETECT_STATUSES: Possible statuses of a detection.
    REGISTRY_SIZES: Default sizes ``N_reg`` of the registry.
    EXTRA_FIELDS: Fields of ``extra`` (§3.10.4), all set when there are votes; set to ``None``
        when there are none.
"""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional, Union

from multimark import __version__
from multimark._astindex import AstIndex
from multimark.channels import CHANNELS
from multimark.codec import ERASURE, decode_erasures, encode
from multimark.config import Config
from multimark.embed import message_to_bits
from multimark.layout import Vote, build_layout, read_votes
from multimark.prf import derive_seed

DETECT_STATUSES = ("OK", "FAILED")
REGISTRY_SIZES: tuple[int, ...] = (1, 16, 1024)

EXTRA_FIELDS: tuple[str, ...] = (
    "n_sites",
    "n_votes",
    "n_sites_by_channel",
    "n_name_sites",
    "agreement",
    "score_nreg16",
    "score_nreg1024",
    "score_decode",
    "best_nreg16",
    "best_nreg1024",
    "decoded_message_open",
    "decode_status",
    "bits_correct",
    "n_erasures",
    "sites",
    "skipped_sites",
    "library_version",
)


@dataclass
class DetectResult:
    """Outcome of a detection.

    Attributes:
        status: ``OK`` or ``FAILED``.
        score: Main score (``N_reg = 1``), or ``None``.
        reason: Reason of a failure (``syntax_error``, ``no_sites``), or ``None``.
        extra: Fields of §3.10.4; ``skipped_sites`` is always ``None``, since it is known only at
            embedding time.
        decoded_message: Message of the open decoding as a string of bits, or ``None``.
        native_decision: Decision of the method (see the module docstring), or ``None``.
    """

    status: str
    score: Optional[float] = None
    reason: Optional[str] = None
    extra: dict[str, Any] = field(default_factory=dict)
    decoded_message: Optional[str] = None
    native_decision: Optional[bool] = None


def bits_str(bits: Sequence[int]) -> str:
    """Writes bits as a string of ``0`` and ``1``.

    Args:
        bits: The bits.

    Returns:
        The string.
    """
    return "".join(str(b) for b in bits)


def binom_tail_log10(n: int, a: int) -> float:
    """Computes ``log10 P[Bin(n, 1/2) ≥ a]`` exactly.

    Args:
        n: Number of votes.
        a: Agreement.

    Returns:
        0 for ``a ≤ 0``, minus infinity for ``a > n``.
    """
    if a <= 0:
        return 0.0
    if a > n:
        return -math.inf
    tail = sum(math.comb(n, k) for k in range(a, n + 1))
    return math.log10(tail) - n * math.log10(2)


def binom_tail_score(n: int, a: int) -> float:
    """Computes the score ``-log10(P[Bin(N, 1/2) ≥ A])`` exactly with ``math.comb`` (§3.10.2).

    Args:
        n: Number of votes ``N``.
        a: Agreement ``A``.

    Returns:
        The score.
    """
    return -binom_tail_log10(n, a)


def normal_tail_score(agreement: float, total: float) -> float:
    """Computes the score with non-uniform weights (§3.10.2).

    ``z = (2A − W)/√W`` and ``score = -log10(Φ̄(z))``.

    Args:
        agreement: Weighted agreement ``A``.
        total: Total weight ``W`` of the votes.

    Returns:
        The score; 0 for a non-positive total weight, infinity when the tail is 0.
    """
    if total <= 0:
        return 0.0
    z = (2 * agreement - total) / math.sqrt(total)
    tail = 0.5 * math.erfc(z / math.sqrt(2))
    return -math.log10(tail) if tail > 0 else math.inf


def registry_decoys(
    registry_seed: int, method: str, k: int, expected: Sequence[int], message_bits: int
) -> list[list[int]]:
    """Returns the decoys of the registry (§3.10.1).

    The decoy ``j`` (``j = 1..k``) is ``derive_seed(seed, "<method>-registry", str(j)) %
    2**bits``; a decoy equal to the expected message is replaced by the one of ``j + 10**6``.

    Args:
        registry_seed: Global seed of the benchmark.
        method: Name of the method (``multimark`` or ``mcss``).
        k: Number of decoys.
        expected: Bits of the expected message.
        message_bits: Number of bits of the message.

    Returns:
        The decoys as lists of bits, most significant bit first.
    """
    out: list[list[int]] = []
    exp = list(expected)
    for j in range(1, k + 1):
        value = derive_seed(registry_seed, f"{method}-registry", str(j)) % 2**message_bits
        bits = [int(c) for c in format(value, f"0{message_bits}b")]
        if bits == exp:
            value = (
                derive_seed(registry_seed, f"{method}-registry", str(j + 10**6)) % 2**message_bits
            )
            bits = [int(c) for c in format(value, f"0{message_bits}b")]
        out.append(bits)
    return out


def _load_weights(cfg: Config) -> Optional[dict[str, float]]:
    """Loads the weights of the channels for the vote.

    Args:
        cfg: Configuration.

    Returns:
        ``None`` for the simple vote; otherwise the weight of each channel, from the JSON file
        ``cfg.channel_weights``.

    Raises:
        NotImplementedError: For ``voting=weighted_erasure``: the specification names a "weighted
            vote with erasures" without defining it (phase P7.5).

    Todo:
        * Define and implement ``voting=weighted_erasure`` once the specification defines the
          weighted vote with erasures (phase P7.5).
    """
    if cfg.voting == "simple":
        return None
    if cfg.voting == "weighted_erasure":
        raise NotImplementedError("voting=weighted_erasure is not defined yet")
    assert cfg.channel_weights is not None
    data = json.loads(Path(cfg.channel_weights).read_text(encoding="utf-8"))
    return {str(k): float(v) for k, v in data.items()}


def _agreement(votes: list[Vote], cw: list[int]) -> float:
    """Computes the weighted agreement between the votes and a codeword.

    Args:
        votes: The votes.
        cw: The codeword.

    Returns:
        The sum of the weights of the votes equal to their bit of ``cw``.
    """
    return sum(v.weight for v in votes if cw[v.index] == v.value)


def detect(
    code: str,
    expected: Union[str, Sequence[int]],
    key: int,
    cfg: Config,
    registry_sizes: Sequence[int] = REGISTRY_SIZES,
    registry_seed: Optional[int] = None,
    method: str = "multimark",
) -> DetectResult:
    """Detects the watermark in a code against an expected message.

    Args:
        code: Python source code.
        expected: Bits of the expected message, or the string of ``0`` and ``1``.
        key: Secret key of the watermark.
        cfg: Configuration.
        registry_sizes: Sizes ``N_reg`` of the registry; ``1`` is the main score.
        registry_seed: Global seed for the decoys; ``cfg.registry_seed`` if ``None``.
        method: Name of the method; it labels the decoys, and ``mcss`` changes
            ``native_decision``.

    Returns:
        The outcome: ``FAILED`` with ``syntax_error`` if the code does not parse, with
        ``no_sites`` if there are no votes; otherwise ``OK`` with all the fields of ``extra``. The
        best candidate of a registry is the one with the highest agreement, the first one on ties.

    Raises:
        ValueError: If the expected message is not valid, or if a registry larger than 1 is
            requested without a seed.
        NotImplementedError: For ``voting=weighted_erasure``.
    """
    exp = message_to_bits(expected, cfg.message_bits)
    try:
        index = AstIndex.from_code(code)
    except (SyntaxError, ValueError):
        return DetectResult("FAILED", reason="syntax_error", extra={"library_version": __version__})
    layout = build_layout(index, cfg, key)
    weights = _load_weights(cfg)
    votes = read_votes(layout, key, cfg, weights)
    by_channel = {c: 0 for c in CHANNELS}
    by_channel["names"] = 0
    for slot in layout.slots:
        by_channel[slot.channel] += 1
    extra: dict[str, Any] = {
        "n_sites": layout.n_bits,
        "n_votes": len(votes),
        "n_sites_by_channel": by_channel,
        "n_name_sites": len(layout.names),
        "skipped_sites": None,
        "library_version": __version__,
    }
    extra["sites"] = _site_records(layout, votes)
    if not votes:
        extra.update({f: None for f in EXTRA_FIELDS if f not in extra})
        return DetectResult("FAILED", reason="no_sites", extra=extra)

    seed = registry_seed if registry_seed is not None else cfg.registry_seed
    n = len(votes)
    total_w = sum(v.weight for v in votes)
    uniform = weights is None

    def score_of(cw: list[int]) -> tuple[float, float]:
        """Returns the agreement and the score of a codeword."""
        a = _agreement(votes, cw)
        s = binom_tail_score(n, int(round(a))) if uniform else normal_tail_score(a, total_w)
        return a, s

    a1, score1 = score_of(encode(exp, cfg.t, cfg.code_matrix, parity_bits=cfg.parity_bits))
    extra["agreement"] = a1
    for size in registry_sizes:
        if size == 1:
            continue
        if seed is None:
            raise ValueError("registry_seed is required for registry sizes > 1")
        cands = [exp, *registry_decoys(seed, method, size - 1, exp, cfg.message_bits)]
        scored = [
            (score_of(encode(m, cfg.t, cfg.code_matrix, parity_bits=cfg.parity_bits)), i)
            for i, m in enumerate(cands)
        ]
        (a_best, s_best), i_best = max(scored, key=lambda x: (x[0][0], -x[1]))
        extra[f"score_nreg{size}"] = s_best
        extra[f"best_nreg{size}"] = bits_str(cands[i_best])
    for size in (16, 1024):
        extra.setdefault(f"score_nreg{size}", None)
        extra.setdefault(f"best_nreg{size}", None)

    tally = _majority(votes, layout.b)
    decoded, status = decode_erasures(
        tally, cfg.message_bits, cfg.t, cfg.code_matrix, parity_bits=cfg.parity_bits
    )
    if decoded is not None:
        bits_correct = sum(1 for d, e in zip(decoded, exp) if d == e)
    else:
        bits_correct = sum(
            1 for i in range(cfg.message_bits) if tally[i] != ERASURE and tally[i] == exp[i]
        )
    extra.update(
        decoded_message_open=bits_str(decoded) if decoded is not None else None,
        decode_status=status,
        bits_correct=bits_correct,
        n_erasures=sum(1 for v in tally if v == ERASURE),
        score_decode=bits_correct / cfg.message_bits,
    )
    native: Optional[bool]
    if method == "mcss":
        native = decoded is not None and decoded == exp
    else:
        native = binom_tail_log10(n, int(round(a1))) <= math.log10(0.01) if uniform else None
    extra["native_decision"] = native
    return DetectResult(
        "OK",
        score=score1,
        extra=extra,
        decoded_message=extra["decoded_message_open"],
        native_decision=native,
    )


def _majority(votes: list[Vote], b: int) -> list[int]:
    """Computes the weighted majority vote of each position.

    Args:
        votes: The votes.
        b: Codeword length ``B``.

    Returns:
        For each position, 1 or 0 for the heavier side, ``ERASURE`` on a tie or with no vote.
    """
    ones = [0.0] * b
    zeros = [0.0] * b
    for v in votes:
        if v.value:
            ones[v.index] += v.weight
        else:
            zeros[v.index] += v.weight
    return [1 if o > z else 0 if z > o else ERASURE for o, z in zip(ones, zeros)]


def _site_records(layout: Any, votes: list[Vote]) -> list[list[Any]]:
    """Lists one record per vote, for ``extra["sites"]`` (§3.10.4).

    Each record is ``[fid_name, n_params, channel, rank, value_read, vote]``. The name sites
    that cannot be read appear with ``value_read`` and ``vote`` set to ``None``. With V1 (and
    with V2 at 2 bits per name) a variable carries two votes: the second has channel
    ``names_b1``.

    Args:
        layout: Layout of the code.
        votes: Votes of the code.

    Returns:
        The records, in the order of the slots.
    """
    by_slot: dict[int, list[Vote]] = {}
    for v in votes:
        by_slot.setdefault(id(v.slot), []).append(v)
    out: list[list[Any]] = []
    for slot in layout.slots:
        unit = slot.site.unit if slot.site is not None else slot.name.unit
        rank = slot.site.rank if slot.site is not None else slot.name.rank
        vs = by_slot.get(id(slot), [])
        if not vs:
            out.append([unit.name, unit.n_params, slot.channel, rank, None, None])
        for j, v in enumerate(vs):
            channel = slot.channel if j == 0 else f"{slot.channel}_b1"
            out.append([unit.name, unit.n_params, channel, rank, v.value_read, v.value])
    return out


__all__ = ["DetectResult", "binom_tail_score", "detect", "registry_decoys"]
