"""Reference values of embedding and detection (P8, before the parameter ``parity_bits``).

The JSON ``fixtures/golden_embed_detect.json`` was produced with the code of the library at
``8ca6db5`` (a library identical to ``b2b6c18``, the one frozen in P6) before ``codec``,
``config``, ``embed`` and ``detect`` were changed. The test shows that adding ``parity_bits``
changes nothing when the field is ``None``:

- on the 10 programs of ``fixtures/golden_programs.jsonl`` (5 from ``tiny_functions.jsonl``, one
  of them without sites, and 5 long CodeNet programs from ``p2_failures.jsonl``), for the three
  frozen profiles (``mcss`` main, ``multimark`` B = prudent and D = high_capacity): marked code,
  status, reason and ``extra`` of the embedding; status, score, reason, decoded message and
  ``extra`` (sites included) of the detection on the marked and on the original code;
- the SHA-256 digests of the ``random`` and ``dmin4`` matrices for every defined ``t``.

Key, message and registry seed are fixed and written here (not a key in real use).
``library_version`` is left out of the comparison. To regenerate the JSON (only if a change of
behaviour is wanted and approved): ``python -m tests.test_golden_embed_detect --write``.

Attributes:
    FIXTURES: Directory of the test files.
    PROGRAMS: The 10 input programs.
    GOLDEN: Reference values.
    GOLDEN_KEY: Watermark key, fixed and used only by this test.
    GOLDEN_MESSAGE: The 24-bit message.
    GOLDEN_REGISTRY_SEED: Seed of the decoys of the registry.
    PROFILES: Short name of each frozen profile -> name of its preset in the demo.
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
GOLDEN_KEY = 0x5A17C0DE2026BEEF
GOLDEN_MESSAGE = "101100111000111100001010"
GOLDEN_REGISTRY_SEED = 2026
PROFILES = {"mcss": "mcss_main", "B": "multimark_prudent", "D": "multimark_high_capacity"}


def _plain(value: Any) -> Any:
    """Returns the JSON form of a value, without ``library_version``.

    Args:
        value: Value to convert; for a dictionary the key ``library_version`` is dropped.

    Returns:
        The value after a JSON round trip with sorted keys (tuples become lists).
    """
    if isinstance(value, dict):
        value = {k: v for k, v in value.items() if k != "library_version"}
    return json.loads(json.dumps(value, sort_keys=True))


def _detect_view(code: str, preset_name: str) -> dict[str, Any]:
    """Runs the detection of a preset and returns the fields compared by the test.

    Args:
        code: Code to check.
        preset_name: Name of the preset in the demo.

    Returns:
        Status, score, reason, decoded message, native decision and extra fields of the detection.
    """
    preset = PRESETS[preset_name]
    d = detect(code, GOLDEN_MESSAGE, GOLDEN_KEY, preset.config(),
               registry_seed=GOLDEN_REGISTRY_SEED, method=preset.method)  # fmt: skip
    return {"status": d.status, "score": d.score, "reason": d.reason,
            "decoded_message": d.decoded_message, "native_decision": d.native_decision,
            "extra": _plain(d.extra)}  # fmt: skip


def compute() -> dict[str, Any]:
    """Computes the reference values with the current code.

    The ``dmin4`` matrix is left out for ``t = 8``: it is not defined for 32 parity bits.

    Returns:
        ``cases`` (embedding and detections of every profile and program) and ``matrix_digests``,
        in JSON form.
    """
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
        if not (matrix == "dmin4" and t == 8)
    }
    return _plain({"cases": cases, "matrix_digests": digests})


def test_golden_embed_detect() -> None:
    """Checks that the current code gives exactly the reference values."""
    expected = json.loads(GOLDEN.read_text(encoding="utf-8"))
    actual = compute()
    assert sorted(actual["cases"]) == sorted(expected["cases"])
    for name, case in expected["cases"].items():
        assert actual["cases"][name] == case, name
    assert actual["matrix_digests"] == expected["matrix_digests"]


def test_golden_covers_ok_and_failed() -> None:
    """Checks that the corpus has successful embeddings and at least one case without sites."""
    expected = json.loads(GOLDEN.read_text(encoding="utf-8"))
    statuses = {c["embed"]["status"] for c in expected["cases"].values()}
    reasons = {c["embed"]["reason"] for c in expected["cases"].values()}
    assert "OK" in statuses and "FAILED" in statuses and "no_sites" in reasons


def test_matrices_tuple_unchanged() -> None:
    """Checks that ``MATRICES`` is unchanged: the demo ``cli/codec_matrices.py`` iterates on it."""
    assert MATRICES == ("random", "dmin4")


if __name__ == "__main__" and "--write" in sys.argv:
    text = json.dumps(compute(), indent=1, sort_keys=True, ensure_ascii=False) + "\n"
    GOLDEN.write_bytes(text.encode("utf-8"))
    print(f"written {GOLDEN}")
