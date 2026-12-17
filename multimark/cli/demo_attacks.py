"""Demonstration attacks for the web page of the demonstrator (step P7.d), Python only.

Origin: copies of the logic of the **deterministic** attacks of the wm-bench benchmark, at
commit ``8f5588a`` (branch ``posthoc-multimark``), files
``src/bench/attacks/{t1,t2,t3,t4}/*.py`` and ``src/bench/attacks/tools.py``; see the row of
``PROVENANCE.md`` for the full list. Nothing is imported from the benchmark and there is no new
dependency: the benchmark parses the code with tree-sitter, here ``ast`` and ``tokenize`` of the
standard library are used (and ``libcst`` for the renamings, as in the benchmark). Each attack
says in its docstring which file and function it comes from and how it differs. The positions
of the nodes come from ``ast`` instead of tree-sitter: in edge cases (parentheses, comments at
the end of blocks) the text produced may differ from that of the benchmark. **The results of the
thesis come from the benchmark, not from here.**

The random choices use ``random.Random(seed)`` with the fixed seed ``DEMO_SEED``, shown in the
page (in the benchmark the seed is ``derive_seed(global_seed, "attack", attack_id, params_hash,
sample_id)``, §18 of the specification of the benchmark). Same code, same parameters and same
seed give the same result.

T1.1 (black), T1.2 (``ruff --fix``) and T4.1 (python-minifier) use the tools of the benchmark,
with the same versions, from the extra ``demo``; they are imported or run only here and, if they
are missing, the attack is disabled (``unavailable``).

Not included: T2.2 and T2.3, which use an LLM; T4.2, JavaScript only; T1.3 ``insert`` and T1.4
``natural``, which use the comment and name pools of the benchmark (phase ``attack_pools``). Of
T2.1 there is only the AST catalog (the Ruff rules are missing). T3.1 (re-marking with a second
key) is ``remark``: for the post-hoc methods the benchmark applies the method again with the key
``k2``, without an LLM.

Attributes:
    DEMO_SEED: Fixed seed of the attacks.
    APPLIED: Status of an attack that changed the code.
    UNCHANGED: Status of an attack that found nothing to change.
    NOT_APPLICABLE: Status of an attack that does not apply to the code.
    TOOL_ERROR: Status of an attack that failed; the code is left unchanged.
    RESERVED: Keywords, soft keywords and builtins: never used as new names. The soft keywords
        are those of ``keyword.softkwlist`` of Python 3.11 (the environment of the benchmark),
        written out because the list is empty in Python 3.9.
    FUNCTIONS: Node types of function definitions.
    CATALOG: The rules of the AST catalog of T2.1, in the fixed order of application
        (``CATALOG`` of ``t2/refactor.py``, Python entries).
    FUNCTION_POOL: Human-written functions for the dilution: MBPP ``task_id`` 2, 5, 8, 9 (field
        ``code``), from the fixture ``tests/fixtures/tiny_functions.jsonl`` (see
        ``PROVENANCE.md``; license CC BY 4.0). The benchmark uses the pool of the phase
        ``function_pools``.
    POSITIONS: Positions of the functions added by the dilution.
    DEMO_EXTRA_HINT: Text shown when a tool of the extra ``demo`` is missing.
    TOOL_PINS: Versions of the external tools of the extra ``demo``, as pinned in the benchmark
        (``requirements-bench-core.lock`` of wm-bench at ``8f5588a``).
    RUFF_TIMEOUT_S: Time limit of a run of ruff, in seconds.
    REMARK_ID: Identifier of the re-marking attack.
    ATTACK_NOTE: Fixed note of the page (the attacks left out by point 1 of step P7.d, see
        above).
    ATTACKS: The attacks of the page, by identifier.
"""


from __future__ import annotations

import ast
import builtins
import importlib.metadata
import importlib.util
import io
import keyword
import math
import random
import re
import string
import subprocess
import sys
import tempfile
import tokenize
import warnings
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

DEMO_SEED = 2026
APPLIED, UNCHANGED, NOT_APPLICABLE, TOOL_ERROR = (
    "APPLIED",
    "UNCHANGED",
    "NOT_APPLICABLE",
    "TOOL_ERROR",
)


@dataclass(frozen=True)
class ParamSpec:
    """Parameter of an attack in the page: a menu (``choices``) or free text.

    Attributes:
        name: Name of the parameter.
        label: Label shown in the page.
        default: Default value.
        choices: Values of the menu; empty for free text.
    """

    name: str
    label: str
    default: Any
    choices: tuple[Any, ...] = ()


@dataclass(frozen=True)
class AttackSpec:
    """Description of an attack in the page.

    Attributes:
        attack_id: Identifier of the attack (for example ``T1.4``).
        label: Label shown in the page.
        params: Parameters of the attack.
        source: File of the benchmark it comes from, under ``src/bench/attacks/``.
    """
    attack_id: str
    label: str
    params: tuple[ParamSpec, ...]
    source: str


@dataclass(frozen=True)
class AttackResult:
    """Result of an attack (statuses as ``AttackStatus`` of the benchmark).

    With ``TOOL_ERROR`` and ``NOT_APPLICABLE`` the code is the starting one.

    Attributes:
        attack_id: Identifier of the attack.
        params: Parameters used, defaults included.
        seed: Seed of the attack.
        status: Status of the attack.
        code: The attacked code.
        detail: Details of the attack (counts, tool and version, error).
    """

    attack_id: str
    params: dict[str, Any]
    seed: int
    status: str
    code: str
    detail: dict[str, Any] = field(default_factory=dict)

    @property
    def parses(self) -> bool:
        """Whether the attacked code is still valid Python."""
        return parses(self.code)


def parses(code: str) -> bool:
    """Checks whether a code is valid Python, ignoring warnings.

    Args:
        code: Python source code.

    Returns:
        ``True`` if ``ast.parse`` succeeds.
    """
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            ast.parse(code)
    except (SyntaxError, ValueError):
        return False
    return True


def _outcome(original: str, new: str, detail: dict[str, Any]) -> tuple[str, str, dict[str, Any]]:
    """Returns the outcome of a change, as ``outcome`` of ``attacks/base.py``.

    Args:
        original: The starting code.
        new: The new code.
        detail: Details of the attack.

    Returns:
        ``APPLIED`` if the code changed, otherwise ``UNCHANGED``, with the new code and the
        details.
    """
    return (APPLIED if new != original else UNCHANGED), new, detail


def _tool_error(
    original: str, error: str, detail: dict[str, Any]
) -> tuple[str, str, dict[str, Any]]:
    """Returns the outcome of a failed attack: the original code and the error.

    Args:
        original: The starting code.
        error: The error, cut to 2000 characters.
        detail: Details of the attack.

    Returns:
        ``TOOL_ERROR``, the original code and the details with the error.
    """
    return TOOL_ERROR, original, {**detail, "error": error[:2000]}


class _Source:
    """Code with the table of the line starts, to turn positions into offsets.

    Positions of ``ast`` (line, column in UTF-8 bytes) and of ``tokenize`` (line, column in
    characters) become offsets in characters.

    Attributes:
        code: The code.
        lines: Its lines.
        starts: Offset of the start of each line, plus one past the end.
    """

    def __init__(self, code: str) -> None:
        """Builds the table of the line starts.

        Args:
            code: Python source code.
        """
        self.code = code
        self.lines = code.split("\n")
        self.starts = [0]
        for line in self.lines:
            self.starts.append(self.starts[-1] + len(line) + 1)

    def at(self, lineno: int, col_bytes: int) -> int:
        """Converts an ``ast`` position into an offset.

        Args:
            lineno: Line, from 1.
            col_bytes: Column in UTF-8 bytes.

        Returns:
            The offset in characters.
        """
        line = self.lines[lineno - 1]
        return self.starts[lineno - 1] + len(
            line.encode("utf-8")[:col_bytes].decode("utf-8", "replace")
        )

    def at_char(self, lineno: int, col: int) -> int:
        """Converts a ``tokenize`` position into an offset.

        Args:
            lineno: Line, from 1.
            col: Column in characters.

        Returns:
            The offset in characters.
        """
        return self.starts[lineno - 1] + col

    def start(self, node: ast.AST) -> int:
        """Returns the offset of the start of a node.

        Args:
            node: The node.

        Returns:
            The offset.
        """
        return self.at(node.lineno, node.col_offset)  # type: ignore[attr-defined]

    def end(self, node: ast.AST) -> int:
        """Returns the offset of the end of a node.

        Args:
            node: The node.

        Returns:
            The offset.
        """
        return self.at(node.end_lineno, node.end_col_offset)  # type: ignore[attr-defined]

    def span(self, node: ast.AST) -> tuple[int, int]:
        """Returns the offsets of the start and end of a node.

        Args:
            node: The node.

        Returns:
            The two offsets.
        """
        return self.start(node), self.end(node)

    def text(self, node: ast.AST) -> str:
        """Returns the text of a node.

        Args:
            node: The node.

        Returns:
            The text.
        """
        s, e = self.span(node)
        return self.code[s:e]

    def row(self, offset: int) -> int:
        """Returns the line of an offset.

        Args:
            offset: The offset.

        Returns:
            The line, from 0.
        """
        return self.code.count("\n", 0, offset)

    def column(self, offset: int) -> int:
        """Returns the column of an offset.

        Args:
            offset: The offset.

        Returns:
            The column, in characters.
        """
        return offset - (self.code.rfind("\n", 0, offset) + 1)

    def indent(self, offset: int) -> str:
        """Returns the leading spaces of the line that contains an offset.

        Same as ``_indent`` of T2.1.

        Args:
            offset: The offset.

        Returns:
            The spaces and tabs.
        """
        start = self.code.rfind("\n", 0, offset) + 1
        line = self.code[start:].split("\n", 1)[0]
        return line[: len(line) - len(line.lstrip(" \t"))]


_IDENT = re.compile(r"[A-Za-z_$][\w$]*")
_SOFT_KEYWORDS = ("_", "case", "match")
RESERVED = frozenset(keyword.kwlist) | frozenset(_SOFT_KEYWORDS) | frozenset(dir(builtins))
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


def identifiers_in(code: str) -> set[str]:
    """Collects the words that could be identifiers, also in strings and comments.

    Copy of ``identifiers_in`` of ``t1/common.py``.

    Args:
        code: Python source code.

    Returns:
        The words.
    """
    return set(_IDENT.findall(code))


