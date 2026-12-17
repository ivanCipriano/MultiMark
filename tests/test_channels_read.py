"""Recognition of the channels (§3.3.1 of ``PIPELINE_metodo.md``, the specification of the method).

Covers present/absent, form 0/form 1, excluded cases, mode ``paper``, ``guards=False`` and the
non-interference between the two forms (§3.3.2 item 3). The tests follow the channels in order:
1 ``aug_assign``, 2 and 3 ``compare_dir`` and ``equality_dir``, 4 ``list_comp``, 5 ``ternary``,
6 ``operand_order``, 7 ``empty_coll``, 8 ``none_check``; then ``guards=False`` and the
non-interference.

Attributes:
    LOOP: A function with a ``list_comp`` site in form 0 (empty list and append loop).
    COMP: The same function in form 1 (list comprehension).
    IF_FORM: A function with a ``ternary`` site in form 0 (``if``/``else`` statement).
    EXP_FORM: The same function in form 1 (conditional expression).
    FORM_PAIRS: Pairs (form 0, form 1) of the same code that differ in the form of a single
        site: the keys (fid, channel, rank) must be the same and a single value must change. The
        last three pairs are a ternary with a branch that contains a site of channel 6 (only the
        ternary changes), a ternary whose branches are sites of channel 7, and an
        ``aug_assign`` whose ``e`` contains a site of channel 6.
"""

from __future__ import annotations

import pytest

from multimark.channels import ReadOptions
from tests.helpers import channel_values, keys_values, read


@pytest.mark.parametrize(
    "stmt,value",
    [
        ("x = x + 1", 0),
        ("x = x - 2.5", 0),
        ("x += 1", 1),
        ("x -= 3", 1),
        ("x = x / y", 0),
        ("x //= y", 1),
        ("x = x % (y + 1)", 0),
        ("x **= 2", 1),
    ],
)
def test_aug_assign_forms(stmt: str, value: int) -> None:
    """Checks the two forms of ``aug_assign``.

    Args:
        stmt: Statement in the body of the function.
        value: Expected value of the site.
    """
    assert channel_values(f"def f(x, y):\n    {stmt}\n", "aug_assign") == [value]


@pytest.mark.parametrize(
    "stmt",
    [
        "x = x * 2",
        "x *= 2",
        "x |= y",
        "x = x & y",
        "x ^= 1",
        "x <<= 1",
        "x = x @ y",
        "x = x + y",
        "x += y",
        "x = x + True",
        "x = x / g(y)",
        "x = y + 1",
        "x.a = x.a + 1",
        "x = 1 + x",
        "x = y = x + 1",
    ],
)
def test_aug_assign_excluded(stmt: str) -> None:
    """Checks the assignments that are not ``aug_assign`` sites.

    The reasons, in order: never ``*``, nor ``|``, ``&``, ``^``, ``<<``, ``@``; ``+`` only with a
    numeric constant; ``bool`` is not numeric; ``e`` is not pure; a different target; a target that
    is not a ``Name``; ``x`` not on the left (it is not a site of channel 6 either, see the
    non-interference tests); several targets.

    Args:
        stmt: Statement in the body of the function.
    """
    assert channel_values(f"def f(x, y):\n    {stmt}\n", "aug_assign") == []


@pytest.mark.parametrize(
    "expr,value",
    [
        ("1 < a", 0),
        ("a > 1", 1),
        ("a <= a.b", 0),
        ("a[0] >= a.b", 1),
        ("len(a) < a", 1),
        ("-1 < a", 1),
        ("a < a + 1", 0),
        ("(a, b) < a", 1),
    ],
)
def test_compare_dir_forms(expr: str, value: int) -> None:
    """Checks the two forms of ``compare_dir``.

    The kinds of the operands decide the form: ``Constant`` (0) on the left of ``Name`` (1);
    ``Name`` (1) before ``Attribute`` (2); ``Subscript`` (3) after ``Attribute`` (2); ``Call`` (4)
    after ``Name`` (1), with only one operand not pure; ``UnaryOp`` (5); ``Tuple`` (other, 6).

    Args:
        expr: Expression returned by the function.
        value: Expected value of the site.
    """
    assert channel_values(f"def f(a, b):\n    return {expr}\n", "compare_dir") == [value]


