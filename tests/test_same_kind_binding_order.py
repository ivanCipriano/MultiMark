"""Tests of the option ``canonical.same_kind = binding_order`` (§3.11 [v1.3.2], MD28).

The section is that of ``PIPELINE_metodo.md``, the specification of the method, version 1.3.2;
MD28 is a deviation from the MCSS paper, listed in ``docs/mcss_deviations.md``. With the option,
in channels 2 and 3 a comparison between two ``Name`` nodes is a site, whose canonical form comes
from the order of the first bindings.

Properties checked:

- reading: parameters before local variables, then visit order of the first binding; no site
  without a binding in the scope of the unit, with the same variable, with variables of a
  comprehension or of a ``list_comp`` loop, or with a first binding that is a ``NamedExpr``;
- non-interference: for all the ``2^k`` writings of the sites the set of sites stays the initial
  one and every site reads back the written value;
- name independence: a consistent renaming of all the variables changes no bit read;
- embedding and detection with the option (and with 2 bits per name).

Attributes:
    BO: Reading options with ``same_kind="binding_order"``.
    FIXTURE: Failures of P2; the tests use their original programs.
    SETTINGS: Hypothesis settings of the property tests (30 examples, no deadline).
    COMBOS: Fragments for the ``2^k`` writings, by name:

        - ``ternary_walrus``: a ternary with a ``NamedExpr`` in the condition (form 1 moves
          ``x`` before ``m``);
        - ``list_comp_compares``: ``list_comp`` in both forms with comparisons in the element;
        - ``else_return_nested_if``: ``else_return`` and ``nested_if`` that move comparisons
          between variables;
        - ``aug_and_loop``: ``aug_assign``, ``range_zero`` and comparisons inside a ``for``;
        - ``nested_scopes``: a nested function and a lambda;
        - ``module_code``: module code.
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
from multimark.channels import ReadOptions
from multimark.config import Config, mcss_profile, multimark_base
from multimark.detect import detect
from multimark.embed import embed
from multimark.layout import build_layout
from multimark.rewrite import WriteRequest, write_structural
from multimark.sites import find_sites
from multimark.synthetic import generate
from tests.renaming import rename_all_variables

BO = ReadOptions(same_kind="binding_order")
FIXTURE = Path(__file__).parent / "fixtures" / "p2_failures.jsonl"
SETTINGS = settings(max_examples=30, deadline=None, suppress_health_check=[HealthCheck.too_slow])


def _compares(code: str, options: ReadOptions = BO) -> list[tuple[str, int]]:
    """Returns the comparison sites of a snippet, as text and value.

    Args:
        code: Snippet, dedented here.
        options: Reading options.

    Returns:
        ``(text of the comparison, value)`` of every site of channels 2 and 3, in site order.
    """
    sites = find_sites(AstIndex.from_code(textwrap.dedent(code).lstrip("\n")), options)
    return [
        (ast.unparse(s.node), s.value)
        for s in sites
        if s.channel in ("compare_dir", "equality_dir")
    ]


def test_order_params_then_visit_order() -> None:
    """Checks the canonical order: parameters, then visit order of the first binding.

    The sites come in the output order of §3.9: first channel 2, then channel 3.
    """
    code = """
        def f(a, b):
            c = a
            d = b
            return a < b, b < a, c == a, a != c, d >= c, c > d
        """
    assert _compares(code) == [
        ("a < b", 0), ("b < a", 1), ("d >= c", 1), ("c > d", 0), ("c == a", 1), ("a != c", 0),
    ]  # fmt: skip


def test_off_keeps_name_pairs_out() -> None:
    """Checks that without the option comparisons between two names are not sites."""
    code = "def f(a, b):\n    return a < b, a == b\n"
    assert _compares(code, ReadOptions()) == []
    assert len(_compares(code)) == 2


def test_parameters_before_locals_across_scopes() -> None:
    """Checks that a parameter comes before a local variable of an enclosing scope.

    ``t`` is bound before the ``lambda``, but ``p`` is a parameter: it comes first.
    """
    code = """
        def f(a):
            t = a
            h = lambda p: p < t
            def g(b):
                return t < b
            return h, g
        """
    assert _compares(code) == [("p < t", 0), ("t < b", 1)]


def test_module_level_code() -> None:
    """Checks comparisons between names in module code."""
    code = "n = int(input())\nm = n + 1\nprint(n < m, m == n)\n"
    assert _compares(code) == [("n < m", 0), ("m == n", 1)]


@pytest.mark.parametrize(
    "code",
    [
        "N = 3\n\n\ndef f(a):\n    return a < N\n",
        "def f(a):\n    return a < len\n",
        "def f(a):\n    return a < zeta\n",
        "def f(a):\n    return a == a\n",
        "def f(a):\n    global g\n    g = 1\n    return a < g\n",
        "def f(a):\n    import os\n    os = a\n    return a < os\n",
        "def f(a):\n    def g():\n        pass\n    return a == g\n",
        "class C:\n    u = 1\n    v = 2\n    w = u < v\n",
        "def f(xs, y):\n    return [x < y for x in xs]\n",
        "def f(xs, y):\n    out = []\n    for x in xs:\n        out.append(x < y)\n"
        "    return out\n",
        "def f(a):\n    if (m := a):\n        x = 1\n    else:\n        x = 2\n    return x < m\n",
    ],
)
def test_not_a_site(code: str) -> None:
    """Checks the comparisons between names that are not sites.

    The cases, in order: a module name read in a function; a builtin; an undefined name; the same
    variable; a ``global``; a binding that is not a variable (``import``); a ``def``; class
    attributes; a comprehension variable; the target of a loop with only the append (form 0 of
    ``list_comp``); a first binding that is a ``NamedExpr``.

    Args:
        code: Code to read.
    """
    assert _compares(code) == []


def test_loop_target_outside_append_loop_is_a_site() -> None:
    """Checks that the target of an ordinary loop can be part of a site."""
    code = (
        "def f(n, k):\n    for i in range(n):\n        if i < k:\n            k = i\n    return k\n"
    )
    assert _compares(code) == [("i < k", 1)]


def test_options_validation() -> None:
    """Checks the validation of the option in ``ReadOptions`` and ``Config``."""
    with pytest.raises(ValueError):
        ReadOptions(same_kind="text")
    with pytest.raises(ValueError):
        ReadOptions(canonical="paper", same_kind="binding_order")
    with pytest.raises(ValueError):
        mcss_profile().with_(canonical_same_kind="binding_order")
    cfg = multimark_base().with_(canonical_same_kind="binding_order")
    assert cfg.read_options.same_kind == "binding_order"
    assert multimark_base().canonical_same_kind == mcss_profile().canonical_same_kind == "off"


COMBOS = {
    "ternary_walrus": """
        def f(a, b):
            if (m := a + 1):
                x = a
            else:
                x = b
            return x < m, x < b, a <= b
        """,
    "list_comp_compares": """
        def f(xs, y):
            w = y
            out = []
            for x in xs:
                out.append(w < y)
            res = [y == z for z in xs]
            return out, res, y > w
        """,
    "else_return_nested_if": """
        def f(a, b, c):
            t = a + 1
            if c is None:
                return t
            else:
                if a:
                    if b:
                        t = b
                return t >= a
        """,
    "aug_and_loop": """
        def f(a, b):
            s = 0
            s = s + 1
            for i in range(0, a):
                if i < b:
                    s += 2
            return s == b
        """,
    "nested_scopes": """
        def f(a, b):
            def g(c):
                return c < a, a == b
            h = lambda p: p > b
            return g, h
        """,
    "module_code": """
        n = int(input())
        m = n + 1
        if n < m:
            k = m
        else:
            k = n
        print(k != n, m * m)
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
    sites = find_sites(index, BO)
    keys = [s.key for s in sites]
    assert any(isinstance(s.node, ast.Compare) and isinstance(s.node.left, ast.Name)
               and isinstance(s.node.comparators[0], ast.Name) for s in sites), name  # fmt: skip
    assert 2 <= len(sites) <= 10, (name, keys)
    for bits in itertools.product((0, 1), repeat=len(sites)):
        new, unwritable = write_structural(
            code, index, [WriteRequest(s, b) for s, b in zip(sites, bits)]
        )
        assert not unwritable, (name, bits)
        after = find_sites(AstIndex.from_code(new), BO)
        assert [s.key for s in after] == keys, (name, bits, new)
        assert [s.value for s in after] == list(bits), (name, bits, new)


