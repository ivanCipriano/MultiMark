"""Inventory of the sites (§2, phase P0, and §6.1 of ``PIPELINE_metodo.md``).

``PIPELINE_metodo.md`` is the specification of the method. Per sample (``inventory_code``):

- ``n_sites_<channel>`` for each of the 14 structural channels (0 for the channels that are not
  active: ``channels="mcss8"`` reads only 1–8, ``"extended"`` 1–14);
- ``n_sites_structural``: sum over the channels;
- ``n_vars``: sites of the names channel according to the rule of §3.6.1;
- ``n_vars_module``: how many of ``n_vars`` are module variables (0 with
  ``module_level=False``; used for decision O of §7);
- ``n_sites_total = n_sites_structural + n_vars`` (one bit per variable, as V2 of the base
  configuration: it is the ``N`` of §3.9 compared with ``B = 32``; confirmed by Ivan on 13
  November 2026); with ``bits_per_name = 2`` (version 1.3.2; deviation MD27 from the MCSS
  paper, listed in ``docs/mcss_deviations.md``) ``n_sites_structural + 2·n_vars``;
- ``n_bits_v1 = n_sites_structural + 2·n_vars``: capacity with the names channel V1 of
  ``mcss`` (2 bits per variable). The variables are those of the options of the inventory: for
  the full ``mcss`` profile it is run with ``--canonical paper --include-params``;
- ``n_functions``: function units of §3.2 (outermost functions, ``MODULE`` excluded);
- ``n_duplicate_fids``: number of distinct ``fid`` shared by at least two functions of the
  sample (their sites share the keys ``(fid, channel, rank)``, see ``sites.py``);
- ``loc``: lines of code as in ``bench.lang.line_counter`` of the benchmark (a line counts if
  it contains a token that is not a comment; multi-line strings count for all their lines;
  docstrings excluded).

Per dataset (``summarize``): mean, median, P25, P75 (linear interpolation, as the default of
``numpy.percentile``) and fraction of samples with ``n_sites_total ≥ 32``, ``≥ 20``, ``≥ 13``;
fraction of samples with at least one duplicate ``fid``; most frequent channel (by total
number of sites). The samples that do not parse are counted apart (``n_parse_errors``) and do
not enter the statistics.

Attributes:
    THRESHOLDS: Thresholds of ``n_sites_total`` in the summary.
    STAT_COLUMNS: Columns of the rows summarized with mean, median and quartiles.
"""

from __future__ import annotations

import ast
import io
import math
import tokenize
from collections.abc import Iterable, Sequence
from typing import Any, Optional

from multimark._astindex import AstIndex, iter_preorder
from multimark.channels import CHANNELS, ReadContext, ReadOptions
from multimark.names import BITS_PER_NAME, name_sites, styles_of_variant
from multimark.sites import count_by_channel, find_sites, loop_form_targets

THRESHOLDS = (32, 20, 13)
STAT_COLUMNS = (
    "n_sites_total",
    "n_sites_structural",
    "n_vars",
    "n_vars_module",
    "n_bits_v1",
    *(f"n_sites_{c}" for c in CHANNELS),
    "n_functions",
    "n_duplicate_fids",
    "loc",
)

_NON_CODE_TOKENS = frozenset(
    {
        tokenize.COMMENT,
        tokenize.NL,
        tokenize.NEWLINE,
        tokenize.INDENT,
        tokenize.DEDENT,
        tokenize.ENDMARKER,
        tokenize.ENCODING,
    }
)


