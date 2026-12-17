"""Round-trip properties (§2 P1 step 6, §4.4 item 1) on generated synthetic fragments.

The sections are those of ``PIPELINE_metodo.md``, the specification of the method. This is a
reduced version for the suite: the full check (500 fragments x 100 keys) is
``python -m multimark.cli.selftest`` and its outcome is in ``docs/milestone_logs/P1_selftest.txt``.

Attributes:
    SETTINGS: Hypothesis settings of the property tests (25 examples, no deadline).
"""

from __future__ import annotations

import random

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from multimark._astindex import AstIndex
from multimark.cli.selftest import PROFILES, add_comments, readings, strip_comments
from multimark.detect import detect
from multimark.embed import embed
from multimark.layout import build_layout
from multimark.synthetic import generate

SETTINGS = settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.too_slow])


@SETTINGS
@given(
    seed=st.integers(0, 10**6),
    n_statements=st.integers(3, 45),
    n_functions=st.integers(1, 3),
    key=st.integers(0, 2**31 - 1),
    profile=st.sampled_from(sorted(PROFILES)),
)
def test_roundtrip(seed: int, n_statements: int, n_functions: int, key: int, profile: str) -> None:
    """Checks embedding and detection on a synthetic fragment.

    The embedding writes every site; the agreement misses only the wrong names; without wrong names
    the decoded message is never a wrong message, and it is the right one when the codeword is fully
    covered; with fewer sites than codeword bits there are erasures or the decoding is ``ok``.

    Args:
        seed: Seed of the fragment.
        n_statements: Number of statements per function.
        n_functions: Number of functions.
        key: Watermark key; it also seeds the message.
        profile: Name of the profile in ``PROFILES`` of the selftest.
    """
    cfg = PROFILES[profile]
    method = "mcss" if profile == "mcss" else "multimark"
    code = generate(seed, n_statements, n_functions)
    msg = [random.Random(key).getrandbits(1) for _ in range(cfg.message_bits)]
    r = embed(code, msg, key, cfg)
    assert r.status in ("OK", "PARTIAL"), (r.reason, r.extra.get("error"))
    assert r.extra["skipped_sites"] == 0
    d = detect(r.code, msg, key, cfg, registry_sizes=(1,), method=method)
    n_votes = d.extra["n_votes"]
    assert d.extra["agreement"] == n_votes - r.extra["n_names_wrong"]
    expected = "".join(map(str, msg))
    if r.extra["n_names_wrong"] == 0:
        assert d.decoded_message in (None, expected)
    layout = build_layout(AstIndex.from_code(r.code), cfg, key)
    covered = len({i for s in layout.slots for i in s.indices}) == cfg.codeword_length
    if covered and r.extra["n_names_wrong"] == 0:
        assert d.decoded_message == expected
    if r.extra["n_sites"] < cfg.codeword_length:
        assert d.extra["n_erasures"] > 0 or d.extra["decode_status"] == "ok"


@SETTINGS
@given(seed=st.integers(0, 10**6), key=st.integers(0, 2**31 - 1),
       profile=st.sampled_from(sorted(PROFILES)))  # fmt: skip
def test_readings_invariant_to_comments(seed: int, key: int, profile: str) -> None:
    """Checks that adding and removing comments does not change the readings.

    Args:
        seed: Seed of the fragment and of the message.
        key: Watermark key.
        profile: Name of the profile in ``PROFILES`` of the selftest.
    """
    cfg = PROFILES[profile]
    code = generate(seed, 20, 2)
    msg = [random.Random(seed).getrandbits(1) for _ in range(cfg.message_bits)]
    marked = embed(code, msg, key, cfg).code
    base = readings(marked, cfg, key)
    assert readings(add_comments(marked), cfg, key) == base
    assert readings(strip_comments(add_comments(marked)), cfg, key) == base


def test_readings_invariant_to_black() -> None:
    """Checks that reformatting with ``black`` does not change the readings (skipped without it)."""
    black = __import__("pytest").importorskip("black")
    for seed in range(8):
        for cfg in PROFILES.values():
            code = generate(seed, 25, 2)
            msg = [random.Random(seed).getrandbits(1) for _ in range(cfg.message_bits)]
            marked = embed(code, msg, 1000 + seed, cfg).code
            reformatted = black.format_str(add_comments(marked), mode=black.Mode(line_length=60))
            assert readings(reformatted, cfg, 1000 + seed) == readings(marked, cfg, 1000 + seed)
