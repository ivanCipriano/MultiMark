"""Message, 6-bit alphabet and compact code (§3.7–3.8 of ``PIPELINE_metodo.md``).

``PIPELINE_metodo.md`` is the specification of the method; the page numbers refer to the MCSS
paper (Choi, Gao, Duan, *Multi-Channel Spread-Spectrum*, arXiv 2607.06009v1).

- Alphabet of MCSS (pp. 4–5): a–z 0–25, A–Z 26–51, 0–9 52–61, ``_`` 62, padding 63.
- Systematic linear code over GF(2): ``cw = m ∥ m·P``, where ``P`` is a ``message_bits × 4t``
  matrix with random entries from
  ``random.Random(int.from_bytes(sha256(b"posthoc-compact-code-v1")[:8]))``, read row by row;
  ``B = message_bits + 4t``. The matrix of the paper is not known (its seed is not published,
  p. 3): this one has the same construction and its own seed (deviation MD7 from the paper,
  listed in ``docs/mcss_deviations.md``).
- **Matrix per profile** (``code.matrix``, added in version 1.2.2 of the specification,
  deviation MD18): ``random`` is the construction above (``mcss``); the rows of ``dmin4`` are
  ``message_bits`` distinct vectors of ``4t`` bits with odd weight ≥ 3, drawn with
  ``random.Random(seed).sample`` from the sorted list of all such vectors (seed from the first 8
  bytes of ``sha256(b"multimark-compact-code-dmin4-v1")``). Every nonzero codeword then has an
  even weight ≥ 4: minimum distance 4 (a shortened extended Hamming code). The list is sorted
  by integer value, with the first bit of the row as the most significant bit (lexicographic
  order of the bit tuples).
- Erasure-only decoding (Theorem 5.2 of MCSS, p. 7): the bits decided by the vote are known; the
  erased positions are found by solving ``H · cw = 0`` (``H = [Pᵀ | I]``) with Gaussian
  elimination over GF(2). A unique solution gives the message; none gives ``inconsistent``;
  more than one gives ``ambiguous``. There is no error correction.
- **Free number of parity bits** (``parity_bits``, added for phase P8 of the benchmark, the
  experiments on message lengths from 4 to 24 bits): every function that takes ``t`` also
  takes ``parity_bits`` last; with ``None`` there are ``4t`` parity bits (the behaviour of phase
  P6, identical byte for byte), otherwise ``parity_bits`` takes precedence over ``t``.
- **Matrix ``maxdist``** (phase P8, only in ``ALL_MATRICES``): the highest distance that the
  three constructions can give for ``m`` rows and ``p`` parity bits. If the vectors of odd
  weight ≥ 3 are enough (``m ≤ 2^(p−1) − p``) it is the same matrix as ``dmin4`` (same call,
  distance ≥ 4); otherwise, if the distinct vectors of weight ≥ 2 are enough
  (``m ≤ 2^p − 1 − p``), ``m`` of them are drawn with ``random.Random(seed_d3).sample`` from
  their sorted list (distance 3); otherwise the sorted list of the ``2^p − 1`` nonzero vectors
  is shuffled with ``random.Random(seed_d2).shuffle`` and repeated cyclically up to ``m`` rows
  (distance 2). The seeds come from the first 8 bytes of the ``sha256`` of their own labels, so
  the sequences of ``random`` and ``dmin4`` do not change.

Attributes:
    ERASURE: Value of the vote for a bit with no decision (a tie or no vote).
    DECODE_STATUSES: Possible statuses of ``decode_erasures``.
    ALPHABET: The 63 characters of the 6-bit alphabet, in code order.
    PAD: Code of the padding symbol.
    MATRICES: Values of ``code.matrix`` of version 1.2.2 of the specification; the demo
        ``cli/codec_matrices.py`` iterates over them.
    ALL_MATRICES: All the matrices accepted by ``Config`` and ``_matrix`` (phase P8);
        ``maxdist`` is kept out of ``MATRICES`` so that the demo does not change.
"""

from __future__ import annotations

import hashlib
import random
from collections.abc import Sequence
from functools import cache
from typing import Optional

ERASURE = -1

DECODE_STATUSES = ("ok", "inconsistent", "ambiguous")

ALPHABET = (
    "abcdefghijklmnopqrstuvwxyz" "ABCDEFGHIJKLMNOPQRSTUVWXYZ" "0123456789" "_"
)  # fmt: skip
PAD = 63
_SEED_LABEL = b"posthoc-compact-code-v1"
_DMIN4_SEED_LABEL = b"multimark-compact-code-dmin4-v1"
_MAXDIST_D3_SEED_LABEL = b"multimark-compact-code-maxdist-d3-v1"
_MAXDIST_D2_SEED_LABEL = b"multimark-compact-code-maxdist-d2-v1"
MATRICES = ("random", "dmin4")
ALL_MATRICES = (*MATRICES, "maxdist")
_DMIN4_MAX_PARITY = 16


