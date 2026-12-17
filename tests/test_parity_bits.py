"""P8: free number of parity bits (``parity_bits``) and the ``maxdist`` matrix.

The five pairs (message ``m``, parity bits ``p``, matrix) are those decided by Ivan for P8;
``m = 24``/``p = 8``/``dmin4`` is P6. With ``parity_bits = None`` everything stays as before (see
also ``test_golden_embed_detect.py``).

Attributes:
    P8_PAIRS: The five P8 pairs as ``(m, p, matrix, d)``, where ``d`` is the exact minimum
        distance computed with ``codec_check.minimum_distance``.
    PROGRAMS: Golden programs; the tests use the long CodeNet ones.
    KEY: Watermark key, fixed and used only by the tests.
    T_ANY: Value of ``t`` passed when ``parity_bits`` is given (then ``t`` does not matter).
    ANALYSE_P6_BEFORE: Values of ``analyse(24, 2, "dmin4", samples=2000)`` produced by the code
        before the fix for codewords shorter than 9 bits (commit ``b959850``), as
        ``(f, exact, p_unique, p_wrong_e1, n)``.
"""

from __future__ import annotations

import itertools
import json
import random
from pathlib import Path
from typing import Any

import pytest

from multimark.codec import (
    ALL_MATRICES,
    ERASURE,
    MATRICES,
    codeword_length,
    decode_erasures,
    encode,
    matrix_digest,
    parity_matrix,
)
from multimark.codec_check import analyse, minimum_distance
from multimark.config import T_VALUES, Config, multimark_base
from multimark.detect import detect
from multimark.embed import embed
from multimark.synthetic import generate

P8_PAIRS = [
    (4, 2, "maxdist", 2),
    (8, 4, "maxdist", 3),
    (12, 6, "dmin4", 4),
    (16, 8, "dmin4", 4),
    (20, 8, "dmin4", 4),
]
PROGRAMS = Path(__file__).parent / "fixtures" / "golden_programs.jsonl"
KEY = 0x0DDC0FFEE2026
T_ANY = 2


def _messages(m: int, n: int, seed: int) -> list[list[int]]:
    """Returns random messages.

    Args:
        m: Number of bits of each message.
        n: Number of messages.
        seed: Seed of the random generator.

    Returns:
        ``n`` messages of ``m`` bits.
    """
    rng = random.Random(seed)
    return [[rng.getrandbits(1) for _ in range(m)] for _ in range(n)]


def _long_programs() -> list[str]:
    """Returns the code of the CodeNet programs among the golden programs."""
    rows = [json.loads(line) for line in PROGRAMS.read_text(encoding="utf-8").splitlines()]
    return [r["code"] for r in rows if r["program_id"].startswith("codenet/")]


def test_parity_none_equals_4t() -> None:
    """Checks that ``parity_bits = 4t`` gives the same matrices, codewords and decoding as ``None``.

    The pair ``dmin4`` with ``t = 8`` is skipped: it was already an error (``NotImplementedError``)
    before P8.
    """
    for matrix in MATRICES:
        for t in T_VALUES:
            if matrix == "dmin4" and t == 8:
                continue
            p = 4 * t
            assert matrix_digest(24, t, matrix) == matrix_digest(24, t, matrix, parity_bits=p)
            assert parity_matrix(24, t, matrix) == parity_matrix(24, t, matrix, parity_bits=p)
            assert codeword_length(24, t) == codeword_length(24, t, parity_bits=p)
            for msg in _messages(24, 5, seed=t):
                cw = encode(msg, t, matrix)
                assert cw == encode(msg, t, matrix, parity_bits=p)
                tally = [ERASURE if i % 7 == 0 else v for i, v in enumerate(cw)]
                assert decode_erasures(tally, 24, t, matrix) == decode_erasures(
                    tally, 24, t, matrix, parity_bits=p
                )
    assert Config().n_parity == 8 and Config().codeword_length == 32


def test_maxdist_equals_dmin4_when_enough() -> None:
    """Checks that ``maxdist`` equals ``dmin4`` when there are enough rows of odd weight >= 3."""
    for p in range(4, 9):
        for m in range(1, 2 ** (p - 1) - p + 1):
            assert parity_matrix(m, T_ANY, "maxdist", parity_bits=p) == parity_matrix(
                m, T_ANY, "dmin4", parity_bits=p
            ), (m, p)


