"""Scope rule for new names and order of the positional pool of ``mcss``.

The scope rule is that of §3.6.4 [v1.2.1] of ``PIPELINE_metodo.md`` (the specification of the
method, version 1.2.1) and of MD16, a deviation from the MCSS paper listed in
``docs/mcss_deviations.md``. The pool follows the paper (p. 5, step 4): first all the variables,
then the structural sites.

Attributes:
    CODE: A module variable and two functions with variables of the same name.
"""

from __future__ import annotations

from multimark._astindex import AstIndex
from multimark.config import mcss_profile
from multimark.embed import _ScopeNames
from multimark.layout import build_layout
from multimark.names import render_style

CODE = """\
LIMIT_VALUE = 3


def f(total_count):
    item_list = [1]
    if total_count is None:
        return LIMIT_VALUE
    return item_list


def g(total_count):
    item_list = []
    x = total_count + 1
    return item_list, x
"""


def test_pool_order_names_first_then_structural() -> None:
    """Checks that the ``mcss`` pool has all the names first, then the structural sites.

    The variables take 2 consecutive positions of the ``phi`` stream, the structural sites one.
    """
    cfg = mcss_profile()
    layout = build_layout(AstIndex.from_code(CODE), cfg, 7)
    kinds = [s.is_name for s in layout.slots]
    assert any(kinds) and not all(kinds)
    first_structural = kinds.index(False)
    assert all(kinds[:first_structural]) and not any(kinds[first_structural:])
    n_names = first_structural
    assert all(len(s.indices) == 2 for s in layout.slots[:n_names])
    assert all(len(s.indices) == 1 for s in layout.slots[n_names:])


def test_scope_names_allow_same_new_name_in_two_functions() -> None:
    """Checks that two functions can use the same new name.

    A module name read by ``f`` is in the scope of ``f``; ``g`` does not read it.
    """
    cfg = mcss_profile()
    index = AstIndex.from_code(CODE)
    layout = build_layout(index, cfg, 7)
    scope = _ScopeNames(index)
    by_unit = {}
    for slot in layout.names:
        assert slot.name is not None
        if slot.name.name == "item_list":
            by_unit[slot.name.unit.name] = slot
    sf, sg = by_unit["f"], by_unit["g"]
    scope.add(sf, "itemList")
    assert "itemList" in scope.for_slot(sf)
    assert "itemList" not in scope.for_slot(sg)
    assert "LIMIT_VALUE" in scope.for_slot(sf)
    assert "LIMIT_VALUE" not in scope.for_slot(sg)


def test_scope_names_module_variable_renames_propagate() -> None:
    """Checks the scope of a module variable and of the functions that read it.

    The new name of the module variable is in the scope of ``f``, which reads it. MD20: for the
    module, the names chosen in the units that read the variable count (``f`` reads it, ``g`` does
    not).
    """
    cfg = mcss_profile()
    index = AstIndex.from_code(CODE)
    layout = build_layout(index, cfg, 7)
    scope = _ScopeNames(index)
    module = next(s for s in layout.names if s.name is not None and s.name.unit.is_module)
    local_f = next(s for s in layout.names if s.name is not None and s.name.unit.name == "f")
    local_g = next(s for s in layout.names if s.name is not None and s.name.unit.name == "g")
    scope.add(module, "limitValue")
    assert "limitValue" in scope.for_slot(local_f)
    assert "limitValue" not in scope.for_slot(local_g)
    scope.add(local_g, "fooBar")
    assert "fooBar" not in scope.for_slot(module)
    scope.add(local_f, "barBaz")
    assert "barBaz" in scope.for_slot(module)


def test_scope_names_parameter_with_module_name_is_not_a_reader() -> None:
    """Checks that a parameter with the name of a module variable does not read it.

    The case of fixture ``p00004``: the parameter ``a`` of a function becomes ``aVal``; the module
    variable ``a`` can become ``aVal`` too, because the function does not read it.
    """
    code = "def inverse(a, b):\n    return a - b\n\n\na, b = 1, 2\nprint(inverse(a, b))\n"
    cfg = mcss_profile().with_(names_single_letter="extend_except_loop")
    index = AstIndex.from_code(code)
    layout = build_layout(index, cfg, 7)
    scope = _ScopeNames(index)
    param = next(s for s in layout.names if s.name is not None and s.name.unit.name == "inverse")
    module = next(s for s in layout.names if s.name is not None and s.name.unit.is_module)
    assert param.name is not None and module.name is not None
    scope.add(param, render_style([param.name.name, "val"], 1))
    assert "aVal" not in scope.for_slot(module)