def n_parity(t: int, parity_bits: Optional[int] = None) -> int:
    """Returns the number of parity bits.

    Args:
        t: Parameter ``t`` of the compact code.
        parity_bits: Explicit number of parity bits, or ``None``.

    Returns:
        ``4t`` if ``parity_bits`` is ``None``, otherwise ``parity_bits`` (which takes precedence
        over ``t``).
    """
    return 4 * t if parity_bits is None else parity_bits


def codeword_length(message_bits: int, t: int, parity_bits: Optional[int] = None) -> int:
    """Returns the codeword length ``B``.

    Args:
        message_bits: Number of bits of the message.
        t: Parameter ``t`` of the compact code.
        parity_bits: Explicit number of parity bits, or ``None`` for ``4t``.

    Returns:
        ``message_bits + 4t``, or ``message_bits + parity_bits``.
    """
    return message_bits + n_parity(t, parity_bits)


def text_to_bits(text: str, n_chars: Optional[int] = None) -> list[int]:
    """Converts a text into bits, 6 per character, most significant bit first.

    Only for the demonstrator: the benchmark works with bits.

    Args:
        text: Characters of ``ALPHABET``.
        n_chars: If given, the text is padded with the padding symbol 63 up to this many characters.

    Returns:
        The bits of the text.

    Raises:
        ValueError: If ``text`` is longer than ``n_chars``, or contains a character outside the
            alphabet.
    """
    if n_chars is not None:
        if len(text) > n_chars:
            raise ValueError(f"text longer than {n_chars} characters")
    bits: list[int] = []
    codes = [ALPHABET.index(c) if c in ALPHABET else _bad_char(c) for c in text]
    if n_chars is not None:
        codes += [PAD] * (n_chars - len(text))
    for code in codes:
        bits.extend((code >> (5 - i)) & 1 for i in range(6))
    return bits


def _bad_char(c: str) -> int:
    """Raises the error for a character outside the alphabet.

    Args:
        c: The character.

    Raises:
        ValueError: Always.
    """
    raise ValueError(f"character {c!r} not in the 6-bit alphabet")


def bits_to_text(bits: Sequence[int]) -> str:
    """Converts bits into a text, dropping the padding symbol.

    Args:
        bits: Bits, 6 per character, most significant bit first.

    Returns:
        The decoded text.

    Raises:
        ValueError: If the number of bits is not a multiple of 6.
    """
    if len(bits) % 6:
        raise ValueError("bit length must be a multiple of 6")
    out = []
    for i in range(0, len(bits), 6):
        code = 0
        for b in bits[i : i + 6]:
            code = (code << 1) | (b & 1)
        if code != PAD:
            out.append(ALPHABET[code])
    return "".join(out)


def _seed(label: bytes) -> int:
    """Returns the first 8 bytes of the SHA-256 of a label, as a big-endian integer.

    Args:
        label: Label of the random sequence.

    Returns:
        The seed for ``random.Random``.
    """
    return int.from_bytes(hashlib.sha256(label).digest()[:8], "big")


def dmin4_candidates(n_parity: int) -> list[tuple[int, ...]]:
    """Lists the vectors of ``n_parity`` bits with odd weight ≥ 3, in sorted order.

    Args:
        n_parity: Number of parity bits (bits per vector).

    Returns:
        The vectors as tuples of bits, sorted by integer value with the first bit as the most
        significant one (120 vectors for 8 bits).

    Raises:
        NotImplementedError: If ``n_parity`` is above 16: §3.8 of the specification defines
            ``dmin4`` for ``t = 2``, and for ``t = 8`` the list (about ``2^31`` vectors) cannot be
            enumerated.
    """
    if n_parity > _DMIN4_MAX_PARITY:
        raise NotImplementedError(f"code.matrix=dmin4 is not defined for {n_parity} parity bits")
    out = []
    for value in range(2**n_parity):
        vec = tuple((value >> (n_parity - 1 - i)) & 1 for i in range(n_parity))
        weight = sum(vec)
        if weight >= 3 and weight % 2 == 1:
            out.append(vec)
    return out


def _sorted_vectors(n_parity: int, min_weight: int) -> list[tuple[int, ...]]:
    """Lists the vectors of ``n_parity`` bits with weight ≥ ``min_weight``, in sorted order.

    Args:
        n_parity: Number of bits per vector.
        min_weight: Minimum number of ones.

    Returns:
        The vectors as tuples of bits, sorted with the first bit as the most significant one.
    """
    out = []
    for value in range(2**n_parity):
        vec = tuple((value >> (n_parity - 1 - i)) & 1 for i in range(n_parity))
        if sum(vec) >= min_weight:
            out.append(vec)
    return out


