"""Linking of sites to bits, and the mask with the key.

Reference: §3.4–3.5, §4.1 and §4.2 point 2 of ``PIPELINE_metodo.md`` (the specification of the
method).

- ``multimark`` (2A, ``linking=function_channel``)::

      off(f, c) = prf_int(K, "offset", name(f), str(n_params(f)), c) mod B
      phi(s)    = (off(f, c) + rank(s)) mod B

  The names channel is channel ``"names"``; with V1 (2 bits per variable) the variable of rank
  ``r`` takes positions ``off + 2r`` and ``off + 2r + 1``.
- ``function_single_run`` (ablation): a single ``off(f) = prf_int(K, "offset", name,
  n_params)`` and one rank over all the sites of the function, in the order of §3.9 (channels
  1..14, then the names). The specification does not say whether the names enter the single
  rank; here they do, after the channels.
- ``mcss`` (``positional``): pool "first all the variables (2 positions each), then the
  structural sites", in visit order; for cycle ``k = i // B`` a permutation of ``0..B-1`` with
  Fisher-Yates driven by the stream ``prf_int(K, "fy", str(j))``, ``j = 0, 1, …`` consumed in
  order (decision I of §7 of the specification: the permutations of the first cycles do not
  depend on ``N``); ``phi(i) = perm_k[i mod B]``. "Modern" Fisher-Yates: for ``i`` from
  ``B-1`` down to ``1``, ``r = stream mod (i+1)`` and swap of ``perm[i]`` and ``perm[r]`` (the
  bias of the modulo on 64 bits is negligible).
- Mask (1B): ``mask(s) = prf_bit(K, "mask", name(f), str(n_params(f)), c, str(rank(s)))``.

Attributes:
    LINKING_MODES: Allowed values of ``linking``.
"""

from __future__ import annotations

from multimark.prf import prf_bit, prf_int

LINKING_MODES = ("function_channel", "function_single_run", "positional")


def offset(key: int, fid_name: str, n_params: int, channel: str, b: int) -> int:
    """Returns the offset ``off(f, c)`` of §3.4.

    Args:
        key: Secret key of the watermark.
        fid_name: Name of the function (``""`` for ``MODULE``).
        n_params: Number of parameters of the function.
        channel: Name of the channel.
        b: Codeword length ``B``.

    Returns:
        An index in ``[0, B)``.
    """
    return prf_int(key, "offset", fid_name, str(n_params), channel) % b


def phi_function(key: int, fid_name: str, n_params: int, channel: str, rank: int, b: int) -> int:
    """Returns the bit index of a site with ``linking=function_channel``.

    Args:
        key: Secret key of the watermark.
        fid_name: Name of the function (``""`` for ``MODULE``).
        n_params: Number of parameters of the function.
        channel: Name of the channel.
        rank: Rank of the site in its function and channel.
        b: Codeword length ``B``.

    Returns:
        ``(off(f, c) + rank) mod B``.
    """
    return (offset(key, fid_name, n_params, channel, b) + rank) % b


def phi_single_run(key: int, fid_name: str, n_params: int, run_rank: int, b: int) -> int:
    """Returns the bit index of a site with ``linking=function_single_run``.

    Args:
        key: Secret key of the watermark.
        fid_name: Name of the function (``""`` for ``MODULE``).
        n_params: Number of parameters of the function.
        run_rank: Rank of the site over all the channels of the function.
        b: Codeword length ``B``.

    Returns:
        ``(off(f) + run_rank) mod B``.
    """
    return (prf_int(key, "offset", fid_name, str(n_params)) + run_rank) % b


def permutations(key: int, n_cycles: int, b: int) -> list[list[int]]:
    """Returns the first permutations of ``0..b-1``, with Fisher-Yates on the stream ``"fy"``.

    Args:
        key: Secret key of the watermark.
        n_cycles: Number of permutations.
        b: Codeword length ``B``.

    Returns:
        ``n_cycles`` permutations; the stream index ``j`` continues from one to the next.
    """
    perms: list[list[int]] = []
    j = 0
    for _ in range(n_cycles):
        perm = list(range(b))
        for i in range(b - 1, 0, -1):
            r = prf_int(key, "fy", str(j)) % (i + 1)
            j += 1
            perm[i], perm[r] = perm[r], perm[i]
        perms.append(perm)
    return perms


def phi_positional(key: int, n_slots: int, b: int) -> list[int]:
    """Returns the bit indices of the positions of the pool of MCSS (§4.1).

    Args:
        key: Secret key of the watermark.
        n_slots: Number of positions of the pool.
        b: Codeword length ``B``.

    Returns:
        ``perm_k[i mod B]`` for each position ``i``, with ``k = i // B``.
    """
    n_cycles = -(-n_slots // b) if n_slots else 0
    perms = permutations(key, n_cycles, b)
    return [perms[i // b][i % b] for i in range(n_slots)]


def mask(key: int, fid_name: str, n_params: int, channel: str, rank: int) -> int:
    """Returns the mask bit of a structural site (§3.5).

    Args:
        key: Secret key of the watermark.
        fid_name: Name of the function (``""`` for ``MODULE``).
        n_params: Number of parameters of the function.
        channel: Name of the channel.
        rank: Rank of the site in its function and channel.

    Returns:
        ``0`` or ``1``.
    """
    return prf_bit(key, "mask", fid_name, str(n_params), channel, str(rank))
