"""Tests of the PRF (§3.5), the derived seed (§3.10.1), the alphabet and the code (§3.7-3.8).

The sections are those of ``PIPELINE_metodo.md``, the specification of the method.

Attributes:
    MATRIX_24_2_SHA256: Control value of the parity matrix for 24 bits and ``t = 2`` (§3.8); it
        changes only if the construction of the matrix changes.
"""

from __future__ import annotations

import hashlib
import hmac
import random

import pytest

from multimark.codec import (
    ERASURE,
    bits_to_text,
    codeword_length,
    decode_erasures,
    encode,
    matrix_digest,
    parity_matrix,
    text_to_bits,
)
from multimark.prf import derive_seed, prf, prf_bit, prf_int


def test_prf_definition() -> None:
    """Checks ``prf``, ``prf_int`` and ``prf_bit`` against their definition with HMAC-SHA256."""
    expected = hmac.new((7).to_bytes(8, "big"), b"mask|f|2|aug_assign|0", hashlib.sha256).digest()
    assert prf(7, "mask", "f", "2", "aug_assign", "0") == expected
    assert prf_int(7, "a") == int.from_bytes(prf(7, "a")[:8], "big")
    assert prf_bit(7, "a") == prf(7, "a")[-1] & 1
    with pytest.raises(ValueError):
        prf(-1, "a")


def test_prf_bits_are_balanced() -> None:
    """Checks that about half of 2000 PRF bits are ones."""
    ones = sum(prf_bit(12345, "name", f"var_{i}") for i in range(2000))
    assert 900 < ones < 1100


def test_derive_seed_matches_benchmark_definition() -> None:
    """Checks ``derive_seed`` against the seed derivation of the benchmark."""
    payload = b"20261001|multimark-registry|1"
    expected = int.from_bytes(hashlib.sha256(payload).digest()[:8], "big") % (2**31 - 1)
    assert derive_seed(20261001, "multimark-registry", "1") == expected
    assert derive_seed(1, None) == derive_seed("1", "None")


def test_alphabet_roundtrip() -> None:
    """Checks the 6-bit alphabet: round trip, padding and invalid inputs."""
    bits = text_to_bits("gpt4")
    assert len(bits) == 24 and bits_to_text(bits) == "gpt4"
    assert text_to_bits("a") == [0] * 6 and text_to_bits("_") == [1, 1, 1, 1, 1, 0]
    assert bits_to_text(text_to_bits("ab", n_chars=4)) == "ab"
    with pytest.raises(ValueError):
        text_to_bits("a-b")
    with pytest.raises(ValueError):
        bits_to_text([0] * 5)


def test_matrix_is_fixed() -> None:
    """Checks the control value, the shape of the parity matrix and the codeword lengths."""
    assert matrix_digest(24, 2) == MATRIX_24_2_SHA256
    p = parity_matrix(24, 2)
    assert len(p) == 24 and all(len(r) == 8 for r in p)
    assert parity_matrix(24, 0) == [[] for _ in range(24)]
    assert [codeword_length(24, t) for t in (0, 2, 4, 8)] == [24, 32, 40, 56]


MATRIX_24_2_SHA256 = "b671eb3e8cb7832152c5d08b794f10d5579d607babd016072a371b77065e259c"


def _msg(rng: random.Random, n: int = 24) -> list[int]:
    """Returns a random message.

    Args:
        rng: Random generator.
        n: Number of bits.

    Returns:
        ``n`` random bits.
    """
    return [rng.getrandbits(1) for _ in range(n)]


@pytest.mark.parametrize("t", [0, 2, 4, 8])
def test_encode_is_systematic_and_linear(t: int) -> None:
    """Checks that the code is systematic and linear.

    Args:
        t: Number of parity bits per group (``4t`` parity bits in all).
    """
    rng = random.Random(t)
    a, b = _msg(rng), _msg(rng)
    ca, cb = encode(a, t), encode(b, t)
    assert ca[:24] == a and len(ca) == 24 + 4 * t
    assert encode([x ^ y for x, y in zip(a, b)], t) == [x ^ y for x, y in zip(ca, cb)]


@pytest.mark.parametrize("t", [0, 2, 4, 8])
def test_decode_without_erasures(t: int) -> None:
    """Checks that a codeword without erasures decodes to its message.

    Args:
        t: Number of parity bits per group.
    """
    rng = random.Random(100 + t)
    for _ in range(50):
        m = _msg(rng)
        assert decode_erasures(encode(m, t), 24, t) == (m, "ok")


@pytest.mark.parametrize("t", [2, 4, 8])
def test_decode_recovers_erasures_when_unique(t: int) -> None:
    """Checks that erasures give the right message or ``ambiguous``, never a wrong message.

    Args:
        t: Number of parity bits per group.
    """
    rng = random.Random(200 + t)
    recovered = 0
    for _ in range(200):
        m = _msg(rng)
        cw = encode(m, t)
        k = rng.randint(1, 4 * t)
        erased = rng.sample(range(len(cw)), k)
        tally = [ERASURE if i in erased else v for i, v in enumerate(cw)]
        decoded, status = decode_erasures(tally, 24, t)
        assert status in ("ok", "ambiguous")
        if status == "ok":
            assert decoded == m
            recovered += 1
    assert recovered > 0


def test_decode_parity_erasures_only_is_always_ok() -> None:
    """Checks that erasing only the parity bits always decodes."""
    m = _msg(random.Random(5))
    cw = encode(m, 2)
    tally = cw[:24] + [ERASURE] * 8
    assert decode_erasures(tally, 24, 2) == (m, "ok")


def test_decode_too_many_erasures_is_ambiguous() -> None:
    """Checks that too many erasures give ``ambiguous``."""
    cw = encode(_msg(random.Random(6)), 2)
    tally = [ERASURE] * 9 + cw[9:]
    assert decode_erasures(tally, 24, 2)[1] == "ambiguous"
    assert decode_erasures([ERASURE] + cw[1:24], 24, 0) == (None, "ambiguous")


def test_decode_detects_inconsistency() -> None:
    """Checks that a wrong message bit (an error, not an erasure) can give ``inconsistent``."""
    rng = random.Random(7)
    seen = False
    for _ in range(50):
        cw = encode(_msg(rng), 2)
        flipped = list(cw)
        flipped[rng.randrange(24)] ^= 1
        decoded, status = decode_erasures(flipped, 24, 2)
        if status == "inconsistent":
            seen = True
            assert decoded is None
    assert seen


def test_decode_input_validation() -> None:
    """Checks the errors for a wrong length and for values that are not bits."""
    with pytest.raises(ValueError):
        decode_erasures([0] * 31, 24, 2)
    with pytest.raises(ValueError):
        decode_erasures([2] * 32, 24, 2)
    with pytest.raises(ValueError):
        encode([0, 2], 2)