class NameFactory:
    """Generator of new random names (``NameFactory`` of ``t1/common.py``).

    Only ``random`` names: a lowercase letter followed by 7 lowercase alphanumeric characters,
    never a reserved word nor a name of the file.

    Attributes:
        rng: Random generator.
        blocked: Names that cannot be used; each new name is added.
    """

    def __init__(self, rng: random.Random, taken: set[str]) -> None:
        """Blocks the names of the file and the reserved words.

        Args:
            rng: Random generator.
            taken: Names already in the file.
        """
        self.rng = rng
        self.blocked = set(taken) | RESERVED

    def _free(self, name: str) -> bool:
        """Checks whether a name can be used.

        Args:
            name: The name.

        Returns:
            ``True`` if it is not blocked and not a dunder.
        """
        return name not in self.blocked and not (name.startswith("__") and name.endswith("__"))

    def random(self) -> str:
        """Returns a new random name and blocks it.

        Returns:
            The name.
        """
        alphabet = string.ascii_lowercase + string.digits
        while True:
            name = self.rng.choice(string.ascii_lowercase) + "".join(
                self.rng.choice(alphabet) for _ in range(7)
            )
            if self._free(name):
                self.blocked.add(name)
                return name


def _is_docstring(stmt: ast.stmt) -> bool:
    """Checks whether a statement is a string expression (also an f-string).

    Args:
        stmt: The statement.

    Returns:
        ``True`` if so.
    """
    return isinstance(stmt, ast.Expr) and (
        (isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str))
        or isinstance(stmt.value, ast.JoinedStr)
    )


def _parents(tree: ast.AST) -> dict[int, ast.AST]:
    """Maps every node to its parent.

    Args:
        tree: The tree.

    Returns:
        The parent by ``id`` of the child.
    """
    out: dict[int, ast.AST] = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            out[id(child)] = node
    return out


def _preorder(node: ast.AST) -> list[ast.AST]:
    """Lists the nodes depth-first in source order (as ``iter_nodes`` of the benchmark).

    Args:
        node: The root.

    Returns:
        The nodes.
    """
    out: list[ast.AST] = []
    stack = [node]
    while stack:
        cur = stack.pop()
        out.append(cur)
        stack.extend(reversed(list(ast.iter_child_nodes(cur))))
    return out


def remove_comments(code: str) -> tuple[str, int]:
    """Removes the comments (T1.3 ``mode=remove``).

    Copy of ``remove_comments`` of ``t1/comments.py``. A line with only the comment disappears; a
    comment at the end of a line is removed with the spaces before it; docstrings stay.
    Difference: the comments are found with ``tokenize`` (``COMMENT`` tokens) instead of the
    comment nodes of tree-sitter.

    Args:
        code: Python source code.

    Returns:
        The new code and the number of comments removed.
    """
    src = _Source(code)
    spans = []
    for tok in tokenize.generate_tokens(io.StringIO(code).readline):
        if tok.type == tokenize.COMMENT:
            spans.append((src.at_char(*tok.start), src.at_char(*tok.end)))
    out = code
    for start, end in sorted(spans, reverse=True):
        line_start = out.rfind("\n", 0, start) + 1
        line_end = out.find("\n", end)
        line_end = len(out) if line_end < 0 else line_end
        before, after = out[line_start:start], out[end:line_end]
        if not before.strip() and not after.strip():
            out = out[:line_start] + out[min(line_end + 1, len(out)) :]
        elif not after.strip():
            out = out[: line_start + len(before.rstrip())] + out[line_end:]
        else:
            pad = "" if (before.endswith((" ", "\t")) or after.startswith((" ", "\t"))) else " "
            out = out[:start] + pad + out[end:]
    return out, len(spans)


def _t1_3(code: str, params: dict[str, Any], rng: random.Random) -> tuple[str, str, dict[str, Any]]:
    """Applies T1.3, removal of the comments.

    See ``remove_comments``; a code that parsed and no longer parses is a ``TOOL_ERROR``.

    Args:
        code: Python source code.
        params: Parameters of the attack, defaults included.
        rng: Random generator seeded with the seed of the attack.

    Returns:
        The status, the attacked code (the original one with ``TOOL_ERROR`` and
        ``NOT_APPLICABLE``) and the details.
    """
    try:
        new, n = remove_comments(code)
    except (tokenize.TokenError, SyntaxError) as exc:
        return _tool_error(code, f"tokenize: {exc}", {"n_removed": 0})
    detail = {"n_removed": n}
    if parses(code) and not parses(new):
        return _tool_error(code, "the attacked code no longer parses", detail)
    return _outcome(code, new, detail)


@dataclass
class Candidate:
    """Renamable name and its spans, in characters (``Candidate`` of ``t1/rename.py``).

    Attributes:
        name: The name.
        function: Index of its function scope, from 1; 0 for the module.
        spans: Spans of its occurrences.
    """

    name: str
    function: int
    spans: list[tuple[int, int]] = field(default_factory=list)

    @property
    def first(self) -> int:
        """Offset of the first occurrence."""
        return min(s for s, _ in self.spans)


_PY_DYNAMIC_CALL = re.compile(r"\b(?:locals|vars|eval|exec)\s*\(")
_PY_DYNAMIC_MODULE = re.compile(r"\b(?:globals|locals|vars|eval|exec)\s*\(")


def _cst_spans(
    assignments: list[Any], span: Callable[[Any], tuple[int, int]]
) -> Optional[list[tuple[int, int]]]:
    """Collects the spans of a group of assignments and their uses.

    Copy of ``_python_spans`` of ``t1/rename.py``.

    Args:
        assignments: Assignments of ``libcst`` with the same name.
        span: Function that gives the span of a ``libcst`` node.

    Returns:
        The sorted spans; ``None`` if the group contains anything other than names and
        parameters.
    """
    import libcst as cst

    spans: list[tuple[int, int]] = []
    for assignment in assignments:
        node = getattr(assignment, "node", None)
        if isinstance(node, cst.Param):
            spans.append(span(node.name))
        elif isinstance(node, cst.Name):
            spans.append(span(node))
        else:
            return None
        for access in assignment.references:
            if not isinstance(access.node, cst.Name):
                return None
            spans.append(span(access.node))
    return sorted(set(spans))


def _cst_context(code: str) -> tuple[Any, Any, Callable[[Any], tuple[int, int]]]:
    """Parses a code with ``libcst`` and resolves scopes and positions.

    Args:
        code: Python source code.

    Returns:
        The metadata wrapper, the scopes, and a function that gives the span of a node.
    """
    import libcst as cst
    from libcst.metadata import MetadataWrapper, PositionProvider, ScopeProvider

    wrapper = MetadataWrapper(cst.parse_module(code))
    scopes = wrapper.resolve(ScopeProvider)
    positions = wrapper.resolve(PositionProvider)
    line_starts = [0]
    for line in code.splitlines(keepends=True):
        line_starts.append(line_starts[-1] + len(line))

    def span(node: Any) -> tuple[int, int]:
        """Returns the span of a ``libcst`` node, in characters.

        Args:
            node: The node.

        Returns:
            The two offsets.
        """
        rng = positions[node]
        return (
            line_starts[rng.start.line - 1] + rng.start.column,
            line_starts[rng.end.line - 1] + rng.end.column,
        )

    return wrapper, scopes, span


def _declared_outer(tree: ast.AST) -> set[str]:
    """Collects the names declared ``global`` or ``nonlocal``.

    Args:
        tree: The tree.

    Returns:
        The names.
    """
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Global, ast.Nonlocal)):
            out.update(node.names)
    return out


def python_candidates(code: str, entry_point: Optional[str] = None) -> list[Candidate]:
    """Collects the renamable groups of the function scopes.

    Copy of ``python_candidates`` of ``t1/rename.py`` (``libcst`` with ``ScopeProvider``).
    Excluded: ``self``, ``cls``, dunders, names in ``global``/``nonlocal``, names used as keyword
    arguments, functions with ``locals``, ``vars``, ``eval``, ``exec``. No difference (in the
    demonstrator ``entry_point`` is ``None``: the problem does not arise).

    Args:
        code: Python source code.
        entry_point: Name never renamed, or ``None``.

    Returns:
        The candidates, by first occurrence and name.
    """
    from libcst.metadata import FunctionScope

    tree = ast.parse(code)
    keyword_args = {kw.arg for kw in ast.walk(tree) if isinstance(kw, ast.keyword) and kw.arg}
    declared_outer = _declared_outer(tree)
    wrapper, scopes, span = _cst_context(code)
    seen: set[int] = set()
    out: list[Candidate] = []
    function_index = 0
    for scope in scopes.values():
        if not isinstance(scope, FunctionScope) or id(scope) in seen:
            continue
        seen.add(id(scope))
        function_index += 1
        if _PY_DYNAMIC_CALL.search(wrapper.module.code_for_node(scope.node)):
            continue
        groups: dict[str, list[Any]] = defaultdict(list)
        for assignment in scope.assignments:
            groups[assignment.name].append(assignment)
        for name, assignments in sorted(groups.items()):
            if (
                name in ("self", "cls")
                or name == entry_point
                or name in declared_outer
                or name in keyword_args
                or (name.startswith("__") and name.endswith("__"))
            ):
                continue
            spans = _cst_spans(assignments, span)
            if spans:
                out.append(Candidate(name, function_index, spans))
    return sorted(out, key=lambda c: (c.first, c.name))


def _rename_rewrite(code: str, renames: list[tuple[Candidate, str]]) -> str:
    """Applies the renamings from the end to the start (``rewrite`` of ``t1/rename.py``).

    Args:
        code: Python source code.
        renames: Candidates with their new names.

    Returns:
        The new code.
    """
    edits = [(s, e, new) for cand, new in renames for s, e in cand.spans]
    out = code
    for start, end, text in sorted(edits, reverse=True):
        out = out[:start] + text + out[end:]
    return out


def _t1_4(code: str, params: dict[str, Any], rng: random.Random) -> tuple[str, str, dict[str, Any]]:
    """Applies T1.4, renaming (``RenameAttack.apply`` of ``t1/rename.py``).

    Only ``name_kind=random``, Python only: ``max(1, round(ratio × candidates))`` candidates
    chosen with the seed are renamed.

    Args:
        code: Python source code.
        params: Parameters of the attack, defaults included.
        rng: Random generator seeded with the seed of the attack.

    Returns:
        The status, the attacked code (the original one with ``TOOL_ERROR`` and
        ``NOT_APPLICABLE``) and the details.
    """
    try:
        candidates = python_candidates(code)
    except SyntaxError as exc:
        return _tool_error(code, f"SyntaxError: {exc}", {"n_candidates": 0})
    n = len(candidates)
    k = max(1, round(float(params["ratio"]) * n)) if n else 0
    chosen = sorted(rng.sample(range(n), k))
    names = NameFactory(rng, identifiers_in(code))
    renames = [(candidates[i], names.random()) for i in chosen]
    new = _rename_rewrite(code, renames)
    detail = {
        "n_candidates": n,
        "n_renamed": k,
        "n_occurrences": sum(len(c.spans) for c, _ in renames),
    }
    try:
        ast.parse(new)
    except SyntaxError as exc:
        return _tool_error(code, f"renamed code does not parse: {exc}", detail)
    return _outcome(code, new, detail)


_SEGMENT = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z0-9]+|[A-Z]+[0-9]*|[0-9]+")
_CORE = re.compile(r"^(_*)(.*?)(_*)$", re.DOTALL)
_ASCII_CORE = re.compile(r"[A-Za-z0-9_]+")


