"""Limits of the erasure decoding with wrong votes (§3.8 [v1.2.2], MD18).

The section is that of ``PIPELINE_metodo.md``, the specification of the method, version 1.2.2;
MD18 is a deviation from the MCSS paper, listed in ``docs/mcss_deviations.md``.

``e`` = bits decided by the vote but wrong, ``f`` = erased bits, at the input of the decoder.
The decoding does not correct errors: with ``e > 0`` it can return a wrong message when a
codeword at distance ``<= e + f`` agrees with the known bits.

- matrix ``random`` (``mcss``): minimum distance 2 (the parity row of bit 12 has weight 1);
  guarantee: with ``e = 0`` never a wrong message;
- matrix ``dmin4`` (``multimark``): minimum distance 4; guarantees: with ``f <= 3`` the decoding
  always succeeds, with ``e + f <= 3`` never a wrong message, with ``e = 0`` never.

Attributes:
    T: Number of parity bits per group used by the tests (32-bit codewords for 24 bits).
    DMIN4_24_2_SHA256: Control value of the ``dmin4`` matrix for 24 bits and ``t = 2``.
"""

from __future__ import annotations

import itertools
import random

import pytest

from multimark.codec import (
    ERASURE,
    decode_erasures,
    dmin4_candidates,
    encode,
    matrix_digest,
    parity_matrix,
)
from multimark.codec_check import adopt_dmin4, analyse, classify, columns, minimum_distance

T = 2
DMIN4_24_2_SHA256 = "37732f1e4421fc6ec83a732397eb4892a4293be0bab4b000014795160cadb333"


def test_minimum_distances() -> None:
    """Checks the minimum distances of the two matrices and the weight-1 row of bit 12."""
    assert minimum_distance(24, T, "random") == 2
    assert parity_matrix(24, T)[12] == [0, 0, 0, 0, 1, 0, 0, 0]
    assert minimum_distance(24, T, "dmin4") == 4


def test_dmin4_matrix_construction() -> None:
    """Checks the construction of the ``dmin4`` matrix and its errors."""
    assert matrix_digest(24, T, "dmin4") == DMIN4_24_2_SHA256
    pool = dmin4_candidates(8)
    assert len(pool) == 120 and pool == sorted(pool)
    rows = [tuple(r) for r in parity_matrix(24, T, "dmin4")]
    assert len(set(rows)) == 24
    assert all(r in pool and sum(r) % 2 == 1 and sum(r) >= 3 for r in rows)
    assert parity_matrix(24, 0, "dmin4") == [[] for _ in range(24)]
    with pytest.raises(NotImplementedError):
        parity_matrix(24, 8, "dmin4")
    with pytest.raises(ValueError):
        parity_matrix(24, T, "other")


def test_case_424242_decoder_input() -> None:
    """Checks the decoder input of the selftest case that gives a wrong message.

    The case is fragment 424242 (23 statements, key 33782, random matrix): ``e = 1`` (position 30)
    and ``f = 6``.
    """
    msg = [random.Random(33782).getrandbits(1) for _ in range(24)]
    tally = encode(msg, T)
    tally[30] ^= 1
    for i in (0, 1, 3, 5, 6, 7):
        tally[i] = ERASURE
    decoded, status = decode_erasures(tally, 24, T)
    assert status == "ok" and decoded is not None and decoded != msg
    assert "".join(map(str, decoded)) == "101011111111111111111111"


def test_random_matrix_wrong_message_with_e1_f1() -> None:
    """Checks that with the random matrix ``e = 1`` and ``f = 1`` give a wrong message.

    The wrong bit is bit 12 and the erased one is parity bit 28; with ``dmin4`` the same input gives
    no message.
    """
    tally = encode([0] * 24, T)
    tally[12] = 1
    tally[28] = ERASURE
    decoded, status = decode_erasures(tally, 24, T)
    assert status == "ok" and decoded == [int(i == 12) for i in range(24)]
    tally = encode([0] * 24, T, "dmin4")
    tally[12] = 1
    tally[28] = ERASURE
    assert decode_erasures(tally, 24, T, "dmin4")[0] is None


def test_dmin4_up_to_three_erasures_always_decode() -> None:
    """Checks that with ``dmin4`` every set of at most three erasures decodes."""
    msg = [random.Random(1).getrandbits(1) for _ in range(24)]
    cw = encode(msg, T, "dmin4")
    for f in range(4):
        for erased in itertools.combinations(range(32), f):
            tally = list(cw)
            for i in erased:
                tally[i] = ERASURE
            assert decode_erasures(tally, 24, T, "dmin4") == (msg, "ok"), erased


def test_dmin4_never_wrong_with_e_plus_f_at_most_3() -> None:
    """Checks that with ``dmin4`` and ``e + f <= 3`` the decoder never gives a message."""
    msg = [random.Random(2).getrandbits(1) for _ in range(24)]
    cw = encode(msg, T, "dmin4")
    for e in (1, 2, 3):
        for f in range(0, 4 - e):
            for positions in itertools.combinations(range(32), e + f):
                for wrong in itertools.combinations(positions, e):
                    tally = list(cw)
                    for i in positions:
                        tally[i] = (cw[i] ^ 1) if i in wrong else ERASURE
                    decoded, _ = decode_erasures(tally, 24, T, "dmin4")
                    assert decoded is None, (wrong, positions)


@pytest.mark.parametrize("matrix", ["random", "dmin4"])
def test_no_wrong_message_without_errors(matrix: str) -> None:
    """Checks that without wrong bits the decoder never gives a wrong message.

    Args:
        matrix: Code matrix.
    """
    rng = random.Random(5)
    for _ in range(400):
        msg = [rng.getrandbits(1) for _ in range(24)]
        tally = encode(msg, T, matrix)
        for i in rng.sample(range(32), rng.randint(0, 12)):
            tally[i] = ERASURE
        decoded, status = decode_erasures(tally, 24, T, matrix)
        assert status in ("ok", "ambiguous") and (decoded is None or decoded == msg)


@pytest.mark.parametrize("matrix", ["random", "dmin4"])
def test_classify_matches_decoder(matrix: str) -> None:
    """Checks that ``classify`` predicts the outcome of the decoder.

    Args:
        matrix: Code matrix.
    """
    cols = columns(24, T, matrix)
    rng = random.Random(9)
    for _ in range(1500):
        msg = [rng.getrandbits(1) for _ in range(24)]
        cw = encode(msg, T, matrix)
        f = rng.randint(0, 8)
        positions = rng.sample(range(32), f + 1)
        erased, j = tuple(positions[:f]), positions[f] if rng.random() < 0.7 else -1
        tally = list(cw)
        for i in erased:
            tally[i] = ERASURE
        if j >= 0:
            tally[j] ^= 1
        decoded, status = decode_erasures(tally, 24, T, matrix)
        got = classify(cols, 24, erased, j)
        if got == "ok":
            assert decoded == msg
        elif got == "wrong":
            assert decoded is not None and decoded != msg
        else:
            assert decoded is None and status in ("inconsistent", "ambiguous")


def test_adoption_criterion_passes() -> None:
    """Checks that ``dmin4`` passes the adoption criterion and its guarantees on the samples."""
    r = analyse(24, T, "random", samples=2000)
    d = analyse(24, T, "dmin4", samples=2000)
    assert adopt_dmin4(r, d)
    by_f = {row.f: row for row in d}
    assert all(by_f[f].p_unique == 1.0 for f in range(4))
    assert by_f[1].p_wrong_e1 == by_f[2].p_wrong_e1 == 0.0
