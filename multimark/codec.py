"""Messaggio, alfabeto a 6 bit e codice compatto (PIPELINE_metodo.md §3.7–3.8).

- Alfabeto di MCSS (p. 4–5): a–z 0–25, A–Z 26–51, 0–9 52–61, ``_`` 62, riempimento 63.
- Codice sistematico lineare su GF(2): ``cw = m ∥ m·P``, ``P`` matrice ``message_bits × 4t`` a
  elementi casuali da ``random.Random(int.from_bytes(sha256(b"posthoc-compact-code-v1")[:8]))``,
  letti riga per riga; ``B = message_bits + 4t``. La matrice del paper non è nota (seme non
  pubblicato, p. 3): la nostra ha la stessa costruzione e un seme nostro (MD7).
- **[v1.2.2] Matrice per profilo** (``code.matrix``, MD18): ``random`` è la costruzione sopra
  (``mcss``); ``dmin4`` ha come righe ``message_bits`` vettori distinti di ``4t`` bit di peso
  dispari ≥ 3, estratti con ``random.Random(seme).sample`` dalla lista ordinata di tutti questi
  vettori (seme dai primi 8 byte di ``sha256(b"multimark-compact-code-dmin4-v1")``). Ogni parola
  di codice non nulla ha allora peso pari e ≥ 4: distanza minima 4 (codice di Hamming esteso
  accorciato). Lista ordinata: per valore intero, con il primo bit della riga come bit più
  significativo (ordine lessicografico delle tuple di bit).
- Decodifica per sole cancellazioni (Teorema 5.2 di MCSS, p. 7): i bit decisi dal voto sono noti;
  per le posizioni cancellate si risolve ``H · cw = 0`` (``H = [Pᵀ | I]``) con eliminazione di Gauss
  su GF(2). Soluzione unica → messaggio; nessuna → ``inconsistent``; più di una → ``ambiguous``.
  Nessuna correzione di errori.
- **[P8] Numero di bit di controllo libero** (``parity_bits``): ogni funzione che riceve ``t``
  accetta in coda ``parity_bits``; con ``None`` i bit di controllo sono ``4t`` (comportamento
  di P6, identico byte per byte), altrimenti ``parity_bits`` prevale su ``t``.
- **[P8] Matrice ``maxdist``** (solo in ``ALL_MATRICES``): la distanza più alta che le tre
  costruzioni sanno dare per ``m`` righe e ``p`` bit di controllo. Se bastano i vettori di
  peso dispari ≥ 3 (``m ≤ 2^(p−1) − p``) è la stessa matrice di ``dmin4`` (stessa chiamata,
  distanza ≥ 4); altrimenti, se bastano i vettori distinti di peso ≥ 2 (``m ≤ 2^p − 1 − p``),
  ``m`` di essi estratti con ``random.Random(seme_d3).sample`` dalla loro lista ordinata
  (distanza 3); altrimenti la lista ordinata dei ``2^p − 1`` vettori non nulli mescolata con
  ``random.Random(seme_d2).shuffle`` e ripetuta ciclicamente fino a ``m`` righe (distanza 2).
  Semi dai primi 8 byte di ``sha256`` di etichette proprie, così le sequenze di ``random`` e di
  ``dmin4`` non cambiano.
"""

from __future__ import annotations

import hashlib
import random
from collections.abc import Sequence
from functools import cache
from typing import Optional

#: Valore del voto per bit senza decisione (pareggio o nessun voto).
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
#: Valori di ``code.matrix`` (§3.11 [v1.2.2]); la demo ``cli/codec_matrices.py`` li scorre.
MATRICES = ("random", "dmin4")
#: [P8] Tutte le matrici accettate da ``Config`` e da ``_matrix`` (``maxdist`` è fuori da
#: ``MATRICES`` perché la demo non cambi).
ALL_MATRICES = (*MATRICES, "maxdist")
#: Oltre questa lunghezza la lista ordinata di ``dmin4`` non si enumera (t = 8: ~2^31 vettori).
_DMIN4_MAX_PARITY = 16


def n_parity(t: int, parity_bits: Optional[int] = None) -> int:
    """Numero di bit di controllo: ``4t`` se ``parity_bits`` è ``None``, altrimenti
    ``parity_bits`` (che prevale su ``t``)."""
    return 4 * t if parity_bits is None else parity_bits


def codeword_length(message_bits: int, t: int, parity_bits: Optional[int] = None) -> int:
    """``B = message_bits + 4t`` (o ``message_bits + parity_bits``)."""
    return message_bits + n_parity(t, parity_bits)


def text_to_bits(text: str, n_chars: Optional[int] = None) -> list[int]:
    """Testo → bit (6 per carattere, il più significativo prima); con ``n_chars`` si completa con
    il simbolo di riempimento 63. Solo per il dimostratore: il benchmark lavora in bit."""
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
    raise ValueError(f"character {c!r} not in the 6-bit alphabet")


def bits_to_text(bits: Sequence[int]) -> str:
    """Bit → testo; il simbolo di riempimento si toglie."""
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
    return int.from_bytes(hashlib.sha256(label).digest()[:8], "big")