def norm(name: str) -> str:
    """Normalizes a name into snake_case segments (``norm`` of ``t1/snake_case.py``).

    The normalization is that of §3.6.2 of ``PIPELINE_metodo.md`` (the specification of the
    method).

    Args:
        name: The name.

    Returns:
        The lowercase segments joined with ``_``.
    """
    out: list[str] = []
    for part in name.split("_"):
        out.extend(_SEGMENT.findall(part))
    return "_".join(s.lower() for s in out)


def snake_name(name: str) -> str:
    """Writes the core of a name in snake_case, keeping the ``_`` at the edges.

    Copy of ``snake_name`` of ``t1/snake_case.py``.

    Args:
        name: The name.

    Returns:
        The new name; the same name if its core is empty or not ASCII.
    """
    match = _CORE.match(name)
    assert match is not None
    lead, core, trail = match.groups()
    if not core or not _ASCII_CORE.fullmatch(core):
        return name
    new = norm(core)
    return f"{lead}{new}{trail}" if new else name


def is_all_caps(name: str) -> bool:
    """Checks whether a name is in ``ALL_CAPS``.

    Args:
        name: The name.

    Returns:
        ``True`` if its core has letters and no lowercase letter.
    """
    core = name.strip("_")
    return any(c.isalpha() for c in core) and not any(c.islower() for c in core)


def _all_names(tree: ast.Module) -> set[str]:
    """Collects the strings assigned to ``__all__``.

    Args:
        tree: The module.

    Returns:
        The exported names.
    """
    out: set[str] = set()
    for node in ast.walk(tree):
        targets: list[ast.expr] = []
        if isinstance(node, ast.Assign):
            targets = list(node.targets)
        elif isinstance(node, (ast.AugAssign, ast.AnnAssign)):
            targets = [node.target]
        if any(isinstance(t, ast.Name) and t.id == "__all__" for t in targets):
            value = getattr(node, "value", None)
            if value is not None:
                for sub in ast.walk(value):
                    if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                        out.add(sub.value)
    return out


def module_candidates(code: str, entry_point: Optional[str] = None) -> list[Candidate]:
    """Collects the renamable module names (``module_candidates`` of ``t1/snake_case.py``).

    Args:
        code: Python source code.
        entry_point: Name never renamed, or ``None``.

    Returns:
        The candidates; none if the module calls ``globals``, ``locals``, ``vars``, ``eval`` or
        ``exec``.
    """
    from libcst.metadata import GlobalScope

    if _PY_DYNAMIC_MODULE.search(code):
        return []
    tree = ast.parse(code)
    keyword_args = {kw.arg for kw in ast.walk(tree) if isinstance(kw, ast.keyword) and kw.arg}
    declared = _declared_outer(tree)
    exported = _all_names(tree)
    _wrapper, scopes, span = _cst_context(code)
    scope = next((s for s in scopes.values() if isinstance(s, GlobalScope)), None)
    if scope is None:
        return []
    groups: dict[str, list[Any]] = defaultdict(list)
    for assignment in scope.assignments:
        groups[assignment.name].append(assignment)
    out: list[Candidate] = []
    for name, assignments in sorted(groups.items()):
        if (
            name in ("self", "cls")
            or name == entry_point
            or name in declared
            or name in keyword_args
            or name in exported
            or (name.startswith("__") and name.endswith("__"))
        ):
            continue
        spans = _cst_spans(assignments, span)
        if spans:
            out.append(Candidate(name, 0, spans))
    return out


def _snake_rewrite(code: str, renames: list[tuple[Candidate, str]]) -> str:
    """Applies the renamings of T1.6.

    Args:
        code: Python source code.
        renames: Candidates with their new names.

    Returns:
        The new code.

    Raises:
        ValueError: If a span gets two names or two spans overlap.
    """
    edits: dict[tuple[int, int], str] = {}
    for cand, new in renames:
        for s in cand.spans:
            if edits.setdefault(s, new) != new:
                raise ValueError(f"span {s} renamed twice ({edits[s]}, {new})")
    ordered = sorted(edits.items(), reverse=True)
    for ((start, end), _), ((after, _end), _t) in zip(ordered[1:], ordered):
        if end > after:
            raise ValueError(f"overlapping spans at {start}")
    out = code
    for (start, end), text in ordered:
        out = out[:start] + text + out[end:]
    return out


def _t1_6(code: str, params: dict[str, Any], rng: random.Random) -> tuple[str, str, dict[str, Any]]:
    """Applies T1.6, names in snake_case (``SnakeCaseAttack.apply`` of ``t1/snake_case.py``).

    No difference (deterministic, without a language model). ``caps=keep`` leaves the module
    names in ``ALL_CAPS``.

    Args:
        code: Python source code.
        params: Parameters of the attack, defaults included.
        rng: Random generator seeded with the seed of the attack.

    Returns:
        The status, the attacked code (the original one with ``TOOL_ERROR`` and
        ``NOT_APPLICABLE``) and the details.
    """
    try:
        local = python_candidates(code)
        module = module_candidates(code)
    except SyntaxError as exc:
        return _tool_error(code, f"SyntaxError: {exc}", {"n_candidates": 0})
    candidates = sorted([*local, *module], key=lambda c: (c.first, c.function, c.name))
    blocked = identifiers_in(code) | RESERVED
    given: dict[str, str] = {}
    renames: list[tuple[Candidate, str]] = []
    collisions = caps_kept = 0
    for cand in candidates:
        target = snake_name(cand.name)
        if target == cand.name:
            continue
        if cand.function == 0 and params["caps"] == "keep" and is_all_caps(cand.name):
            caps_kept += 1
            continue
        if cand.name not in given:
            new, i = target, 0
            while new in blocked or (new.startswith("__") and new.endswith("__")):
                i += 1
                new = f"{target}_{i}"
            collisions += i > 0
            blocked.add(new)
            given[cand.name] = new
        renames.append((cand, given[cand.name]))
    detail = {"n_candidates": len(candidates), "n_renamed": len(renames),
              "n_collisions": collisions, "n_caps_kept": caps_kept}  # fmt: skip
    try:
        new_code = _snake_rewrite(code, renames)
    except ValueError as exc:
        return _tool_error(code, str(exc), detail)
    try:
        ast.parse(new_code)
    except SyntaxError as exc:
        return _tool_error(code, f"renamed code does not parse: {exc}", detail)
    return _outcome(code, new_code, detail)


@dataclass(frozen=True)
class _Site:
    """Point before a statement (``Site`` of ``t1/common.py``).

    Attributes:
        line_start: Offset of the start of the line.
        indent: Indentation of the statement.
        statement: The statement.
        function: The function that contains the block.
        function_body: Whether the block is the direct body of the function.
        first: Whether the statement is the first of its block.
    """

    line_start: int
    indent: str
    statement: ast.stmt
    function: ast.AST
    function_body: bool
    first: bool


_BLOCK_FIELDS = ("body", "orelse", "finalbody")


def _blocks(node: ast.AST) -> list[list[ast.stmt]]:
    """Lists the statement blocks of a node.

    Bodies, ``else``, ``finally``, ``except`` handlers and the ``case`` blocks of ``match``
    (Python 3.10 and later).

    Args:
        node: The node.

    Returns:
        The non-empty blocks.
    """
    out = [getattr(node, f) for f in _BLOCK_FIELDS if isinstance(getattr(node, f, None), list)]
    out = [b for b in out if b and isinstance(b[0], ast.stmt)]
    if isinstance(node, ast.Try):
        out += [h.body for h in node.handlers]
    match_cases = getattr(node, "cases", None)
    if match_cases:
        out += [c.body for c in match_cases]
    return out


def statement_sites(code: str, tree: ast.Module) -> list[_Site]:
    """Lists the points before the statements of the blocks inside functions.

    Copy of ``statement_sites`` of ``t1/common.py``: only statements that open their line.
    Difference: the blocks are the statement lists of ``ast`` (bodies, ``else``, ``finally``,
    ``except``, ``case``).

    Args:
        code: Python source code.
        tree: Its tree.

    Returns:
        The points, by position.
    """
    src = _Source(code)
    sites: list[_Site] = []

    def visit(node: ast.AST, function: Optional[ast.AST]) -> None:
        """Collects the points of a node and its descendants.

        Args:
            node: The node.
            function: The innermost enclosing function, or ``None``.
        """
        inner = node if isinstance(node, FUNCTIONS) else function
        if inner is not None:
            for block in _blocks(node):
                is_body = isinstance(node, FUNCTIONS) and block is getattr(node, "body", None)
                for i, stmt in enumerate(block):
                    start = src.start(stmt)
                    line_start = code.rfind("\n", 0, start) + 1
                    prefix = code[line_start:start]
                    if prefix.strip():
                        continue
                    sites.append(_Site(line_start, prefix, stmt, inner, is_body, i == 0))
        for child in ast.iter_child_nodes(node):
            visit(child, inner)

    visit(tree, None)
    return sorted(sites, key=lambda s: s.line_start)


def _insert_line(code: str, site: _Site, text: str) -> str:
    """Inserts a line before the statement of a point.

    Args:
        code: Python source code.
        site: The point.
        text: The line, without indentation.

    Returns:
        The new code.
    """
    return code[: site.line_start] + site.indent + text + "\n" + code[site.line_start :]


_FORBIDDEN_T15 = (ast.Call, ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp,
                  ast.NamedExpr, ast.Await, ast.Yield, ast.YieldFrom, ast.AugAssign)  # fmt: skip
_BINARY_T15 = (ast.BinOp, ast.Compare, ast.BoolOp)


def _callee(node: ast.AST) -> Optional[str]:
    """Returns the name of the called function or method.

    Args:
        node: The node.

    Returns:
        The name; ``None`` if the node is not a call to a name or attribute.
    """
    if not isinstance(node, ast.Call):
        return None
    f = node.func
    if isinstance(f, ast.Name):
        return f.id
    if isinstance(f, ast.Attribute):
        return f.attr
    return None


def _recursive(fn: ast.AST) -> bool:
    """Checks whether a function calls itself by name.

    Args:
        fn: The function.

    Returns:
        ``True`` if so.
    """
    name = getattr(fn, "name", None)
    return name is not None and any(_callee(n) == name for n in ast.walk(fn))


def _statement_ok(stmt: ast.stmt) -> bool:
    """Checks whether a statement can host an extraction (``_statement_ok`` of T1.5).

    Allowed, in Python: an expression, an assignment with one target (``x = y = ...`` is a nested
    assignment) or a ``return``, without calls, lambdas, comprehensions, ``:=``, ``await``,
    ``yield``.

    Args:
        stmt: The statement.

    Returns:
        ``True`` if allowed.
    """
    if not isinstance(stmt, (ast.Expr, ast.Return, ast.Assign, ast.AnnAssign)):
        return False
    if isinstance(stmt, ast.Assign) and len(stmt.targets) != 1:
        return False
    return not any(isinstance(n, _FORBIDDEN_T15) for n in ast.walk(stmt))


