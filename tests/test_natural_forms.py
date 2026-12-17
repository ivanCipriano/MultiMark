"""Tests of the option ``canonical.natural_forms`` (§3.11 [v1.3.9], MD29).

The section is that of ``PIPELINE_metodo.md``, the specification of the method, version 1.3.9;
MD29 is a deviation from the MCSS paper, listed in ``docs/mcss_deviations.md``. With the option
there is no site with a constant operand in channels 2, 3 and 6; with ``const_left_zero`` there
is also no ``range_zero`` or ``slice_lower`` site.

Properties checked:

- reading: simple, negative and constant expressions, strings; constant on the left or on the
  right in the original; comparisons without constants stay sites;
- non-interference: for all the ``2^k`` writings the set of sites stays the initial one;
- no marked code has more comparisons or ``+``/``*`` with the constant on the left than the
  original;
- with ``off`` the reading is the one of before; with the option only sites are removed;
- embedding and detection, inventory, ``Config``.

Attributes:
    CL: Reading options with ``natural_forms="const_left"``.
    CLZ: Reading options with ``natural_forms="const_left_zero"``.
    FIXTURE: Failures of P2; the tests use their distinct original programs.
    SETTINGS: Hypothesis settings of the property test (30 examples, no deadline).
    EXTRA_COMBOS: Fragments for the ``2^k`` writings, besides ``COMBOS`` of
        ``test_same_kind_binding_order.py``: comparisons with a constant next to ``square``,
        ``list_comp`` and an ``operand_order`` inside an operand; and comparisons with a
        constant next to ``range_zero``, ``slice_lower`` and ``aug_assign``.
"""

from __future__ import annotations

import ast
import itertools
import json
import random
import textwrap
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from multimark._astindex import AstIndex
from multimark.channels import ReadOptions, is_constant_expr
from multimark.cli import inventory as inventory_cli
from multimark.config import Config, mcss_profile, multimark_base
from multimark.detect import detect
from multimark.embed import embed
from multimark.inventory import inventory_code
from multimark.layout import build_layout
from multimark.rewrite import WriteRequest, write_structural
from multimark.sites import find_sites
from multimark.synthetic import generate
from tests.test_same_kind_binding_order import COMBOS

CL = ReadOptions(natural_forms="const_left")
CLZ = ReadOptions(natural_forms="const_left_zero")
FIXTURE = Path(__file__).parent / "fixtures" / "p2_failures.jsonl"
SETTINGS = settings(max_examples=30, deadline=None, suppress_health_check=[HealthCheck.too_slow])


def _src(code: str) -> str:
    """Returns a code snippet without its common indentation and leading blank lines."""
    return textwrap.dedent(code).lstrip("\n")


def _channels(code: str, options: ReadOptions) -> list[str]:
    """Returns the channels of the sites of a snippet, in order.

    Args:
        code: Snippet, dedented with ``_src``.
        options: Reading options.

    Returns:
        The channel of every site.
    """
    return [s.channel for s in find_sites(AstIndex.from_code(_src(code)), options)]


@pytest.mark.parametrize(
    "expr",
    ["0", "-1", "+2", "10**9 + 7", "'a'", "3.5", "(1, 2)", "-(2 * 3)"],
)
def test_constant_expressions(expr: str) -> None:
    """Checks expressions that ``is_constant_expr`` treats as constant.

    Args:
        expr: Expression.
    """
    assert is_constant_expr(ast.parse(expr, mode="eval").body)


@pytest.mark.parametrize("expr", ["x", "-x", "x + 1", "f(1)", "a[0]", "(1, x)", "len(a)"])
def test_non_constant_expressions(expr: str) -> None:
    """Checks expressions that ``is_constant_expr`` does not treat as constant.

    Args:
        expr: Expression.
    """
    assert not is_constant_expr(ast.parse(expr, mode="eval").body)


@pytest.mark.parametrize(
    "compare",
    ["x < 10", "10 > x", "x == 0", "0 == x", "x >= -1", "x < 10**9 + 7", "s != 'a'", "'a' == s"],
)
def test_compare_with_constant_is_not_a_site(compare: str) -> None:
    """Checks that a comparison with a constant is a site only without the option.

    Args:
        compare: Comparison returned by the function.
    """
    code = f"def f(x, s):\n    return {compare}\n"
    assert _channels(code, ReadOptions()) in (["compare_dir"], ["equality_dir"])
    assert _channels(code, CL) == _channels(code, CLZ) == []


