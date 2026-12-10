"""P8: numero di bit di controllo libero (``parity_bits``) e matrice ``maxdist``.

Le cinque coppie (messaggio ``m``, bit di controllo ``p``, matrice) sono quelle decise da Ivan per
P8; ``m = 24``/``p = 8``/``dmin4`` è P6. Con ``parity_bits = None`` tutto resta come prima (vedi
anche ``test_golden_embed_detect.py``).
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

# (m, p, matrice, distanza minima esatta calcolata con codec_check.minimum_distance)
P8_PAIRS = [
    (4, 2, "maxdist", 2),
    (8, 4, "maxdist", 3),
    (12, 6, "dmin4", 4),
    (16, 8, "dmin4", 4),
    (20, 8, "dmin4", 4),
]
PROGRAMS = Path(__file__).parent / "fixtures" / "golden_programs.jsonl"
KEY = 0x0DDC0FFEE2026  # fissa, solo per i test
T_ANY = 2  # con parity_bits indicato t non conta


def _messages(m: int, n: int, seed: int) -> list[list[int]]:
    rng = random.Random(seed)
    return [[rng.getrandbits(1) for _ in range(m)] for _ in range(n)]


def _long_programs() -> list[str]:
    rows = [json.loads(line) for line in PROGRAMS.read_text(encoding="utf-8").splitlines()]
    return [r["code"] for r in rows if r["program_id"].startswith("codenet/")]


# ---------------------------------------------------------------------------- identità con None
def test_parity_none_equals_4t() -> None:
    for matrix in MATRICES:
        for t in T_VALUES:
            if matrix == "dmin4" and t == 8:
                continue  # già un errore (NotImplementedError) prima di P8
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
    for p in range(4, 9):
        for m in range(1, 2 ** (p - 1) - p + 1):
            assert parity_matrix(m, T_ANY, "maxdist", parity_bits=p) == parity_matrix(
                m, T_ANY, "dmin4", parity_bits=p
            ), (m, p)


def test_all_matrices() -> None:
    assert ALL_MATRICES == ("random", "dmin4", "maxdist")
    assert parity_matrix(5, T_ANY, "maxdist", parity_bits=0) == [[] for _ in range(5)]
    with pytest.raises(ValueError):
        parity_matrix(5, T_ANY, "other", parity_bits=3)


# ---------------------------------------------------------------------------- le cinque coppie
@pytest.mark.parametrize(("m", "p", "matrix", "d"), P8_PAIRS)
def test_p8_minimum_distance(m: int, p: int, matrix: str, d: int) -> None:
    assert minimum_distance(m, T_ANY, matrix, parity_bits=p) == d
    if matrix == "dmin4":
        assert d >= 4


@pytest.mark.parametrize(("m", "p", "matrix", "d"), P8_PAIRS)
def test_p8_erasures_recoverable(m: int, p: int, matrix: str, d: int) -> None:
    b = m + p
    for msg in _messages(m, 3, seed=m * 100 + p):
        cw = encode(msg, T_ANY, matrix, parity_bits=p)
        assert len(cw) == b
        # ogni insieme di al più d − 1 cancellazioni si decodifica in modo unico e corretto
        for f in range(d):
            for erased in itertools.combinations(range(b), f):
                tally = [ERASURE if i in erased else v for i, v in enumerate(cw)]
                assert decode_erasures(tally, m, T_ANY, matrix, parity_bits=p) == (msg, "ok")
    # con d cancellazioni sul supporto di una parola di peso minimo la decodifica è ambigua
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
    cfg = multimark_base().with_(
        message_bits=m, parity_bits=p, code_matrix=matrix, names_variant=variant
    )
    assert cfg.codeword_length == m + p
    # Frammenti sintetici con molti siti (114–248): copertura completa e messaggio esatto.
    for s in range(3):
        msg = "".join(map(str, _messages(m, 1, seed=2000 + s)[0]))
        e = embed(generate(500 + s, 120), msg, KEY, cfg)
        assert e.status == "OK" and e.extra["codeword_length"] == m + p
        r = detect(e.code, msg, KEY, cfg, registry_sizes=(1,))
        assert r.status == "OK" and r.extra["agreement"] == r.extra["n_votes"]
        assert r.extra["n_erasures"] == 0 and r.extra["decode_status"] == "ok"
        assert r.decoded_message == msg
    # Programmi CodeNet (3–36 siti): stesse regole, ma la copertura di rado è completa.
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


# ---------------------------------------------------------------------------- Config
def test_parity_bits_validation() -> None:
    bad: list[Any] = [-1, 17, True, "4", 2.0]
    for value in bad:
        with pytest.raises(ValueError):
            Config(parity_bits=value)
    with pytest.raises(ValueError):  # 2^3 − 4 = 4 vettori di peso dispari ≥ 3 per 8 righe
        Config(message_bits=8, parity_bits=4, code_matrix="dmin4")
    for p in range(17):
        assert Config(parity_bits=p, code_matrix="maxdist").n_parity == p
        assert Config(parity_bits=p, code_matrix="random").codeword_length == 24 + p
    with pytest.raises(ValueError):
        Config(code_matrix="nope")
    # con None nessun controllo nuovo: come prima di P8 si costruisce e fallisce solo all'uso
    cfg = Config(t=8, code_matrix="dmin4")
    assert cfg.parity_bits is None and cfg.codeword_length == 56


def test_parity_bits_overrides_t() -> None:
    cfg = Config(t=4, parity_bits=8)
    assert cfg.n_parity == 8 and cfg.codeword_length == 32
    for msg in _messages(24, 5, seed=3):
        assert encode(msg, 4, "dmin4", parity_bits=8) == encode(msg, 2, "dmin4")
        assert encode(msg, 0, "random", parity_bits=12) == encode(msg, 3, "random")
    # inserimento e rilevazione identici a quelli di t = 2 (8 bit di controllo)
    code = _long_programs()[0]
    text = "101100111000111100001010"
    a = embed(code, text, KEY, Config(t=2))
    b = embed(code, text, KEY, Config(t=4, parity_bits=8))
    assert (a.code, a.status, a.extra) == (b.code, b.status, b.extra)
    ra = detect(a.code, text, KEY, Config(t=2), registry_sizes=(1,))
    rb = detect(b.code, text, KEY, Config(t=4, parity_bits=8), registry_sizes=(1,))
    assert (ra.score, ra.extra, ra.decoded_message) == (rb.score, rb.extra, rb.decoded_message)


# ---------------------------------------------------------------------------- codec_check.analyse
def test_analyse_small_codeword() -> None:
    """Con B < 9 ``analyse`` si ferma a f = B − 1 e coincide con l'enumerazione completa delle
    cancellazioni decodificate da ``decode_erasures`` (m = 4, p = 2, ``maxdist``: B = 6)."""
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
    assert [r.p_unique for r in rows] == [1.0, 1.0, 11 / 15, 0.0, 0.0, 0.0]  # come nel report
    # B = 3: righe fino a f = 2, senza errori
    assert [r.f for r in analyse(2, T_ANY, "maxdist", samples=10, parity_bits=1)] == [0, 1, 2]


# Valori di analyse(24, 2, "dmin4", samples=2000) prodotti con il codice prima della correzione
# per B < 9 (commit b959850): (f, esatto, p_unique, p_wrong_e1, n).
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
    rows = analyse(24, 2, "dmin4", samples=2000)
    assert [(r.f, r.exact, r.p_unique, r.p_wrong_e1, r.n) for r in rows] == ANALYSE_P6_BEFORE