def _excluded_expr(path: list[ast.AST]) -> bool:
    """Checks whether an expression is excluded from extraction (``_excluded_expr`` of T1.5).

    Excluded: the right side of ``and``/``or``, the branches of a conditional expression and the
    left side of an assignment.

    Args:
        path: Nodes from the statement to the expression.

    Returns:
        ``True`` if excluded.
    """
    for parent, child in zip(path, path[1:]):
        if isinstance(parent, ast.BoolOp) and child is not parent.values[0]:
            return True
        if isinstance(parent, ast.IfExp) and child is not parent.test:
            return True
        if isinstance(parent, ast.Assign) and child in parent.targets:
            return True
        if isinstance(parent, ast.AnnAssign) and child is parent.target:
            return True
    return False


def _extract_candidates(site: _Site) -> list[ast.AST]:
    """Lists the binary expressions of a point that can be moved into a temporary.

    Args:
        site: The point.

    Returns:
        The expressions, with at least one name or attribute.
    """
    stmt = site.statement
    if not _statement_ok(stmt):
        return []
    out: list[ast.AST] = []

    def visit(node: ast.AST, path: list[ast.AST]) -> None:
        """Collects the candidates of a node and its descendants.

        Args:
            node: The node.
            path: Nodes from the statement to the parent of ``node``.
        """
        here = [*path, node]
        if (
            isinstance(node, _BINARY_T15)
            and any(isinstance(n, (ast.Name, ast.Attribute)) for n in ast.walk(node))
            and not _excluded_expr(here)
        ):
            out.append(node)
        for child in ast.iter_child_nodes(node):
            visit(child, here)

    visit(stmt, [])
    return out


def _t1_5(code: str, params: dict[str, Any], rng: random.Random) -> tuple[str, str, dict[str, Any]]:
    """Applies T1.5, localized edits (``LocalEditsAttack.apply`` of ``t1/local_edits.py``).

    ``k`` edits, each of a kind chosen with the seed among ``unused_var`` (``x = 0``),
    ``stderr_log`` (``print(..., file=__import__("sys").stderr)`` in the direct body of a
    non-recursive function) and ``extract`` (a binary expression without side effects moved into a
    temporary). Differences: the analysis uses ``ast``; a chain ``a and b and c`` is one node (in
    tree-sitter ``a and b`` is a candidate too).

    Args:
        code: Python source code.
        params: Parameters of the attack, defaults included.
        rng: Random generator seeded with the seed of the attack.

    Returns:
        The status, the attacked code (the original one with ``TOOL_ERROR`` and
        ``NOT_APPLICABLE``) and the details.
    """
    if not parses(code):
        return _tool_error(code, "the code does not parse", {})
    names = NameFactory(rng, identifiers_in(code))
    new = code
    edits: list[str] = []
    for _ in range(int(params["k"])):
        tree = ast.parse(new)
        sites = [
            s
            for s in statement_sites(new, tree)
            if not (s.first and s.function_body and _is_docstring(s.statement))
        ]
        top = [s for s in sites if s.function_body and not _recursive(s.function)]
        extract = [(s, e) for s in sites for e in _extract_candidates(s)]
        options: dict[str, Callable[[str], str]] = {}
        if sites:
            options["unused_var"] = lambda c, s=sites: _insert_line(  # type: ignore[misc]
                c, rng.choice(s), f"{names.random()} = 0"
            )
        if top:
            options["stderr_log"] = lambda c, s=top: _add_log(c, rng, s)  # type: ignore[misc]
        if extract:
            options["extract"] = lambda c, e=extract: _add_extract(c, rng, e, names)  # type: ignore[misc]
        if not options:
            break
        kind = rng.choice(sorted(options))
        new = options[kind](new)
        edits.append(kind)
    detail = {"k": int(params["k"]), "n_edits": len(edits), "edits": edits}
    if not parses(new):
        return _tool_error(code, "the edited code no longer parses", detail)
    return _outcome(code, new, detail)


def _add_log(code: str, rng: random.Random, sites: list[_Site]) -> str:
    """Inserts a print to stderr with a random message at a random point.

    Args:
        code: Python source code.
        rng: Random generator.
        sites: Points in the direct body of non-recursive functions.

    Returns:
        The new code.
    """
    site = rng.choice(sites)
    message = f"trace {rng.randrange(16**6):06x}"
    return _insert_line(code, site, f'print("{message}", file=__import__("sys").stderr)')


def _add_extract(
    code: str, rng: random.Random, candidates: list[tuple[_Site, ast.AST]], names: NameFactory
) -> str:
    """Moves a random expression into a new temporary variable.

    Args:
        code: Python source code.
        rng: Random generator.
        candidates: Points with their expressions.
        names: Generator of the name of the temporary.

    Returns:
        The new code.
    """
    site, expr = rng.choice(candidates)
    start, end = _Source(code).span(expr)
    name = names.random()
    replaced = code[:start] + name + code[end:]
    return _insert_line(replaced, site, f"{name} = ({code[start:end]})")


_SKIP = (ast.expr_context, ast.boolop, ast.operator, ast.unaryop, ast.cmpop)


def _positioned(node: ast.AST) -> bool:
    """Checks whether a node has a position.

    Args:
        node: The node.

    Returns:
        ``True`` if it has a start and an end.
    """
    return getattr(node, "end_lineno", None) is not None and hasattr(node, "col_offset")


def _children(node: ast.AST, src: _Source) -> list[ast.AST]:
    """Lists the children with a position, in source order.

    Children without a position, such as ``arguments``, are crossed; f-strings are leaves
    (their inner positions are unreliable before Python 3.12).

    Args:
        node: The node.
        src: The code.

    Returns:
        The children.
    """
    if isinstance(node, ast.JoinedStr):
        return []
    out: list[ast.AST] = []
    for child in ast.iter_child_nodes(node):
        if isinstance(child, _SKIP):
            continue
        if _positioned(child):
            out.append(child)
        else:
            out.extend(_children(child, src))
    return sorted(out, key=src.start)


class _Rule:
    """Rule of the AST catalog of T2.1 (``Rule`` of ``t2/refactor.py``).

    ``match`` chooses the nodes, ``build`` writes the new text.

    Attributes:
        name: Name of the rule in the catalog.
        src: The code.
        tree: Its tree.
        names: Generator of new names, or ``None``.
        parents: Parent of each node, by ``id``.
    """

    name = ""

    def __init__(self, src: _Source, tree: ast.Module, names: Optional[NameFactory]) -> None:
        """Prepares the rule for a code.

        Args:
            src: The code.
            tree: Its tree.
            names: Generator of new names, or ``None``.
        """
        self.src = src
        self.tree = tree
        self.names = names
        self.parents = _parents(tree)

    def match(self, node: ast.AST) -> bool:
        """Checks whether the rule applies to a node.

        Args:
            node: The node.

        Raises:
            NotImplementedError: Always; subclasses implement it.
        """
        raise NotImplementedError

    def build(self, node: ast.AST, r: _Renderer) -> str:
        """Writes the new text of a node.

        Args:
            node: The node.
            r: Renderer, used for the text of the children.

        Raises:
            NotImplementedError: Always; subclasses implement it.
        """
        raise NotImplementedError


class _Renderer:
    """Text of a node with a rule applied to every node that satisfies it, also nested.

    Copy of ``rewrite`` of ``t2/refactor.py``: the text of a transformed node uses the already
    transformed text of its children.

    Attributes:
        src: The code.
        rule: The rule.
        count: Number of nodes transformed so far.
    """

    def __init__(self, src: _Source, rule: _Rule) -> None:
        """Prepares the rendering of a code with a rule.

        Args:
            src: The code.
            rule: The rule.
        """
        self.src = src
        self.rule = rule
        self.count = 0

    def node(self, node: ast.AST) -> str:
        """Writes the text of a node.

        Args:
            node: The node.

        Returns:
            The text, transformed where the rule applies.
        """
        if self.rule.match(node):
            self.count += 1
            return self.rule.build(node, self)
        start, end = self.src.span(node)
        return self.span(start, end, _children(node, self.src))

    def block(self, stmts: Sequence[ast.stmt]) -> str:
        """Writes the text of a block of statements.

        Args:
            stmts: The statements.

        Returns:
            The text, from the start of the first to the end of the last.
        """
        return self.span(self.src.start(stmts[0]), self.src.end(stmts[-1]), list(stmts))

    def span(self, start: int, end: int, children: Sequence[ast.AST]) -> str:
        """Writes the text of a span, replacing the children with their rendered text.

        Children outside the span are skipped (for example the decorators, which in ``ast``
        come before the start of the node).

        Args:
            start: Start offset.
            end: End offset.
            children: Children inside the span, in source order.

        Returns:
            The text.
        """
        code = self.src.code
        out: list[str] = []
        pos = start
        for child in children:
            cs, ce = self.src.span(child)
            if cs < pos or ce > end:
                continue
            out.append(code[pos:cs])
            out.append(self.node(child))
            pos = ce
        out.append(code[pos:end])
        return "".join(out)


def _numeric(node: Optional[ast.AST]) -> bool:
    """Checks whether a node is a numeric literal, not a boolean (``NUMBERS`` of tree-sitter).

    Args:
        node: The node, or ``None``.

    Returns:
        ``True`` if so.
    """
    return (
        isinstance(node, ast.Constant)
        and isinstance(node.value, (int, float, complex))
        and not isinstance(node.value, bool)
    )


def _numeric_literal(node: Optional[ast.AST]) -> bool:
    """Checks whether a node is a numeric literal, possibly negated.

    Args:
        node: The node, or ``None``.

    Returns:
        ``True`` if so.
    """
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return _numeric_literal(node.operand)
    return _numeric(node)


def _bound_names(stmts: Sequence[ast.stmt]) -> set[str]:
    """Collects the identifiers bound in some statements.

    Copy of ``_bound_names`` of ``t2/refactor.py``: targets of assignments, ``for``,
    comprehensions, ``:=``, ``with ... as``, ``except ... as``, ``del``, ``global``, ``nonlocal``
    (all the identifiers of the target, also ``i`` in ``a[i] = ...``).

    Args:
        stmts: The statements.

    Returns:
        The identifiers.
    """

    def idents(node: Optional[ast.AST]) -> set[str]:
        """Collects the names and attribute names under a node.

        Args:
            node: The node, or ``None``.

        Returns:
            The identifiers.
        """
        out: set[str] = set()
        for n in ast.walk(node) if node is not None else []:
            if isinstance(n, ast.Name):
                out.add(n.id)
            elif isinstance(n, ast.Attribute):
                out.add(n.attr)
        return out

    out: set[str] = set()
    for stmt in stmts:
        for n in ast.walk(stmt):
            if isinstance(n, ast.Assign):
                for t in n.targets:
                    out |= idents(t)
            elif isinstance(n, (ast.AugAssign, ast.AnnAssign, ast.For, ast.AsyncFor, ast.NamedExpr,
                                ast.comprehension)):  # fmt: skip
                out |= idents(n.target)
            elif isinstance(n, ast.withitem):
                out |= idents(n.optional_vars)
            elif isinstance(n, ast.ExceptHandler) and n.name:
                out.add(n.name)
            elif isinstance(n, ast.Delete):
                for t in n.targets:
                    out |= idents(t)
            elif isinstance(n, (ast.Global, ast.Nonlocal)):
                out.update(n.names)
    return out


