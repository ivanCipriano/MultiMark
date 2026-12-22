"""Tests of the inventory of the candidate channels (P0-bis).

One fragment per pattern and form, absent cases, aggregation, estimate and command line.

Attributes:
    CASES: ``(fragment, counter, expected occurrences)``. Every pattern has its forms and at
        least one absent case. The patterns, by letter (with the transformation they come from,
        when there is one):

        - a. superfluous ``else`` after ``return`` (T16);
        - b. ``range(len(a))`` with ``a[i]`` / ``enumerate`` (T38);
        - c. ``x*x`` / ``x**2`` (T7);
        - d. ``not a == b`` / ``a != b``;
        - e. ``len(a) == 0``, ``len(a) > 0`` / ``a``, ``not a`` in a condition;
        - f. ``a[0:n]`` / ``a[:n]``, ``a[i:len(a)]`` / ``a[i:]`` (T2);
        - g. methods of ``str`` (T39); ``f0_guarded`` counts a receiver that is certainly a
          ``str`` (guard of channel 15, not adopted), not when ``input`` or ``str`` is redefined;
        - h. ``if c: return True else: return False`` / ``return bool(c)`` / ``return c``;
        - i. ``elif`` / ``else: if`` (T9): same AST, a single counter;
        - j. nested ``if`` / ``if a and b`` (T17);
        - k. ``range(0, n)`` / ``range(n)``;
        - l. ``a == b or a == c`` / ``a in (b, c)`` (T6);
        - m. ``[x for x in a]`` / ``list(a)`` (T31);
        - n. ``sorted(a)[::-1]`` / ``sorted(a, reverse=True)``;
        - o. f-string / ``format`` / concatenation with ``str()``; a nested format spec does not
          count;
        - p. ``a == True`` and similar / ``a``, ``not a`` (the same as e.f1);
        - q. ``while True`` with a single ``if ...: break`` at the top / ``while not cond``; the
          ``break`` of a nested ``for`` does not count;
        - r. constant ``**`` constant;
        - s. ``d.get(k, None)`` / ``d.get(k)``;
        - t. ``return None`` / ``return``;
        - u. ``x = x + 1`` / ``x += 1`` (for comparison);
        - v. ``max(a, b)`` / ``a if a > b else b``;
        - w. ``s == ""`` / ``not s`` / ``len(s) == 0``.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from multimark.candidates import (
    COUNTERS,
    PATTERNS,
    PATTERNS_BY_NAME,
    added_sites,
    candidate_hits,
    count_candidates,
    estimate,
    estimate_counters,
    rank_patterns,
    sample_row,
    summarize_candidates,
)
from multimark.cli.candidates import main
from tests.helpers import src


def counts(code: str) -> dict:
    """Counts the candidates of a code.

    Args:
        code: Source code, dedented by ``src``.

    Returns:
        The counters of the candidates.
    """
    out = count_candidates(src(code))
    assert out is not None
    return out


CASES = [
    ("def f(c):\n    if c:\n        return 1\n    else:\n        return 2\n", "else_return_f0", 1),
    ("def f(c):\n    if c:\n        return 1\n    return 2\n", "else_return_f1", 1),
    ("def f(c):\n    if c:\n        g()\n        return 1\n    return 2\n", "else_return_f1", 0),
    ("def f(c):\n    if c:\n        return 1\n    g()\n", "else_return_f1", 0),
    ("def f(a):\n    for i in range(len(a)):\n        print(a[i])\n", "range_len_f0", 1),
    ("def f(a, b):\n    for i in range(len(a)):\n        print(b[i])\n", "range_len_f0", 0),
    ("def f(a):\n    for i, x in enumerate(a):\n        print(x)\n", "range_len_f1", 1),
    ("def f(a):\n    for i, x in enumerate(a, start=1):\n        print(x)\n", "range_len_f1", 0),
    ("def f(x):\n    return x * x\n", "square_f0", 1),
    ("def f(x):\n    return g(x) * g(x)\n", "square_f0", 0),
    ("def f(x):\n    return x ** 2\n", "square_f1", 1),
    ("def f(x):\n    return x ** 3\n", "square_f1", 0),
    ("def f(a, b):\n    return not a == b\n", "not_eq_f0", 1),
    ("def f(a, b):\n    return a != b\n", "not_eq_f1", 1),
    ("def f(a, b):\n    return not a < b\n", "not_eq_f0", 0),
    ("def f(a):\n    return len(a) == 0, len(a) > 0\n", "len_test_f0", 2),
    ("def f(a):\n    return len(a) >= 0, len(a) == 1\n", "len_test_f0", 0),
    ("def f(a, b):\n    if not a and b.c:\n        pass\n", "len_test_f1", 2),
    ("def f(a):\n    return not a\n", "len_test_f1", 0),
    ("def f(a, n, i):\n    return a[0:n], a[i:len(a)]\n", "slice_bound_f0", 2),
    ("def f(a, n, i):\n    return a[:n], a[i:]\n", "slice_bound_f1", 2),
    ("def f(a, n, i):\n    return a[i:n], a[:], a[::2]\n", "slice_bound_f0", 0),
    ("def f(a, n, i):\n    return a[i:n], a[:], a[::2]\n", "slice_bound_f1", 0),
    ("def f(s):\n    return s.split(','), ','.join(s), s.strip()\n", "str_method_f0", 3),
    ("def f(s):\n    return str.split(s, ',')\n", "str_method_f1", 1),
    ("def f(s):\n    return str.split(s, ',')\n", "str_method_f0", 0),
    ("def f(s):\n    return s.encode()\n", "str_method_f0", 0),
    ("def f(x):\n    return ','.join(x), f'{x}'.upper(), input().split()\n",
     "str_method_f0_guarded", 3),
    ("def f(x):\n    return str(x).strip(), repr(x).lower(), format(x).replace('a', 'b')\n",
     "str_method_f0_guarded", 3),
    ("def f(s, x):\n    return s.split(), x.y.strip(), g(x).lower(), b'a'.split()\n",
     "str_method_f0_guarded", 0),
    ("def input():\n    pass\ndef f():\n    return input().split()\n",
     "str_method_f0_guarded", 0),
    ("str = bytes\ndef f():\n    return 'a'.split()\n", "str_method_f0_guarded", 0),
    ("def f(s):\n    return str.split(s)\n", "str_method_f0_guarded", 0),
    ("def f(c):\n    if c:\n        return True\n    else:\n        return False\n",
     "bool_return_f0", 1),
    ("def f(c):\n    if c:\n        return False\n    else:\n        return True\n",
     "bool_return_f0", 0),
    ("def f(c):\n    return bool(c)\n", "bool_return_f1", 1),
    ("def f(a, b):\n    return a < b\n", "bool_return_f2", 1),
    ("def f(a, b):\n    return a\n", "bool_return_f2", 0),
    ("def f(a, b):\n    if a:\n        pass\n    elif b:\n        pass\n", "elif_f0", 1),
    ("def f(a, b):\n    if a:\n        pass\n    else:\n        if b:\n            pass\n",
     "elif_f0", 1),
    ("def f(a, b):\n    if a:\n        pass\n    else:\n        g()\n", "elif_f0", 0),
    ("def f(a, b):\n    if a:\n        if b:\n            g()\n", "nested_if_f0", 1),
    ("def f(a, b):\n    if a:\n        if b:\n            g()\n        else:\n            h()\n",
     "nested_if_f0", 0),
    ("def f(a, b):\n    if a and b:\n        g()\n", "nested_if_f1", 1),
    ("def f(a, b):\n    if a and b:\n        g()\n    else:\n        h()\n", "nested_if_f1", 0),
    ("def f(n):\n    return range(0, n)\n", "range_zero_f0", 1),
    ("def f(n):\n    return range(n)\n", "range_zero_f1", 1),
    ("def f(n):\n    return range(1, n)\n", "range_zero_f0", 0),
    ("def f(a, b, c):\n    return a == b or a == c\n", "or_eq_f0", 1),
    ("def f(a, b, c):\n    return a == b or c == b\n", "or_eq_f0", 0),
    ("def f(a, b, c):\n    return a in (b, c), a in [b, c]\n", "or_eq_f1", 2),
    ("def f(a, b):\n    return a in b\n", "or_eq_f1", 0),
    ("def f(a):\n    return [x for x in a]\n", "identity_comp_f0", 1),
    ("def f(a):\n    return [x + 1 for x in a], [x for x in a if x]\n", "identity_comp_f0", 0),
    ("def f(a):\n    return list(a)\n", "identity_comp_f1", 1),
    ("def f(a):\n    return list(), list(a, b)\n", "identity_comp_f1", 0),
    ("def f(a):\n    return sorted(a)[::-1]\n", "sorted_rev_f0", 1),
    ("def f(a):\n    return sorted(a)[::2], a[::-1]\n", "sorted_rev_f0", 0),
    ("def f(a):\n    return sorted(a, reverse=True)\n", "sorted_rev_f1", 1),
    ("def f(a):\n    return sorted(a, reverse=False)\n", "sorted_rev_f1", 0),
    ("def f(x):\n    return f'{x:>{4}}'\n", "str_build_f0", 1),
    ("def f(x):\n    return '{}'.format(x)\n", "str_build_f1", 1),
    ("def f(x):\n    return 'a' + str(x) + 'b'\n", "str_build_f2", 1),
    ("def f(x):\n    return 'a' + x\n", "str_build_f2", 0),
    ("def f(a):\n    return a == True, a == False, a is True, a is False\n", "bool_cmp_f0", 4),
    ("def f(a):\n    return a == 1, a is None\n", "bool_cmp_f0", 0),
    ("def f(a):\n    while a:\n        pass\n", "bool_cmp_f1", 1),
    ("def f(c):\n    while True:\n        if c():\n            break\n        g()\n",
     "while_break_f0", 1),
    ("def f(c):\n    while True:\n        if c():\n            break\n        if d():\n"
     "            break\n", "while_break_f0", 0),
    ("def f(c):\n    while True:\n        g()\n        if c():\n            break\n",
     "while_break_f0", 0),
    ("def f(c):\n    while True:\n        if c():\n            break\n        for x in y:\n"
     "            break\n", "while_break_f0", 1),
    ("def f(c):\n    while not c():\n        g()\n", "while_break_f1", 1),
    ("def f(c):\n    while c():\n        g()\n", "while_break_f1", 0),
    ("def f():\n    return 10 ** 3\n", "const_pow_f0", 1),
    ("def f(x):\n    return 10 ** x, 1000, 1e3\n", "const_pow_f0", 0),
    ("def f(d, k):\n    return d.get(k, None)\n", "get_none_f0", 1),
    ("def f(d, k):\n    return d.get(k)\n", "get_none_f1", 1),
    ("def f(d, k):\n    return d.get(k, 0)\n", "get_none_f0", 0),
    ("def f():\n    return None\n", "return_none_f0", 1),
    ("def f():\n    return\n", "return_none_f1", 1),
    ("def f():\n    return 0\n", "return_none_f0", 0),
    ("def f(x):\n    x = x + 1\n    x -= 2\n", "aug_inc_f0", 1),
    ("def f(x):\n    x = x + 1\n    x -= 2\n", "aug_inc_f1", 1),
    ("def f(x, y):\n    x += y\n", "aug_inc_f1", 0),
    ("def f(a, b):\n    return max(a, b)\n", "max_ternary_f0", 1),
    ("def f(a, b):\n    return max(a), max(a, b, c)\n", "max_ternary_f0", 0),
    ("def f(a, b):\n    return a if a > b else b, b if a < b else a\n", "max_ternary_f1", 2),
    ("def f(a, b):\n    return a if a < b else b\n", "max_ternary_f1", 0),
    ("def f(s):\n    return s == '', '' == s\n", "empty_str_f0", 2),
    ("def f(s):\n    return s == ' '\n", "empty_str_f0", 0),
    ("def f(s):\n    if not s:\n        pass\n", "empty_str_f1", 1),
    ("def f(s):\n    return len(s) == 0, len(s) > 0\n", "empty_str_f2", 1),
]  # fmt: skip


@pytest.mark.parametrize("code,counter,expected", CASES)
def test_pattern_counts(code: str, counter: str, expected: int) -> None:
    """Checks the count of one counter on one fragment.

    Args:
        code: The fragment.
        counter: Name of the counter, without the ``cand_`` prefix.
        expected: Expected occurrences.
    """
    assert counts(code)[f"cand_{counter}"] == expected


def test_every_pattern_and_form_is_tested() -> None:
    """Checks that every counter has a positive case and every pattern an absent one."""
    tested = {f"cand_{c}" for _, c, n in CASES if n > 0}
    absent = {f"cand_{c}" for _, c, n in CASES if n == 0}
    assert tested == set(COUNTERS)
    assert {p.name for p in PATTERNS} == {c[5:].rsplit("_f", 1)[0] for c in absent}


def test_guarded_is_subset_of_f0() -> None:
    """Checks that ``str_method_f0_guarded`` counts a subset of ``str_method_f0``."""
    c = counts("def f(s):\n    return 'a'.join(s), s.join('a')\n")
    assert (c["cand_str_method_f0"], c["cand_str_method_f0_guarded"]) == (2, 1)
    assert PATTERNS_BY_NAME["str_method"].counter(2) == "cand_str_method_f0_guarded"


def test_letters_and_names_are_unique() -> None:
    """Checks that the letters of the patterns are a to w and the names are unique."""
    assert [p.letter for p in PATTERNS] == list("abcdefghijklmnopqrstuvw")
    assert len(PATTERNS_BY_NAME) == len(PATTERNS)


def test_counting_does_not_change_code() -> None:
    """Checks that counting does not change the code."""
    code = src("def f(a):\n    return a[0:2] if not a else a[:2]\n")
    before = code
    count_candidates(code)
    assert code == before


def test_formatting_and_comments_do_not_matter() -> None:
    """Checks that formatting and comments do not change the counts."""
    a = counts("def f(a):\n    return a[0:2], len(a) == 0\n")
    b = counts("def f(a):   # c\n    return (a[0 : 2],\n            len( a )==0)\n")
    assert a == b


def test_syntax_error() -> None:
    """Checks the result for a code that does not parse."""
    assert count_candidates("def f(:\n") is None
    assert sample_row("def f(:\n") == {"parse_ok": False}


def test_hits_have_positions() -> None:
    """Checks that the occurrences have line, column and text."""
    hits = candidate_hits("def f(n):\n    return range(0, n)\n")
    assert ("cand_range_zero_f0", 2, 11, "range(0, n)") in hits


def test_estimate_counters() -> None:
    """Checks the counters used by the two estimates.

    u (already a channel), i and r (same AST) are out of both estimates. The prudent exclusions,
    confirmed, are e.f1, g.f0, h.f2, p and w. With ``all_forms``, ``f0_guarded`` is inside ``f0``
    and is not added twice, and the repeated counters (p.f1, w.f1, w.f2) are left out.
    """
    for name in ("aug_inc", "elif", "const_pow"):
        assert estimate_counters(PATTERNS_BY_NAME[name]) == ()
        assert estimate_counters(PATTERNS_BY_NAME[name], all_forms=True) == ()
    assert estimate_counters(PATTERNS_BY_NAME["len_test"]) == ("cand_len_test_f0",)
    assert estimate_counters(PATTERNS_BY_NAME["str_method"]) == (
        "cand_str_method_f1",
        "cand_str_method_f0_guarded",
    )
    assert estimate_counters(PATTERNS_BY_NAME["str_method"], all_forms=True) == (
        "cand_str_method_f0",
        "cand_str_method_f1",
    )
    assert estimate_counters(PATTERNS_BY_NAME["bool_return"]) == (
        "cand_bool_return_f0",
        "cand_bool_return_f1",
    )
    assert estimate_counters(PATTERNS_BY_NAME["bool_cmp"]) == ()
    assert estimate_counters(PATTERNS_BY_NAME["empty_str"]) == ()
    assert estimate_counters(PATTERNS_BY_NAME["len_test"], all_forms=True) == (
        "cand_len_test_f0",
        "cand_len_test_f1",
    )
    assert estimate_counters(PATTERNS_BY_NAME["bool_cmp"], all_forms=True) == ("cand_bool_cmp_f0",)
    assert estimate_counters(PATTERNS_BY_NAME["empty_str"], all_forms=True) == (
        "cand_empty_str_f0",
    )


def test_len_test_extended_forms() -> None:
    """Checks the extended forms of ``len_test``; w.f2 stays only ``len(s) == 0``."""
    assert counts("def f(a):\n    return len(a) != 0, len(a) >= 1\n")["cand_len_test_f0"] == 2
    assert counts("def f(a):\n    return len(a) != 0, len(a) >= 1\n")["cand_empty_str_f2"] == 0


def _added(code: str, names: list, variant: str) -> int:
    """Returns the sites added by some patterns to a code.

    Args:
        code: Source code, dedented by ``src``.
        names: Names of the patterns, in order.
        variant: ``prudent`` or ``no_overlap``.

    Returns:
        The number of added sites.
    """
    return added_sites(sample_row(src(code)), names, variant)


def test_no_overlap_existing_sites_win() -> None:
    """Checks that without overlaps the existing sites win.

    ``a != 1`` is an ``equality_dir`` site, so d.f1 does not count; ``len(a) > 0`` is a
    ``compare_dir`` site, so e.f0 does not count; ``a != b`` (same kind) is not a site, so d.f1
    counts.
    """
    code = "def f(a):\n    return a != 1\n"
    assert _added(code, ["not_eq"], "prudent") == 1
    assert _added(code, ["not_eq"], "no_overlap") == 0
    assert _added("def f(a):\n    return len(a) > 0\n", ["len_test"], "no_overlap") == 0
    assert _added("def f(a, b):\n    return a != b\n", ["not_eq"], "no_overlap") == 1


def test_no_overlap_between_patterns_follows_order() -> None:
    """Checks that overlaps between patterns follow their order.

    Independent occurrences in the same sample all count.
    """
    loop = "def f(a):\n    for i in range(len(a)):\n        print(a[i])\n"
    assert _added(loop, ["range_len", "range_zero"], "prudent") == 2
    assert _added(loop, ["range_len", "range_zero"], "no_overlap") == 1
    assert _added(loop, ["range_zero", "range_len"], "no_overlap") == 1
    both = "def f(c):\n    if c:\n        return True\n    else:\n        return False\n"
    assert _added(both, ["else_return", "bool_return"], "prudent") == 2
    assert _added(both, ["else_return", "bool_return"], "no_overlap") == 1
    two = "def f(n, m):\n    return range(0, n), range(0, m)\n"
    assert _added(two, ["range_zero"], "no_overlap") == 2


def test_rank_no_overlap_ignores_hits_on_sites() -> None:
    """Checks that the ``no_overlap`` ranking ignores occurrences on sites.

    Ties are broken by letter (d before k).
    """
    rows = [sample_row("def f(a, b):\n    return a != 1, a != 2, a != b, range(0, 3)\n")]
    assert dict(rank_patterns(rows))["not_eq"] == 3
    ranking = rank_patterns(rows, "no_overlap")
    assert dict(ranking)["not_eq"] == 1
    assert ranking[0] == ("not_eq", 1) and ranking[1] == ("range_zero", 1)
    with pytest.raises(ValueError):
        rank_patterns(rows, "nope")


def _rows() -> list:
    """Returns the rows of two samples and of one that does not parse."""
    return [
        sample_row("def f(a):\n    return a[0:1], a[0:2], range(0, 3)\n"),
        sample_row("def f(a):\n    return range(0, 3)\n"),
        sample_row("def f(:\n"),
    ]


def test_summary() -> None:
    """Checks the summary of the candidates."""
    s = summarize_candidates(_rows())
    assert (s["n_samples"], s["n_parsed"]) == (3, 2)
    st = s["counters"]["cand_range_zero_f0"]
    assert (st["total"], st["mean"], st["frac_ge_1"]) == (2, 1.0, 1.0)
    assert s["counters"]["cand_slice_bound_f0"]["frac_ge_1"] == 0.5


def test_ranking_and_estimate() -> None:
    """Checks the ranking and the estimate.

    Ties are broken by letter (f before k). With no pattern no sample has a site: ``a`` and ``f``
    are not name sites.
    """
    rows = _rows()
    ranking = rank_patterns(rows)
    assert ranking[:2] == [("slice_bound", 2), ("range_zero", 2)]
    assert all(total == 0 for _, total in ranking[2:])
    assert "len_test" in [n for n, _ in ranking] and "elif" not in [n for n, _ in ranking]
    assert added_sites(rows[0], ["range_zero", "slice_bound"]) == 3
    est = estimate(rows, ranking, ks=(1, 2), thresholds=(1, 3))
    assert est[0]["frac_ge_1"] == 0.0
    assert est[1] == {"patterns": ["slice_bound"], "frac_ge_1": 0.5, "frac_ge_3": 0.0}
    assert est[2] == {"patterns": ["slice_bound", "range_zero"], "frac_ge_1": 1.0, "frac_ge_3": 0.5}
    assert math.isnan(estimate([], [], ks=(), thresholds=(8,))[0]["frac_ge_8"])
    est_no = estimate(rows, rank_patterns(rows, "no_overlap"), ks=(2,), thresholds=(3,),
                      variant="no_overlap")  # fmt: skip
    assert est_no[2]["frac_ge_3"] == 0.5


def test_cli(tmp_path: Path) -> None:
    """Checks the command line with two groups.

    Args:
        tmp_path: Temporary directory of the test.
    """
    paths = {}
    for label, code in (("canonical", "def f(n):\n    return range(0, n)\n"),
                        ("qwen", "def f(a):\n    return a[:2]\n")):  # fmt: skip
        p = tmp_path / f"{label}.jsonl"
        p.write_text(json.dumps({"id": label, "code": code}) + "\n", encoding="utf-8")
        paths[label] = p
    summary, js, out = tmp_path / "s.txt", tmp_path / "s.json", tmp_path / "rows.csv"
    rc = main(
        ["--input", f"canonical={paths['canonical']}", "--input", f"qwen={paths['qwen']}",
         "--summary", str(summary), "--summary-json", str(js), "--output", str(out),
         "--id-field", "id"]
    )  # fmt: skip
    assert rc == 0
    text = summary.read_text(encoding="utf-8")
    assert "== group canonical" in text and "== group qwen" in text
    assert "ranking prudent" in text and "estimate all_forms, group qwen" in text
    assert "ranking no_overlap" in text and "estimate no_overlap, group canonical" in text
    assert set(json.loads(js.read_text(encoding="utf-8"))["estimate"]) == {
        "prudent",
        "all_forms",
        "no_overlap",
    }
    data = json.loads(js.read_text(encoding="utf-8"))
    assert data["groups"]["canonical"]["counters"]["cand_range_zero_f0"]["total"] == 1
    assert set(data["estimate"]["prudent"]["groups"]) == {"canonical", "qwen"}
    assert out.read_text(encoding="utf-8").splitlines()[0].startswith("group,id,parse_ok")


def test_cli_bad_input(tmp_path: Path) -> None:
    """Checks that an input without label or an unknown estimate group stops the command.

    Args:
        tmp_path: Temporary directory of the test.
    """
    with pytest.raises(SystemExit):
        main(["--input", "no-label"])
    p = tmp_path / "a.jsonl"
    p.write_text('{"code": "x = 1\\n"}\n', encoding="utf-8")
    with pytest.raises(SystemExit):
        main(["--input", f"a={p}", "--estimate-groups", "b"])
