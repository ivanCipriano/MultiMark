"""The claims of ``docs/reports/P0_esempi.md`` (sites and non-sites of the three examples).

If one of these tests fails, the behaviour of the recognition has changed: the report must be
regenerated and read again.

Attributes:
    P0: Reading options of the report: it describes the eight channels of MCSS, so the reading is
        fixed to ``channels="mcss8"``.
    A: Code of example 1, identical to that of the report (whose lines are numbered there).
    B: Code of example 2, identical to that of the report.
    C: Code of example 3, identical to that of the report.
"""

from __future__ import annotations

import ast

from multimark._astindex import AstIndex
from multimark.channels import ReadOptions
from multimark.inventory import inventory_code
from multimark.names import name_sites
from multimark.sites import find_sites, find_sites_in_code, loop_form_targets

P0 = ReadOptions(channels="mcss8")

A = '''from typing import List


def below_zero(operations: List[int]) -> bool:
    """ You're given a list of deposit and withdrawal operations on a bank account that starts with
    zero balance. Your task is to detect if at any point the balance of account falls below zero, and
    at that point function should return True. Otherwise it should return False.
    >>> below_zero([1, 2, 3])
    False
    >>> below_zero([1, 2, -4, 5])
    True
    """
    balance = 0

    for op in operations:
        balance += op
        if balance < 0:
            return True

    return False
'''

B = """class Stats:
    def __init__(self, values=None):
        if values is None:
            values = []
        self.values = values
        self.total = 0

    def add(self, value):
        self.values.append(value)
        self.total = self.total + value
        return self


def mean(values):
    if len(values) == 0:
        return None
    return sum(values) / len(values)


def summary(values, digits=2):
    stats = Stats(values)
    scaled = []
    for item in values:
        scaled.append(item * 2)
    avg = mean(values)
    label = "empty" if avg is None else "ok"
    spread = max(values) - min(values) if values else 0
    count = len(values)
    count -= 1
    ratio = 100 * count
    return {"label": label, "avg": round(avg, digits), "ratio": ratio, "spread": spread}
"""

C = """def tricky(x, items, flag):
    x = x * 2
    x = 1 + x
    x = x + flag
    if flag:
        res = x + 1
    elif items:
        res = 0
    else:
        res = 1
    out = []
    for val in items:
        out.append(val)
    print(val)
    pick = x if flag else (1 if items else 2)
    both = 1 + 2
    return 0 < x < 10, flag == True, len(items) < len(out), pick, both, res


def shadow(list):
    return list()
"""


def site_texts(code: str, guards: bool = True) -> set:
    """Returns the channel and the first line of text of every site of a code.

    Args:
        code: Source code.
        guards: Whether the guards are on.

    Returns:
        ``(channel, first line of the text of the site)`` of every site of the eight MCSS channels.
    """
    return {
        (s.channel, (ast.get_source_segment(code, s.node) or "").split(chr(10))[0].strip())
        for s in find_sites_in_code(code, ReadOptions(guards=guards, channels="mcss8"))
    }


def name_set(code: str, include_params: bool = False) -> set:
    """Returns the names of the name sites of a code.

    Args:
        code: Source code.
        include_params: Whether parameters are name sites.

    Returns:
        The names, without the targets of ``list_comp`` loops.
    """
    index = AstIndex.from_code(code)
    targets = loop_form_targets(find_sites(index, P0), index)
    return {
        n.name
        for n in name_sites(index, include_params=include_params, excluded_binding_ids=targets)
    }


def test_example_1_short_function() -> None:
    """Checks the claims on example 1: a short function."""
    assert site_texts(A) == {("compare_dir", "balance < 0")}
    assert [s.value for s in find_sites_in_code(A, P0)] == [1]
    assert name_set(A) == {"balance", "op"}
    assert name_set(A, include_params=True) == {"operations", "balance", "op"}
    assert ("aug_assign", "balance += op") in site_texts(A, guards=False)
    row = inventory_code(A, channels="mcss8")
    assert (row["n_sites_total"], row["n_bits_v1"], row["loc"]) == (3, 5, 8)


def test_example_2_functions_and_class() -> None:
    """Checks the claims on example 2: functions and a class.

    The ``[]`` of ``scaled = []`` belongs to the ``list_comp`` site: there is a single
    ``empty_coll``, at line 4.
    """
    sites = site_texts(B)
    assert sites == {
        ("empty_coll", "[]"),
        ("none_check", "values is None"),
        ("equality_dir", "len(values) == 0"),
        ("aug_assign", "count -= 1"),
        ("list_comp", "scaled = []"),
        ("ternary", 'label = "empty" if avg is None else "ok"'),
        ("operand_order", "item * 2"),
        ("operand_order", "100 * count"),
        ("none_check", "avg is None"),
    }
    empties = [s for s in find_sites_in_code(B, P0) if s.channel == "empty_coll"]
    assert [s.lineno for s in empties] == [4]
    assert [u.fid for u in AstIndex.from_code(B).functions] == [
        ("__init__", 2), ("add", 2), ("mean", 1), ("summary", 2),
    ]  # fmt: skip
    assert name_set(B) == {"stats", "scaled", "avg", "label", "spread", "count", "ratio"}
    assert "values" not in name_set(B, include_params=True)
    assert {"value", "digits"} <= name_set(B, include_params=True)
    assert any(t.startswith("spread") for _, t in site_texts(B, guards=False))
    assert (
        inventory_code(B, canonical="paper", include_params=True, channels="mcss8")["n_bits_v1"]
        == 27
    )


def test_example_3_near_sites() -> None:
    """Checks the claims on example 3: candidates that are not sites.

    MD21: ``list`` is bound in the module (the parameter of ``shadow``), so not even ``[]`` is a
    site.
    """
    assert site_texts(C) == {
        ("operand_order", "x * 2"),
        ("operand_order", "x + 1"),
    }
    assert name_set(C) == {"res", "out", "val", "pick", "both"}
    assert name_set(C, include_params=True) == {
        "items", "flag", "res", "out", "val", "pick", "both", "list",
    }  # fmt: skip
    assert site_texts(C, guards=False) == {
        ("aug_assign", "x = x * 2"),
        ("aug_assign", "x = x + flag"),
        ("list_comp", "out = []"),
        ("operand_order", "x + 1"),
        ("empty_coll", "list()"),
    }