def _maxdist(message_bits: int, n_parity: int) -> tuple[tuple[int, ...], ...]:
    """Builds the rows of the ``maxdist`` matrix (see the module docstring).

    Args:
        message_bits: Number of rows.
        n_parity: Number of parity bits (length of each row).

    Returns:
        ``message_bits`` rows: those of ``dmin4`` (distance ≥ 4) when enough vectors of odd weight
        ≥ 3 exist, otherwise distinct vectors of weight ≥ 2 (distance 3), otherwise the nonzero
        vectors repeated cyclically (distance 2). With no parity bits, empty rows.

    Raises:
        NotImplementedError: If ``n_parity`` is above 16.
    """
    if n_parity == 0:
        return tuple(() for _ in range(message_bits))
    if n_parity > _DMIN4_MAX_PARITY:
        raise NotImplementedError(f"code.matrix=maxdist is not defined for {n_parity} parity bits")
    if len(dmin4_candidates(n_parity)) >= message_bits:
        return _matrix(message_bits, n_parity, "dmin4")
    pool = _sorted_vectors(n_parity, 2)
    if len(pool) >= message_bits:
        return tuple(random.Random(_seed(_MAXDIST_D3_SEED_LABEL)).sample(pool, message_bits))
    nonzero = _sorted_vectors(n_parity, 1)
    random.Random(_seed(_MAXDIST_D2_SEED_LABEL)).shuffle(nonzero)
    return tuple(nonzero[i % len(nonzero)] for i in range(message_bits))


@cache
def _matrix(
    message_bits: int, n_parity: int, matrix: str = "random"
) -> tuple[tuple[int, ...], ...]:
    """Builds the parity matrix ``P`` of the compact code, with a cache.

    Args:
        message_bits: Number of rows.
        n_parity: Number of parity bits (length of each row).
        matrix: Construction, one of ``ALL_MATRICES``.

    Returns:
        The rows of ``P`` as tuples of bits. ``random`` draws every entry with ``getrandbits(1)``
        row by row; ``dmin4`` with no parity bits gives the same empty rows as ``random``.

    Raises:
        ValueError: If ``matrix`` is unknown, or if ``dmin4`` has fewer vectors than rows.
        NotImplementedError: If the sorted list of ``dmin4`` or ``maxdist`` cannot be enumerated
            for ``n_parity``.
    """
    if matrix not in ALL_MATRICES:
        raise ValueError(f"code.matrix must be one of {ALL_MATRICES}: {matrix!r}")
    if matrix == "maxdist":
        return _maxdist(message_bits, n_parity)
    if matrix == "dmin4" and n_parity > 0:
        pool = dmin4_candidates(n_parity)
        if len(pool) < message_bits:
            raise ValueError(f"dmin4 needs {message_bits} rows, only {len(pool)} vectors")
        return tuple(random.Random(_seed(_DMIN4_SEED_LABEL)).sample(pool, message_bits))
    rng = random.Random(_seed(_SEED_LABEL))
    return tuple(tuple(rng.getrandbits(1) for _ in range(n_parity)) for _ in range(message_bits))


def check_matrix(message_bits: int, n_parity_bits: int, matrix: str) -> None:
    """Checks that a matrix can be built (phase P8).

    Args:
        message_bits: Number of rows.
        n_parity_bits: Number of parity bits.
        matrix: Construction, one of ``ALL_MATRICES``.

    Raises:
        ValueError: If the matrix cannot be built, for example ``dmin4`` with
            ``2^(p−1) − p < message_bits``, or a list that cannot be enumerated.
    """
    try:
        _matrix(message_bits, n_parity_bits, matrix)
    except NotImplementedError as exc:
        raise ValueError(str(exc)) from None


def parity_matrix(
    message_bits: int, t: int, matrix: str = "random", parity_bits: Optional[int] = None
) -> list[list[int]]:
    """Returns the parity matrix ``P`` of the compact code.

    Args:
        message_bits: Number of rows.
        t: Parameter ``t`` of the compact code.
        matrix: Construction, one of ``ALL_MATRICES``.
        parity_bits: Explicit number of parity bits, or ``None`` for ``4t``.

    Returns:
        ``P`` as a list of rows (``message_bits × 4t``, or ``× parity_bits``).
    """
    return [list(row) for row in _matrix(message_bits, n_parity(t, parity_bits), matrix)]


