"""Fixes MD20-MD25 (cases of criterion (a) of P2).

A site exists only if the writer can give it every value and the reading finds it again; the rule
depends only on the code that is read.
"""

from __future__ import annotations

import itertools
import random
from pathlib import Path

import pytest

from multimark._astindex import AstIndex
from multimark.channels import ReadOptions
from multimark.config import mcss_profile, multimark_base
from multimark.detect import detect
from multimark.embed import embed
from multimark.layout import build_layout
from multimark.names import (
    RETRY_SUFFIXES,
    TYPE_SUFFIXES,
    name_sites,
    render_style,
    segments,
    style_writable,
)
from multimark.rewrite import WriteRequest, write_structural
from multimark.sites import find_sites


def _texts(code: str, channel: str, options: ReadOptions) -> list[str]:
    """Returns the text of the sites of one channel.

    Args:
        code: Source code.
        channel: Name of the channel.
        options: Reading options.

    Returns:
        The unparsed node of every site of the channel, in reading order.
    """
    import ast

    return [
        ast.unparse(s.node)
        for s in find_sites(AstIndex.from_code(code), options)
        if s.channel == channel
    ]


@pytest.mark.parametrize(
    "name", ["count_3", "min_1", "X_1", "i_2", "check_3", "tR", "c_k", "x_ys_1"]
)
def test_style_not_writable(name: str) -> None:
    """Checks names that cannot be written in every style (MD20).

    Args:
        name: The name.
    """
    assert not style_writable(name)


@pytest.mark.parametrize("name", ["XYs", "Yes", "total_count", "nCount", "a", "N", "x1", "rowCol"])
def test_style_writable(name: str) -> None:
    """Checks names that can be written in every style, also after rendering (MD20).

    The rule also holds on the marked code.

    Args:
        name: The name.
    """
    assert style_writable(name)
    segs = segments(name)
    if len(segs) < 2:
        segs = [*segs, "val"]
    for style in range(4):
        assert style_writable(render_style(segs, style))


def test_v1b_needs_only_snake_and_camel() -> None:
    """Checks that V1b needs only snake and camel case (MD20).

    ``c_k`` becomes ``cK``, but ``CK`` is not read again as two segments.
    """
    assert style_writable("c_k", (0, 1))
    assert not style_writable("c_k", (0, 1, 2, 3))


def test_style_rule_only_for_style_variants() -> None:
    """Checks that the style rule applies only to the style variants (MD20).

    V2 keeps ``count_3``, V1 (four styles) does not; the MCSS layout also has the parameter ``d``.
    """
    code = "def f(d):\n    count_3 = 1\n    total_count = 2\n    return count_3 + total_count\n"
    index = AstIndex.from_code(code)
    assert [s.name for s in name_sites(index)] == ["count_3", "total_count"]
    assert [s.name for s in name_sites(index, styles=(0, 1, 2, 3))] == ["total_count"]
    mcss = build_layout(index, mcss_profile(), 3)
    assert [s.name.name for s in mcss.names if s.name] == ["d", "total_count"]


def test_retry_suffixes_order() -> None:
    """Checks that the retry suffixes start with the type suffixes and have no repeats."""
    assert RETRY_SUFFIXES[: len(TYPE_SUFFIXES)] == TYPE_SUFFIXES
    assert len(set(RETRY_SUFFIXES)) == len(RETRY_SUFFIXES)


def test_conflict_tries_next_suffix() -> None:
    """Checks that a conflict with an existing name tries the next suffix.

    ``q`` must be extended, but ``q_val`` (and its renderings) already exists: the next suffix is
    tried.
    """
    code = "q_val = 1\nq = 2\nqVal = 3\nQVal = 4\nQ_VAL = 5\nprint(q, q_val, qVal, QVal, Q_VAL)\n"
    cfg = mcss_profile()
    for key in range(12):
        msg = [random.Random(key).getrandbits(1) for _ in range(24)]
        r = embed(code, msg, key, cfg)
        assert r.extra["n_names_unwritable"] == 0, key
        assert r.extra["n_names_wrong"] == 0 and r.extra["n_names_unread"] == 0, key


