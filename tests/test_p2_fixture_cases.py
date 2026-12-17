"""Cases of criterion (a) of P2: all ``mcss`` cases and the ``rewrite_mismatch`` of ``multimark``.

The cases come from ``tests/fixtures/p2_failures.jsonl`` (attack ``none``, CodeNet files). The
keys of the benchmark are not in the fixture (``MethodAdapter.key`` derives them): the tests use
keys of their own, with the expected message of the case. After the fixes MD20-MD25 (deviations
from the MCSS paper, listed in ``docs/mcss_deviations.md``), embedding and detection with the
same key and message must give:

- a successful embedding (``OK``/``PARTIAL``), no skipped site, no unwritable name;
- the same sites before and after (no site lost or new);
- no wrong vote and no unreadable name, hence a consistent decoding: never ``inconsistent``,
  never a message different from the expected one.

Attributes:
    FIXTURE: Failures of P2.
    KEYS: Keys used for every case.
    CASES: The selected cases.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from multimark._astindex import AstIndex
from multimark.config import mcss_profile, multimark_base
from multimark.detect import detect
from multimark.embed import embed
from multimark.layout import build_layout

FIXTURE = Path(__file__).parent / "fixtures" / "p2_failures.jsonl"
KEYS = (1000, 1001, 1002, 20261117)


def _cases() -> list[dict]:
    """Returns the cases of ``mcss`` and those of ``multimark`` with a rewrite mismatch."""
    rows = [json.loads(line) for line in FIXTURE.read_text(encoding="utf-8").splitlines()]
    return [r for r in rows if r["method"] == "mcss" or "embed_rewrite_mismatch" in r["reasons"]]


CASES = _cases()


def test_fixture_selection() -> None:
    """Checks that the selection has 30 ``mcss`` cases and 1 ``multimark`` case."""
    methods = [r["method"] for r in CASES]
    assert methods.count("mcss") == 30 and methods.count("multimark") == 1


@pytest.mark.parametrize(
    "case",
    CASES,
    ids=[f"{r['method']}-{r['sample_id'].split('/')[1]}-{r['reasons'][0]}" for r in CASES],
)
def test_fixture_case_decodes_consistently(case: dict) -> None:
    """Checks embedding and detection of a case with every key of ``KEYS``.

    Args:
        case: Row of the fixture.
    """
    cfg = mcss_profile() if case["method"] == "mcss" else multimark_base()
    code = case["original_code"]
    msg = [int(c) for c in case["expected_message"]]
    expected = case["expected_message"]
    for key in KEYS:
        r = embed(code, msg, key, cfg)
        assert r.status in ("OK", "PARTIAL"), (key, r.reason, r.extra.get("error"))
        x = r.extra
        assert x["skipped_sites"] == 0, key
        assert x["n_names_unwritable"] == 0 and x["n_names_unread"] == 0, key
        assert x["n_names_wrong"] == 0, key
        before = build_layout(AstIndex.from_code(code), cfg, key)
        after = build_layout(AstIndex.from_code(r.code), cfg, key)
        assert [s.uid for s in after.slots] == [s.uid for s in before.slots], key
        assert [s.indices for s in after.slots] == [s.indices for s in before.slots], key
        d = detect(r.code, msg, key, cfg, registry_sizes=(1,), method=case["method"])
        assert d.extra["agreement"] == d.extra["n_votes"], key
        assert d.extra["decode_status"] != "inconsistent", key
        assert d.decoded_message in (None, expected), key
        if len({i for s in after.slots for i in s.indices}) == cfg.codeword_length:
            assert d.decoded_message == expected, key
