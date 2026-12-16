"""Equivalence of the P8 configurations, of the codec, of the error messages and of the profiles."""

from __future__ import annotations

import pytest

from multimark.cli.demo import PRESETS
from multimark.config import Config
from tests.equivalence import cases

EXPECTED_ALL = cases.load_expected()
EXPECTED = EXPECTED_ALL["p8"]
ACTUAL = None


def _actual() -> dict:
    global ACTUAL
    if ACTUAL is None:
        ACTUAL = cases.compute_p8_cases()
    return ACTUAL


def test_p8_case_names() -> None:
    assert sorted(_actual()) == sorted(EXPECTED["cases"])
    assert len(EXPECTED["cases"]) == 24 * len(cases.load_programs())


@pytest.mark.parametrize("name", sorted(EXPECTED["cases"]))
def test_p8_case(name: str) -> None:
    assert _actual()[name] == EXPECTED["cases"][name]


def test_p8_global_random_untouched() -> None:
    for case in EXPECTED["cases"].values():
        assert case["embed"]["global_random_untouched"]
        assert case["detect_marked"]["global_random_untouched"]
        assert case["detect_original"]["global_random_untouched"]


def test_p8_at_24_bits_equals_p6() -> None:
    """At 24 bits, B and D with names are the P6 configurations: same outputs."""
    for prog in cases.load_programs():
        pid = prog["program_id"]
        for p8, p6 in (("m24_B_names", "multimark_B"), ("m24_D_names", "multimark_D")):
            assert EXPECTED["cases"][f"{p8}|{pid}"] == EXPECTED_ALL["p6"][f"{p6}|{pid}"]


def test_codec() -> None:
    assert cases.compute_codec() == EXPECTED["codec"]


def test_errors() -> None:
    assert cases.compute_errors() == EXPECTED["errors"]


def test_profiles() -> None:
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
    """The P6 fields written in ``cases.py`` are those of the frozen presets of the demo."""
    method, native = cases.P6_CONFIGS[label]
    assert method == PRESETS[preset].method
    assert Config(**native) == PRESETS[preset].config().with_(registry_seed=cases.REGISTRY_SEED)
