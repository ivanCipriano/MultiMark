"""Keyed pseudorandom function (PRF) and the seed derivation of the benchmark.

The PRF is the one of §3.5 of the specification of the method (``PIPELINE_metodo.md``):

```
prf(K, *parts) = HMAC_SHA256(key = K.to_bytes(8, "big"), msg = "|".join(parts).encode("utf-8"))
prf_int(...)   = int.from_bytes(prf(...)[:8], "big")
prf_bit(...)   = prf(...)[-1] & 1
```

``derive_seed`` is the seed derivation of the benchmark, used for the decoys of the registry
(§3.10.1 of the specification).
"""

from __future__ import annotations

import hashlib
import hmac


def prf(key: int, *parts: str) -> bytes:
    """Computes the HMAC-SHA256 of the joined parts under the watermark key.

    Args:
        key: Secret key of the watermark, an integer in ``[0, 2**64)`` used as 8 big-endian bytes.
        *parts: Strings joined with ``|`` and encoded in UTF-8 to form the message.

    Returns:
        The 32-byte digest.

    Raises:
        ValueError: If ``key`` does not fit in 8 unsigned bytes.
    """
    if key < 0 or key >= 2**64:
        raise ValueError("key must fit in 8 unsigned bytes")
    msg = "|".join(parts).encode("utf-8")
    return hmac.new(key.to_bytes(8, "big"), msg, hashlib.sha256).digest()


def prf_int(key: int, *parts: str) -> int:
    """Returns the first 8 bytes of ``prf`` as a big-endian integer.

    Args:
        key: Secret key of the watermark (see ``prf``).
        *parts: Strings that form the message of ``prf``.

    Returns:
        An integer in ``[0, 2**64)``.
    """
    return int.from_bytes(prf(key, *parts)[:8], "big")


def prf_bit(key: int, *parts: str) -> int:
    """Returns the least significant bit of the last byte of ``prf``.

    Args:
        key: Secret key of the watermark (see ``prf``).
        *parts: Strings that form the message of ``prf``.

    Returns:
        ``0`` or ``1``.
    """
    return prf(key, *parts)[-1] & 1


def derive_seed(*parts: object) -> int:
    """Derives a seed in ``[0, 2**31 - 1)`` from a sequence of values.

    The values are converted with ``str`` and joined with ``|``; the seed is the first 8 bytes of
    their SHA-256, read big-endian, modulo ``2**31 - 1``.

    Origin: wm-bench, ``packages/bench-contracts/bench_contracts/seeds.py::derive_seed`` (see
    ``PROVENANCE.md``, the list of copied code). It is copied unchanged because the library does not
    depend on the benchmark, and the decoys of the registry (§3.10.1 of ``PIPELINE_metodo.md``) must
    be the same as those computed there.

    Args:
        *parts: Values that identify the seed, for example the global seed and a label.

    Returns:
        The derived seed.
    """
    payload = "|".join(str(p) for p in parts).encode("utf-8")
    return int.from_bytes(hashlib.sha256(payload).digest()[:8], "big") % (2**31 - 1)