@pytest.mark.parametrize("compare", ["x < len(a)", "a[0] == x", "f(x) >= x.y", "x + 1 < len(a)"])
def test_compare_without_constant_stays(compare: str) -> None:
    """Checks that a comparison without constants stays a site.

    ``x + 1`` inside the operand is no longer an ``operand_order`` site; the comparison is.

    Args:
        compare: Comparison returned by the function.
    """
    code = f"def f(x, a):\n    return {compare}\n"
    compares = [c for c in _channels(code, CL) if c in ("compare_dir", "equality_dir")]
    assert len(compares) == 1, compare
    assert "operand_order" not in _channels(code, CL)


def test_operand_order_with_constant_is_not_a_site() -> None:
    """Checks that ``operand_order`` sites disappear with the option."""
    code = "def f(n, a):\n    return n + 1, 2 * a[0], a.x * 3\n"
    assert _channels(code, ReadOptions()).count("operand_order") == 3
    assert "operand_order" not in _channels(code, CL)


def test_operand_order_sites_always_have_a_constant() -> None:
    """Checks that every ``operand_order`` site of the fixture has a constant operand.

    By definition (§3.3.1) every ``operand_order`` site has a numeric constant on one side, so with
    the option the channel stays empty on the fixture too.
    """
    rows = [json.loads(line) for line in FIXTURE.read_text(encoding="utf-8").splitlines()]
    total = 0
    for code in {r["original_code"] for r in rows}:
        index = AstIndex.from_code(code)
        base = [s for s in find_sites(index, ReadOptions()) if s.channel == "operand_order"]
        total += len(base)
        nodes = [s.node for s in base if isinstance(s.node, ast.BinOp)]
        assert len(nodes) == len(base)
        assert all(is_constant_expr(n.left) or is_constant_expr(n.right) for n in nodes)
        assert not [s for s in find_sites(index, CL) if s.channel == "operand_order"]
    assert total > 0


def test_range_and_slice_by_mode() -> None:
    """Checks that only ``const_left_zero`` removes ``range_zero`` and ``slice_lower``."""
    code = "def f(a, n):\n    for i in range(0, n):\n        a = a[0:i] + a[:n]\n    return a\n"
    for options in (ReadOptions(), CL):
        chans = _channels(code, options)
        assert chans.count("range_zero") == 1 and chans.count("slice_lower") == 2
    chans = _channels(code, CLZ)
    assert "range_zero" not in chans and "slice_lower" not in chans


def test_other_channels_unchanged() -> None:
    """Checks that the other channels do not change with the option."""
    code = """
    def f(a, b):
        s = 0
        s = s + b
        out = []
        for x in a:
            out.append(x * x)
        if b is None:
            return None
        return out
    """
    assert _channels(code, CLZ) == _channels(code, ReadOptions())


def test_validation() -> None:
    """Checks the validation of the option in ``ReadOptions`` and ``Config``."""
    with pytest.raises(ValueError):
        ReadOptions(natural_forms="all")
    with pytest.raises(ValueError):
        ReadOptions(canonical="paper", natural_forms="const_left")
    with pytest.raises(ValueError):
        Config(canonical_natural_forms="x")
    for mode in ("const_left", "const_left_zero"):
        with pytest.raises(ValueError):
            mcss_profile().with_(canonical_natural_forms=mode)
        assert (
            multimark_base().with_(canonical_natural_forms=mode).read_options.natural_forms == mode
        )
    assert (
        multimark_base().canonical_natural_forms == mcss_profile().canonical_natural_forms == "off"
    )


EXTRA_COMBOS = {
    "constants_and_square": """
        def f(a, n):
            out = []
            for x in a:
                out.append(x * x)
            if n * n > len(a):
                return out
            return [y for y in a if y > 0], n + 1 < len(a)
        """,
    "constants_and_ranges": """
        def f(a, n):
            s = 0
            for i in range(0, n):
                if a[i] == 0:
                    s += 1
            t = a[0:n]
            return s, t, n * 2 < len(t)
        """,
}


@pytest.mark.parametrize("mode", ["const_left", "const_left_zero"])
@pytest.mark.parametrize("name", [*COMBOS, *EXTRA_COMBOS])
def test_all_writes_keep_site_set(name: str, mode: str) -> None:
    """Checks every writing of the sites of a fragment with the option.

    Args:
        name: Name of the fragment in ``COMBOS`` or ``EXTRA_COMBOS``.
        mode: Value of the option.
    """
    options = ReadOptions(natural_forms=mode)
    code = _src({**COMBOS, **EXTRA_COMBOS}[name])
    index = AstIndex.from_code(code)
    sites = find_sites(index, options)
    keys = [s.key for s in sites]
    assert len(sites) <= 10, (name, keys)
    if name in EXTRA_COMBOS:
        assert sites, name
    for bits in itertools.product((0, 1), repeat=len(sites)):
        new, unwritable = write_structural(
            code, index, [WriteRequest(s, b) for s, b in zip(sites, bits)]
        )
        assert not unwritable, (name, bits)
        after = find_sites(AstIndex.from_code(new), options)
        assert [s.key for s in after] == keys, (name, bits, new)
        assert [s.value for s in after] == list(bits), (name, bits, new)


