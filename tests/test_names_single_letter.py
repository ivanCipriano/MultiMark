"""Single-letter variables (``names.single_letter``, §3.11 and §4.2 item 9 [v1.2.6]).

The sections are those of ``PIPELINE_metodo.md``, the specification of the method, version
1.2.6. The three modes:

- ``exclude``: rule (c) of §3.6.1, ``len >= 2`` (default of ``multimark``, decision R of §7);
- ``extend_except_loop``: single-letter names allowed, except the targets of ``for`` and of
  comprehensions (default of ``mcss``, §4.2 item 9, outcome of v1.2.7);
- ``extend_all``: all single-letter names.

With V1/V1b (``mcss``) an extended single-letter name takes the suffix of §4.2 item 4 (``n = 0``
gives ``n_count``); with V2/V2b it follows the rule of all names (§3.6.4).

Attributes:
    CODE: A function with single-letter variables, loop and comprehension targets.
    MODULE_CODE: Module code with single-letter variables and a loop and a comprehension target.
    SL_CODE: Two functions with many single-letter variables, used for the round trip.
"""

from __future__ import annotations

import json
import random
from pathlib import Path

import pytest

from multimark._astindex import AstIndex
from multimark.cli.inventory import main as inventory_main
from multimark.codec import encode
from multimark.config import Config, mcss_profile, multimark_base
from multimark.detect import detect
from multimark.embed import embed
from multimark.inventory import inventory_code
from multimark.layout import build_layout
from multimark.names import (
    BASE_CANDIDATES,
    MAX_CANDIDATES,
    SINGLE_LETTER_MODES,
    StaticProposer,
    name_bit,
    name_sites,
    read_style,
    valid_new_name,
)
from multimark.synthetic import generate

CODE = """\
def f(data):
    n = 0
    s = ""
    total_count = 0
    for i in range(3):
        n += i
    for v in data:
        total_count += v
    m = [k for k in data]
    q = [q for q in data]
    return n, s, total_count, m
"""

MODULE_CODE = """\
x = 3
for j in range(x):
    pass
y = [z for z in range(x)]
"""


def _names(code: str, mode: str, module_level: bool = False) -> list[str]:
    """Returns the names of the name sites of a code.

    Args:
        code: Source code.
        mode: Value of ``single_letter``.
        module_level: Whether module variables are name sites.

    Returns:
        The names, in order.
    """
    sites = name_sites(AstIndex.from_code(code), module_level=module_level, single_letter=mode)
    return [s.name for s in sites]


def test_sites_by_mode() -> None:
    """Checks the name sites of each mode.

    ``i`` and ``v`` are ``for`` targets; ``q`` is also a comprehension target; ``k`` is only a
    comprehension target (rule (a)).
    """
    assert _names(CODE, "exclude") == ["total_count"]
    assert _names(CODE, "extend_except_loop") == ["n", "s", "total_count", "m"]
    assert _names(CODE, "extend_all") == ["n", "s", "total_count", "i", "v", "m", "q"]
    with pytest.raises(ValueError):
        _names(CODE, "other")


def test_module_level_sites_by_mode() -> None:
    """Checks the module name sites of each mode."""
    assert _names(MODULE_CODE, "exclude", module_level=True) == []
    assert _names(MODULE_CODE, "extend_except_loop", module_level=True) == ["x", "y"]
    assert _names(MODULE_CODE, "extend_all", module_level=True) == ["x", "j", "y"]


def test_underscore_and_self_stay_excluded() -> None:
    """Checks that ``_`` and ``self`` stay excluded with ``extend_all``."""
    code = "def f(self):\n    _ = 1\n    a = self\n    return a\n"
    assert _names(code, "extend_all") == ["a"]


def test_config_defaults_and_validation() -> None:
    """Checks the defaults of the two profiles and the validation of the mode."""
    assert multimark_base().names_single_letter == "exclude"
    assert mcss_profile().names_single_letter == "extend_except_loop"
    for mode in SINGLE_LETTER_MODES:
        assert Config(names_single_letter=mode).names_single_letter == mode
    with pytest.raises(ValueError):
        Config(names_single_letter="all")


def test_inventory_counts_by_mode() -> None:
    """Checks the counts of the inventory for each mode."""
    rows = {m: inventory_code(CODE, single_letter=m) for m in SINGLE_LETTER_MODES}
    assert [rows[m]["n_vars"] for m in SINGLE_LETTER_MODES] == [1, 4, 7]
    assert rows["extend_all"]["n_bits_v1"] == rows["extend_all"]["n_sites_structural"] + 14


def test_inventory_cli_single_letter(tmp_path: Path) -> None:
    """Checks the option of the inventory command line.

    Args:
        tmp_path: Temporary directory of the test.
    """
    inp = tmp_path / "in.jsonl"
    inp.write_text(json.dumps({"code": CODE}) + "\n", encoding="utf-8")
    for mode, expected in zip(SINGLE_LETTER_MODES, (1, 4, 7)):
        out = tmp_path / f"rows_{mode}.jsonl"
        js = tmp_path / f"s_{mode}.json"
        args = ["--input", str(inp), "--output", str(out), "--summary-json", str(js),
                "--single-letter", mode]  # fmt: skip
        assert inventory_main(args) == 0
        assert json.loads(out.read_text(encoding="utf-8").splitlines()[0])["n_vars"] == expected
        assert json.loads(js.read_text(encoding="utf-8"))["options"]["single_letter"] == mode
    with pytest.raises(SystemExit):
        inventory_main(["--input", str(inp), "--single-letter", "all"])


