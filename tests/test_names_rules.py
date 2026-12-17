"""Tests of the names channel: normalization, styles, suffixes, validity and ``StaticProposer``.

The sections are those of ``PIPELINE_metodo.md``, the specification of the method:
normalization (§3.6.2), styles V1/V1b (§4.3), V2/V2b, suffixes (§4.2 item 4), validity of the
candidates and ``StaticProposer`` (§3.6.4).
"""

from __future__ import annotations

import ast
import builtins
import keyword
import re

import pytest

from multimark._astindex import AstIndex
from multimark.names import (
    EXTRA_SUFFIXES,
    MAX_CANDIDATES,
    PREFIXES,
    SUFFIXES,
    StaticProposer,
    first_binding_value,
    name_bit,
    name_sites,
    name_slot,
    normalize_name,
    read_style,
    read_style_v1b,
    render_style,
    segments,
    synonyms,
    type_suffix,
    valid_new_name,
)
from multimark.prf import prf_bit, prf_int


@pytest.mark.parametrize(
    "name,norm",
    [("totalCount", "total_count"), ("TotalCount", "total_count"), ("TOTAL_COUNT", "total_count"),
     ("total_count", "total_count"), ("HTTPResponse", "http_response"), ("x", "x"),
     ("item2Count", "item2_count"), ("getHTTP", "get_http"), ("a__b", "a_b")],
)  # fmt: skip
def test_normalize_name(name: str, norm: str) -> None:
    """Checks the normalized form of a name.

    Args:
        name: Name.
        norm: Expected normalized form.
    """
    assert normalize_name(name) == norm


@pytest.mark.parametrize(
    "name,style",
    [("total_count", 0), ("totalCount", 1), ("TotalCount", 2), ("TOTAL_COUNT", 3),
     ("total", None), ("HTTPResponse", None), ("total_Count", None), ("a_b_c", 0)],
)  # fmt: skip
def test_read_style(name: str, style: object) -> None:
    """Checks the style read from a name (V1), ``None`` when it has none.

    Args:
        name: Name.
        style: Expected style.
    """
    assert read_style(name) == style


def test_render_and_read_roundtrip() -> None:
    """Checks that a rendered style reads back and keeps the normalized name."""
    for name in ("max_value", "itemCount", "row_index2", "best_sum_so_far"):
        segs = segments(name)
        for style in range(4):
            rendered = render_style(segs, style)
            assert read_style(rendered) == style
            assert normalize_name(rendered) == normalize_name(name)
    with pytest.raises(ValueError):
        render_style(["a", "b"], 4)


def test_v1b() -> None:
    """Checks the V1b styles (snake and camel case only)."""
    assert [read_style_v1b(n) for n in ("a_b", "aB", "AB", "A_B", "ab")] == [0, 1, None, None, None]


def test_v2_and_v2b_depend_only_on_normalized_name() -> None:
    """Checks that the V2 bit and the V2b slot depend only on the normalized name."""
    assert (
        name_bit(5, "totalCount") == name_bit(5, "total_count") == prf_bit(5, "name", "total_count")
    )
    assert name_slot(5, "TOTAL_COUNT", 32) == prf_int(5, "name-slot", "total_count") % 32


@pytest.mark.parametrize(
    "value,suffix",
    [("0", "count"), ("1.5", "val"), ("'a'", "str"), ("True", "flag"), ("[]", "list"),
     ("[x for x in y]", "list"), ("{}", "map"), ("dict()", "map"), ("int(s)", "count"),
     ("f(x)", "val"), ("None", "val")],
)  # fmt: skip
def test_type_suffix(value: str, suffix: str) -> None:
    """Checks the suffix deduced from the first value of a variable.

    Args:
        value: Assigned expression.
        suffix: Expected suffix.
    """
    node = ast.parse(f"v = {value}").body[0]
    assert isinstance(node, ast.Assign)
    assert type_suffix(node.value) == suffix
    assert type_suffix(None) == "val"


def test_first_binding_value_and_position() -> None:
    """Checks the first bound value and the position of the name sites."""
    index = AstIndex.from_code("def f(a):\n    total = 0\n    for item in a:\n        pass\n")
    sites = name_sites(index)
    assert [s.name for s in sites] == ["total", "item"]
    assert all(s.position >= 0 for s in sites)
    value = first_binding_value(index, sites[0])
    assert isinstance(value, ast.Constant) and value.value == 0
    assert first_binding_value(index, sites[1]) is None


def test_class_bodies_inside_functions_are_not_bindings() -> None:
    """Checks that the body of a class defined in a function binds no name site."""
    code = (
        "def f():\n    class Local:\n        attr_name = 1\n        def method(self):\n"
        "            inner = 2\n            return inner\n    outer = Local\n    return outer\n"
    )
    assert [s.name for s in name_sites(AstIndex.from_code(code))] == ["inner", "outer"]


def test_valid_new_name() -> None:
    """Checks the rules of validity of a new name."""
    used = {"taken", "total"}
    assert valid_new_name("new_total", "total", used)
    for bad in ("taken", "total", "list", "class", "match", "x", "_hidden", "trailing_", "Upper",
                "two-words", "self", "cls"):  # fmt: skip
        assert not valid_new_name(bad, "total", used), bad
    assert valid_new_name("totalCount", "total", used, snake=False)


def test_synonyms_dictionary() -> None:
    """Checks the dictionary of synonyms: snake-case keys and values, no builtins or keywords."""
    data = synonyms()
    snake = re.compile(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*")
    assert len(data) >= 300
    for key, values in data.items():
        assert snake.fullmatch(key), key
        assert values, key
        for v in values:
            assert snake.fullmatch(v) and v not in builtins.__dict__ and not keyword.iskeyword(v)
            assert v != key


def test_static_proposer_order_and_validity() -> None:
    """Checks the order and the validity of the static candidates.

    The first candidate is the first valid synonym (``counter`` is already used in the module), and
    the proposer is deterministic.
    """
    code = "def f(a):\n    count = 0\n    counter = 1\n    return count + counter\n"
    got = StaticProposer().propose(code, "f", "count", k=8)
    assert len(got) == 8
    assert got[0] == "total"
    assert "counter" not in got and "count" not in got
    assert got == StaticProposer().propose(code, "f", "count", k=8)


def test_static_proposer_without_synonyms_uses_suffixes_then_prefixes() -> None:
    """Checks the candidates of a name without synonyms.

    They are the suffixes, then the prefixes, then the extra suffixes up to ``MAX_CANDIDATES``.
    """
    code = "def f():\n    zorblax = 1\n    return zorblax\n"
    expected = [f"zorblax_{s}" for s in SUFFIXES] + [f"{p}zorblax" for p in PREFIXES]
    assert StaticProposer().propose(code, "f", "zorblax", k=8) == expected[:8]
    got = StaticProposer().propose(code, "f", "zorblax", k=MAX_CANDIDATES)
    assert got[: len(expected)] == expected
    assert got[len(expected) :] == [f"zorblax_{s}" for s in EXTRA_SUFFIXES][: MAX_CANDIDATES - 11]
    assert len(got) == MAX_CANDIDATES


def test_static_proposer_normalizes_camel_case() -> None:
    """Checks that a camel-case name is normalized before looking up synonyms."""
    got = StaticProposer().propose("def f():\n    maxVal = 1\n", "f", "maxVal", k=3)
    assert got[:3] == ["maximum", "largest", "highest"]