def test_none_check_keeps_none_on_the_right() -> None:
    """Checks that every writing of ``none_check`` sites keeps ``None`` on the right."""
    code = "def f(a, b):\n    if a is None:\n        return b == None\n    return a is not None\n"
    index = AstIndex.from_code(code)
    sites = [s for s in find_sites(index, CL) if s.channel == "none_check"]
    assert len(sites) == 3
    for bits in itertools.product((0, 1), repeat=len(sites)):
        new, _ = write_structural(code, index, [WriteRequest(s, b) for s, b in zip(sites, bits)])
        for node in ast.walk(ast.parse(new)):
            if isinstance(node, ast.Compare):
                assert not (isinstance(node.left, ast.Constant) and node.left.value is None), new


def _const_left(code: str) -> int:
    """Counts comparisons and ``+``/``*`` with the constant on the left.

    Args:
        code: Source code.

    Returns:
        The number of comparisons with one operator, additions and multiplications whose left
        operand is constant and whose right operand is not.
    """
    n = 0
    for node in ast.walk(ast.parse(code)):
        if isinstance(node, ast.Compare) and len(node.ops) == 1:
            left, right = node.left, node.comparators[0]
        elif isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mult)):
            left, right = node.left, node.right
        else:
            continue
        n += int(is_constant_expr(left) and not is_constant_expr(right))
    return n


def _range_zero(code: str) -> int:
    """Counts the calls ``range(0, ...)`` with two arguments.

    Args:
        code: Source code.

    Returns:
        The number of calls.
    """
    return sum(
        isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "range"
        and len(n.args) == 2 and isinstance(n.args[0], ast.Constant) and n.args[0].value == 0
        for n in ast.walk(ast.parse(code))
    )  # fmt: skip


@SETTINGS
@given(
    seed=st.integers(0, 10**6),
    n_statements=st.integers(3, 40),
    n_functions=st.integers(1, 3),
    key=st.integers(0, 2**31 - 1),
    mode=st.sampled_from(["const_left", "const_left_zero"]),
    bits_per_name=st.sampled_from([1, 2]),
)
def test_marked_code_adds_no_constant_on_the_left(
    seed: int, n_statements: int, n_functions: int, key: int, mode: str, bits_per_name: int
) -> None:
    """Checks that the embedding adds no constant on the left.

    With ``const_left_zero`` the number of ``range(0, ...)`` does not change either; the detection
    agrees except for the wrong names.

    Args:
        seed: Seed of the synthetic fragment.
        n_statements: Number of statements per function.
        n_functions: Number of functions.
        key: Watermark key; it also seeds the message.
        mode: Value of the option.
        bits_per_name: Bits per name.
    """
    code = generate(seed, n_statements, n_functions)
    cfg = multimark_base().with_(canonical_natural_forms=mode, names_bits_per_name=bits_per_name)
    msg = [random.Random(key).getrandbits(1) for _ in range(cfg.message_bits)]
    r = embed(code, msg, key, cfg)
    assert r.status in ("OK", "PARTIAL", "FAILED")
    if r.status == "FAILED":
        assert r.reason == "no_sites", r.reason
        return
    assert r.extra["skipped_sites"] == 0
    assert _const_left(r.code) <= _const_left(code), r.code
    if mode == "const_left_zero":
        assert _range_zero(r.code) == _range_zero(code)
    d = detect(r.code, msg, key, cfg, registry_sizes=(1,))
    assert d.extra["agreement"] == d.extra["n_votes"] - r.extra["n_names_wrong"]


