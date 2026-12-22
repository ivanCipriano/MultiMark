"""Equivalence of the P8 configurations, of the codec, of the error messages and of the profiles.

Attributes:
    EXPECTED_ALL: All the expected outputs, read from ``fixtures/expected_p8.json``.
    EXPECTED: The ``p8`` part of ``EXPECTED_ALL``.
    ACTUAL: P8 cases of the current code, computed on first use.
"""

from __future__ import annotations

import pytest

from multimark.cli.demo import PRESETS
from multimark.config import Config
from tests.equivalence import cases

EXPECTED_ALL = cases.load_expected()
EXPECTED = EXPECTED_ALL["p8"]
ACTUAL = None


def _actual() -> dict:
    """Returns the P8 cases of the current code, computing them on the first call."""
    global ACTUAL
    if ACTUAL is None:
        ACTUAL = cases.compute_p8_cases()
    return ACTUAL


def test_p8_case_names() -> None:
    """Checks the names of the cases: 24 configurations for each program."""
    assert sorted(_actual()) == sorted(EXPECTED["cases"])
    assert len(EXPECTED["cases"]) == 24 * len(cases.load_programs())


@pytest.mark.parametrize("name", sorted(EXPECTED["cases"]))
def test_p8_case(name: str) -> None:
    """Checks the outputs of one case.

    Args:
        name: Name of the case, ``"<label>|<program_id>"``.
    """
    assert _actual()[name] == EXPECTED["cases"][name]


def test_p8_global_random_untouched() -> None:
    """Checks that embedding and detection never touch the global ``random`` generator."""
    for case in EXPECTED["cases"].values():
        assert case["embed"]["global_random_untouched"]
        assert case["detect_marked"]["global_random_untouched"]
        assert case["detect_original"]["global_random_untouched"]


def test_p8_at_24_bits_equals_p6() -> None:
    """Checks that at 24 bits B and D with names give the same outputs as in P6.

    At 24 bits these two P8 configurations are the P6 configurations.
    """
    for prog in cases.load_programs():
        pid = prog["program_id"]
        for p8, p6 in (("m24_B_names", "multimark_B"), ("m24_D_names", "multimark_D")):
            assert EXPECTED["cases"][f"{p8}|{pid}"] == EXPECTED_ALL["p6"][f"{p6}|{pid}"]


def test_codec() -> None:
    """Checks matrices, encoding and erasure decoding."""
    assert cases.compute_codec() == EXPECTED["codec"]


def test_errors() -> None:
    """Checks the type and message of the errors raised by invalid inputs."""
    assert cases.compute_errors() == EXPECTED["errors"]


def test_profiles() -> None:
    """Checks all the fields of the two profiles of the library."""
    assert cases.compute_profiles() == EXPECTED["profiles"]


@pytest.mark.parametrize(
    "label, preset",
    [
        ("mcss_main", "mcss_main"),
        ("multimark_B", "multimark_prudent"),
        ("multimark_D", "multimark_high_capacity"),
    ],
)
def test_p6_configs_match_demo_presets(label: str, preset: str) -> None:
    """Checks that the P6 fields written in ``cases.py`` are those of the frozen demo presets.

    Args:
        label: Label of the P6 configuration in ``cases.P6_CONFIGS``.
        preset: Name of the corresponding preset in ``multimark.cli.demo.PRESETS``.
    """
    method, native = cases.P6_CONFIGS[label]
    assert method == PRESETS[preset].method
    assert Config(**native) == PRESETS[preset].config().with_(registry_seed=cases.REGISTRY_SEED)