def test_module_single_letter_extended_despite_parameter() -> None:
    """Checks that module single letters are extended despite a parameter with the same name.

    Case p00004: the parameters ``a, b`` of ``inverse`` and the module variables ``a, b``.
    """
    code = (
        "def inverse(a, b):\n    return a - b\n\n\n"
        "while True:\n    a, b = [float(i) for i in input().split()]\n    print(inverse(a, b))\n"
    )
    cfg = mcss_profile()
    for key in range(12):
        msg = [random.Random(key).getrandbits(1) for _ in range(24)]
        r = embed(code, msg, key, cfg)
        assert r.extra["n_names_unwritable"] == 0 and r.extra["n_names_unread"] == 0, key


def test_empty_literal_not_a_site_when_constructor_is_bound() -> None:
    """Checks that an empty literal is not a site when its constructor is bound (MD21)."""
    code = "def dict(a):\n    d = {}\n    return d\n\n\ndef g():\n    return [], {}\n"
    assert _texts(code, "empty_coll", ReadOptions()) == ["[]"]
    assert _texts(code, "empty_coll", ReadOptions(guards=False)) == ["{}", "[]", "{}"]


def test_paper_tie_with_inner_site_is_not_a_site() -> None:
    """Checks that a ``paper`` tie with a site inside is not a site (MD22).

    ``2 * c`` is an ``operand_order`` site: the comparison that contains it no longer has a
    direction given by its text.
    """
    code = "def f(a, b, c):\n    return a + b <= 2 * c, a + b <= c - b\n"
    paper = ReadOptions(canonical="paper", channels="mcss8")
    assert _texts(code, "compare_dir", paper) == ["a + b <= c - b"]
    assert _texts(code, "operand_order", paper) == ["2 * c"]


def test_list_comp_with_sites_in_element_and_iterable() -> None:
    """Checks ``list_comp`` with sites in the element and in the iterable (MD23).

    With positional linking, ``[]`` and ``n + 1`` change the order of visit, so the loop is not a
    site. With different channels, linking by function and channel does not depend on the order, so
    it is a site. With ``operand_order`` sites in both parts, it is never a site.
    """
    code = "def f(n):\n    g = [[] for _ in range(n + 1)]\n    return g\n"
    positional = ReadOptions(canonical="paper", channels="mcss8", visit_order=True)
    assert _texts(code, "list_comp", positional) == []
    assert _texts(code, "list_comp", ReadOptions(channels="mcss8")) == [
        "g = [[] for _ in range(n + 1)]"
    ]
    same = "def f(a):\n    g = [x + 1 for x in a[0:3] + 1]\n    return g\n"
    assert _texts(same, "list_comp", ReadOptions()) == []


@pytest.mark.parametrize(
    "code",
    [
        "def f(p, i):\n    if i:\n        t = 1\n        if t:\n            return 0\n"
        "        return t\n    return 2\n",
        "def g(n, i):\n    for i in range(n):\n        if n and i:\n            if n <= i:\n"
        "                break\n            n += i\n    return n\n",
        "def h(a, b):\n    if a:\n        b = 1\n    else:\n        if b:\n            return 1\n"
        "        b = 2\n    return b\n",
    ],
)
def test_else_return_inside_if_keeps_every_site(code: str) -> None:
    """Checks that every value of the sites is written and read again (MD24).

    The cases: in p03050 (``f``) the inner ``else_return`` closes the body of another
    ``else_return``; in p03050 (``main``) the ``else_return`` is the first statement of the body of
    a ``nested_if`` in form 1; in form 0, the first element of the ``orelse`` would become an
    ``elif``.

    Args:
        code: Source code.
    """
    index = AstIndex.from_code(code)
    sites = find_sites(index, ReadOptions())
    keys = [s.key for s in sites]
    for bits in itertools.product((0, 1), repeat=len(sites)):
        new, unwritable = write_structural(
            code, index, [WriteRequest(s, b) for s, b in zip(sites, bits)]
        )
        assert not unwritable
        after = find_sites(AstIndex.from_code(new), ReadOptions())
        assert [s.key for s in after] == keys, (bits, new)
        assert [s.value for s in after] == list(bits), (bits, new)