def test_v1_extends_with_type_suffix() -> None:
    """Checks that with V1 a single-letter name gets the suffix of its type.

    ``n`` and ``s`` become two-word names with the suffix of the type of the first binding; the
    ``for`` targets are not touched.
    """
    cfg = mcss_profile().with_(names_single_letter="extend_except_loop")
    msg = [random.Random(3).getrandbits(1) for _ in range(24)]
    r = embed(CODE, msg, 77, cfg)
    sites = name_sites(AstIndex.from_code(r.code), include_params=True,
                       single_letter="extend_except_loop")  # fmt: skip
    names = {s.name for s in sites}
    assert any(n.lower().replace("_", "") == "ncount" for n in names)
    assert any(n.lower().replace("_", "") == "sstr" for n in names)
    assert "i" in r.code and "for v in data" in r.code
    assert all(read_style(n) is not None for n in names if n not in ("data",))


def test_v2_single_letter_follows_proposer_order() -> None:
    """Checks that with V2 a single-letter name follows the order of the proposer.

    With V2 a single-letter name follows the rule of all names (§3.6.4): the candidates of the
    proposer in their order, then the extra suffixes up to 32; no type suffix.
    """
    code = "def f(a):\n    n = 0\n    return n + a\n"
    cfg = multimark_base().with_(names_single_letter="extend_all")
    proposer = StaticProposer()
    n_renamed = 0
    for key in range(40):
        msg = [random.Random(key).getrandbits(1) for _ in range(24)]
        layout = build_layout(AstIndex.from_code(code), cfg, key)
        (slot,) = layout.names
        want = encode(msg, cfg.t, cfg.code_matrix)[slot.indices[0]]
        r = embed(code, msg, key, cfg)
        (site,) = name_sites(AstIndex.from_code(r.code), single_letter="extend_all")
        if name_bit(key, "n") == want:
            assert site.name == "n"
            continue
        expected = next(
            c
            for k in (BASE_CANDIDATES, MAX_CANDIDATES)
            for c in proposer.propose(code, "f", "n", k=k)
            if valid_new_name(c, "n", {"f", "a", "n"}) and name_bit(key, c) == want
        )
        assert site.name == expected
        n_renamed += 1
    assert n_renamed > 0


SL_CODE = """\
def g(data, flag):
    n = len(data)
    s = ""
    t = []
    for i in range(0, n):
        t.append(data[i] * 2)
    w = [x for x in data if x is not None]
    if flag:
        r = n + 1
    else:
        r = 0
    return n, s, t, w, r


def h(values):
    a = 0
    b = 1.5
    for v in values:
        a += v
    c = a if a > 0 else b
    return c
"""


def _fragments() -> list[str]:
    """Returns ``SL_CODE`` alone and after six synthetic fragments."""
    out = [SL_CODE]
    for seed in range(6):
        out.append(generate(seed, 18, 2) + "\n\n" + SL_CODE)
    return out


@pytest.mark.parametrize("mode", ["extend_except_loop", "extend_all"])
@pytest.mark.parametrize("profile", ["multimark", "mcss"])
def test_roundtrip_single_letter(profile: str, mode: str) -> None:
    """Checks embedding and detection with single-letter names.

    The sites are the same before and after the embedding; the agreement misses only the wrong
    names; without wrong names the decoded message is never wrong, and it is right when the
    codeword is fully covered.

    Args:
        profile: ``multimark`` or ``mcss``.
        mode: Value of ``single_letter``.
    """
    base = multimark_base() if profile == "multimark" else mcss_profile()
    cfg = base.with_(names_single_letter=mode)
    method = "mcss" if profile == "mcss" else "multimark"
    n_decoded = 0
    for i, code in enumerate(_fragments()):
        for key in range(1000 + 10 * i, 1006 + 10 * i):
            msg = [random.Random(key).getrandbits(1) for _ in range(cfg.message_bits)]
            r = embed(code, msg, key, cfg)
            assert r.status in ("OK", "PARTIAL"), (r.reason, r.extra.get("error"))
            assert r.extra["skipped_sites"] == 0
            n_before = build_layout(AstIndex.from_code(code), cfg, key).n_bits
            layout = build_layout(AstIndex.from_code(r.code), cfg, key)
            assert layout.n_bits == n_before
            d = detect(r.code, msg, key, cfg, registry_sizes=(1,), method=method)
            assert d.extra["agreement"] == d.extra["n_votes"] - r.extra["n_names_wrong"]
            expected = "".join(map(str, msg))
            if r.extra["n_names_wrong"] == 0:
                assert d.decoded_message in (None, expected)
                covered = {j for s in layout.slots for j in s.indices}
                if len(covered) == cfg.codeword_length:
                    assert d.decoded_message == expected
            n_decoded += d.decoded_message == expected
    assert n_decoded > 0


def test_more_name_sites_with_extension() -> None:
    """Checks that each mode has more name sites than the previous one."""
    for base in (multimark_base(), mcss_profile()):
        counts = [
            len(
                build_layout(
                    AstIndex.from_code(SL_CODE), base.with_(names_single_letter=m), 5
                ).names
            )  # fmt: skip
            for m in SINGLE_LETTER_MODES
        ]
        assert counts[0] < counts[1] < counts[2]
