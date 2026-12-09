"""Valori di riferimento di inserimento e rilevazione (P8, prima del parametro ``parity_bits``).

Il JSON ``fixtures/golden_embed_detect.json`` è stato prodotto con il codice della libreria a
``8ca6db5`` (libreria identica a ``b2b6c18``, quella congelata in P6) prima di toccare ``codec``,
``config``, ``embed`` e ``detect``. Il test dimostra che l'aggiunta di ``parity_bits`` non cambia
niente quando il campo vale ``None``:

- sui 10 programmi di ``fixtures/golden_programs.jsonl`` (5 di ``tiny_functions.jsonl``, fra cui
  uno senza siti, e 5 programmi CodeNet lunghi di ``p2_failures.jsonl``), per i tre profili
  congelati (``mcss`` main, ``multimark`` B = prudent e D = high_capacity): codice marcato, stato,
  motivo ed ``extra`` dell'inserimento; stato, punteggio, motivo, messaggio decodificato ed
  ``extra`` (siti compresi) della rilevazione sul codice marcato e sull'originale;
- le impronte SHA-256 delle matrici ``random`` e ``dmin4`` per ogni ``t`` definito.

Chiave, messaggio e seme del registro sono fissi e scritti qui (non è una chiave d'uso).
``library_version`` si esclude dal confronto. Per rigenerare il JSON (solo se una modifica del
comportamento è voluta e approvata): ``python -m tests.test_golden_embed_detect --write``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from multimark.cli.demo import PRESETS
from multimark.codec import MATRICES, matrix_digest
from multimark.config import T_VALUES
from multimark.detect import detect
from multimark.embed import embed

FIXTURES = Path(__file__).parent / "fixtures"
PROGRAMS = FIXTURES / "golden_programs.jsonl"
GOLDEN = FIXTURES / "golden_embed_detect.json"
GOLDEN_KEY = 0x5A17C0DE2026BEEF  # fissa, solo per questo test
GOLDEN_MESSAGE = "101100111000111100001010"
GOLDEN_REGISTRY_SEED = 2026
PROFILES = {"mcss": "mcss_main", "B": "multimark_prudent", "D": "multimark_high_capacity"}


def _plain(value: Any) -> Any:
    """Forma JSON (tuple → liste, chiavi ordinate) senza ``library_version``."""
    if isinstance(value, dict):
        value = {k: v for k, v in value.items() if k != "library_version"}
    return json.loads(json.dumps(value, sort_keys=True))


def _detect_view(code: str, preset_name: str) -> dict[str, Any]:
    preset = PRESETS[preset_name]
    d = detect(code, GOLDEN_MESSAGE, GOLDEN_KEY, preset.config(),
               registry_seed=GOLDEN_REGISTRY_SEED, method=preset.method)  # fmt: skip
    return {"status": d.status, "score": d.score, "reason": d.reason,
            "decoded_message": d.decoded_message, "native_decision": d.native_decision,
            "extra": _plain(d.extra)}  # fmt: skip


def compute() -> dict[str, Any]:
    programs = [json.loads(line) for line in PROGRAMS.read_text(encoding="utf-8").splitlines()]
    cases: dict[str, Any] = {}
    for prog in programs:
        for profile, preset_name in PROFILES.items():
            e = embed(prog["code"], GOLDEN_MESSAGE, GOLDEN_KEY, PRESETS[preset_name].config())
            cases[f"{profile}|{prog['program_id']}"] = {
                "embed": {
                    "code": e.code,
                    "status": e.status,
                    "reason": e.reason,
                    "extra": _plain(e.extra),
                },
                "detect_marked": _detect_view(e.code, preset_name),
                "detect_original": _detect_view(prog["code"], preset_name),
            }
    digests = {
        f"{matrix}|t={t}": matrix_digest(24, t, matrix)
        for matrix in MATRICES
        for t in T_VALUES
        if not (matrix == "dmin4" and t == 8)  # dmin4 non è definita per 32 bit di parità
    }
    return _plain({"cases": cases, "matrix_digests": digests})


def test_golden_embed_detect() -> None:
    expected = json.loads(GOLDEN.read_text(encoding="utf-8"))
    actual = compute()
    assert sorted(actual["cases"]) == sorted(expected["cases"])
    for name, case in expected["cases"].items():
        assert actual["cases"][name] == case, name
    assert actual["matrix_digests"] == expected["matrix_digests"]


def test_golden_covers_ok_and_failed() -> None:
    """Il corpus contiene inserimenti riusciti e almeno un caso senza siti."""
    expected = json.loads(GOLDEN.read_text(encoding="utf-8"))
    statuses = {c["embed"]["status"] for c in expected["cases"].values()}
    reasons = {c["embed"]["reason"] for c in expected["cases"].values()}
    assert "OK" in statuses and "FAILED" in statuses and "no_sites" in reasons


def test_matrices_tuple_unchanged() -> None:
    """``MATRICES`` resta com'è: la demo ``cli/codec_matrices.py`` la scorre."""
    assert MATRICES == ("random", "dmin4")


if __name__ == "__main__" and "--write" in sys.argv:
    text = json.dumps(compute(), indent=1, sort_keys=True, ensure_ascii=False) + "\n"
    GOLDEN.write_bytes(text.encode("utf-8"))
    print(f"written {GOLDEN}")