def _reading(code: str, options: ReadOptions) -> list[tuple]:
    """Returns the key and the value of every site of a code.

    Args:
        code: Source code.
        options: Reading options.

    Returns:
        ``(key, value)`` of every site.
    """
    return [(s.key, s.value) for s in find_sites(AstIndex.from_code(code), options)]


def _check_renaming(code: str, seed: int) -> None:
    """Checks that renaming the variables does not change the bits read.

    By name: no bit changes, in any channel. By variable (variables with the same name separated):
    no bit changes outside ``list_comp``, whose condition on ``x`` (MD12) depends on the names by
    construction (the loop form binds ``x`` in the scope of the function).

    Args:
        code: Source code.
        seed: Seed of the renaming.
    """
    by_name, _ = rename_all_variables(code, seed, split_scopes=False)
    by_var, _ = rename_all_variables(code, seed, split_scopes=True)
    for options in (ReadOptions(), BO):
        base = _reading(code, options)
        assert _reading(by_name, options) == base, (options.same_kind, by_name)
        keep = [r for r in base if r[0][2] != "list_comp"]
        assert [r for r in _reading(by_var, options) if r[0][2] != "list_comp"] == keep, (
            options.same_kind,
            by_var,
        )


@SETTINGS
@given(
    seed=st.integers(0, 10**6),
    n_statements=st.integers(3, 30),
    n_functions=st.integers(1, 3),
    rename_seed=st.integers(0, 10**6),
)
def test_renaming_keeps_every_bit_synthetic(
    seed: int, n_statements: int, n_functions: int, rename_seed: int
) -> None:
    """Checks the renaming on synthetic fragments with comparisons between names.

    Args:
        seed: Seed of the fragment.
        n_statements: Number of statements per function.
        n_functions: Number of functions.
        rename_seed: Seed of the renaming.
    """
    code = generate(seed, n_statements, n_functions, name_compares=True)
    _check_renaming(code, rename_seed)


