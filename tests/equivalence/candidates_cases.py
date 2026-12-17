"""Reference cases of the equivalence tests of ``multimark.candidates`` (P0-bis inventory).

The expected outputs in ``fixtures/expected_candidates.json`` were produced by running this module
on the library of the ``p8`` branch (commit ``3ffc8ff``), before any refactoring of
``multimark/candidates.py``. They pin, for every input:

- the counters of ``count_candidates``;
- the occurrences in the order in which ``scan`` registers them (counter, node type, start and end
  position, positions of the owned nodes): the order matters for the ``no_overlap`` estimate;
- the occurrences of ``candidate_hits`` (sorted by position, with the source text);
- the row of ``sample_row``;

and, on all the rows together, ``summarize_candidates`` and, for every variant, ``rank_patterns``
and ``estimate``.

Inputs (every counter is non-zero on at least one of them): the ten programs of
``fixtures/programs.jsonl``, the functions of ``tests/fixtures/tiny_functions.jsonl``, the distinct
original programs of ``tests/fixtures/p2_failures.jsonl`` and the snippets of ``CASES`` in
``tests/test_candidates.py`` (one per pattern and form).

To regenerate the expected outputs (only on the ``p8`` library, never to make a test pass):
``python -m tests.equivalence.candidates_cases --write``.

Attributes:
    HERE: Directory of this module.
    FIXTURES: Directory of the files of the equivalence tests.
    TEST_FIXTURES: Directory of the files of the other tests (``tests/fixtures``).
    EXPECTED: Expected outputs, produced on the ``p8`` library.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from multimark._astindex import AstIndex
from multimark.candidates import (
    VARIANTS,
    candidate_hits,
    count_candidates,
    estimate,
    rank_patterns,
    sample_row,
    scan,
    summarize_candidates,
)
from tests.helpers import src
from tests.test_candidates import CASES

HERE = Path(__file__).parent
FIXTURES = HERE / "fixtures"
TEST_FIXTURES = HERE.parent / "fixtures"
EXPECTED = FIXTURES / "expected_candidates.json"


def plain(value: Any) -> Any:
    """Returns the JSON form of a value.

    Args:
        value: Value to convert.

    Returns:
        The value with sets turned into sorted lists, tuples into lists and dictionary keys into
        strings, recursively.
    """
    if isinstance(value, (set, frozenset)):
        return sorted(plain(v) for v in value)
    if isinstance(value, dict):
        return {str(k): plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    return value


def _jsonl(path: Path, field: str) -> list:
    """Returns one field of every row of a JSON Lines file.

    Args:
        path: The file.
        field: Name of the field.

    Returns:
        The values of the field, in the order of the rows.
    """
    return [json.loads(line)[field] for line in path.read_text(encoding="utf-8").splitlines()]


def load_inputs() -> dict[str, str]:
    """Returns every input, in a fixed order.

    Returns:
        ``name -> code``, with names ``programs/<i>``, ``tiny/<i>``, ``p2/<i>`` (distinct original
        programs only) and ``cases/<i>``.
    """
    out: dict[str, str] = {}
    for i, code in enumerate(_jsonl(FIXTURES / "programs.jsonl", "code")):
        out[f"programs/{i:02d}"] = code
    for i, code in enumerate(_jsonl(TEST_FIXTURES / "tiny_functions.jsonl", "code")):
        out[f"tiny/{i:02d}"] = code
    originals = dict.fromkeys(_jsonl(TEST_FIXTURES / "p2_failures.jsonl", "original_code"))
    for i, code in enumerate(originals):
        out[f"p2/{i:03d}"] = code
    for i, (code, _, _) in enumerate(CASES):
        out[f"cases/{i:03d}"] = src(code)
    return out


def scan_hits(code: str) -> list:
    """Returns the occurrences of ``scan`` in registration order.

    Args:
        code: Code to scan.

    Returns:
        One list per occurrence: counter, node type, start and end position, and the positions
        (visit order) of the owned nodes, sorted.
    """
    index = AstIndex.from_code(code)
    pos = index.position
    return [
        [
            key,
            type(node).__name__,
            getattr(node, "lineno", None),
            getattr(node, "col_offset", None),
            getattr(node, "end_lineno", None),
            getattr(node, "end_col_offset", None),
            sorted(pos[i] for i in owned),
        ]
        for key, node, owned in scan(index).hits
    ]


def compute() -> dict[str, Any]:
    """Computes all the expected outputs.

    Returns:
        ``inputs`` (counters, occurrences and sample row of every input) and ``aggregate`` (summary,
        and ranking and estimate of every variant), in JSON form.
    """
    inputs = load_inputs()
    per_input: dict[str, Any] = {}
    rows = []
    for name, code in inputs.items():
        row = sample_row(code)
        rows.append(row)
        per_input[name] = {
            "counts": count_candidates(code),
            "scan_hits": scan_hits(code),
            "candidate_hits": candidate_hits(code),
            "sample_row": row,
        }
    aggregate: dict[str, Any] = {"summary": summarize_candidates(rows)}
    for variant in VARIANTS:
        ranking = rank_patterns(rows, variant)
        aggregate[f"rank|{variant}"] = ranking
        aggregate[f"estimate|{variant}"] = estimate(rows, ranking, variant=variant)
    return plain({"inputs": per_input, "aggregate": aggregate})


def load_expected() -> dict[str, Any]:
    """Returns the expected outputs read from ``EXPECTED``."""
    return json.loads(EXPECTED.read_text(encoding="utf-8"))


if __name__ == "__main__" and "--write" in sys.argv:
    text = json.dumps(compute(), indent=1, sort_keys=True, ensure_ascii=False) + "\n"
    EXPECTED.write_bytes(text.encode("utf-8"))
    print(f"written {EXPECTED}")
