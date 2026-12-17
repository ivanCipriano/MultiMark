"""Equivalence of ``multimark.candidates``: counters, occurrences and their order, sample rows,
summary, ranking and estimate (see ``candidates_cases.py``)."""

from __future__ import annotations

import pytest

from multimark.candidates import COUNTERS
from tests.equivalence import candidates_cases

EXPECTED = candidates_cases.load_expected()
ACTUAL = None


def _actual() -> dict:
    global ACTUAL
    if ACTUAL is None:
        ACTUAL = candidates_cases.compute()
    return ACTUAL


def test_input_names() -> None:
    assert sorted(_actual()["inputs"]) == sorted(EXPECTED["inputs"])


@pytest.mark.parametrize("name", sorted(EXPECTED["inputs"]))
def test_input(name: str) -> None:
    assert _actual()["inputs"][name] == EXPECTED["inputs"][name]


def test_aggregate() -> None:
    assert _actual()["aggregate"] == EXPECTED["aggregate"]


def test_every_counter_is_covered() -> None:
    """Every counter is non-zero on at least one input."""
    seen = {k for case in EXPECTED["inputs"].values() for k, v in case["counts"].items() if v}
    assert seen == set(COUNTERS)


def test_registration_order_is_pinned() -> None:
    """Some input has occurrences registered in an order different from the sorted one, so the
    registration order is really checked."""
    assert any(
        [h[0] for h in case["scan_hits"]] != [h[0] for h in case["candidate_hits"]]
        for case in EXPECTED["inputs"].values()
    )
