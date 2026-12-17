"""Synthetic snippets for the property tests and the self-validation.

Reference: §2, phase P1 step 6, and §4.4 point 1 of ``PIPELINE_metodo.md`` (the specification
of the method).

``generate(seed, n_statements)`` builds, deterministically, a module with one or more functions
that contain sites of all the channels (1–14) and variables of the names channel, written at
random in the two forms. With ``name_compares=True`` (option ``canonical.same_kind``, version
1.3.2 of the specification) there are also comparisons between two variables (``a < b``,
``a == b``); without it, the snippets are the usual ones. The snippets are valid code but are
not meant to be run (the tests that run code use hand-written snippets,
``tests/test_channels_exec.py``).

Attributes:
    WORDS: Words used to build the names of the variables.
"""

from __future__ import annotations

import random
from typing import Optional

WORDS = (
    "item", "count", "total", "value", "index", "result", "score", "name", "size", "level",
    "node", "price", "weight", "row", "col", "key", "page", "line", "word", "point",
)  # fmt: skip


def _fresh(rng: random.Random, used: set[str]) -> str:
    """Returns a new two-word name, in snake_case or camelCase.

    Its normalized form is never reused: two names such as ``word_row`` and ``wordRow`` in the
    same function would prevent the style renaming of V1.

    Args:
        rng: Random generator.
        used: Normalized forms already used; the new one is added.

    Returns:
        The new name.
    """
    while True:
        a, b = rng.sample(WORDS, 2)
        name = f"{a}_{b}" if rng.random() < 0.6 else f"{a}{b.capitalize()}"
        norm = f"{a}_{b}"
        if norm not in used:
            used.add(norm)
            return name


def _statement(
    kind: int, rng: random.Random, used: set[str], ind: str, bound: Optional[list[str]] = None
) -> list[str]:
    """Returns the lines of a statement that contains a site of a channel.

    Args:
        kind: Channel of the site (1–14), 0 for a name site only, 15 for a comparison between two
            variables already bound in ``bound``.
        rng: Random generator; it also picks the form.
        used: Normalized forms already used.
        ind: Indentation of the statement.
        bound: Variables already bound, or ``None``; the new variable is added to it.

    Returns:
        The lines of the statement.
    """
    v = _fresh(rng, used)
    if bound is not None:
        if kind == 15:
            pool = ["n", "flag", *bound[-6:]]
            a, b = rng.sample(pool, 2)
            op = rng.choice(["<", "<=", ">", ">=", "==", "!="])
            bound.append(v)
            return [f"{ind}{v} = {a} {op} {b}"]
        bound.append(v)
    f = rng.random() < 0.5
    if kind == 1:
        upd = f"{v} = {v} + 1" if f else f"{v} += 2"
        return [f"{ind}{v} = n", f"{ind}{upd}"]
    if kind == 2:
        return [f"{ind}{v} = n < 3" if f else f"{ind}{v} = 3 > n"]
    if kind == 3:
        return [f"{ind}{v} = n == 1" if f else f"{ind}{v} = 1 != n"]
    if kind == 4:
        x = _fresh(rng, used)
        if f:
            return [f"{ind}{v} = []", f"{ind}for {x} in data:", f"{ind}    {v}.append({x} * 2)"]
        return [f"{ind}{v} = [{x} * 2 for {x} in data]"]
    if kind == 5:
        if f:
            return [f"{ind}if n:", f"{ind}    {v} = n", f"{ind}else:", f"{ind}    {v} = 0"]
        return [f"{ind}{v} = n if flag else 0"]
    if kind == 6:
        return [f"{ind}{v} = n + 1" if f else f"{ind}{v} = 2 * n"]
    if kind == 7:
        return [f"{ind}{v} = " + rng.choice(["[]", "{}", "list()", "dict()"])]
    if kind == 8:
        return [f"{ind}{v} = n is None" if f else f"{ind}{v} = n != None"]
    if kind == 9:
        return [f"{ind}{v} = range(0, n)" if f else f"{ind}{v} = range(n)"]
    if kind == 10:
        return [f"{ind}{v} = data[0:n]" if f else f"{ind}{v} = data[:n]"]
    if kind == 12:
        if f:
            return [f"{ind}if n:", f"{ind}    if flag:", f"{ind}        {v} = 1"]
        return [f"{ind}if n and flag:", f"{ind}    {v} = 1"]
    if kind == 13:
        return [f"{ind}{v} = n * n" if f else f"{ind}{v} = n ** 2"]
    return [f"{ind}{v} = n"]


def generate(
    seed: int, n_statements: int = 30, n_functions: int = 1, name_compares: bool = False
) -> str:
    """Generates a module of synthetic snippets.

    Each function opens with an ``else_return`` in form 1 or ends with one in form 0, and closes
    with a ``return_none``.

    Args:
        seed: Seed of the random generator.
        n_statements: Approximate number of statements per function.
        n_functions: Number of functions.
        name_compares: Whether to add comparisons between two variables (see the module
            docstring).

    Returns:
        The source of the module, ending with a newline.
    """
    rng = random.Random(seed)
    used: set[str] = set()
    out: list[str] = []
    for fi in range(n_functions):
        out.append(f"def func_{fi}(n, data, flag):")
        body: list[str] = []
        er_form1 = rng.random() < 0.5
        if er_form1:
            body += ["    if flag is None:", "        return 0"]
        kinds = [0, *range(1, 11), 12, 13, *([15] if name_compares else [])]
        bound: Optional[list[str]] = [] if name_compares else None
        for _ in range(n_statements):
            body += _statement(rng.choice(kinds), rng, used, "    ", bound)
        last = "    return None" if rng.random() < 0.5 else "    return"
        if er_form1:
            body.append(last)
        else:
            body += ["    if n:", "        return 1", "    else:", "    " + last]
        out += body
        out.append("")
        out.append("")
    return "\n".join(out).rstrip() + "\n"
