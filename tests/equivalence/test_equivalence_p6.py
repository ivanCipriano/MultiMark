"""Equivalence of the three configurations frozen in P6 (``mcss`` main, ``multimark`` B and D).

Uses only names that also exist at ``b2b6c18``: the same test, with the same expected file, also
passes on the library used by P6.

Attributes:
    EXPECTED: Expected P6 cases, read from ``fixtures/expected_p8.json``.
    ACTUAL: P6 cases of the current code, computed on first use.
"""

from __future__ import annotations

import pytest

from tests.equivalence import cases

EXPECTED = cases.load_expected()["p6"]
ACTUAL = None


def _actual() -> dict:
    """Returns the P6 cases of the current code, computing them on the first call."""
    global ACTUAL
    if ACTUAL is None:
        ACTUAL = cases.compute_p6()
    return ACTUAL


def test_p6_case_names() -> None:
    """Checks the names of the cases: one per P6 configuration and program."""
    assert sorted(_actual()) == sorted(EXPECTED)
    assert len(EXPECTED) == len(cases.P6_CONFIGS) * len(cases.load_programs())


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_p6_case(name: str) -> None:
    """Checks the outputs of one case.

    Args:
        name: Name of the case, ``"<label>|<program_id>"``.
    """
    assert _actual()[name] == EXPECTED[name]


def test_p6_global_random_untouched() -> None:
    """Checks that embedding and detection never touch the global ``random`` generator."""
    for case in EXPECTED.values():
        assert case["embed"]["global_random_untouched"]
        assert case["detect_marked"]["global_random_untouched"]
        assert case["detect_original"]["global_random_untouched"]


def test_p6_covers_ok_and_failed() -> None:
    """Checks that the embeddings have both ``OK`` and ``FAILED``, and the reason ``no_sites``."""
    statuses = {c["embed"]["status"] for c in EXPECTED.values()}
    reasons = {c["embed"]["reason"] for c in EXPECTED.values()}
    assert "OK" in statuses and "FAILED" in statuses and "no_sites" in reasons