@pytest.mark.parametrize(
    "expr",
    [
        "a < b",
        "a.x < b.y",
        "1 < 2",
        "a < b < 3",
        "len(a) < len(b)",
        "len(a) < g(b) + 1",
        "(a < b) < 1",
        "a == 1",
        "a in b",
    ],
)
def test_compare_dir_excluded(expr: str) -> None:
    """Checks the comparisons that are not ``compare_dir`` sites.

    The reasons, in order: same kind (three cases); two operators; two operands that are not pure
    (also with the same kind); an operand that is a ``Compare``; channel 3, not 2; ``in``.

    Args:
        expr: Expression returned by the function.
    """
    assert channel_values(f"def f(a, b):\n    return {expr}\n", "compare_dir") == []


@pytest.mark.parametrize(
    "expr,value",
    [("a == 1", 1), ("1 != a", 0), ("a.b == a", 1), ("a[0] != len(a)", 0)],
)
def test_equality_dir_forms(expr: str, value: int) -> None:
    """Checks the two forms of ``equality_dir``.

    Args:
        expr: Expression returned by the function.
        value: Expected value of the site.
    """
    assert channel_values(f"def f(a):\n    return {expr}\n", "equality_dir") == [value]


@pytest.mark.parametrize(
    "expr",
    ["a == None", "None != a", "a == True", "False == a", "a == a", "a == b == 1", "a in b"],
)
def test_equality_dir_excluded(expr: str) -> None:
    """Checks the comparisons that are not ``equality_dir`` sites.

    Args:
        expr: Expression returned by the function.
    """
    assert channel_values(f"def f(a, b):\n    return {expr}\n", "equality_dir") == []


def test_compare_paper_mode_breaks_ties_by_text() -> None:
    """Checks that mode ``paper`` breaks the ties of kind by the text of the operands."""
    code = "def f(alpha, beta):\n    return alpha < beta, beta == alpha, alpha < alpha\n"
    assert channel_values(code, "compare_dir") == []
    assert channel_values(code, "compare_dir", canonical="paper") == [0]
    assert channel_values(code, "equality_dir", canonical="paper") == [1]


def test_compare_paper_mode_depends_on_names() -> None:
    """Checks that in mode ``paper`` the form depends on the names."""
    a = channel_values(
        "def f(alpha, beta):\n    return alpha < beta\n", "compare_dir", canonical="paper"
    )
    b = channel_values(
        "def f(zeta, beta):\n    return zeta < beta\n", "compare_dir", canonical="paper"
    )
    assert a == [0] and b == [1]


def test_compare_kind_mode_independent_of_names() -> None:
    """Checks that in mode ``kind`` the form does not depend on the names."""
    a = channel_values("def f(alpha):\n    return alpha < 3\n", "compare_dir")
    b = channel_values("def f(zeta):\n    return zeta < 3\n", "compare_dir")
    assert a == b == [1]


def test_bad_canonical_mode() -> None:
    """Checks that an unknown ``canonical`` mode raises ``ValueError``."""
    with pytest.raises(ValueError):
        ReadOptions(canonical="nope")


LOOP = """
def f(items):
    out = []
    for item in items:
        out.append(item * 2)
    return out
"""
COMP = """
def f(items):
    out = [item * 2 for item in items]
    return out
"""


def test_list_comp_forms() -> None:
    """Checks the two forms of ``list_comp``."""
    assert channel_values(LOOP, "list_comp") == [0]
    assert channel_values(COMP, "list_comp") == [1]