def matrix_digest(
    message_bits: int, t: int, matrix: str = "random", parity_bits: Optional[int] = None
) -> str:
    """Returns the SHA-256 of a matrix, as a check value.

    The matrix is written as one line of ``0`` and ``1`` per row, lines joined with newlines.

    Args:
        message_bits: Number of rows.
        t: Parameter ``t`` of the compact code.
        matrix: Construction, one of ``ALL_MATRICES``.
        parity_bits: Explicit number of parity bits, or ``None`` for ``4t``.

    Returns:
        The hexadecimal digest.
    """
    rows = _matrix(message_bits, n_parity(t, parity_bits), matrix)
    text = "\n".join("".join(map(str, row)) for row in rows)
    return hashlib.sha256(text.encode("ascii")).hexdigest()


def _check_bits(bits: Sequence[int], name: str) -> None:
    """Checks that a sequence contains only bits.

    Args:
        bits: Values to check.
        name: Name of the argument, used in the error message.

    Raises:
        ValueError: If a value is not ``0`` or ``1``.
    """
    if any(b not in (0, 1) for b in bits):
        raise ValueError(f"{name} must contain only 0/1")


def encode(
    message: Sequence[int], t: int, matrix: str = "random", parity_bits: Optional[int] = None
) -> list[int]:
    """Encodes a message into the codeword ``cw = m ∥ m·P``.

    Args:
        message: Bits of the message.
        t: Parameter ``t`` of the compact code.
        matrix: Construction of ``P``, one of ``ALL_MATRICES``.
        parity_bits: Explicit number of parity bits, or ``None`` for ``4t``.

    Returns:
        The codeword of length ``B``: the message followed by the parity bits.

    Raises:
        ValueError: If ``message`` contains a value other than ``0`` or ``1``.
    """
    _check_bits(message, "message")
    p = n_parity(t, parity_bits)
    rows = _matrix(len(message), p, matrix)
    parity = [0] * p
    for bit, row in zip(message, rows):
        if bit:
            parity = [p ^ r for p, r in zip(parity, row)]
    return [*message, *parity]


def decode_erasures(
    tally: Sequence[int],
    message_bits: int,
    t: int,
    matrix: str = "random",
    parity_bits: Optional[int] = None,
) -> tuple[Optional[list[int]], str]:
    """Decodes a codeword with erasures only.

    The parity equations ``sum_i P[i][j]·cw[i] + cw[message_bits + j] = 0`` are written as
    bitmasks over the erased positions, with their constant term, and solved with Gaussian
    elimination over GF(2).

    Args:
        tally: ``B`` values, each ``0``, ``1`` or ``ERASURE``.
        message_bits: Number of bits of the message.
        t: Parameter ``t`` of the compact code.
        matrix: Construction of ``P``, one of ``ALL_MATRICES``.
        parity_bits: Explicit number of parity bits, or ``None`` for ``4t``.

    Returns:
        ``(message, "ok")`` if the solution is unique, ``(None, "inconsistent")`` if the known
        bits violate the parity equations, ``(None, "ambiguous")`` if the erasures leave more than
        one solution.

    Raises:
        ValueError: If ``tally`` does not have ``B`` entries, or contains a value other than ``0``,
            ``1`` and ``ERASURE``.
    """
    p = n_parity(t, parity_bits)
    b = codeword_length(message_bits, t, parity_bits)
    if len(tally) != b:
        raise ValueError(f"tally must have {b} entries")
    if any(v not in (0, 1, ERASURE) for v in tally):
        raise ValueError("tally entries must be 0, 1 or ERASURE")
    rows = _matrix(message_bits, p, matrix)
    unknown = [i for i, v in enumerate(tally) if v == ERASURE]
    col = {pos: k for k, pos in enumerate(unknown)}
    equations: list[tuple[int, int]] = []
    for j in range(p):
        mask, rhs = 0, 0
        positions = [i for i in range(message_bits) if rows[i][j]] + [message_bits + j]
        for pos in positions:
            if pos in col:
                mask |= 1 << col[pos]
            else:
                rhs ^= tally[pos]
        equations.append((mask, rhs))
    pivots: dict[int, tuple[int, int]] = {}
    for mask, rhs in equations:
        for bit, (pmask, prhs) in pivots.items():
            if mask >> bit & 1:
                mask ^= pmask
                rhs ^= prhs
        if mask == 0:
            if rhs:
                return None, "inconsistent"
            continue
        lead = mask.bit_length() - 1
        for bit in list(pivots):
            pmask, prhs = pivots[bit]
            if pmask >> lead & 1:
                pivots[bit] = (pmask ^ mask, prhs ^ rhs)
        pivots[lead] = (mask, rhs)
    if len(pivots) < len(unknown):
        return None, "ambiguous"
    cw = list(tally)
    for lead, (mask, rhs) in pivots.items():
        assert mask == 1 << lead
        cw[unknown[lead]] = rhs
    return cw[:message_bits], "ok"
