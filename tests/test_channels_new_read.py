"""Reading of channels 9-14 (§3.3.1b [v1.2]), option ``channels`` and non-interference rules.

The section is that of ``PIPELINE_metodo.md``, the specification of the method, version 1.2.
The tests follow the channels in order: 9 ``range_zero``, 10 ``slice_lower``, 11
``else_return``, 12 ``nested_if``, 13 ``square``, 14 ``return_none``; then the option
``channels`` and the non-interference of the new channels.

Attributes:
    ER0: A function with an ``else_return`` site in form 0.
    ER1: The same function in form 1.
    NI0: A function with a ``nested_if`` site in form 0.
    NI1: The same function in form 1.
    NEW_PAIRS: Pairs (form 0, form 1) that differ in a single site of the new channels: same keys,
        a single different value. This holds by construction of the set of sites; the writing
        in P1 checks it on all the ``2^k`` combinations. The last two pairs are an
        ``else_return`` whose moved statements contain other sites and a ``nested_if`` whose
        tests contain sites.
"""

from __future__ import annotations

import pytest

from multimark.channels import CHANNEL_SETS, CHANNELS, ReadOptions
from multimark.inventory import inventory_code
from tests.helpers import channel_values, keys_values, read


@pytest.mark.parametrize(
    "expr,value", [("range(0, n)", 0), ("range(n)", 1), ("range(0, len(n))", 0)]
)
def test_range_zero_forms(expr: str, value: int) -> None:
    """Checks the two forms of ``range_zero``.

    Args:
        expr: Expression returned by the function.
        value: Expected value of the site.
    """
    assert channel_values(f"def f(n):\n    return {expr}\n", "range_zero") == [value]


@pytest.mark.parametrize(
    "expr", ["range(1, n)", "range(0, n, 2)", "range(0.0, n)", "range(False, n)", "range(*n)",
             "range(n, stop=3)", "range()", "xrange(0, n)"],
)  # fmt: skip
def test_range_zero_excluded(expr: str) -> None:
    """Checks the calls of ``range`` that are not ``range_zero`` sites.

    Args:
        expr: Expression returned by the function.
    """
    assert channel_values(f"def f(n):\n    return {expr}\n", "range_zero") == []


def test_range_zero_rebound() -> None:
    """Checks that a rebound ``range`` is not a site, unless the guards are off."""
    code = "range = lambda *a: a\ndef f(n):\n    return range(0, n)\n"
    assert channel_values(code, "range_zero") == []
    assert channel_values(code, "range_zero", guards=False) == [0]


@pytest.mark.parametrize(
    "expr,value", [("a[0:n]", 0), ("a[0:]", 0), ("a[:n]", 1), ("a[:]", 1), ("a[0:len(a)]", 0)]
)
def test_slice_lower_forms(expr: str, value: int) -> None:
    """Checks the two forms of ``slice_lower``.

    Args:
        expr: Expression returned by the function.
        value: Expected value of the site.
    """
    assert channel_values(f"def f(a, n):\n    return {expr}\n", "slice_lower") == [value]


@pytest.mark.parametrize("expr", ["a[1:n]", "a[i:]", "a[0:n:2]", "a[::2]", "a[0]", "a[0:n, 1]"])
def test_slice_lower_excluded(expr: str) -> None:
    """Checks the subscripts that are not ``slice_lower`` sites.

    Args:
        expr: Expression returned by the function.
    """
    assert channel_values(f"def f(a, n, i):\n    return {expr}\n", "slice_lower") == []


ER0 = "def f(c, x):\n    if c:\n        return 1\n    else:\n        x = 2\n        return x\n"
ER1 = "def f(c, x):\n    if c:\n        return 1\n    x = 2\n    return x\n"


def test_else_return_forms() -> None:
    """Checks the two forms of ``else_return``."""
    assert channel_values(ER0, "else_return") == [0]
    assert channel_values(ER1, "else_return") == [1]


@pytest.mark.parametrize("terminator", ["return", "raise ValueError()", "continue", "break"])
def test_else_return_terminators(terminator: str) -> None:
    """Checks that ``return``, ``raise``, ``continue`` and ``break`` end the body of the ``if``.

    Args:
        terminator: Last statement of the body of the ``if``.
    """
    code = f"def f(a):\n    for c in a:\n        if c:\n            {terminator}\n        g(c)\n"
    assert channel_values(code, "else_return") == [1]