@pytest.mark.parametrize(
    "code",
    [
        "def f(a):\n    out = []\n    for v in a:\n        out.append(v)\n        g(v)\n",
        "def f(a):\n    out = []\n    for v in a:\n        out.append(v)\n    else:\n        g()\n",
        "def f(a):\n    out = []\n    k = 1\n    for v in a:\n        out.append(v)\n",
        "def f(a):\n    out = []\n    for v in a:\n        out.append(v)\n    return out, v\n",
        "def f(a):\n    out = []\n    for v in a:\n        out.append(len(out))\n",
        "def f(v):\n    out = []\n    for v in v:\n        out.append(v)\n",
        "def f(a):\n    out = []\n    for v in a:\n        out.append(*v)\n",
        "def f(a):\n    out = []\n    for v, w in a:\n        out.append(v)\n",
        "def f(a, o):\n    out = []\n    for v in a:\n        o.append(v)\n",
        "def f(a):\n    out = [v for v in a if v]\n",
        "def f(a):\n    out = [v for v in a for w in v]\n",
        "def f(a):\n    out = [v for v, w in a]\n",
        "def f(a):\n    out = [v for v in a]\n    return v\n",
        "async def f(a):\n    out = []\n    async for v in a:\n        out.append(v)\n",
        "def f(a):\n    out = list()\n    for v in a:\n        out.append(v)\n",
    ],
)
def test_list_comp_excluded(code: str) -> None:
    """Checks the loops and comprehensions that are not ``list_comp`` sites.

    The cases, in order: two statements in the body; an ``else`` of the ``for``; statements that are
    not consecutive; ``x`` read after the loop; ``L`` in ``expr``; ``x`` in ``it``; a starred
    argument of ``append``; a tuple target; another list; a comprehension with ``if``, with two
    clauses or with a tuple target; a comprehension with ``x`` read after it; ``async for``;
    ``L = list()``, which is not form 0.

    Args:
        code: Function to read.
    """
    assert channel_values(code, "list_comp") == []


@pytest.mark.parametrize(
    "code",
    [
        "def f(a, v):\n    print(v)\n    out = []\n    for v in a:\n        out.append(v)\n",
        "def f(a, b):\n    for w in b:\n        print(v)\n"
        "        out = []\n        for v in a:\n            out.append(v)\n",
        "def f(a):\n    out = []\n    for v in a:\n        out.append(v)\n    del v\n",
        "def f(a):\n    def g():\n        return v\n"
        "    out = []\n    for v in a:\n        out.append(v)\n",
        "def f(a, v):\n    print(v)\n    out = [v for v in a]\n",
        "def f(a):\n    out = [v for v in a]\n    other = [v for v in out]\n",
    ],
)
def test_list_comp_var_with_other_references_is_excluded(code: str) -> None:
    """Checks that the loop variable must have no other reference.

    The cases, in order: a read before the loop; a read "before" inside an outer loop (after in
    time); a ``del``; a read in a nested function (same unit); the comprehension form with a read
    before; a read inside another comprehension of the function.

    Args:
        code: Function to read.
    """
    assert channel_values(code, "list_comp") == []


def test_list_comp_var_other_bindings_are_allowed() -> None:
    """Checks that other bindings of the loop variable are allowed."""
    loop = "def f(a):\n    v = 0\n    out = []\n    for v in a:\n        out.append(v + 1)\n"
    comp = "def f(a):\n    v = 0\n    out = [v + 1 for v in a]\n"
    assert channel_values(loop, "list_comp") == [0]
    assert channel_values(comp, "list_comp") == [1]


def test_list_comp_iterable_need_not_be_pure() -> None:
    """Checks that the iterable need not be pure."""
    code = "def f(n):\n    out = []\n    for v in range(n):\n        out.append(g(v))\n"
    assert channel_values(code, "list_comp") == [0]


def test_list_comp_var_reference_in_other_function_is_irrelevant() -> None:
    """Checks that references to the loop variable in another function do not matter."""
    code = "def f(a):\n    out = [v for v in a]\n    return out\ndef h(v):\n    return v\n"
    assert channel_values(code, "list_comp") == [1]


IF_FORM = """
def f(a, b):
    if a:
        x = b
    else:
        x = 1
    return x
"""
EXP_FORM = """
def f(a, b):
    x = b if a else 1
    return x
"""


def test_ternary_forms() -> None:
    """Checks the two forms of ``ternary``."""
    assert channel_values(IF_FORM, "ternary") == [0]
    assert channel_values(EXP_FORM, "ternary") == [1]