@SETTINGS
@given(rename_seed=st.integers(0, 10**6))
def test_renaming_keeps_every_bit_combos(rename_seed: int) -> None:
    """Checks the renaming on the fragments of ``COMBOS``.

    Args:
        rename_seed: Seed of the renaming.
    """
    for code in COMBOS.values():
        _check_renaming(textwrap.dedent(code).lstrip("\n"), rename_seed)


def test_renaming_keeps_every_bit_fixture() -> None:
    """Checks the renaming on the programs of the fixture."""
    rows = [json.loads(line) for line in FIXTURE.read_text(encoding="utf-8").splitlines()]
    for i, row in enumerate(rows):
        _check_renaming(row["original_code"], i)


def test_renaming_actually_changes_names() -> None:
    """Checks that the renaming really changes the names.

    Five names change (``a``, ``b``, ``c``, ``p``, ``h``; ``g`` is a ``def``) and the three sites
    (``c < a``, ``p > b`` of channel 2, ``a == b`` of channel 3) keep their values.
    """
    code = textwrap.dedent(COMBOS["nested_scopes"]).lstrip("\n")
    new, n = rename_all_variables(code, 1)
    assert n == 5 and "zq" in new and " a " not in new
    assert [v for _, v in _compares(new)] == [v for _, v in _compares(code)] == [1, 1, 0]


def _roundtrip(code: str, key: int, cfg: Config) -> None:
    """Checks embedding and detection of a code.

    Every site is written and the agreement misses only the wrong names; without wrong names the
    decoded message is never wrong, and it is right when the codeword is fully covered.

    Args:
        code: Source code.
        key: Watermark key; it also seeds the message.
        cfg: Configuration.
    """
    msg = [random.Random(key).getrandbits(1) for _ in range(cfg.message_bits)]
    r = embed(code, msg, key, cfg)
    assert r.status in ("OK", "PARTIAL"), (r.reason, r.extra.get("error"))
    assert r.extra["skipped_sites"] == 0
    d = detect(r.code, msg, key, cfg, registry_sizes=(1,))
    assert d.extra["agreement"] == d.extra["n_votes"] - r.extra["n_names_wrong"]
    expected = "".join(map(str, msg))
    if r.extra["n_names_wrong"] == 0:
        assert d.decoded_message in (None, expected)
        layout = build_layout(AstIndex.from_code(r.code), cfg, key)
        if len({i for s in layout.slots for i in s.indices}) == cfg.codeword_length:
            assert d.decoded_message == expected