@pytest.mark.parametrize(
    "code, channel",
    [
        ("def f(d): t = [x for x in d]; return t\n", "list_comp"),
        ("def f(d):\n    y = 1; t = [x for x in d]\n    return t, y\n", "list_comp"),
        ("def f(d, c):\n    if c: t = [x for x in d]\n    return d\n", "list_comp"),
        ("def f(c, a, b): x = a if c else b; return x\n", "ternary"),
        ("def f(c, a, b):\n    q = 1; x = a if c else b\n    return x, q\n", "ternary"),
    ],
)
def test_shared_line_is_not_a_site(code: str, channel: str) -> None:
    """Checks that a ``list_comp`` or ``ternary`` on a shared line is not a site (MD25).

    Args:
        code: Source code.
        channel: Name of the channel.
    """
    assert _texts(code, channel, ReadOptions()) == []


def test_own_line_is_still_a_site() -> None:
    """Checks that the same constructs on their own line are still sites (MD25)."""
    code = "def f(d, c, a, b):\n    t = [x for x in d]\n    y = a if c else b\n    return t, y\n"
    assert len(_texts(code, "list_comp", ReadOptions())) == 1
    assert len(_texts(code, "ternary", ReadOptions())) == 1


def test_duplicate_fid_functions_round_trip() -> None:
    """Checks embedding and detection with functions with the same ``fid``.

    p03050: two functions ``main`` without parameters; the keys ``(fid, channel, rank)`` coincide.
    """
    code = (
        "def main():\n    ans = f(3)\n    print(ans)\n\n\n"
        "def f(x):\n    return x + 1\n\n\n"
        "def main():\n    ans = 0\n    for i in range(1, 9):\n        ans += i\n    print(ans)\n"
    )
    for cfg, method in ((mcss_profile(), "mcss"), (multimark_base(), "multimark")):
        for key in range(8):
            msg = [random.Random(key).getrandbits(1) for _ in range(24)]
            r = embed(code, msg, key, cfg)
            assert r.status in ("OK", "PARTIAL"), (method, key, r.extra.get("error"))
            assert r.extra["skipped_sites"] == 0
            d = detect(r.code, msg, key, cfg, registry_sizes=(1,), method=method)
            assert d.extra["agreement"] == d.extra["n_votes"] - r.extra["n_names_wrong"]


def test_inventory_counts_mcss_rules() -> None:
    """Checks that the inventory counts with the rules of MCSS."""
    from multimark.inventory import inventory_code

    code = (
        "def f(n):\n    count_3 = 1\n    grid = [[] for _ in range(n + 1)]\n"
        "    return grid, count_3\n"
    )
    base = inventory_code(code, channels="mcss8")
    mcss = inventory_code(code, channels="mcss8", linking="positional", name_variant="V1")
    assert (base["n_sites_list_comp"], base["n_vars"]) == (1, 2)
    assert (mcss["n_sites_list_comp"], mcss["n_vars"]) == (0, 1)


def test_inventory_cli_mcss_rules(tmp_path: Path) -> None:
    """Checks the options of the MCSS rules in the command line of the inventory.

    Args:
        tmp_path: Temporary directory of the test.
    """
    import json

    from multimark.cli.inventory import main

    inp = tmp_path / "in.jsonl"
    inp.write_text(json.dumps({"code": "def f():\n    count_3 = 1\n    return count_3\n"}) + "\n")
    js = tmp_path / "s.json"
    args = ["--input", str(inp), "--summary-json", str(js), "--summary", str(tmp_path / "s.txt")]
    assert main([*args, "--name-variant", "V1", "--linking", "positional"]) == 0
    options = json.loads(js.read_text(encoding="utf-8"))["options"]
    assert (options["name_variant"], options["linking"]) == ("V1", "positional")