def test_all_matrices() -> None:
    """Checks the list of matrices, ``maxdist`` without parity bits and an unknown matrix."""
    assert ALL_MATRICES == ("random", "dmin4", "maxdist")
    assert parity_matrix(5, T_ANY, "maxdist", parity_bits=0) == [[] for _ in range(5)]
    with pytest.raises(ValueError):
        parity_matrix(5, T_ANY, "other", parity_bits=3)


@pytest.mark.parametrize(("m", "p", "matrix", "d"), P8_PAIRS)
def test_p8_minimum_distance(m: int, p: int, matrix: str, d: int) -> None:
    """Checks the minimum distance of a P8 pair.

    Args:
        m: Number of message bits.
        p: Number of parity bits.
        matrix: Code matrix.
        d: Expected minimum distance (at least 4 for ``dmin4``).
    """
    assert minimum_distance(m, T_ANY, matrix, parity_bits=p) == d
    if matrix == "dmin4":
        assert d >= 4


@pytest.mark.parametrize(("m", "p", "matrix", "d"), P8_PAIRS)
def test_p8_erasures_recoverable(m: int, p: int, matrix: str, d: int) -> None:
    """Checks which sets of erasures a P8 pair decodes.

    Every set of at most ``d - 1`` erasures decodes to the right message; ``d`` erasures on the
    support of a codeword of minimum weight give ``ambiguous``.

    Args:
        m: Number of message bits.
        p: Number of parity bits.
        matrix: Code matrix.
        d: Minimum distance of the pair.
    """
    b = m + p
    for msg in _messages(m, 3, seed=m * 100 + p):
        cw = encode(msg, T_ANY, matrix, parity_bits=p)
        assert len(cw) == b
        for f in range(d):
            for erased in itertools.combinations(range(b), f):
                tally = [ERASURE if i in erased else v for i, v in enumerate(cw)]
                assert decode_erasures(tally, m, T_ANY, matrix, parity_bits=p) == (msg, "ok")
    support = None
    for w in range(1, 5):
        for pos in itertools.combinations(range(m), w):
            word = encode([1 if i in pos else 0 for i in range(m)], T_ANY, matrix, parity_bits=p)
            if sum(word) == d:
                support = [i for i, v in enumerate(word) if v]
                break
        if support is not None:
            break
    assert support is not None
    tally = [ERASURE if i in support else 0 for i in range(b)]
    assert decode_erasures(tally, m, T_ANY, matrix, parity_bits=p) == (None, "ambiguous")


@pytest.mark.parametrize("variant", ["V2", "V0"])
@pytest.mark.parametrize(("m", "p", "matrix", "d"), P8_PAIRS)
def test_p8_roundtrip(m: int, p: int, matrix: str, d: int, variant: str) -> None:
    """Checks embedding and detection with a P8 pair.

    On synthetic fragments with many sites (114-248) the coverage is complete and the message
    is exact. On the CodeNet programs (3-36 sites) the same rules hold, but the coverage is rarely
    complete: the status is ``OK`` whenever there are at least ``m + p`` sites, and a decoded
    message is always right.

    Args:
        m: Number of message bits.
        p: Number of parity bits.
        matrix: Code matrix.
        d: Minimum distance of the pair (not used).
        variant: Names variant (``V2`` with names, ``V0`` without).
    """
    cfg = multimark_base().with_(
        message_bits=m, parity_bits=p, code_matrix=matrix, names_variant=variant
    )
    assert cfg.codeword_length == m + p
    for s in range(3):
        msg = "".join(map(str, _messages(m, 1, seed=2000 + s)[0]))
        e = embed(generate(500 + s, 120), msg, KEY, cfg)
        assert e.status == "OK" and e.extra["codeword_length"] == m + p
        r = detect(e.code, msg, KEY, cfg, registry_sizes=(1,))
        assert r.status == "OK" and r.extra["agreement"] == r.extra["n_votes"]
        assert r.extra["n_erasures"] == 0 and r.extra["decode_status"] == "ok"
        assert r.decoded_message == msg
    for i, code in enumerate(_long_programs()):
        msg = "".join(map(str, _messages(m, 1, seed=1000 + i)[0]))
        e = embed(code, msg, KEY, cfg)
        assert e.status in ("OK", "PARTIAL"), e.reason
        assert e.extra["codeword_length"] == m + p
        if e.extra["n_sites"] >= m + p:
            assert e.status == "OK"
        r = detect(e.code, msg, KEY, cfg, registry_sizes=(1,))
        assert r.status == "OK"
        assert r.extra["agreement"] == r.extra["n_votes"]
        if r.extra["decode_status"] == "ok":
            assert r.decoded_message == msg


