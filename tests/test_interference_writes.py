"""Non-interference (§3.3.2 item 3, acceptance criteria of P1 [v1.2]).

The section is that of ``PIPELINE_metodo.md``, the specification of the method, version 1.2.
Fragments that combine old and new channels on the same nodes: for **all** the ``2^k`` possible
writings of the ``k`` sites, the set of sites ``(fid, channel, rank)`` stays the initial one and
every site reads back the written value.

Attributes:
    COMBOS: The fragments, by name:

        - ``and_return_then_statements``: ``if a and b: return X`` and statements after it
          (``else_return`` wins, ``nested_if`` is excluded);
        - ``list_call_and_list_comp``: ``L = list()`` and an append loop (neither ``empty_coll``
          nor ``list_comp``), and ``L = []`` and a loop (``list_comp``);
        - ``aug_inside_range``: ``x = x + 1`` inside a ``for`` over ``range(0, x + 1)``;
        - ``ternary_after_else_return``: a ternary as the statement after an ``if`` that ends
          with ``return`` (rule ``_ifish``: that ``if`` is not an ``else_return`` site in either
          form of the ternary);
        - ``ternary_after_else_return_with_more``: a ternary after an ``else_return`` followed
          by other statements (the site stays);
        - ``else_return_with_comprehension``: an ``else_return`` in form 0 with a
          ``list_comp`` and an ``empty_coll`` in the ``else``;
        - ``nested_if_with_compare``: a ``nested_if`` with sites in the tests and in the body;
        - ``nested_if_with_ternary_body``: a ``nested_if`` whose body is a ternary (rule
          ``_ifish``);
        - ``square_operand_slice``: ``square``, ``operand_order`` and a slice in the same
          computation;
        - ``ternary_branches_empty_coll``: a ternary with empty collections in the branches and
          a comparison with ``None`` in the test.
"""

from __future__ import annotations

import itertools
import textwrap

import pytest

from multimark._astindex import AstIndex
from multimark.channels import ReadOptions
from multimark.rewrite import WriteRequest, write_structural
from multimark.sites import find_sites

COMBOS = {
    "and_return_then_statements": """
        def f(a, b, x):
            if a and b:
                return x[0:2]
            y = x + 1
            return None
        """,
    "list_call_and_list_comp": """
        def f(a):
            out = list()
            for v in a:
                out.append(v)
            res = []
            for w in a:
                res.append(w * 2)
            return out, res
        """,
    "aug_inside_range": """
        def f(x):
            for i in range(0, x + 1):
                x = x + 1
            return x
        """,
    "ternary_after_else_return": """
        def f(c, n):
            if c is None:
                return 0
            if n:
                y = n
            else:
                y = 0
            return y
        """,
    "ternary_after_else_return_with_more": """
        def f(c, n):
            if c is None:
                return 0
            z = n + 1
            if n:
                y = n
            else:
                y = 0
            return y, z
        """,
    "else_return_with_comprehension": """
        def f(c, a):
            if c:
                return None
            else:
                out = [v * 2 for v in a]
                extra = {}
                return out, extra
        """,
    "nested_if_with_compare": """
        def f(a, b, x):
            if a < 1:
                if b is None:
                    x = x - 1
            return x
        """,
    "nested_if_with_ternary_body": """
        def f(a, b, n):
            if a and b:
                if n:
                    y = n
                else:
                    y = 0
            return None
        """,
    "square_operand_slice": """
        def f(x, data):
            y = x * x + 1
            z = data[0:x ** 2]
            return y, z, 2 * x
        """,
    "ternary_branches_empty_coll": """
        def f(a):
            if a is None:
                v = []
            else:
                v = {}
            return v
        """,
}


@pytest.mark.parametrize("name", list(COMBOS))
def test_all_writes_keep_site_set(name: str) -> None:
    """Checks every writing of the sites of a fragment.

    Args:
        name: Name of the fragment in ``COMBOS``.
    """
    code = textwrap.dedent(COMBOS[name]).lstrip("\n")
    index = AstIndex.from_code(code)
    sites = find_sites(index, ReadOptions())
    keys = [s.key for s in sites]
    assert 2 <= len(sites) <= 9, (name, [s.key for s in sites])
    for bits in itertools.product((0, 1), repeat=len(sites)):
        requests = [WriteRequest(s, b) for s, b in zip(sites, bits)]
        new, unwritable = write_structural(code, index, requests)
        assert not unwritable, (name, bits)
        after = find_sites(AstIndex.from_code(new), ReadOptions())
        assert [s.key for s in after] == keys, (name, bits, new)
        assert [s.value for s in after] == list(bits), (name, bits, new)


def test_expected_channels_in_combos() -> None:
    """Checks that the fragments contain, or exclude, the expected channels."""
    def channels(name: str) -> set[str]:
        """Returns the channels of the sites of a fragment of ``COMBOS``."""
        code = textwrap.dedent(COMBOS[name]).lstrip("\n")
        return {s.channel for s in find_sites(AstIndex.from_code(code), ReadOptions())}

    assert "else_return" in channels("and_return_then_statements")
    assert "nested_if" not in channels("and_return_then_statements")
    assert channels("list_call_and_list_comp") >= {"list_comp"}
    assert "empty_coll" not in channels("list_call_and_list_comp")
    assert {"aug_assign", "range_zero"} <= channels("aug_inside_range")
    assert "else_return" not in channels("ternary_after_else_return")
    assert {"else_return", "ternary"} <= channels("ternary_after_else_return_with_more")
    assert {"ternary", "empty_coll"} <= channels("ternary_branches_empty_coll")
    assert {"nested_if", "compare_dir", "none_check", "aug_assign"} <= channels(
        "nested_if_with_compare"
    )
    assert "nested_if" not in channels("nested_if_with_ternary_body")