def dmin4_candidates(n_parity: int) -> list[tuple[int, ...]]:
    """Lista ordinata dei vettori di ``n_parity`` bit di peso dispari ≥ 3 (120 per 8 bit)."""
    if n_parity > _DMIN4_MAX_PARITY:
        # TODO(ivan): §3.8 definisce dmin4 per t = 2; per t = 8 la lista (~2^31) non si enumera.
        raise NotImplementedError(f"code.matrix=dmin4 is not defined for {n_parity} parity bits")
    out = []
    for value in range(2**n_parity):
        vec = tuple((value >> (n_parity - 1 - i)) & 1 for i in range(n_parity))
        weight = sum(vec)
        if weight >= 3 and weight % 2 == 1:
            out.append(vec)
    return out


def _sorted_vectors(n_parity: int, min_weight: int) -> list[tuple[int, ...]]:
    """Lista ordinata (primo bit più significativo) dei vettori di ``n_parity`` bit di peso
    ``≥ min_weight``."""
    out = []
    for value in range(2**n_parity):
        vec = tuple((value >> (n_parity - 1 - i)) & 1 for i in range(n_parity))
        if sum(vec) >= min_weight:
            out.append(vec)
    return out


def _maxdist(message_bits: int, n_parity: int) -> tuple[tuple[int, ...], ...]:
    """Righe della matrice ``maxdist`` (docstring del modulo, [P8])."""
    if n_parity == 0:
        return tuple(() for _ in range(message_bits))
    if n_parity > _DMIN4_MAX_PARITY:
        raise NotImplementedError(f"code.matrix=maxdist is not defined for {n_parity} parity bits")
    if len(dmin4_candidates(n_parity)) >= message_bits:
        return _matrix(message_bits, n_parity, "dmin4")  # distanza ≥ 4
    pool = _sorted_vectors(n_parity, 2)
    if len(pool) >= message_bits:  # distanza 3
        return tuple(random.Random(_seed(_MAXDIST_D3_SEED_LABEL)).sample(pool, message_bits))
    nonzero = _sorted_vectors(n_parity, 1)  # distanza 2
    random.Random(_seed(_MAXDIST_D2_SEED_LABEL)).shuffle(nonzero)
    return tuple(nonzero[i % len(nonzero)] for i in range(message_bits))


@cache
def _matrix(
    message_bits: int, n_parity: int, matrix: str = "random"
) -> tuple[tuple[int, ...], ...]:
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
    """[P8] ``ValueError`` se la matrice ``matrix`` con ``message_bits`` righe e
    ``n_parity_bits`` bit di controllo non si può costruire (per ``dmin4``:
    ``2^(p−1) − p < message_bits``)."""
    try:
        _matrix(message_bits, n_parity_bits, matrix)
    except NotImplementedError as exc:
        raise ValueError(str(exc)) from None


def parity_matrix(
    message_bits: int, t: int, matrix: str = "random", parity_bits: Optional[int] = None
) -> list[list[int]]:
    """Matrice ``P`` (``message_bits × 4t``, o ``× parity_bits``) del codice compatto."""
    return [list(row) for row in _matrix(message_bits, n_parity(t, parity_bits), matrix)]


def matrix_digest(
    message_bits: int, t: int, matrix: str = "random", parity_bits: Optional[int] = None
) -> str:
    """SHA-256 della matrice (righe di ``0``/``1`` unite da ``\\n``): valore di controllo."""
    rows = _matrix(message_bits, n_parity(t, parity_bits), matrix)
    text = "\n".join("".join(map(str, row)) for row in rows)
    return hashlib.sha256(text.encode("ascii")).hexdigest()


def _check_bits(bits: Sequence[int], name: str) -> None:
    if any(b not in (0, 1) for b in bits):
        raise ValueError(f"{name} must contain only 0/1")


def encode(
    message: Sequence[int], t: int, matrix: str = "random", parity_bits: Optional[int] = None
) -> list[int]:
    """Parola di codice ``cw = m ∥ m·P`` di lunghezza ``B``."""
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
    """Decodifica per cancellazioni.

    ``tally``: ``B`` valori ``0``, ``1`` o ``ERASURE``. Restituisce ``(messaggio, "ok")`` se la
    soluzione è unica, ``(None, "inconsistent")`` se i bit noti violano le parità, ``(None,
    "ambiguous")`` se le cancellazioni lasciano più soluzioni."""
    p = n_parity(t, parity_bits)
    b = codeword_length(message_bits, t, parity_bits)
    if len(tally) != b:
        raise ValueError(f"tally must have {b} entries")
    if any(v not in (0, 1, ERASURE) for v in tally):
        raise ValueError("tally entries must be 0, 1 or ERASURE")
    rows = _matrix(message_bits, p, matrix)
    unknown = [i for i, v in enumerate(tally) if v == ERASURE]
    col = {pos: k for k, pos in enumerate(unknown)}
    # Equazioni: per ogni parità j, sum_i P[i][j]·cw[i] + cw[message_bits + j] = 0.
    # Come bitmask sulle incognite, con termine noto.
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
    # Eliminazione di Gauss su GF(2).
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