@pytest.mark.parametrize(
    "code",
    [
        "def f(a):\n    if a:\n        x = 1\n    else:\n        y = 2\n",
        "def f(a):\n    if a:\n        x = 1\n        g()\n    else:\n        x = 2\n",
        "def f(a):\n    if a:\n        x = 1\n",
        "def f(a):\n    if a:\n        x = g()\n    else:\n        x = 2\n",
        "def f(a):\n    x = g() if a else 2\n",
        "def f(a, b):\n    if a:\n        g()\n"
        "    elif b:\n        x = 1\n    else:\n        x = 0\n",
        "def f(a, b):\n    if a:\n        pass\n    else:\n        x = 1 if b else 2\n",
        "def f(a, x):\n    x = x + 1 if a else x - 1\n",
        "def f(a, x):\n    x = 1 + x if a else 0\n",
        "def f(a, x):\n    if a:\n        x = x / 2\n    else:\n        x = 0\n",
        "def f(a, b):\n    x = 1 if a else (2 if b else 3)\n",
        "def f(a, o):\n    o.x = 1 if a else 2\n",
    ],
)
def test_ternary_excluded(code: str) -> None:
    """Checks the conditionals that are not ``ternary`` sites.

    The cases, in order: different targets; two statements in a branch; no ``else``; branches that
    are not pure (both forms); an ``elif`` (the inner ``If`` is the only element of the
    ``orelse``); form 1 in the ``orelse`` of an ``If`` (its form 0 would be an ``elif``); branches
    that would be ``aug_assign`` sites (three cases); a nested ``IfExp``; a target that is not a
    ``Name``.

    Args:
        code: Function to read.
    """
    assert channel_values(code, "ternary") == []


@pytest.mark.parametrize(
    "expr,value",
    [("a + 1", 0), ("1 + a", 1), ("a.b * 2.0", 0), ("3 * a[0]", 1)],
)
def test_operand_order_forms(expr: str, value: int) -> None:
    """Checks the two forms of ``operand_order``.

    Args:
        expr: Expression returned by the function.
        value: Expected value of the site.
    """
    assert channel_values(f"def f(a):\n    return {expr}\n", "operand_order") == [value]


@pytest.mark.parametrize(
    "expr",
    [
        "a - 1",
        "a + b",
        "1 + 2",
        "a + True",
        "a + 1j",
        "a + 's'",
        "g(a) + 1",
        "-a + 1",
        "a + 1 + 2",
    ],
)
def test_operand_order_excluded(expr: str) -> None:
    """Checks the operations that are not ``operand_order`` sites.

    The reasons, in order: an operator that is not commutative; no constant; two constants;
    ``bool``; complex; string; ``Call`` (kind 4); ``UnaryOp`` (kind 5); a child of a ``BinOp`` with
    the same operator, while the outer one has a ``BinOp`` operand.

    Args:
        expr: Expression returned by the function.
    """
    assert channel_values(f"def f(a):\n    return {expr}\n", "operand_order") == []


def test_operand_order_child_of_other_operator_is_site() -> None:
    """Checks that an operand of a different operator can be a site."""
    assert channel_values("def f(a):\n    return (a * 2) + b\n", "operand_order") == [0]


def test_operand_order_excluded_when_it_would_make_aug_assign() -> None:
    """Checks that ``x = 1 + x`` is not an ``operand_order`` site.

    Its other form, ``x = x + 1``, would be an ``aug_assign`` site.
    """
    assert channel_values("def f(x):\n    x = 1 + x\n", "operand_order") == []
    assert channel_values("def f(x):\n    x = 2 * x\n", "operand_order") == [1]
    assert channel_values("def f(x, y):\n    y = 1 + x\n", "operand_order") == [1]


@pytest.mark.parametrize(
    "expr,value",
    [("[]", 0), ("{}", 0), ("list()", 1), ("dict()", 1)],
)
def test_empty_coll_forms(expr: str, value: int) -> None:
    """Checks the two forms of ``empty_coll``.

    Args:
        expr: Expression returned by the function.
        value: Expected value of the site.
    """
    assert channel_values(f"def f():\n    return {expr}\n", "empty_coll") == [value]