def _docstring_rows(tree: ast.Module) -> set:
    """Collects the lines occupied by docstrings.

    Args:
        tree: The module.

    Returns:
        The line numbers of the docstrings of the module, its classes and its functions.
    """
    rows: set = set()
    for node in iter_preorder(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = node.body
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                doc = body[0]
                rows.update(range(doc.lineno, (doc.end_lineno or doc.lineno) + 1))
    return rows


def count_loc(code: str, tree: Optional[ast.Module] = None) -> int:
    """Counts the lines of code (see the module docstring).

    Args:
        code: Python source code.
        tree: Its module tree, parsed again if ``None``.

    Returns:
        The number of lines with a token that is not a comment, docstrings excluded.
    """
    tree = tree if tree is not None else ast.parse(code)
    rows: set = set()
    for tok in tokenize.generate_tokens(io.StringIO(code).readline):
        if tok.type in _NON_CODE_TOKENS:
            continue
        rows.update(range(tok.start[0], tok.end[0] + 1))
    return len(rows - _docstring_rows(tree))


def inventory_code(
    code: str,
    canonical: str = "kind",
    guards: bool = True,
    include_params: bool = False,
    module_level: bool = False,
    channels: str = "extended",
    single_letter: str = "exclude",
    linking: str = "function_channel",
    name_variant: str = "V2",
    bits_per_name: int = 1,
    same_kind: str = "off",
    natural_forms: str = "off",
) -> dict[str, Any]:
    """Builds the inventory row of a sample.

    ``linking`` and ``name_variant`` are used only by the conditions that depend on them (MD23 for
    ``list_comp`` with ``linking=positional``; MD20 for the names with V1/V1b): to count the sites
    of ``mcss`` one passes ``linking="positional"`` and ``name_variant="V1"``.

    Args:
        code: Python source code.
        canonical: Value of ``canonical``.
        guards: Whether the semantic conditions apply.
        include_params: Whether parameters are name sites.
        module_level: Whether module variables are name sites.
        channels: Channel set.
        single_letter: Value of ``names.single_letter``.
        linking: Value of ``linking``.
        name_variant: Variant of the names channel.
        bits_per_name: ``names.bits_per_name`` (MD27); it enters only ``n_sites_total``.
        same_kind: ``canonical.same_kind`` (MD28); it adds the comparisons between two names to
            channels 2 and 3.
        natural_forms: ``canonical.natural_forms`` (MD29); it removes the sites with a constant
            operand (channels 2, 3, 6) and, with ``const_left_zero``, those of ``range_zero`` and
            ``slice_lower``.

    Returns:
        The row; ``parse_ok=False`` with ``error`` if ``ast.parse`` fails.

    Raises:
        ValueError: If ``bits_per_name`` or another option is not allowed.
    """
    if bits_per_name not in BITS_PER_NAME:
        raise ValueError(f"bits_per_name must be one of {BITS_PER_NAME}: {bits_per_name}")
    try:
        index = AstIndex.from_code(code)
    except (SyntaxError, ValueError) as exc:
        return {"parse_ok": False, "error": f"{type(exc).__name__}: {exc}"}
    options = ReadOptions(
        canonical=canonical,
        guards=guards,
        channels=channels,
        visit_order=linking == "positional",
        same_kind=same_kind,
        natural_forms=natural_forms,
    )
    ctx = ReadContext(index, options)
    sites = find_sites(index, ctx=ctx)
    names = name_sites(
        index,
        include_params=include_params,
        excluded_binding_ids=loop_form_targets(sites, index),
        module_level=module_level,
        single_letter=single_letter,
        styles=styles_of_variant(name_variant),
    )
    counts = count_by_channel(sites)
    row: dict[str, Any] = {"parse_ok": True, "error": None}
    row["n_sites_total"] = len(sites) + bits_per_name * len(names)
    row["n_sites_structural"] = len(sites)
    row["n_vars"] = len(names)
    row["n_vars_module"] = sum(1 for n in names if n.unit.is_module)
    row["n_bits_v1"] = len(sites) + 2 * len(names)
    for channel in CHANNELS:
        row[f"n_sites_{channel}"] = counts[channel]
    row["n_functions"] = len(index.functions)
    row["n_duplicate_fids"] = index.n_duplicate_fids
    row["loc"] = count_loc(code, index.tree)
    return row


def quantile(values: Sequence[float], q: float) -> float:
    """Computes a quantile with linear interpolation (the default of ``numpy.percentile``).

    Args:
        values: The values.
        q: Quantile, between 0 and 1.

    Returns:
        The quantile; NaN with no values.
    """
    if not values:
        return math.nan
    data = sorted(values)
    pos = (len(data) - 1) * q
    lo = math.floor(pos)
    hi = min(lo + 1, len(data) - 1)
    return data[lo] + (data[hi] - data[lo]) * (pos - lo)


def summarize(rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Summarizes the rows of a dataset (see the module docstring).

    Args:
        rows: Rows of ``inventory_code``.

    Returns:
        The summary: counts, statistics per column, fractions above the thresholds and with
        duplicate ``fid``, sites per channel and the most frequent channels (``None`` with no
        site).
    """
    all_rows = list(rows)
    ok = [r for r in all_rows if r.get("parse_ok")]
    out: dict[str, Any] = {
        "n_samples": len(all_rows),
        "n_parsed": len(ok),
        "n_parse_errors": len(all_rows) - len(ok),
        "stats": {},
    }
    for col in STAT_COLUMNS:
        vals = [float(r[col]) for r in ok]
        out["stats"][col] = {
            "mean": sum(vals) / len(vals) if vals else math.nan,
            "median": quantile(vals, 0.5),
            "p25": quantile(vals, 0.25),
            "p75": quantile(vals, 0.75),
        }
    totals = [r["n_sites_total"] for r in ok]
    for th in THRESHOLDS:
        out[f"frac_total_ge_{th}"] = (
            sum(1 for v in totals if v >= th) / len(totals) if totals else math.nan
        )
    out["frac_with_duplicate_fids"] = (
        sum(1 for r in ok if r["n_duplicate_fids"] > 0) / len(ok) if ok else math.nan
    )
    channel_totals = {c: sum(r[f"n_sites_{c}"] for r in ok) for c in CHANNELS}
    channel_totals["names"] = sum(r["n_vars"] for r in ok)
    out["sites_by_channel"] = channel_totals
    structural = {c: channel_totals[c] for c in CHANNELS}
    out["most_frequent_structural_channel"] = (
        max(CHANNELS, key=lambda c: (structural[c], -CHANNELS.index(c)))
        if any(structural.values())
        else None
    )
    out["most_frequent_channel"] = (
        max(channel_totals, key=lambda c: channel_totals[c])
        if any(channel_totals.values())
        else None
    )
    return out


def format_summary(summary: dict[str, Any], label: str = "") -> str:
    """Writes a summary as text (for ``docs/milestone_logs/P0_inventory.txt``).

    Args:
        summary: Output of ``summarize``.
        label: Label added to the title.

    Returns:
        The text, ending with a newline.
    """
    lines: list[str] = []
    title = f"Inventory {label}".strip()
    lines.append(title)
    lines.append("=" * len(title))
    lines.append(
        f"samples={summary['n_samples']} parsed={summary['n_parsed']} "
        f"parse_errors={summary['n_parse_errors']}"
    )
    for th in THRESHOLDS:
        lines.append(f"frac n_sites_total >= {th}: {summary[f'frac_total_ge_{th}']:.4f}")
    lines.append(f"frac with duplicate fids: {summary['frac_with_duplicate_fids']:.4f}")
    lines.append(f"most frequent structural channel: {summary['most_frequent_structural_channel']}")
    lines.append(f"most frequent channel (names included): {summary['most_frequent_channel']}")
    lines.append("")
    lines.append(f"{'column':<26}{'mean':>10}{'median':>10}{'p25':>10}{'p75':>10}")
    for col, st in summary["stats"].items():
        lines.append(
            f"{col:<26}{st['mean']:>10.3f}{st['median']:>10.3f}{st['p25']:>10.3f}{st['p75']:>10.3f}"
        )
    lines.append("")
    lines.append("total sites by channel:")
    for channel, total in summary["sites_by_channel"].items():
        lines.append(f"  {channel:<16}{total:>10}")
    return "\n".join(lines) + "\n"