def test_parity_bits_validation() -> None:
    """Checks the validation of ``parity_bits`` in ``Config``.

    With 8 rows and 4 parity bits ``dmin4`` is rejected: there are only ``2^3 - 4 = 4`` vectors of
    odd weight >= 3. With ``None`` there is no new check: as before P8, the configuration is built
    and fails only when used.
    """
    bad: list[Any] = [-1, 17, True, "4", 2.0]
    for value in bad:
        with pytest.raises(ValueError):
            Config(parity_bits=value)
    with pytest.raises(ValueError):
        Config(message_bits=8, parity_bits=4, code_matrix="dmin4")
    for p in range(17):
        assert Config(parity_bits=p, code_matrix="maxdist").n_parity == p
        assert Config(parity_bits=p, code_matrix="random").codeword_length == 24 + p
    with pytest.raises(ValueError):
        Config(code_matrix="nope")
    cfg = Config(t=8, code_matrix="dmin4")
    assert cfg.parity_bits is None and cfg.codeword_length == 56


def test_parity_bits_overrides_t() -> None:
    """Checks that ``parity_bits`` overrides ``t``.

    Embedding and detection with ``t = 4, parity_bits = 8`` are identical to those of ``t = 2``
    (8 parity bits).
    """
    cfg = Config(t=4, parity_bits=8)
    assert cfg.n_parity == 8 and cfg.codeword_length == 32
    for msg in _messages(24, 5, seed=3):
        assert encode(msg, 4, "dmin4", parity_bits=8) == encode(msg, 2, "dmin4")
        assert encode(msg, 0, "random", parity_bits=12) == encode(msg, 3, "random")
    code = _long_programs()[0]
    text = "101100111000111100001010"
    a = embed(code, text, KEY, Config(t=2))
    b = embed(code, text, KEY, Config(t=4, parity_bits=8))
    assert (a.code, a.status, a.extra) == (b.code, b.status, b.extra)
    ra = detect(a.code, text, KEY, Config(t=2), registry_sizes=(1,))
    rb = detect(b.code, text, KEY, Config(t=4, parity_bits=8), registry_sizes=(1,))
    assert (ra.score, ra.extra, ra.decoded_message) == (rb.score, rb.extra, rb.decoded_message)


def test_analyse_small_codeword() -> None:
    """Checks ``analyse`` on codewords shorter than 9 bits.

    With ``B < 9`` ``analyse`` stops at ``f = B - 1`` and agrees with the full enumeration of the
    erasures decoded by ``decode_erasures`` (``m = 4``, ``p = 2``, ``maxdist``: ``B = 6``); the
    values are those of the report. With ``B = 3`` the rows go up to ``f = 2``, without errors.
    """
    m, p, b = 4, 2, 6
    rows = analyse(m, T_ANY, "maxdist", samples=1000, parity_bits=p)
    assert [r.f for r in rows] == list(range(b)) and all(r.exact for r in rows)
    msg = [1, 0, 1, 1]
    cw = encode(msg, T_ANY, "maxdist", parity_bits=p)
    for r in rows:
        sets = list(itertools.combinations(range(b), r.f))
        ok = sum(
            decode_erasures(
                [ERASURE if i in e else v for i, v in enumerate(cw)],
                m, T_ANY, "maxdist", parity_bits=p,
            ) == (msg, "ok")
            for e in sets
        )  # fmt: skip
        assert r.n == len(sets) and r.p_unique == ok / len(sets), r.f
    assert [r.p_unique for r in rows] == [1.0, 1.0, 11 / 15, 0.0, 0.0, 0.0]
    assert [r.f for r in analyse(2, T_ANY, "maxdist", samples=10, parity_bits=1)] == [0, 1, 2]


ANALYSE_P6_BEFORE = [
    (0, True, 1.0, 0.0, 1),
    (1, True, 1.0, 0.0, 32),
    (2, True, 1.0, 0.0, 496),
    (3, True, 1.0, 0.007897664071190212, 4960),
    (4, True, 0.9921023359288098, 0.03159065628476085, 35960),
    (5, True, 0.9605116796440489, 0.08492571110757985, 201376),
    (6, False, 0.873, 0.1985, 2000),
    (7, False, 0.673, 0.31, 2000),
    (8, False, 0.367, 0.367, 2000),
]


def test_analyse_p6_unchanged() -> None:
    """Checks that ``analyse`` gives for P6 the values of ``ANALYSE_P6_BEFORE``."""
    rows = analyse(24, 2, "dmin4", samples=2000)
    assert [(r.f, r.exact, r.p_unique, r.p_wrong_e1, r.n) for r in rows] == ANALYSE_P6_BEFORE