@pytest.mark.parametrize(
    "expr",
    ["[1]", "{1: 2}", "{**a}", "list(a)", "dict(a=1)", "set()", "()", "list[int]"],
)
def test_empty_coll_excluded(expr: str) -> None:
    """Checks the collections that are not ``empty_coll`` sites.

    Args:
        expr: Expression returned by the function.
    """
    assert channel_values(f"def f(a):\n    return {expr}\n", "empty_coll") == []


@pytest.mark.parametrize(
    "code",
    [
        "list = tuple\ndef f():\n    return list()\n",
        "def f(list):\n    return list()\n",
        "from x import y as list\ndef f():\n    return list()\n",
        "def list():\n    pass\ndef f():\n    return list()\n",
    ],
)
def test_empty_coll_rebound_builtin(code: str) -> None:
    """Checks that ``list()`` is not a site when ``list`` is bound in the module.

    Args:
        code: Module that binds ``list``.
    """
    assert channel_values(code, "empty_coll") == []


def test_empty_coll_rebound_only_affects_that_name() -> None:
    """Checks that a bound ``list`` excludes only the list forms.

    MD21: with ``list`` bound, ``[]`` is not a site either (form 1 would disappear); ``dict`` and
    ``{}`` stay sites.
    """
    code = "def f(list):\n    return dict(), [], {}\n"
    assert channel_values(code, "empty_coll") == [1, 0]


def test_empty_list_call_before_append_loop_is_not_a_site() -> None:
    """Checks that ``list()`` before an append loop is neither ``empty_coll`` nor ``list_comp``."""
    code = "def f(a):\n    out = list()\n    for v in a:\n        out.append(v)\n    return out\n"
    assert channel_values(code, "empty_coll") == []
    assert channel_values(code, "list_comp") == []


def test_empty_list_before_non_qualifying_loop_is_empty_coll() -> None:
    """Checks that ``[]`` before a loop that is not a ``list_comp`` site is ``empty_coll``."""
    code = "def f(a):\n    out = []\n    for v in a:\n        out.append(v)\n    return v\n"
    assert channel_values(code, "list_comp") == []
    assert channel_values(code, "empty_coll") == [0]


@pytest.mark.parametrize(
    "expr,value",
    [
        ("a is None", 0),
        ("a is not None", 0),
        ("a == None", 1),
        ("a != None", 1),
        ("a.b is None", 0),
    ],
)
def test_none_check_forms(expr: str, value: int) -> None:
    """Checks the two forms of ``none_check``.

    Args:
        expr: Expression returned by the function.
        value: Expected value of the site.
    """
    assert channel_values(f"def f(a):\n    return {expr}\n", "none_check") == [value]


@pytest.mark.parametrize(
    "expr", ["None is a", "g(a) is None", "a is None is None", "a < None", "a in None"]
)
def test_none_check_excluded(expr: str) -> None:
    """Checks the comparisons with ``None`` that are not ``none_check`` sites.

    Args:
        expr: Expression returned by the function.
    """
    assert channel_values(f"def f(a):\n    return {expr}\n", "none_check") == []


@pytest.mark.parametrize(
    "code,channel",
    [
        ("def f(x, y):\n    x = x * y\n", "aug_assign"),
        ("def f(x):\n    x |= g()\n", "aug_assign"),
        ("def f(a):\n    return len(a) < g(a) + 1\n", "compare_dir"),
        ("def f(a):\n    return g(a) is None\n", "none_check"),
        ("def f(a):\n    return g(a) + 1\n", "operand_order"),
        ("def f(a):\n    x = g() if a else 2\n", "ternary"),
        (
            "def f(a):\n    out = []\n    for v in a:\n        out.append(v)\n    return v\n",
            "list_comp",
        ),
        ("def f(list):\n    return list()\n", "empty_coll"),
    ],
)
def test_no_guards_adds_sites(code: str, channel: str) -> None:
    """Checks that ``guards=False`` adds the sites excluded only by the guards.

    Args:
        code: Function to read.
        channel: Channel of the site.
    """
    assert channel_values(code, channel) == []
    assert len(channel_values(code, channel, guards=False)) == 1