def _has_own_continue(stmts: Sequence[ast.stmt]) -> bool:
    """Checks whether a loop body has a ``continue`` that belongs to the loop.

    No loop, function or class may lie in between.

    Args:
        stmts: Body of the loop.

    Returns:
        ``True`` if so.
    """
    stack: list[ast.AST] = list(stmts)
    while stack:
        n = stack.pop()
        if isinstance(n, ast.Continue):
            return True
        if isinstance(n, (ast.For, ast.AsyncFor, ast.While, *FUNCTIONS, ast.Lambda, ast.ClassDef)):
            continue
        stack.extend(ast.iter_child_nodes(n))
    return False


def _identifier_positions(scope: ast.AST, src: _Source) -> list[tuple[str, int]]:
    """Lists the identifiers of a scope with their positions.

    They are the ``identifier`` nodes of tree-sitter: names, attributes, parameters, keyword
    arguments, names of ``def``/``class``, ``import``, ``global``.

    Args:
        scope: The scope.
        src: The code.

    Returns:
        ``(identifier, offset)`` pairs.
    """
    out: list[tuple[str, int]] = []
    for n in ast.walk(scope):
        pos = src.start(n) if _positioned(n) else None
        if isinstance(n, ast.Name):
            out.append((n.id, src.start(n)))
        elif isinstance(n, ast.Attribute):
            out.append((n.attr, src.end(n) - len(n.attr)))
        elif isinstance(n, ast.arg) and pos is not None:
            out.append((n.arg, pos))
        elif isinstance(n, ast.keyword) and n.arg and pos is not None:
            out.append((n.arg, pos))
        elif isinstance(n, (*FUNCTIONS, ast.ClassDef)):
            out.append((n.name, src.start(n)))
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            for a in n.names:
                for part in [*a.name.split("."), *([a.asname] if a.asname else [])]:
                    out.append((part, src.start(n)))
        elif isinstance(n, (ast.Global, ast.Nonlocal)):
            out.extend((name, src.start(n)) for name in n.names)
        elif isinstance(n, ast.ExceptHandler) and n.name:
            out.append((n.name, src.start(n)))
    return out


class _ForToWhile(_Rule):
    """Rule ``for_to_while`` (``ForToWhilePython`` of ``t2/refactor.py``).

    ``for v in range(...)`` with a non-zero literal step becomes ``v = start`` /
    ``while v < stop:`` / ``v += step``. Excluded: an ``else`` of the loop, a ``continue`` that
    belongs to it, ``v`` reassigned in the body or named elsewhere in the function, a body on the
    line of the ``for``. ``stop`` goes into a temporary unless it is a literal or a name never
    reassigned in the body.
    """

    name = "for_to_while"

    def _range_args(self, node: ast.For) -> Optional[list[ast.expr]]:
        """Returns the arguments of ``range`` of a loop.

        Args:
            node: The loop.

        Returns:
            The 1 to 3 positional arguments; ``None`` if the loop is not over a plain ``range``.
        """
        call = node.iter
        if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name):
            return None
        if call.func.id != "range" or call.keywords or not 1 <= len(call.args) <= 3:
            return None
        if any(isinstance(a, ast.Starred) for a in call.args):
            return None
        return list(call.args)

    def _step(self, values: list[ast.expr]) -> Optional[int]:
        """Returns the step of the ``range``.

        Args:
            values: Arguments of ``range``.

        Returns:
            The step (1 by default); ``None`` if it is not a non-zero integer literal.
        """
        if len(values) < 3:
            return 1
        text = self.src.text(values[2]).replace(" ", "")
        if not re.fullmatch(r"-?\d+", text):
            return None
        return int(text) or None

    def _scope(self, node: ast.AST) -> ast.AST:
        """Returns the innermost function or lambda that contains a node.

        Args:
            node: The node.

        Returns:
            The scope; the module if there is none.
        """
        cur = self.parents.get(id(node))
        while cur is not None:
            if isinstance(cur, (*FUNCTIONS, ast.Lambda)):
                return cur
            cur = self.parents.get(id(cur))
        return self.tree

    def match(self, node: ast.AST) -> bool:
        """Checks whether the rule ``for_to_while`` applies to a node.

        Args:
            node: The node.

        Returns:
            ``True`` if it applies.
        """
        if type(node) is not ast.For or node.orelse or not isinstance(node.target, ast.Name):
            return False
        values = self._range_args(node)
        if values is None or self._step(values) is None:
            return False
        name = node.target.id
        if (
            self.src.row(self.src.start(node.body[0])) == self.src.row(self.src.start(node))
            or _has_own_continue(node.body)
            or name in _bound_names(node.body)
            or any(isinstance(n, ast.Name) and n.id == name for v in values for n in ast.walk(v))
        ):
            return False
        start, end = self.src.span(node)
        return not any(
            ident == name and not start <= pos < end
            for ident, pos in _identifier_positions(self._scope(node), self.src)
        )

    def build(self, node: ast.AST, r: _Renderer) -> str:
        """Writes the new text of a node: the ``while`` loop.

        Args:
            node: A node accepted by ``match``.
            r: Renderer, used for the text of the children.

        Returns:
            The new text.
        """
        assert isinstance(node, ast.For) and isinstance(node.target, ast.Name)
        values = self._range_args(node)
        assert values is not None
        name = node.target.id
        step = self._step(values) or 1
        texts = [r.node(v) for v in values]
        start, stop = ("0", texts[0]) if len(texts) == 1 else (texts[0], texts[1])
        stop_node = values[0] if len(values) == 1 else values[1]
        ind = self.src.indent(self.src.start(node))
        prefix = f"{name} = {start}\n{ind}"
        if not (
            _numeric(stop_node)
            or (isinstance(stop_node, ast.Name) and stop_node.id not in _bound_names(node.body))
        ):
            temp = self.names.random() if self.names else "_stop"
            prefix += f"{temp} = {stop}\n{ind}"
            stop = temp
        code = self.src.code
        colon = code.index(":", self.src.end(node.iter)) + 1
        body_start = self.src.start(node.body[0])
        cmp = " < " if step > 0 else " > "
        body_ind = self.src.indent(body_start)
        return (
            f"{prefix}while {name}{cmp}{stop}:{code[colon:body_start]}{r.block(node.body)}\n"
            f"{body_ind}{name} += {step}"
        )


class _IfElseInversion(_Rule):
    """Rule ``if_else_inversion`` (``IfElseInversion`` of ``t2/refactor.py``, Python).

    ``if c: A else: B`` becomes ``if not (c): B else: A``. Excluded: ``elif`` chains, branches on
    the line of ``if``/``else`` and two blocks with different indentation.
    """

    name = "if_else_inversion"
    _ELSE = re.compile(r"\belse\s*:")

    def _parts(self, node: ast.AST) -> Optional[tuple[int, int]]:
        """Finds the ``else`` of an ``if``.

        Args:
            node: The node.

        Returns:
            The offset of the word ``else`` and the start of the alternative block; ``None`` if the
            rule does not apply.
        """
        if not isinstance(node, ast.If) or not node.orelse:
            return None
        first_alt = node.orelse[0]
        if isinstance(first_alt, ast.If) and self.src.code.startswith(
            "elif", self.src.start(first_alt)
        ):
            return None
        gap_start, gap_end = self.src.end(node.body[-1]), self.src.start(first_alt)
        found = list(self._ELSE.finditer(self.src.code, gap_start, gap_end))
        if not found:
            return None
        else_at = found[-1].start()
        cons, body = self.src.start(node.body[0]), self.src.start(first_alt)
        if self.src.row(cons) == self.src.row(self.src.start(node)) or self.src.row(
            body
        ) == self.src.row(else_at):
            return None
        if self.src.column(cons) != self.src.column(body):
            return None
        return else_at, body

    def match(self, node: ast.AST) -> bool:
        """Checks whether the rule ``if_else_inversion`` applies to a node.

        Args:
            node: The node.

        Returns:
            ``True`` if it applies.
        """
        return self._parts(node) is not None

    def build(self, node: ast.AST, r: _Renderer) -> str:
        """Writes the new text of a node: the inverted ``if``.

        Args:
            node: A node accepted by ``match``.
            r: Renderer, used for the text of the children.

        Returns:
            The new text.
        """
        assert isinstance(node, ast.If)
        code = self.src.code
        start = self.src.start(node)
        cs, ce = self.src.span(node.test)
        body_s, body_e = self.src.start(node.body[0]), self.src.end(node.body[-1])
        alt_s = self.src.start(node.orelse[0])
        return (
            code[start:cs] + "not (" + r.node(node.test) + ")" + code[ce:body_s]
            + r.block(node.orelse) + code[body_e:alt_s] + r.block(node.body)
        )  # fmt: skip


_PY_ALWAYS = frozenset({"/=", "//=", "%=", "**=", "<<=", ">>="})
_PY_LITERAL_ONLY = frozenset({"+=", "-="})


class _CompoundAssignment(_Rule):
    """Rule ``compound_assignment`` (``CompoundAssignment`` of ``t2/refactor.py``).

    In Python, ``x op= e`` becomes ``x = x op (e)`` with ``x`` a plain name: ``/=``, ``//=``,
    ``%=``, ``**=``, ``<<=``, ``>>=`` always, ``+=`` and ``-=`` only with ``e`` a numeric literal.
    """

    name = "compound_assignment"

    def _op(self, node: ast.AugAssign) -> str:
        """Returns the operator of an augmented assignment, as written.

        Args:
            node: The assignment.

        Returns:
            The operator, for example ``+=``.
        """
        return self.src.code[self.src.end(node.target) : self.src.start(node.value)].strip()

    def match(self, node: ast.AST) -> bool:
        """Checks whether the rule ``compound_assignment`` applies to a node.

        Args:
            node: The node.

        Returns:
            ``True`` if it applies.
        """
        if not isinstance(node, ast.AugAssign) or not isinstance(node.target, ast.Name):
            return False
        op = self._op(node)
        return op in _PY_ALWAYS or (op in _PY_LITERAL_ONLY and _numeric_literal(node.value))

    def build(self, node: ast.AST, r: _Renderer) -> str:
        """Writes the new text of a node: the plain assignment.

        Args:
            node: A node accepted by ``match``.
            r: Renderer, used for the text of the children.

        Returns:
            The new text.
        """
        assert isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name)
        name = node.target.id
        return f"{name} = {name} {self._op(node)[:-1]} ({r.node(node.value)})"


