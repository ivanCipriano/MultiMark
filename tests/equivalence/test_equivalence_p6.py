"""Equivalence of the three configurations frozen in P6 (``mcss`` main, ``multimark`` B and D).

Uses only names that also exist at ``b2b6c18``: the same test, with the same expected file, also
passes on the library used by P6.
"""

from __future__ import annotations

import pytest

from tests.equivalence import cases

EXPECTED = cases.load_expected()["p6"]
ACTUAL = None


def _actual() -> dict:
    global ACTUAL
    if ACTUAL is None:
        ACTUAL = cases.compute_p6()
    return ACTUAL


def test_p6_case_names() -> None:
    assert sorted(_actual()) == sorted(EXPECTED)
    assert len(EXPECTED) == len(cases.P6_CONFIGS) * len(cases.load_programs())


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_p6_case(name: str) -> None:
    assert _actual()[name] == EXPECTED[name]


def test_p6_global_random_untouched() -> None:
    for case in EXPECTED.values():
        assert case["embed"]["global_random_untouched"]
        assert case["detect_marked"]["global_random_untouched"]
        assert case["detect_original"]["global_random_untouched"]


def test_p6_covers_ok_and_failed() -> None:
    statuses = {c["embed"]["status"] for c in EXPECTED.values()}
    reasons = {c["embed"]["reason"] for c in EXPECTED.values()}
    assert "OK" in statuses and "FAILED" in statuses and "no_sites" in reasons