@pytest.mark.parametrize(
    "code,channel",
    [
        ("def f(a, b):\n    return a < b\n", "compare_dir"),
        ("def f(a):\n    return a == None\n", "equality_dir"),
        ("def f(a):\n    return 1 + 2\n", "operand_order"),
        ("def f(x):\n    x = 1 + x\n", "operand_order"),
    ],
)
def test_no_guards_keeps_structural_conditions(code: str, channel: str) -> None:
    """Checks that ``guards=False`` keeps the structural conditions.

    The cases: two operands of the same kind (no form); a comparison with ``None``; two constants;
    ``x = 1 + x`` (non-interference).

    Args:
        code: Function to read.
        channel: Channel of the site.
    """
    assert channel_values(code, channel, guards=False) == []


FORM_PAIRS: list[tuple] = [
    ("def f(x):\n    x = x + 1\n    return x < 2\n", "def f(x):\n    x += 1\n    return x < 2\n"),
    ("def f(a, x):\n    return a < 1\n", "def f(a, x):\n    return 1 > a\n"),
    ("def f(a):\n    return 1 == a.b\n", "def f(a):\n    return a.b == 1\n"),
    (LOOP, COMP),
    (IF_FORM, EXP_FORM),
    ("def f(a):\n    return a + 1, []\n", "def f(a):\n    return 1 + a, []\n"),
    ("def f(a):\n    y = a + 1\n", "def f(a):\n    y = 1 + a\n"),
    ("def f(a):\n    y = []\n    return y\n", "def f(a):\n    y = list()\n    return y\n"),
    ("def f(a):\n    return a is None\n", "def f(a):\n    return a == None\n"),
    (
        "def f(a, b):\n    if a:\n        y = b * 2\n    else:\n        y = 0\n",
        "def f(a, b):\n    y = b * 2 if a else 0\n",
    ),
    (
        "def f(a):\n    if a:\n        y = []\n    else:\n        y = {}\n",
        "def f(a):\n    y = [] if a else {}\n",
    ),
    ("def f(x, y):\n    x = x / (y * 2)\n", "def f(x, y):\n    x /= y * 2\n"),
]


@pytest.mark.parametrize("form0,form1", FORM_PAIRS)
def test_changing_one_form_keeps_site_set(form0: str, form1: str) -> None:
    """Checks that changing the form of one site keeps the keys and changes one value.

    Args:
        form0: Code in form 0.
        form1: The same code in form 1.
    """
    for canonical in ("kind", "paper"):
        a = keys_values(form0, canonical=canonical)
        b = keys_values(form1, canonical=canonical)
        assert [k for k, _ in a] == [k for k, _ in b]
        diff = [k for (k, va), (_, vb) in zip(a, b) if va != vb]
        assert len(diff) == 1


@pytest.mark.parametrize(
    "form0,form1",
    [
        ("def f(x):\n    x = 1 + x\n", None),
        ("def f(a, x):\n    if a:\n        x = x + 1\n    else:\n        x = x - 1\n", None),
    ],
)
def test_interfering_candidates_are_stable(form0: str, form1: object) -> None:
    """Checks the candidates that would interfere: neither ``ternary`` nor ``operand_order``.

    The cases: ``x = 1 + x`` is not a site of channel 6 (with ``x + 1`` it would be a site of
    channel 1), so neither form has a site; an ``if`` whose branches are ``aug_assign`` sites gives
    only those sites (the ternary is not a site).

    Args:
        form0: Code to read.
        form1: Not used (always ``None``).
    """
    sites = read(form0)
    assert all(s.channel != "ternary" for s in sites)
    assert all(s.channel != "operand_order" for s in sites)


def test_values_are_binary() -> None:
    """Checks that every value read is 0 or 1."""
    code = "\n".join(p for pair in FORM_PAIRS for p in pair)
    for site in read(code):
        assert site.value in (0, 1)