def _binary_parts(node: ast.AST, src: _Source) -> Optional[tuple[ast.expr, ast.AST, ast.expr]]:
    """Splits a binary operation or a single comparison into its parts.

    Operands in parentheses are refused: in tree-sitter they are ``parenthesized_expression``,
    not atoms.

    Args:
        node: The node.
        src: The code.

    Returns:
        The left operand, the operator and the right operand; ``None`` otherwise.
    """
    op: ast.AST
    if isinstance(node, ast.BinOp):
        left, op, right = node.left, node.op, node.right
    elif isinstance(node, ast.Compare) and len(node.ops) == 1:
        left, op, right = node.left, node.ops[0], node.comparators[0]
    else:
        return None
    if src.start(left) != src.start(node) or src.end(right) != src.end(node):
        return None
    return left, op, right


def _atoms_ok(left: ast.expr, right: ast.expr, src: _Source) -> bool:
    """Checks the operands of a swap: names or numbers, at least one name, different texts.

    Args:
        left: Left operand.
        right: Right operand.
        src: The code.

    Returns:
        ``True`` if they can be swapped.
    """
    def atom(n: ast.expr) -> bool:
        """Checks whether an operand is a name or a numeric literal.

        Args:
            n: The operand.

        Returns:
            ``True`` if so.
        """
        return isinstance(n, ast.Name) or _numeric(n)

    if not (atom(left) and atom(right)):
        return False
    if not (isinstance(left, ast.Name) or isinstance(right, ast.Name)):
        return False
    return src.text(left) != src.text(right)


class _CommutativeSwap(_Rule):
    """Rule ``commutative_swap`` (``CommutativeSwap`` of ``t2/refactor.py``).

    ``a * b``, ``a == b``, ``a != b`` with names or numbers as operands (at least one name):
    the operands are swapped.
    """

    name = "commutative_swap"

    def match(self, node: ast.AST) -> bool:
        """Checks whether the rule ``commutative_swap`` applies to a node.

        Args:
            node: The node.

        Returns:
            ``True`` if it applies.
        """
        parts = _binary_parts(node, self.src)
        return (
            parts is not None
            and isinstance(parts[1], (ast.Mult, ast.Eq, ast.NotEq))
            and _atoms_ok(parts[0], parts[2], self.src)
        )

    def build(self, node: ast.AST, r: _Renderer) -> str:
        """Writes the new text of a node: the swapped operands.

        Args:
            node: A node accepted by ``match``.
            r: Renderer, used for the text of the children.

        Returns:
            The new text.
        """
        parts = _binary_parts(node, self.src)
        assert parts is not None
        left, _op, right = parts
        middle = self.src.code[self.src.end(left) : self.src.start(right)]
        return r.node(right) + middle + r.node(left)


_FLIP = {"<": ">", ">": "<", "<=": ">=", ">=": "<="}
_FLIP_OPS = {ast.Lt: "<", ast.Gt: ">", ast.LtE: "<=", ast.GtE: ">="}


class _ComparisonFlip(_Rule):
    """Rule ``comparison_flip`` (``ComparisonFlip`` of ``t2/refactor.py``).

    ``a < b`` becomes ``b > a`` (and ``<=``/``>=``), with the same conditions on the operands.
    """

    name = "comparison_flip"

    def match(self, node: ast.AST) -> bool:
        """Checks whether the rule ``comparison_flip`` applies to a node.

        Args:
            node: The node.

        Returns:
            ``True`` if it applies.
        """
        parts = _binary_parts(node, self.src)
        return (
            parts is not None
            and type(parts[1]) in _FLIP_OPS
            and isinstance(node, ast.Compare)
            and _atoms_ok(parts[0], parts[2], self.src)
        )

    def build(self, node: ast.AST, r: _Renderer) -> str:
        """Writes the new text of a node: the flipped comparison.

        Args:
            node: A node accepted by ``match``.
            r: Renderer, used for the text of the children.

        Returns:
            The new text.
        """
        parts = _binary_parts(node, self.src)
        assert parts is not None
        left, op, right = parts
        text = _FLIP_OPS[type(op)]  # type: ignore[index]
        middle = self.src.code[self.src.end(left) : self.src.start(right)].replace(
            text, _FLIP[text], 1
        )
        return r.node(right) + middle + r.node(left)


CATALOG: dict[str, type[_Rule]] = {
    "for_to_while": _ForToWhile,
    "if_else_inversion": _IfElseInversion,
    "compound_assignment": _CompoundAssignment,
    "commutative_swap": _CommutativeSwap,
    "comparison_flip": _ComparisonFlip,
}


def _rule_for(code: str, type_name: str, names: Optional[NameFactory]) -> tuple[_Source, _Rule]:
    """Builds a rule of the catalog for a code.

    Args:
        code: Python source code.
        type_name: Name of the rule.
        names: Generator of new names, or ``None``.

    Returns:
        The code with its line table, and the rule.
    """
    src = _Source(code)
    tree = ast.parse(code)
    return src, CATALOG[type_name](src, tree, names)


def ast_applicable(code: str) -> dict[str, int]:
    """Counts the points of each type of the catalog (``ast_applicable`` of the benchmark).

    Args:
        code: Python source code.

    Returns:
        The number of points by type, only the types with at least one point.
    """
    out = {}
    for type_name in CATALOG:
        _src, rule = _rule_for(code, type_name, None)
        n = sum(1 for node in ast.walk(rule.tree) if rule.match(node))
        if n:
            out[type_name] = n
    return out


def apply_ast_type(
    code: str, type_name: str, names: Optional[NameFactory]
) -> Optional[tuple[str, int]]:
    """Applies one type of the catalog at all its points (``apply_ast_type``).

    Copy of ``apply_ast_type`` of the benchmark.

    Args:
        code: Python source code.
        type_name: Name of the rule.
        names: Generator of new names, or ``None``.

    Returns:
        The new code and the number of points; ``None`` if the result no longer parses.
    """
    src, rule = _rule_for(code, type_name, names)
    renderer = _Renderer(src, rule)
    new = renderer.span(0, len(code), _children(rule.tree, src))
    if not renderer.count:
        return code, 0
    if not parses(new):
        return None
    return new, renderer.count


def _t2_1(code: str, params: dict[str, Any], rng: random.Random) -> tuple[str, str, dict[str, Any]]:
    """Applies T2.1, rule-based refactoring, with the AST catalog only.

    Copy of ``RefactorAttack.apply_types`` and ``_finish`` of ``t2/refactor.py``, **only the AST
    catalog** for Python (``for_to_while``, ``if_else_inversion``, ``compound_assignment``,
    ``commutative_swap``, ``comparison_flip``). Difference: the Ruff rules of the benchmark
    (``ruff check --fix`` with 15 rule types equivalent to ACW) are missing, so the ``b`` types
    are drawn among the applicable AST types only.

    Args:
        code: Python source code.
        params: Parameters of the attack, defaults included.
        rng: Random generator seeded with the seed of the attack.

    Returns:
        The status, the attacked code (the original one with ``TOOL_ERROR`` and
        ``NOT_APPLICABLE``) and the details.
    """
    if not code.strip():
        return UNCHANGED, code, {"empty": True}
    if not parses(code):
        return _tool_error(code, "the code does not parse", {})
    applicable = ast_applicable(code)
    types = sorted(applicable)
    b = params["b"]
    chosen = types if b == "all" or len(types) <= int(b) else sorted(rng.sample(types, int(b)))
    names = NameFactory(rng, identifiers_in(code))
    points: dict[str, int] = {}
    rejected: list[str] = []
    current = code
    for type_name in CATALOG:
        if type_name not in chosen:
            continue
        result = apply_ast_type(current, type_name, names)
        if result is None:
            rejected.append(type_name)
            continue
        current, n = result
        if n:
            points[type_name] = n
    detail = {"n_types_applicable": len(applicable), "chosen": chosen, "applied": sorted(points),
              "points": points, "rejected": rejected}  # fmt: skip
    return _outcome(code, current, detail)


def _all_functions(tree: ast.AST) -> list[ast.AST]:
    """Lists all the functions, in source order.

    Args:
        tree: The tree.

    Returns:
        The function nodes.
    """
    return [n for n in _preorder(tree) if isinstance(n, FUNCTIONS)]


def _outermost_functions(tree: ast.AST) -> list[ast.AST]:
    """Lists the functions not nested in other functions.

    Args:
        tree: The tree.

    Returns:
        The function nodes.
    """
    found: list[ast.AST] = []
    stack: list[ast.AST] = [tree]
    while stack:
        node = stack.pop()
        if isinstance(node, FUNCTIONS):
            found.append(node)
            continue
        stack.extend(reversed(list(ast.iter_child_nodes(node))))
    return found


def _line_start(code: str, offset: int) -> int:
    """Moves an offset to the start of its line if only spaces precede it.

    Args:
        code: Python source code.
        offset: The offset.

    Returns:
        The new offset.
    """
    start = code.rfind("\n", 0, offset) + 1
    return start if not code[start:offset].strip() else offset


def _line_end(code: str, offset: int) -> int:
    """Moves an offset past the end of its line if only spaces follow it.

    Args:
        code: Python source code.
        offset: The offset.

    Returns:
        The new offset.
    """
    end = code.find("\n", offset)
    end = len(code) if end < 0 else end
    return end + 1 if not code[offset:end].strip() and end < len(code) else offset


def _top_level(tree: ast.Module) -> list[ast.stmt]:
    """Lists the top-level statements that a truncation can remove.

    Imports, functions, decorated classes (``decorated_definition`` of tree-sitter) and the
    module docstring are left out.

    Args:
        tree: The module.

    Returns:
        The statements.
    """
    out = []
    for i, node in enumerate(tree.body):
        if isinstance(node, (ast.Import, ast.ImportFrom, *FUNCTIONS)):
            continue
        if isinstance(node, ast.ClassDef) and node.decorator_list:
            continue
        if i == 0 and _is_docstring(node):
            continue
        out.append(node)
    return out