@pytest.mark.parametrize(
    "code",
    [
        "def f(c):\n    if c:\n        g()\n    h()\n",
        "def f(c):\n    if c:\n        return 1\n",
        "def f(c, d):\n    if c:\n        return 1\n    elif d:\n        return 2\n",
        "def f(c):\n    if c:\n        return 1\n    else:\n        g()\n    h()\n",
        "def f(c, d):\n    if c:\n        return 1\n    y = 1 if d else 2\n",
        "def f(c, d):\n    if c:\n        return 1\n    else:\n        y = 1 if d else 2\n",
        "def f(c, d):\n    if d:\n        g()\n"
        "    elif c:\n        return 1\n    else:\n        h()\n",
    ],
)
def test_else_return_excluded(code: str) -> None:
    """Checks the ``if`` statements that are not ``else_return`` sites.

    The cases, in order: the body does not end with an exit; form 1 as the last statement of the
    block; form 0 with ``elif`` / ``else: if``; form 0 that is not the last statement of the block
    (non-interference); moved statements that are a single assignment with an ``IfExp``, in either
    form (non-interference with ``ternary``); an ``if`` that is itself an ``elif``.

    Args:
        code: Function to read.
    """
    assert channel_values(code, "else_return") == []


def test_else_return_next_statement_is_if() -> None:
    """Checks that an ``if`` followed by another ``If`` is not a site.

    The first ``if`` is followed by an ``If``: it is not a site; the second one, followed by
    ``return 3``, is.
    """
    code = "def f(c, d):\n    if c:\n        return 1\n    if d:\n        return 2\n    return 3\n"
    sites = [s for s in read(code) if s.channel == "else_return"]
    assert [(s.lineno, s.value) for s in sites] == [(4, 1)]


def test_nested_if_inner_of_chain_is_excluded_outer_is_site() -> None:
    """Checks which ``if`` of a chain is a ``nested_if`` site.

    The inner ``if`` is the only statement of an ``if`` without ``else``: it is excluded and the
    outer one is in form 0. With an ``and`` test and a body made of a single ``if``, the outer one
    is in form 0.
    """
    code = "def f(a, b, c):\n    if c:\n        if a and b:\n            g()\n"
    assert [(s.lineno, s.value) for s in read(code) if s.channel == "nested_if"] == [(2, 0)]
    code = "def f(a, b, c):\n    if a and b:\n        if c:\n            g()\n"
    assert [(s.lineno, s.value) for s in read(code) if s.channel == "nested_if"] == [(2, 0)]


def test_else_return_followed_by_another_if_after_assignment() -> None:
    """Checks an ``else_return`` followed by an assignment and then another ``if``."""
    code = "def f(c, d):\n    if c:\n        return 1\n    y = 2\n    if d:\n        return y\n"
    assert channel_values(code, "else_return") == [1]


NI0 = "def f(a, b):\n    if a:\n        if b:\n            g()\n"
NI1 = "def f(a, b):\n    if a and b:\n        g()\n"


def test_nested_if_forms() -> None:
    """Checks the two forms of ``nested_if``, also with three conditions."""
    assert channel_values(NI0, "nested_if") == [0]
    assert channel_values(NI1, "nested_if") == [1]
    assert channel_values("def f(a, b, c):\n    if a and b and c:\n        g()\n", "nested_if") == [
        1
    ]


@pytest.mark.parametrize(
    "code",
    [
        "def f(a, b, c):\n    if a:\n        if b:\n            if c:\n                g()\n",
        "def f(a, b):\n    if a:\n        if b:\n            g()\n    else:\n        h()\n",
        "def f(a, b):\n    if a:\n        if b:\n            g()\n        else:\n            h()\n",
        "def f(a, b):\n    if a:\n        if b:\n            g()\n        h()\n",
        "def f(a, b):\n    if a or b:\n        g()\n",
        "def f(a, b):\n    if a and b:\n        return 1\n    g()\n",
        "def f(a, b):\n    if a:\n        if b:\n            return 1\n    g()\n",
    ],
)
def test_nested_if_excluded(code: str) -> None:
    """Checks the ``if`` statements that are not ``nested_if`` sites.

    The cases, in order: three nested ``if`` (neither the outer nor the middle one is a site); an
    ``else`` on the outer or on the inner ``if``; an outer body with more statements; form 1 with
    ``or``; non-interference with ``else_return``: a body that ends with ``return`` followed by
    other statements, in either form.

    Args:
        code: Function to read.
    """
    assert channel_values(code, "nested_if") == []


def test_nested_if_with_return_but_nothing_after_is_a_site() -> None:
    """Checks that ``if a and b: return`` with nothing after is a ``nested_if`` site only."""
    code = "def f(a, b):\n    if a and b:\n        return 1\n"
    assert channel_values(code, "nested_if") == [1]
    assert channel_values(code, "else_return") == []


def test_if_and_return_with_statements_after_is_else_return() -> None:
    """Checks that ``if a and b: return`` with statements after is an ``else_return`` site."""
    code = "def f(a, b):\n    if a and b:\n        return 1\n    g()\n"
    assert channel_values(code, "else_return") == [1]