@pytest.mark.parametrize("mode", ["const_left", "const_left_zero"])
@pytest.mark.parametrize("name", list(EXTRA_COMBOS))
def test_roundtrip(name: str, mode: str) -> None:
    """Checks embedding and detection on the fragments of ``EXTRA_COMBOS``.

    Args:
        name: Name of the fragment.
        mode: Value of the option.
    """
    code = _src(EXTRA_COMBOS[name])
    cfg = multimark_base().with_(canonical_natural_forms=mode)
    for key in range(5):
        msg = [random.Random(key).getrandbits(1) for _ in range(cfg.message_bits)]
        r = embed(code, msg, key, cfg)
        assert r.status in ("OK", "PARTIAL"), r.reason
        d = detect(r.code, msg, key, cfg, registry_sizes=(1,))
        assert d.extra["agreement"] == d.extra["n_votes"] - r.extra["n_names_wrong"]
        assert _const_left(r.code) <= _const_left(code)


def test_only_removes_sites_on_fixture() -> None:
    """Checks on the fixture that the option only removes sites.

    The sites that stay have the value of ``off``, and ``off`` reads as before. The only exception:
    a ``list_comp`` loop that MD23 excluded because ``expr`` and ``it`` contained candidates of the
    same channel (for example two comparisons with a constant) can become a site, because those
    candidates are gone.
    """
    rows = [json.loads(line) for line in FIXTURE.read_text(encoding="utf-8").splitlines()]
    removed = 0
    for code in sorted({r["original_code"] for r in rows}):
        index = AstIndex.from_code(code)
        base = {(s.channel, id(s.node)): s.value for s in find_sites(index, ReadOptions())}
        assert base == {
            (s.channel, id(s.node)): s.value
            for s in find_sites(index, ReadOptions(natural_forms="off"))
        }
        for options in (CL, CLZ):
            got = {(s.channel, id(s.node)): s.value for s in find_sites(index, options)}
            kept = {k: v for k, v in got.items() if k[0] != "list_comp" or k in base}
            assert kept.items() <= base.items()
            removed += len(base) - len(kept)
    assert removed > 0


def test_list_comp_freed_by_md23() -> None:
    """Checks the exception of MD23: a ``list_comp`` site that appears with the option."""
    code = _src(
        """
        def f(a):
            out = []
            for x in range(a > 0):
                out.append(x < 1)
            return out
        """
    )
    off = _channels(code, ReadOptions())
    on = _channels(code, CL)
    assert "list_comp" not in off and "list_comp" in on
    assert "compare_dir" in off and "compare_dir" not in on


def test_layout_uses_option() -> None:
    """Checks that the layout uses the option."""
    code = "def f(x, a):\n    if x < 10:\n        return x < len(a)\n    return 0\n"
    index = AstIndex.from_code(code)
    off = build_layout(index, multimark_base(), 3)
    on = build_layout(index, multimark_base().with_(canonical_natural_forms="const_left"), 3)
    assert len(off.structural) == len(on.structural) + 1


def test_inventory_natural_forms() -> None:
    """Checks the counts of the inventory for the three values of the option."""
    code = "def f(a, n):\n    for i in range(0, n):\n        if a[i] == 0:\n            n = n + 1\n    return n < len(a)\n"  # noqa: E501
    off = inventory_code(code)
    cl = inventory_code(code, natural_forms="const_left")
    clz = inventory_code(code, natural_forms="const_left_zero")
    assert off["n_sites_structural"] > cl["n_sites_structural"] > clz["n_sites_structural"]
    assert cl["n_sites_operand_order"] == 0 and off["n_sites_operand_order"] == 0
    assert (off["n_sites_range_zero"], cl["n_sites_range_zero"], clz["n_sites_range_zero"]) == (
        1, 1, 0,
    )  # fmt: skip


def test_inventory_cli_natural_forms(tmp_path: Path) -> None:
    """Checks the option of the inventory command line.

    Without the option the summary stays the one of before; with ``--canonical paper`` the option is
    rejected.

    Args:
        tmp_path: Temporary directory of the test.
    """
    inp = tmp_path / "in.jsonl"
    inp.write_text(json.dumps({"code": "def f(x):\n    return x < 1, x < len(x)\n"}) + "\n")
    js = tmp_path / "s.json"
    txt = tmp_path / "s.txt"
    args = ["--input", str(inp), "--summary-json", str(js), "--summary", str(txt)]
    assert inventory_cli.main([*args, "--natural-forms", "const_left"]) == 0
    assert json.loads(js.read_text(encoding="utf-8"))["options"]["natural_forms"] == "const_left"
    assert "natural_forms=const_left" in txt.read_text(encoding="utf-8")
    assert inventory_cli.main(args) == 0
    assert "natural_forms" not in json.loads(js.read_text(encoding="utf-8"))["options"]
    assert "natural_forms" not in txt.read_text(encoding="utf-8")
    with pytest.raises(SystemExit):
        inventory_cli.main([*args, "--natural-forms", "const_left", "--canonical", "paper"])
