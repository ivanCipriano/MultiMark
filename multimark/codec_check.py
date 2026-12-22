"""Check of the matrices of the compact code before adopting ``dmin4``.

Adoption criterion: at 4 and 5 erasures the unique decoding of ``dmin4`` must not be lower than that
of the random matrix by more than 0.02 (``adopt_dmin4``). For ``f`` erasures chosen at random among
the ``B`` positions (and, for the errors, one wrong vote in one of the ``B − f`` remaining
positions), the columns of
``H = [Pᵀ | I]`` give:

- **unique decoding**: the erased columns are linearly independent (rank ``f``); it is the
  ``ok`` outcome of ``codec.decode_erasures`` with ``e = 0``;
- **wrong message with e = 1** (error in position ``j``): the erased columns are independent and
  column ``j`` lies in their span. The solution is then unique and equals ``cw + e_j + e_S``
  (``S`` = the erasures that represent column ``j``); the message is wrong if ``{j} ∪ S``
  touches a bit of the message. If column ``j`` is not in the span, the outcome is
  ``inconsistent``; if the erased columns are dependent, there is no message.

The enumeration is exact for ``f ≤ 5``; for ``6 ≤ f ≤ 8`` it uses ``samples`` random cases with
a fixed seed. Since phase P8 of the benchmark (message lengths from 4 to 24 bits), with
``B < 9`` the rows stop at ``f = B − 1``.

Attributes:
    EXACT_MAX_F: Largest number of erasures enumerated exactly.
    SAMPLED_F: Numbers of erasures estimated by sampling.
    ADOPTION_F: Numbers of erasures compared by the adoption criterion of ``dmin4``.
    ADOPTION_MARGIN: Largest loss of unique decoding allowed to ``dmin4`` by the criterion.
"""

from __future__ import annotations

import itertools
import random
from dataclasses import dataclass
from math import comb
from typing import Optional

from multimark.codec import _seed, codeword_length, n_parity, parity_matrix

EXACT_MAX_F = 5
SAMPLED_F = (6, 7, 8)
ADOPTION_F = (4, 5)
ADOPTION_MARGIN = 0.02
_SAMPLE_LABEL = b"multimark-codec-matrices-check-v1"


def columns(message_bits: int, t: int, matrix: str, parity_bits: Optional[int] = None) -> list[int]:
    """Returns the columns of ``H = [Pᵀ | I]`` as integers.

    Args:
        message_bits: Number of bits of the message.
        t: Parameter ``t`` of the compact code.
        matrix: Construction of ``P``, one of ``codec.ALL_MATRICES``.
        parity_bits: Explicit number of parity bits, or ``None`` for ``4t``.

    Returns:
        ``B`` integers of ``4t`` (or ``parity_bits``) bits, where bit ``j`` is parity ``j``: first
        the columns of the message bits, then those of the parity bits.
    """
    rows = parity_matrix(message_bits, t, matrix, parity_bits)
    cols = [sum(bit << j for j, bit in enumerate(row)) for row in rows]
    return cols + [1 << j for j in range(n_parity(t, parity_bits))]


def _basis(cols: list[int], erased: tuple[int, ...]) -> Optional[dict[int, tuple[int, int]]]:
    """Builds an echelon basis of the erased columns.

    Args:
        cols: Columns of ``H`` as integers.
        erased: Erased positions.

    Returns:
        A map from leading bit to ``(vector, positions)``, where ``positions`` is the bitmask of the
        erased columns whose sum is ``vector``; ``None`` if the columns are dependent.
    """
    basis: dict[int, tuple[int, int]] = {}
    for pos in erased:
        vec, used = cols[pos], 1 << pos
        while vec:
            lead = vec.bit_length() - 1
            if lead not in basis:
                break
            bvec, bused = basis[lead]
            vec ^= bvec
            used ^= bused
        if not vec:
            return None
        basis[vec.bit_length() - 1] = (vec, used)
    return basis


def _represent(basis: dict[int, tuple[int, int]], vec: int) -> Optional[int]:
    """Writes a vector as a sum of erased columns.

    Args:
        basis: Echelon basis from ``_basis``.
        vec: Vector to represent.

    Returns:
        The bitmask of the positions whose columns sum to ``vec``, or ``None`` if ``vec`` is outside
        their span.
    """
    used = 0
    while vec:
        lead = vec.bit_length() - 1
        if lead not in basis:
            return None
        bvec, bused = basis[lead]
        vec ^= bvec
        used ^= bused
    return used


def classify(cols: list[int], message_bits: int, erased: tuple[int, ...], error: int) -> str:
    """Classifies the decoding with a set of erasures and at most one error.

    Args:
        cols: Columns of ``H`` as integers.
        message_bits: Number of bits of the message.
        erased: Erased positions.
        error: Position of the wrong vote, or ``-1`` for no error.

    Returns:
        With no error, ``"ok"`` or ``"ambiguous"``. With an error: ``"ambiguous_or_inconsistent"``
        if the erased columns are dependent, ``"inconsistent"`` if the error column is outside
        their span, otherwise ``"wrong"`` if the decoded message differs from the right one and
        ``"ok"`` if it does not.
    """
    basis = _basis(cols, erased)
    if error < 0:
        return "ambiguous" if basis is None else "ok"
    if basis is None:
        return "ambiguous_or_inconsistent"
    rep = _represent(basis, cols[error])
    if rep is None:
        return "inconsistent"
    flipped = rep | (1 << error)
    return "wrong" if flipped & ((1 << message_bits) - 1) else "ok"