@pytest.mark.parametrize(
    "expr,value",
    [("x * x", 0), ("x ** 2", 1), ("o.v * o.v", 0), ("o.v ** 2", 1), ("y + x * x", 0),
     ("a / x ** 2", 1), ("-x ** 2", 1)],
)  # fmt: skip
def test_square_forms(expr: str, value: int) -> None:
    """Checks the two forms of ``square``.

    Args:
        expr: Expression returned by the function.
        value: Expected value of the site.
    """
    assert channel_values(f"def f(x, o, y, a):\n    return {expr}\n", "square") == [value]


@pytest.mark.parametrize(
    "expr",
    ["x * y", "x ** 3", "x ** 2.0", "x ** True", "a[0] * a[0]", "g(x) * g(x)", "2 * x * x",
     "a * x ** 2", "x * x * a", "(x + 1) * (x + 1)"],
)  # fmt: skip
def test_square_excluded(expr: str) -> None:
    """Checks the products and powers that are not ``square`` sites.

    Args:
        expr: Expression returned by the function.
    """
    assert channel_values(f"def f(x, y, a):\n    return {expr}\n", "square") == []


def test_square_excluded_when_it_would_make_aug_assign() -> None:
    """Checks that ``x = x * x`` is not a ``square`` site: it would become an ``aug_assign``."""
    assert channel_values("def f(x):\n    x = x * x\n", "square") == []
    assert channel_values("def f(x):\n    x = x ** 2\n", "square") == []
    assert channel_values("def f(x):\n    x = x ** 2\n", "aug_assign") == [0]
    assert channel_values("def f(x, y):\n    y = x * x\n", "square") == [0]


def test_return_none_forms() -> None:
    """Checks the two forms of ``return_none`` and a ``return`` of another value."""
    assert channel_values("def f():\n    return None\n", "return_none") == [0]
    assert channel_values("def f():\n    return\n", "return_none") == [1]
    assert channel_values("def f():\n    return 0\n", "return_none") == []
    assert channel_values("def f():\n    return (None)\n", "return_none") == [0]


def test_channel_sets() -> None:
    """Checks the sets of channels of the option ``channels`` and its errors."""
    assert CHANNEL_SETS["mcss8"] == CHANNELS[:8] and len(CHANNEL_SETS["extended"]) == 14
    assert CHANNELS[8:] == (
        "range_zero", "slice_lower", "else_return", "nested_if", "square", "return_none",
    )  # fmt: skip
    with pytest.raises(ValueError):
        ReadOptions(channels="all")
    with pytest.raises(NotImplementedError):
        ReadOptions(channels="extended+str")


def test_mcss8_reads_only_first_eight() -> None:
    """Checks that ``mcss8`` reads only the first eight channels."""
    code = "def f(n, a):\n    if a < 1:\n        return None\n    return range(0, n), a[0:n]\n"
    ext = {s.channel for s in read(code)}
    old = {s.channel for s in read(code, channels="mcss8")}
    assert old == {"compare_dir"}
    assert ext == {"compare_dir", "return_none", "range_zero", "slice_lower", "else_return"}


def test_inventory_channels_option() -> None:
    """Checks the option ``channels`` of the inventory."""
    code = "def f(n):\n    return range(0, n)\n"
    assert inventory_code(code)["n_sites_range_zero"] == 1
    assert inventory_code(code, channels="mcss8")["n_sites_range_zero"] == 0


def test_fstring_interiors_are_never_sites() -> None:
    """Checks that nothing inside an f-string is a site."""
    code = "def f(a, n):\n    return f'{a < 1} {range(0, n)} {a is None}'\n"
    assert read(code) == []


NEW_PAIRS = [
    ("def f(n):\n    return range(0, n + 1)\n", "def f(n):\n    return range(n + 1)\n"),
    ("def f(a, n):\n    return a[0:n]\n", "def f(a, n):\n    return a[:n]\n"),
    (ER0, ER1),
    (NI0, NI1),
    ("def f(x, y):\n    y = x * x\n", "def f(x, y):\n    y = x ** 2\n"),
    ("def f():\n    return None\n", "def f():\n    return\n"),
    ("def f(c, a):\n    if c:\n        return None\n    else:\n        out = []\n"
     "        for v in a:\n            out.append(v)\n        return out\n",
     "def f(c, a):\n    if c:\n        return None\n    out = []\n"
     "    for v in a:\n        out.append(v)\n    return out\n"),
    ("def f(a, b):\n    if a < 1:\n        if b is None:\n            g()\n",
     "def f(a, b):\n    if a < 1 and b is None:\n        g()\n"),
]  # fmt: skip


@pytest.mark.parametrize("form0,form1", NEW_PAIRS)
def test_new_channels_one_form_change_keeps_site_set(form0: str, form1: str) -> None:
    """Checks that changing one site of a new channel keeps the keys and changes one value.

    Args:
        form0: Code in form 0.
        form1: The same code in form 1.
    """
    a, b = keys_values(form0), keys_values(form1)
    assert [k for k, _ in a] == [k for k, _ in b]
    assert len([k for (k, va), (_, vb) in zip(a, b) if va != vb]) == 1
