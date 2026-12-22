"""Equivalence of ``multimark.candidates`` with the outputs of the ``p8`` library.

Checks counters, occurrences and their order, sample rows, summary, ranking and estimate (see
``candidates_cases.py``).

Attributes:
    EXPECTED: Expected outputs, read from ``fixtures/expected_candidates.json``.
    ACTUAL: Outputs of the current code, computed on first use.
"""

from __future__ import annotations

import pytest

from multimark.candidates import COUNTERS
from tests.equivalence import candidates_cases

EXPECTED = candidates_cases.load_expected()
ACTUAL = None


def _actual() -> dict:
    """Returns the outputs of the current code, computing them on the first call."""
    global ACTUAL
    if ACTUAL is None:
        ACTUAL = candidates_cases.compute()
    return ACTUAL


def test_input_names() -> None:
    """Checks that the current code and the expected file have the same inputs."""
    assert sorted(_actual()["inputs"]) == sorted(EXPECTED["inputs"])


@pytest.mark.parametrize("name", sorted(EXPECTED["inputs"]))
def test_input(name: str) -> None:
    """Checks the outputs of one input.

    Args:
        name: Name of the input.
    """
    assert _actual()["inputs"][name] == EXPECTED["inputs"][name]


def test_aggregate() -> None:
    """Checks the summary, the rankings and the estimates on all the rows together."""
    assert _actual()["aggregate"] == EXPECTED["aggregate"]


def test_every_counter_is_covered() -> None:
    """Checks that every counter is non-zero on at least one input."""
    seen = {k for case in EXPECTED["inputs"].values() for k, v in case["counts"].items() if v}
    assert seen == set(COUNTERS)


def test_registration_order_is_pinned() -> None:
    """Checks that the registration order is really tested.

    Some input must have occurrences registered in an order different from the sorted one.
    """
    assert any(
        [h[0] for h in case["scan_hits"]] != [h[0] for h in case["candidate_hits"]]
        for case in EXPECTED["inputs"].values()
    )