@SETTINGS
@given(
    seed=st.integers(0, 10**6),
    n_statements=st.integers(3, 40),
    n_functions=st.integers(1, 3),
    key=st.integers(0, 2**31 - 1),
    bits_per_name=st.sampled_from([1, 2]),
)
def test_roundtrip_with_binding_order(
    seed: int, n_statements: int, n_functions: int, key: int, bits_per_name: int
) -> None:
    """Checks the round trip with the option on synthetic fragments.

    Args:
        seed: Seed of the fragment.
        n_statements: Number of statements per function.
        n_functions: Number of functions.
        key: Watermark key.
        bits_per_name: Bits per name.
    """
    cfg = multimark_base().with_(
        canonical_same_kind="binding_order", names_bits_per_name=bits_per_name
    )
    _roundtrip(generate(seed, n_statements, n_functions, name_compares=True), key, cfg)


@pytest.mark.parametrize("name", list(COMBOS))
def test_roundtrip_combos(name: str) -> None:
    """Checks the round trip with the option and 2 bits per name on a fragment.

    Args:
        name: Name of the fragment in ``COMBOS``.
    """
    cfg = multimark_base().with_(canonical_same_kind="binding_order", names_bits_per_name=2)
    for key in range(6):
        _roundtrip(textwrap.dedent(COMBOS[name]).lstrip("\n"), key, cfg)


def test_more_sites_than_off() -> None:
    """Checks that the option only adds comparison sites."""
    code = generate(7, 30, 2, name_compares=True)
    off = find_sites(AstIndex.from_code(code), ReadOptions())
    on = find_sites(AstIndex.from_code(code), BO)
    assert len(on) > len(off)
    assert {(s.key, s.value) for s in off if s.channel not in ("compare_dir", "equality_dir")} == {
        (s.key, s.value) for s in on if s.channel not in ("compare_dir", "equality_dir")
    }


def test_synthetic_default_unchanged() -> None:
    """Checks that without ``name_compares`` the fragments are those of before.

    They are the fragments of the P1 logs and of the existing tests.
    """
    assert generate(3, 12, 2) == generate(3, 12, 2, name_compares=False)
    assert " < flag" not in generate(3, 12, 2)


def test_inventory_same_kind() -> None:
    """Checks the counts of the inventory with the option."""
    from multimark.inventory import inventory_code

    code = "def f(a, b):\n    c = a\n    return a < b, c == b\n"
    off = inventory_code(code)
    on = inventory_code(code, same_kind="binding_order")
    assert (off["n_sites_compare_dir"], off["n_sites_equality_dir"]) == (0, 0)
    assert (on["n_sites_compare_dir"], on["n_sites_equality_dir"]) == (1, 1)
    assert on["n_sites_total"] == off["n_sites_total"] + 2


def test_inventory_cli_same_kind(tmp_path: Path) -> None:
    """Checks the option of the inventory command line.

    With ``--canonical paper`` the option is rejected.

    Args:
        tmp_path: Temporary directory of the test.
    """
    from multimark.cli.inventory import main

    inp = tmp_path / "in.jsonl"
    inp.write_text(json.dumps({"code": "def f(a, b):\n    return a < b\n"}) + "\n")
    js = tmp_path / "s.json"
    args = ["--input", str(inp), "--summary-json", str(js), "--summary", str(tmp_path / "s.txt")]
    assert main([*args, "--same-kind", "binding_order"]) == 0
    summary = json.loads(js.read_text(encoding="utf-8"))
    assert summary["options"]["same_kind"] == "binding_order"
    assert "same_kind=binding_order" in (tmp_path / "s.txt").read_text(encoding="utf-8")
    with pytest.raises(SystemExit):
        main([*args, "--same-kind", "binding_order", "--canonical", "paper"])