def _t2_4(code: str, params: dict[str, Any], rng: random.Random) -> tuple[str, str, dict[str, Any]]:
    """Applies T2.4, truncation (``TruncateAttack.apply`` of ``t2/truncate.py``).

    The first ``max(1, ⌊p·n⌋)`` statements of the target body are kept (docstring excluded).
    Difference: the target is the function ``target`` (empty = the first function of the file)
    instead of the entry function of the problem; with ``target`` = ``-`` the rule without an entry
    function applies (``main`` if present, otherwise the top-level statements).

    Args:
        code: Python source code.
        params: Parameters of the attack, defaults included.
        rng: Random generator seeded with the seed of the attack.

    Returns:
        The status, the attacked code (the original one with ``TOOL_ERROR`` and
        ``NOT_APPLICABLE``) and the details.
    """
    if not code.strip():
        return NOT_APPLICABLE, code, {"reason": "extraction_failed"}
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return _tool_error(code, f"SyntaxError: {exc}", {})
    src = _Source(code)
    functions = _all_functions(tree)
    wanted = str(params.get("target") or "").strip()
    if not wanted and functions:
        wanted = str(getattr(functions[0], "name", ""))
    if wanted == "-":
        wanted = ""
    kind: str
    if wanted:
        fn = next((f for f in functions if getattr(f, "name", None) == wanted), None)
        if fn is None:
            return NOT_APPLICABLE, code, {"reason": "entry_not_found"}
        kind, body = "entry", list(fn.body)  # type: ignore[attr-defined]
    else:
        fn = next((f for f in functions if getattr(f, "name", None) == "main"), None)
        kind, body = ("main", list(fn.body)) if fn is not None else ("top_level", [])  # type: ignore[attr-defined]
    statements = _top_level(tree) if kind == "top_level" else body
    if kind != "top_level" and statements and _is_docstring(statements[0]):
        statements = statements[1:]
    n = len(statements)
    keep = max(1, math.floor(float(params["p"]) * n)) if n else 0
    detail: dict[str, Any] = {"p": params["p"], "target": kind, "function": wanted or None,
                              "n": n, "kept": keep}  # fmt: skip
    if keep >= n:
        return UNCHANGED, code, {**detail, "removed": 0}
    dropped = statements[keep:]
    if kind == "top_level":
        spans = [(_line_start(code, src.start(s)), _line_end(code, src.end(s))) for s in dropped]
    else:
        spans = [(src.end(statements[keep - 1]), src.end(statements[-1]))]
    new = code
    for start, end in sorted(spans, reverse=True):
        new = new[:start] + new[end:]
    detail.update(removed=n - keep, parses=parses(new))
    return _outcome(code, new, detail)


def _t2_4k(
    code: str, params: dict[str, Any], rng: random.Random
) -> tuple[str, str, dict[str, Any]]:
    """Applies T2.4k, truncation to k functions.

    Copy of ``TruncateKAttack.apply`` of ``t2/truncate_k.py``: ``k`` outermost functions chosen
    with the seed are kept (with their decorators) and the others are removed; with fewer than 2
    functions the attack does not apply. No difference besides the analysis with ``ast``.

    Args:
        code: Python source code.
        params: Parameters of the attack, defaults included.
        rng: Random generator seeded with the seed of the attack.

    Returns:
        The status, the attacked code (the original one with ``TOOL_ERROR`` and
        ``NOT_APPLICABLE``) and the details.
    """
    if not code.strip():
        return NOT_APPLICABLE, code, {"reason": "extraction_failed"}
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return _tool_error(code, f"SyntaxError: {exc}", {})
    src = _Source(code)
    functions = sorted(_outermost_functions(tree), key=src.start)
    n, k = len(functions), int(params["k"])
    detail: dict[str, Any] = {"k": k, "n": n}
    if n < 2:
        return NOT_APPLICABLE, code, {**detail, "reason": "single_function"}
    names = [str(getattr(f, "name", "?")) for f in functions]
    if k >= n:
        return UNCHANGED, code, {**detail, "kept": names, "removed": 0}
    keep = sorted(rng.sample(range(n), k))
    spans = []
    for i, fn in enumerate(functions):
        if i in keep:
            continue
        start = min([src.start(fn), *(src.start(d) - 1 for d in fn.decorator_list)])  # type: ignore[attr-defined]
        end = src.end(fn)
        line_start = code.rfind("\n", 0, start) + 1
        if not code[line_start:start].strip():
            start = line_start
        line_end = code.find("\n", end)
        line_end = len(code) if line_end < 0 else line_end
        if not code[end:line_end].strip():
            end = min(len(code), line_end + 1)
        spans.append((start, end))
    new = code
    for start, end in sorted(spans, reverse=True):
        new = new[:start] + new[end:]
    detail.update(kept=[names[i] for i in keep], removed=n - k, parses=parses(new))
    return _outcome(code, new, detail)


FUNCTION_POOL: tuple[str, ...] = (
    "def similar_elements(test_tup1, test_tup2):\n  res = tuple(set(test_tup1) & set(test_tup2))\n"
    "  return (res) ",
    "def count_ways(n): \n\tA = [0] * (n + 1) \n\tB = [0] * (n + 1) \n\tA[0] = 1\n\tA[1] = 0\n"
    "\tB[0] = 0\n\tB[1] = 1\n\tfor i in range(2, n+1): \n\t\tA[i] = A[i - 2] + 2 * B[i - 1] \n"
    "\t\tB[i] = A[i - 1] + B[i - 2] \n\treturn A[n] ",
    "def square_nums(nums):\n square_nums = list(map(lambda x: x ** 2, nums))\n return square_nums",
    "def find_Rotations(str): \n    tmp = str + str\n    n = len(str) \n"
    "    for i in range(1,n + 1): \n        substring = tmp[i: i+n] \n"
    "        if (str == substring): \n            return i \n    return n ",
)
POSITIONS = ("before", "after", "around")
_DEF_NAME = re.compile(r"^(\s*(?:async\s+)?def\s+)([A-Za-z_][A-Za-z0-9_]*)", re.MULTILINE)


def _insertion_line(tree: ast.Module) -> int:
    """Returns the line after the module docstring and the leading imports.

    Args:
        tree: The module.

    Returns:
        The number of lines before the insertion point.
    """
    end = 0
    for i, stmt in enumerate(tree.body):
        docstring = i == 0 and _is_docstring(stmt)
        if not (docstring or isinstance(stmt, (ast.Import, ast.ImportFrom))):
            break
        end = stmt.end_lineno or stmt.lineno
    return end


def dilute(code: str, functions: list[str], position: str, tree: ast.Module) -> str:
    """Adds functions to a module (``dilute`` of ``t2/dilution.py``).

    Args:
        code: Python source code.
        functions: Source of the functions to add.
        position: ``before``, ``after`` or ``around`` the code.
        tree: Tree of ``code``.

    Returns:
        The new code.
    """
    n_before = {"before": len(functions), "after": 0}.get(position, math.ceil(len(functions) / 2))
    head, tail = functions[:n_before], functions[n_before:]
    lines = code.splitlines(keepends=True)
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    cut = _insertion_line(tree)
    top, rest = "".join(lines[:cut]), "".join(lines[cut:])

    def block(fs: list[str]) -> str:
        """Joins functions with blank lines.

        Args:
            fs: Source of the functions.

        Returns:
            The block.
        """
        return "\n\n".join(f.rstrip("\n") + "\n" for f in fs)

    out = top
    if head:
        if top.strip():
            out = top.rstrip("\n") + "\n\n\n"
        out += block(head)
        out += "\n\n" + rest.lstrip("\n") if rest.strip() else rest.lstrip("\n")
    else:
        out += rest
    if tail:
        out = out.rstrip("\n") + "\n\n\n" + block(tail)
    return out


def _t2_5(code: str, params: dict[str, Any], rng: random.Random) -> tuple[str, str, dict[str, Any]]:
    """Applies T2.5, dilution (``DilutionAttack.apply`` of ``t2/dilution.py``).

    ``n`` human-written functions chosen with the seed, added at module level (``before``,
    ``after``, ``around``) and never called; a ``def`` that collides with a name of the file becomes
    ``<name>_ext<k>``. Difference: the pool is ``FUNCTION_POOL`` (4 functions of MBPP) instead of
    the phase ``function_pools``.

    Args:
        code: Python source code.
        params: Parameters of the attack, defaults included.
        rng: Random generator seeded with the seed of the attack.

    Returns:
        The status, the attacked code (the original one with ``TOOL_ERROR`` and
        ``NOT_APPLICABLE``) and the details.
    """
    n, position = int(params["n"]), str(params["position"])
    if not code.strip():
        return NOT_APPLICABLE, code, {"reason": "empty_code"}
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return _tool_error(code, f"SyntaxError: {exc}", {"n_inserted": 0})
    ids = rng.sample(range(len(FUNCTION_POOL)), min(n, len(FUNCTION_POOL)))
    blocked = identifiers_in(code) | RESERVED
    chosen, names = [], []
    renamed = 0
    for i in ids:
        fn = FUNCTION_POOL[i]
        name = ast.parse(fn).body[0].name  # type: ignore[attr-defined]
        new, k = name, 0
        while new in blocked:
            k += 1
            new = f"{name}_ext{k}"
        if k:
            fn = _DEF_NAME.sub(lambda m, new=new: m.group(1) + new, fn, count=1)  # type: ignore[misc]
            renamed += 1
        blocked.add(new)
        names.append(new)
        chosen.append(fn)
    detail = {"n_inserted": len(ids), "names": names, "position": position, "n_renamed": renamed}
    new_code = dilute(code, chosen, position, tree)
    if not parses(new_code):
        return _tool_error(code, "diluted code does not parse", detail)
    return APPLIED, new_code, detail


DEMO_EXTRA_HINT = "requires pip install multimark[demo]"
TOOL_PINS = {"black": "24.10.0", "ruff": "0.7.4", "python-minifier": "2.11.3"}
_TOOL_MODULE = {"black": "black", "ruff": "ruff", "python-minifier": "python_minifier"}
_ATTACK_TOOL = {"T1.1": "black", "T1.2": "ruff", "T4.1": "python-minifier"}
RUFF_TIMEOUT_S = 60


def _have_module(module: str) -> bool:
    """Checks whether a module can be imported.

    Args:
        module: Name of the module.

    Returns:
        ``True`` if it is installed.
    """
    return importlib.util.find_spec(module) is not None


def tool_version(tool: str) -> Optional[str]:
    """Returns the installed version of a package.

    Args:
        tool: Name of the package.

    Returns:
        The version, or ``None`` if the package is missing.
    """
    try:
        return importlib.metadata.version(tool)
    except importlib.metadata.PackageNotFoundError:
        return None


def unavailable(attack_id: str) -> Optional[str]:
    """Checks whether an attack can be applied.

    Only T1.1, T1.2 and T4.1 depend on packages of the extra ``demo``.

    Args:
        attack_id: Identifier of the attack.

    Returns:
        ``None`` if it can be applied, otherwise the text for the page (``DEMO_EXTRA_HINT``).
    """
    tool = _ATTACK_TOOL.get(attack_id)
    if tool is None or _have_module(_TOOL_MODULE[tool]):
        return None
    return DEMO_EXTRA_HINT


def _tool_detail(tool: str) -> dict[str, Any]:
    """Returns the details of a tool: name, installed version and pinned version.

    Args:
        tool: Name of the tool.

    Returns:
        The details.
    """
    return {"tool": tool, "version": tool_version(tool), "pinned": TOOL_PINS[tool]}