@dataclass
class Row:
    """One row of the analysis of a matrix, for a number of erasures.

    Attributes:
        f: Number of erasures.
        exact: ``True`` for an exact enumeration, ``False`` for a sampled estimate.
        p_unique: Fraction of the erasure sets with a unique decoding.
        p_wrong_e1: Fraction of the cases with one error that decode to a wrong message.
        n: Number of erasure sets enumerated, or of samples.
    """
    f: int
    exact: bool
    p_unique: float
    p_wrong_e1: float
    n: int


def analyse(
    message_bits: int,
    t: int,
    matrix: str,
    samples: int = 10**6,
    parity_bits: Optional[int] = None,
) -> list[Row]:
    """Analyses unique decoding and wrong messages for every number of erasures.

    For each ``f`` from 0 to ``min(8, B − 1)``: exact enumeration of all the erasure sets (and of
    all the error positions among the ``B − f`` remaining ones) when ``f ≤ 5``, otherwise
    ``samples`` random draws of ``f + 1`` positions, the last one being the error. Since phase P8,
    at most ``B − 1`` erasures, because every case also needs an error position; with ``B ≥ 9``
    the limit stays 8.

    Args:
        message_bits: Number of bits of the message.
        t: Parameter ``t`` of the compact code.
        matrix: Construction of ``P``, one of ``codec.ALL_MATRICES``.
        samples: Number of random cases for each sampled ``f``.
        parity_bits: Explicit number of parity bits, or ``None`` for ``4t``.

    Returns:
        One ``Row`` per number of erasures, in increasing order. The random draws use a seed
        derived from the matrix name and ``f``.
    """
    cols = columns(message_bits, t, matrix, parity_bits)
    b = codeword_length(message_bits, t, parity_bits)
    rows: list[Row] = []
    for f in range(0, min(SAMPLED_F[-1], b - 1) + 1):
        if f <= EXACT_MAX_F:
            unique = wrong = 0
            for erased in itertools.combinations(range(b), f):
                basis = _basis(cols, erased)
                if basis is None:
                    continue
                unique += 1
                for j in range(b):
                    if j in erased:
                        continue
                    rep = _represent(basis, cols[j])
                    if rep is not None and (rep | (1 << j)) & ((1 << message_bits) - 1):
                        wrong += 1
            n_sets = comb(b, f)
            rows.append(Row(f, True, unique / n_sets, wrong / (n_sets * (b - f)), n_sets))
            continue
        rng = random.Random(_seed(_SAMPLE_LABEL + f"|{matrix}|{f}".encode()))
        unique = wrong = 0
        for _ in range(samples):
            positions = rng.sample(range(b), f + 1)
            erased, j = tuple(positions[:f]), positions[f]
            basis = _basis(cols, erased)
            if basis is None:
                continue
            unique += 1
            rep = _represent(basis, cols[j])
            if rep is not None and (rep | (1 << j)) & ((1 << message_bits) - 1):
                wrong += 1
        rows.append(Row(f, False, unique / samples, wrong / samples, samples))
    return rows


def minimum_distance(
    message_bits: int, t: int, matrix: str, parity_bits: Optional[int] = None
) -> int:
    """Computes the minimum weight of the nonzero codewords.

    The messages of weight 1 to 4 are enumerated, so the result is exact up to distance 5.

    Args:
        message_bits: Number of bits of the message.
        t: Parameter ``t`` of the compact code.
        matrix: Construction of ``P``, one of ``codec.ALL_MATRICES``.
        parity_bits: Explicit number of parity bits, or ``None`` for ``4t``.

    Returns:
        The smallest weight found, at most ``B``.
    """
    cols = columns(message_bits, t, matrix, parity_bits)
    best = codeword_length(message_bits, t, parity_bits)
    for w in range(1, 5):
        for pos in itertools.combinations(range(message_bits), w):
            syn = 0
            for p in pos:
                syn ^= cols[p]
            best = min(best, w + bin(syn).count("1"))
    return best


def adopt_dmin4(random_rows: list[Row], dmin4_rows: list[Row]) -> bool:
    """Applies the adoption criterion of ``dmin4``.

    Args:
        random_rows: Analysis of the random matrix.
        dmin4_rows: Analysis of the ``dmin4`` matrix.

    Returns:
        ``True`` if, at ``f = 4`` and ``f = 5``, the unique decoding of ``dmin4`` is not lower than
        that of the random matrix by more than 0.02.
    """
    r = {row.f: row for row in random_rows}
    d = {row.f: row for row in dmin4_rows}
    return all(d[f].p_unique >= r[f].p_unique - ADOPTION_MARGIN for f in ADOPTION_F)