def _with_tool(
    attack_id: str, code: str, run: Callable[[], str]
) -> tuple[str, str, dict[str, Any]]:
    """Runs an attack based on an external tool.

    Copy of ``ToolAttack.apply_many`` and ``ToolAttack._python`` of ``t1/tooling.py``: an empty
    code is ``UNCHANGED``, an exception of the tool is ``TOOL_ERROR`` with the original code (the
    tools raise different errors for invalid code), otherwise ``outcome``. In addition: if the
    package is missing, ``NOT_APPLICABLE`` with ``DEMO_EXTRA_HINT``.

    Args:
        attack_id: Identifier of the attack.
        code: Python source code.
        run: Function that runs the tool and returns the new code.

    Returns:
        The status, the code and the details.
    """
    tool = _ATTACK_TOOL[attack_id]
    hint = unavailable(attack_id)
    if hint is not None:
        return NOT_APPLICABLE, code, {"tool": tool, "reason": hint}
    detail = _tool_detail(tool)
    if not code.strip():
        return UNCHANGED, code, {**detail, "empty": True}
    try:
        new = run()
    except Exception as exc:
        return _tool_error(code, f"{type(exc).__name__}: {exc}", detail)
    return _outcome(code, new, detail)


def _t1_1(code: str, params: dict[str, Any], rng: random.Random) -> tuple[str, str, dict[str, Any]]:
    """Applies T1.1, formatting (``FormatAttack.apply_python`` of ``t1/tooling.py``).

    Python in process: ``black.format_str(code, mode=black.Mode())``. Differences: none, with
    black 24.10.0 of the extra ``demo``.

    Args:
        code: Python source code.
        params: Parameters of the attack, defaults included.
        rng: Random generator seeded with the seed of the attack.

    Returns:
        The status, the attacked code (the original one with ``TOOL_ERROR`` and
        ``NOT_APPLICABLE``) and the details.
    """

    def run() -> str:
        """Formats the code with black.

        Returns:
            The formatted code.
        """
        import black

        return str(black.format_str(code, mode=black.Mode()))

    return _with_tool("T1.1", code, run)


def _ruff_fix(code: str) -> str:
    """Runs ``ruff check --fix`` on one file.

    Copy of ``ToolRunner._ruff`` and ``_run_chunk`` of ``attacks/tools.py`` on a single file:
    ``ruff check --fix --isolated --no-cache --quiet`` (default rules) with the current
    interpreter; exit codes 0 and 1 are accepted (1 = violations that cannot be fixed remain). The
    file is written as bytes, like ``write_text(newline="")``: line endings are unchanged.

    Args:
        code: Python source code.

    Returns:
        The fixed code.

    Raises:
        RuntimeError: If ruff exits with another code.
    """
    with tempfile.TemporaryDirectory(prefix="ruff_") as tmp:
        path = Path(tmp) / "f00000.py"
        path.write_bytes(code.encode("utf-8"))
        proc = subprocess.run(
            [sys.executable, "-m", "ruff", "check", "--fix", "--isolated", "--no-cache",
             "--quiet", path.name],
            cwd=tmp, capture_output=True, text=True, timeout=RUFF_TIMEOUT_S, check=False,
        )  # fmt: skip
        if proc.returncode not in (0, 1):
            raise RuntimeError((proc.stderr or proc.stdout).strip() or f"exit {proc.returncode}")
        return path.read_text(encoding="utf-8")


def _t1_2(code: str, params: dict[str, Any], rng: random.Random) -> tuple[str, str, dict[str, Any]]:
    """Applies T1.2, lint with automatic fixes (``LintAttack`` of ``t1/tooling.py``).

    With ruff as tool, through ``ToolRunner._ruff`` of ``attacks/tools.py``. Differences: one
    file at a time instead of the batches of the benchmark, no separate environment for the tools
    (ruff 0.7.4 of the extra ``demo``, run with the current interpreter). As in the benchmark, a
    file with syntax errors stays as it is (``UNCHANGED``).

    Args:
        code: Python source code.
        params: Parameters of the attack, defaults included.
        rng: Random generator seeded with the seed of the attack.

    Returns:
        The status, the attacked code (the original one with ``TOOL_ERROR`` and
        ``NOT_APPLICABLE``) and the details.
    """
    return _with_tool("T1.2", code, lambda: _ruff_fix(code))


def _t4_1(code: str, params: dict[str, Any], rng: random.Random) -> tuple[str, str, dict[str, Any]]:
    """Applies T4.1, minification (``MinifyAttack.apply_python`` of ``t4/minify.py``).

    ``python_minifier.minify(code, rename_locals=rename, rename_globals=False)`` with the other
    transformations at their defaults. Differences: none, with python-minifier 2.11.3 of the extra
    ``demo``.

    Args:
        code: Python source code.
        params: Parameters of the attack, defaults included.
        rng: Random generator seeded with the seed of the attack.

    Returns:
        The status, the attacked code (the original one with ``TOOL_ERROR`` and
        ``NOT_APPLICABLE``) and the details.
    """
    rename = bool(params["rename"])

    def run() -> str:
        """Minifies the code with python-minifier.

        Returns:
            The minified code.
        """
        import python_minifier

        return str(python_minifier.minify(code, rename_locals=rename, rename_globals=False))

    return _with_tool("T4.1", code, run)


_Apply = Callable[[str, dict[str, Any], random.Random], tuple[str, str, dict[str, Any]]]
_FUNCS: dict[str, _Apply] = {
    "T1.1": _t1_1, "T1.2": _t1_2, "T1.3": _t1_3, "T1.4": _t1_4, "T1.5": _t1_5, "T1.6": _t1_6,
    "T2.1": _t2_1, "T2.4": _t2_4, "T2.4k": _t2_4k, "T2.5": _t2_5, "T4.1": _t4_1,
}  # fmt: skip
REMARK_ID = "T3.1"
ATTACK_NOTE = (
    "Demonstration attacks copied from the benchmark; the LLM-based ones (T2.2, T2.3) are not "
    "available here, nor are T4.2 (JavaScript only), the Ruff rules of T2.1 or the benchmark's "
    "data pools (T1.3 insert, T1.4 natural). The thesis results come from the benchmark."
)
ATTACKS: dict[str, AttackSpec] = {
    "T1.1": AttackSpec("T1.1", "T1.1 formatting (black)", (), "t1/tooling.py"),
    "T1.2": AttackSpec("T1.2", "T1.2 lint with automatic fixes (ruff --fix)", (),
                       "t1/tooling.py"),
    "T1.3": AttackSpec("T1.3", "T1.3 comment removal",
                       (ParamSpec("mode", "mode", "remove", ("remove",)),), "t1/comments.py"),
    "T1.4": AttackSpec("T1.4", "T1.4 renaming of local variables and parameters",
                       (ParamSpec("ratio", "fraction renamed", 0.5, (0.25, 0.5, 0.75, 1.0)),
                        ParamSpec("name_kind", "new names", "random", ("random",))),
                       "t1/rename.py"),
    "T1.5": AttackSpec("T1.5", "T1.5 localized edits without effect",
                       (ParamSpec("k", "edits", 3, (1, 3, 5)),), "t1/local_edits.py"),
    "T1.6": AttackSpec("T1.6", "T1.6 names in snake_case",
                       (ParamSpec("caps", "module constants", "convert", ("convert", "keep")),),
                       "t1/snake_case.py"),
    "T2.1": AttackSpec("T2.1", "T2.1 rule-based refactoring (AST catalog)",
                       (ParamSpec("b", "rule types", "all", (1, 2, 3, "all")),),
                       "t2/refactor.py"),
    "T2.4": AttackSpec("T2.4", "T2.4 body truncation",
                       (ParamSpec("p", "fraction kept", 0.5, (0.75, 0.5)),
                        ParamSpec("target", "function (empty = the first one)", "")),
                       "t2/truncate.py"),
    "T2.4k": AttackSpec("T2.4k", "T2.4k keeps k functions",
                        (ParamSpec("k", "functions kept", 1, tuple(range(1, 11))),),
                        "t2/truncate_k.py"),
    "T2.5": AttackSpec("T2.5", "T2.5 dilution with human-written functions",
                       (ParamSpec("n", "functions added", 2, (1, 2, 3, 4)),
                        ParamSpec("position", "position", "around", POSITIONS)),
                       "t2/dilution.py"),
    "T4.1": AttackSpec("T4.1", "T4.1 minification (python-minifier)",
                       (ParamSpec("rename", "rename local variables", True, (False, True)),),
                       "t4/minify.py"),
    REMARK_ID: AttackSpec(REMARK_ID, "T3.1 re-marking with a second key",
                          (ParamSpec("message_hex", "message (hex)", "123456"),),
                          "t3/remark.py"),
}  # fmt: skip


def apply_attack(
    attack_id: str, code: str, params: dict[str, Any], seed: int = DEMO_SEED
) -> AttackResult:
    """Applies a deterministic attack (not T3.1, see ``remark``) with ``random.Random(seed)``.

    Args:
        attack_id: Identifier of the attack.
        code: Python source code.
        params: Parameters; the missing ones take their default.
        seed: Seed of the attack.

    Returns:
        The result.
    """
    spec = ATTACKS[attack_id]
    full = {p.name: params.get(p.name, p.default) for p in spec.params}
    status, new, detail = _FUNCS[attack_id](code, full, random.Random(seed))
    return AttackResult(attack_id, full, seed, status, new, detail)


def remark(code: str, message_bits: str, key2: int, preset_name: str) -> AttackResult:
    """Applies T3.1 for the post-hoc methods (``RemarkAttack`` of ``t3/remark.py``).

    The method, with the same configuration, is applied again to the marked code with a second
    key (``_post_hoc_multibit``). ``PARTIAL`` is a successful embedding; ``FAILED`` with
    ``no_sites`` is ``UNCHANGED``. Difference: the second key is random and stays in memory (in the
    benchmark it is ``k2``). The result does not contain the key.

    Args:
        code: The marked code.
        message_bits: Message of the re-marking, as 24 bits.
        key2: The second key.
        preset_name: Name of the preset.

    Returns:
        The result, with seed 0.
    """
    from multimark.cli.demo import mark_code

    m = mark_code(code, message_bits, key2, preset_name)
    detail = {"embed_status": m.status, "n_sites": m.n_sites, "message": message_bits}
    if m.code is None:
        if m.reason == "no_sites":
            return AttackResult(REMARK_ID, {"message": message_bits}, 0, UNCHANGED, code, detail)
        return AttackResult(REMARK_ID, {"message": message_bits}, 0, TOOL_ERROR, code,
                            {**detail, "error": m.reason})  # fmt: skip
    status = APPLIED if m.code != code else UNCHANGED
    return AttackResult(REMARK_ID, {"message": message_bits}, 0, status, m.code, detail)


__all__ = ["ATTACKS", "AttackResult", "AttackSpec", "DEMO_EXTRA_HINT", "DEMO_SEED", "ParamSpec",
           "TOOL_PINS", "apply_attack", "parses", "remark", "tool_version",
           "unavailable"]  # fmt: skip
