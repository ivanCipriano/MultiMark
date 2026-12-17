"""Self-validation of phase P1 (§2, phase P1 step 6, and §4.4 point 1 of the specification).

The specification of the method is ``PIPELINE_metodo.md``. For ``--fragments`` synthetic
snippets (``multimark.synthetic``) and ``--keys`` keys, for the profiles ``multimark`` and
``mcss``: embedding, detection and checks.

- **Comparison**: every vote agrees with the message, except the variables without a candidate
  (``n_names_wrong``); hence ``A = N`` and the highest score ``N·log10 2``.
- **Decoding**: with ``N ≥ B`` it returns the message when all the ``B`` positions have a vote
  (guaranteed with ``linking=positional``; not with the linking by function, where the
  positions without a vote are erasures, recoverable up to ``4t``); it **never** returns a
  wrong message. With ``N < B`` it declares erasures.
- **Coverage**: mean fraction of positions of the codeword with at least one vote, as a
  function of ``N`` (``COVERAGE_N``: cases with exactly ``N`` and with ``|N − n| ≤ 2``), next
  to the reference ``1 − (1 − 1/B)^N`` of positions chosen uniformly and independently at
  random.
- **Formatting** (one snippet in five, first key): ``black``, ``ruff format``,
  ``ruff check --fix``, adding and removing comments; the readings must stay identical.
- **Time** of embedding plus detection (registry 1, 16, 1024) on a file of about 100 lines.

Options of the ``multimark`` profile (version 1.3.2 of the specification; ``mcss`` does not
change): ``--bits-per-name`` (``names.bits_per_name``) and ``--same-kind``
(``canonical.same_kind``); with ``--same-kind`` other than ``off`` the snippets also contain
comparisons between two variables (for both profiles). Version 1.3.9: ``--natural-forms``
(``canonical.natural_forms``, deviation MD29 from the MCSS paper, listed in
``docs/mcss_deviations.md``) and ``--suffix-by-type`` (``names.suffix_by_type``, MD30); the
snippets do not change. With ``--suffix-by-type on`` the summary also reports the names chosen
from the full list (``n_names_type_fallback``).

Usage::

    python -m multimark.cli.selftest --fragments 500 --keys 100 \\
        --workers 4 --log docs/milestone_logs/P1_selftest.txt

Attributes:
    PROFILES: The two profiles with their default options.
    COVERAGE_N: Values of ``N`` of the coverage curve.
    COVERAGE_WINDOW: Half-width of the window around each value of ``N``.
"""

from __future__ import annotations

import argparse
import io
import os
import platform
import random
import shutil
import subprocess
import sys
import time
import tokenize
from collections import Counter
from collections.abc import Sequence
from multiprocessing import Pool
from pathlib import Path
from typing import Any, Optional

from multimark import __version__
from multimark._astindex import AstIndex
from multimark.channels import NATURAL_FORMS_MODES, SAME_KIND_MODES
from multimark.codec import ERASURE, encode
from multimark.config import Config, mcss_profile, multimark_base
from multimark.detect import _majority, detect
from multimark.embed import embed
from multimark.layout import build_layout, read_votes
from multimark.names import BITS_PER_NAME, SUFFIX_BY_TYPE_MODES
from multimark.prf import derive_seed
from multimark.synthetic import generate

PROFILES = {"multimark": multimark_base(), "mcss": mcss_profile()}


def profiles(
    bits_per_name: int = 1,
    same_kind: str = "off",
    natural_forms: str = "off",
    suffix_by_type: str = "off",
) -> dict[str, Config]:
    """Builds the two profiles with the options applied to ``multimark``.

    The options are those of versions 1.3.2 and 1.3.9; ``mcss`` stays the profile of §4.

    Args:
        bits_per_name: ``names.bits_per_name``.
        same_kind: ``canonical.same_kind``.
        natural_forms: ``canonical.natural_forms``.
        suffix_by_type: ``names.suffix_by_type``.

    Returns:
        The configurations by profile name.
    """
    base = multimark_base().with_(
        names_bits_per_name=bits_per_name,
        canonical_same_kind=same_kind,
        canonical_natural_forms=natural_forms,
        names_suffix_by_type=suffix_by_type,
    )
    return {"multimark": base, "mcss": mcss_profile()}


COVERAGE_N = (8, 13, 20, 32, 40, 56)
COVERAGE_WINDOW = 2


def fragment(seed: int, name_compares: bool = False) -> str:
    """Generates the snippet of a seed.

    Half are large (at least 32 expected sites), half small; each has 1 to 3 functions.

    Args:
        seed: Seed of the snippet.
        name_compares: Whether to add comparisons between two variables.

    Returns:
        The source of the snippet.
    """
    rng = random.Random(derive_seed("p1-selftest-fragment", seed))
    big = seed % 2 == 0
    n_functions = rng.choice([1, 1, 2, 3])
    n_statements = rng.randint(28, 45) if big else rng.randint(3, 12)
    return generate(seed, n_statements, n_functions, name_compares=name_compares)


def readings(code: str, cfg: Config, key: int) -> list[tuple]:
    """Reads the votes of a code.

    Args:
        code: Python source code.
        cfg: Configuration.
        key: Secret key.

    Returns:
        ``(slot key, index, value)`` for each vote.
    """
    layout = build_layout(AstIndex.from_code(code), cfg, key)
    return [(v.slot.key, v.index, v.value) for v in read_votes(layout, key, cfg)]


def add_comments(code: str) -> str:
    """Adds a first comment line and a trailing comment to every non-empty line.

    Args:
        code: Python source code.

    Returns:
        The commented code.
    """
    lines = code.splitlines()
    out = ["# commento iniziale"]
    for i, line in enumerate(lines):
        out.append(f"{line}  # c{i}" if line.strip() else line)
    return "\n".join(out) + "\n"


def strip_comments(code: str) -> str:
    """Removes all the comments with ``tokenize``.

    Args:
        code: Python source code.

    Returns:
        The code without comments.
    """
    tokens = [t for t in tokenize.generate_tokens(io.StringIO(code).readline)
              if t.type != tokenize.COMMENT]  # fmt: skip
    return tokenize.untokenize(tokens)


def _ruff(args: list[str], code: str) -> Optional[str]:
    """Runs ruff on a code through standard input.

    The executable is ``MULTIMARK_RUFF`` or the one found on the path.

    Args:
        args: Arguments of ruff (for example ``format``).
        code: Python source code.

    Returns:
        The output of ruff, or ``None`` if ruff is missing or prints nothing.
    """
    exe = os.environ.get("MULTIMARK_RUFF") or shutil.which("ruff")
    if exe is None:
        return None
    proc = subprocess.run(
        [exe, *args, "--stdin-filename", "frag.py", "-"],
        input=code, capture_output=True, text=True, timeout=30,
    )  # fmt: skip
    return proc.stdout if proc.stdout.strip() else None


def formatters() -> dict[str, Any]:
    """Returns the available formatting transformations.

    Adding and removing comments are always available; ``black`` and the two ruff transformations
    only when installed.

    Returns:
        The transformations by name.
    """
    out: dict[str, Any] = {"add_comments": add_comments,
                           "strip_comments": lambda c: strip_comments(add_comments(c))}  # fmt: skip
    try:
        import black

        out["black"] = lambda c: black.format_str(c, mode=black.Mode())
    except ImportError:
        pass
    if (os.environ.get("MULTIMARK_RUFF") or shutil.which("ruff")) is not None:
        out["ruff_format"] = lambda c: _ruff(["format"], c)
        out["ruff_check_fix"] = lambda c: _ruff(["check", "--fix", "--exit-zero", "-q"], c)
    return out


def run_case(task: tuple) -> dict[str, Any]:
    """Runs one case of the self-validation.

    Args:
        task: ``(profile, seed of the snippet, index of the key)``, optionally followed by the bits
            per name, ``same_kind``, ``natural_forms`` and ``suffix_by_type`` of the
            ``multimark`` profile.

    Returns:
        The results of the case; only status and reason if the embedding fails.
    """
    profile, frag_seed, key_index, *opts = task
    full = [*opts, *(1, "off", "off", "off")[len(opts) :]]
    bits_per_name, same_kind, natural_forms, suffix_by_type = full
    cfg = profiles(bits_per_name, same_kind, natural_forms, suffix_by_type)[profile]
    method = "mcss" if profile == "mcss" else "multimark"
    code = fragment(frag_seed, name_compares=same_kind != "off")
    rng = random.Random(derive_seed("p1-selftest-key", frag_seed, key_index))
    key = rng.getrandbits(31)
    msg = [rng.getrandbits(1) for _ in range(cfg.message_bits)]
    r = embed(code, msg, key, cfg)
    out: dict[str, Any] = {"profile": profile, "status": r.status, "reason": r.reason}
    if r.status == "FAILED":
        return out
    d = detect(r.code, msg, key, cfg, registry_sizes=(1,), method=method)
    n_votes = d.extra["n_votes"]
    wrong = r.extra["n_names_wrong"]
    layout = build_layout(AstIndex.from_code(r.code), cfg, key)
    tally = _majority(read_votes(layout, key, cfg), cfg.codeword_length)
    cw = encode(msg, cfg.t, cfg.code_matrix)
    n_erased = sum(v == ERASURE for v in tally)
    n_errors = sum(v != ERASURE and v != c for v, c in zip(tally, cw))
    n_covered = len({i for s in layout.slots for i in s.indices})
    covered = n_covered == cfg.codeword_length
    decoded = d.decoded_message
    expected = "".join(map(str, msg))
    out.update(
        n_sites=r.extra["n_sites"],
        n_votes=n_votes,
        skipped=r.extra["skipped_sites"],
        wrong_names=wrong,
        no_candidate=r.extra["n_names_no_candidate"],
        type_fallback=r.extra.get("n_names_type_fallback", 0),
        n_erased=n_erased,
        n_errors=n_errors,
        within_limit=n_errors + n_erased <= 3,
        agreement_ok=d.extra["agreement"] == n_votes - wrong,
        big=r.extra["n_sites"] >= cfg.codeword_length,
        covered=covered,
        coverage=n_covered / cfg.codeword_length,
        decode_status=d.extra["decode_status"],
        decoded_ok=decoded == expected,
        decoded_wrong=decoded is not None and decoded != expected,
        erasures=d.extra["n_erasures"],
    )
    if key_index == 0 and frag_seed % 5 == 0:
        base = readings(r.code, cfg, key)
        inv: dict[str, Optional[bool]] = {}
        for name, fmt in formatters().items():
            new = fmt(r.code)
            inv[name] = None if new is None else readings(new, cfg, key) == base
        out["invariance"] = inv
    return out


def timing(
    repeats: int = 5,
    bits_per_name: int = 1,
    same_kind: str = "off",
    natural_forms: str = "off",
    suffix_by_type: str = "off",
) -> dict[str, float]:
    """Measures the mean time of embedding plus detection for each profile.

    Args:
        repeats: Number of repetitions.
        bits_per_name: ``names.bits_per_name`` of ``multimark``.
        same_kind: ``canonical.same_kind`` of ``multimark``.
        natural_forms: ``canonical.natural_forms`` of ``multimark``.
        suffix_by_type: ``names.suffix_by_type`` of ``multimark``.

    Returns:
        The number of lines of the file and the seconds per profile.
    """
    code = generate(424242, 60, 1, name_compares=same_kind != "off")
    out: dict[str, float] = {"lines": float(len(code.splitlines()))}
    for profile, cfg in profiles(bits_per_name, same_kind, natural_forms, suffix_by_type).items():
        method = "mcss" if profile == "mcss" else "multimark"
        t0 = time.perf_counter()
        for k in range(repeats):
            msg = [(k >> i) & 1 for i in range(24)]
            r = embed(code, msg, 1000 + k, cfg)
            detect(r.code, msg, 1000 + k, cfg, registry_seed=1, method=method)
        out[profile] = (time.perf_counter() - t0) / repeats
    return out


def limit_lines(ok: list[dict[str, Any]], matrix: str) -> list[str]:
    """Reports the wrong messages by band.

    The bands use ``e`` wrong bits and ``f`` erased bits at the input of the decoder (§3.8,
    version 1.2.2): with ``e = 0`` never (both matrices); with ``e + f <= 3`` never (``dmin4``
    only); above that the rate is reported.

    Args:
        ok: Results of the cases whose embedding did not fail.
        matrix: ``code.matrix`` of the profile.

    Returns:
        The lines of the report.
    """
    bands = (
        ("e = 0", [r for r in ok if r["n_errors"] == 0], True),
        ("e > 0, e + f <= 3", [r for r in ok if r["n_errors"] > 0 and r["within_limit"]],
         matrix == "dmin4"),
        ("e > 0, e + f > 3", [r for r in ok if r["n_errors"] > 0 and not r["within_limit"]], False),
    )  # fmt: skip
    out = [f"wrong decoded messages by band (code.matrix = {matrix}):"]
    for label, rs, guaranteed in bands:
        bad = sum(r["decoded_wrong"] for r in rs)
        rate = f"{bad / len(rs):.4f}" if rs else "n/a"
        must = " (must be 0)" if guaranteed else ""
        out.append(f"  {label}: {len(rs)} cases; wrong decoded {bad}{must} (rate {rate})")
    return out


def coverage_lines(ok: list[dict[str, Any]], b: int) -> list[str]:
    """Reports the coverage curve: mean fraction of positions with a vote, by ``N``.

    Args:
        ok: Results of the cases whose embedding did not fail.
        b: Codeword length.

    Returns:
        The lines of the report.
    """
    out = [f"coverage of the B = {b} positions vs N (mean fraction covered; reference = "
           f"1 - (1 - 1/B)^N; window = |N - n| <= {COVERAGE_WINDOW}):"]  # fmt: skip
    for n in COVERAGE_N:
        exact = [r["coverage"] for r in ok if r["n_sites"] == n]
        near = [r["coverage"] for r in ok if abs(r["n_sites"] - n) <= COVERAGE_WINDOW]

        def fmt(xs: list[float]) -> str:
            """Formats a mean with the number of cases.

            Args:
                xs: The values.

            Returns:
                The text; ``n/a`` with no values.
            """
            return f"{sum(xs) / len(xs):.3f} ({len(xs)} cases)" if xs else "n/a (0 cases)"

        ref = 1 - (1 - 1 / b) ** n
        out.append(f"  N = {n:>2}: exact {fmt(exact)}; window {fmt(near)}; reference {ref:.3f}")
    return out


def _new_options(args: argparse.Namespace) -> str:
    """Lists the options of version 1.3.9 for the header, only when active.

    The header of the runs without them does not change.

    Args:
        args: Parsed command-line options.

    Returns:
        The text, possibly empty.
    """
    out = ""
    if args.natural_forms != "off":
        out += f" canonical.natural_forms={args.natural_forms}"
    if args.suffix_by_type != "off":
        out += f" names.suffix_by_type={args.suffix_by_type}"
    return out


def summarize(results: list[dict[str, Any]], args: argparse.Namespace, secs: float) -> str:
    """Writes the summary of the self-validation.

    Args:
        results: Results of all the cases.
        args: Parsed command-line options.
        secs: Wall time in seconds.

    Returns:
        The summary.
    """
    lines = [
        "P1 self-test of multimark (python -m multimark.cli.selftest)",
        f"library {__version__}; python {platform.python_version()}; "
        f"fragments={args.fragments} keys={args.keys}; wall time {secs:.0f} s",
        f"multimark options: names.bits_per_name={args.bits_per_name} "
        f"canonical.same_kind={args.same_kind}{_new_options(args)} (mcss unchanged)",
        "",
    ]
    for profile in PROFILES:
        rs = [r for r in results if r["profile"] == profile]
        ok = [r for r in rs if r["status"] != "FAILED"]
        big = [r for r in ok if r["big"]]
        small = [r for r in ok if not r["big"]]
        big_cov = [r for r in big if r["covered"]]
        lines += [
            f"== profile {profile}: {len(rs)} cases",
            f"embed status: {dict(Counter(r['status'] for r in rs))}; "
            f"failed reasons: {dict(Counter(r['reason'] for r in rs if r['status'] == 'FAILED'))}",
            f"skipped sites (total): {sum(r['skipped'] for r in ok)}; "
            f"name sites without candidate (total): {sum(r['no_candidate'] for r in ok)} "
            f"in {sum(r['no_candidate'] > 0 for r in ok)} cases; wrong name votes (total): "
            f"{sum(r['wrong_names'] for r in ok)}",
            *(
                [
                    f"names from the full list (suffix_by_type fallback, total): "
                    f"{sum(r['type_fallback'] for r in ok)} in "
                    f"{sum(r['type_fallback'] > 0 for r in ok)} cases"
                ]
                if args.suffix_by_type != "off" and profile == "multimark"
                else []
            ),  # fmt: skip
            f"comparison: agreement == N - wrong_names in {sum(r['agreement_ok'] for r in ok)}"
            f"/{len(ok)}",
            f"N >= B: {len(big)} cases; all B positions covered: {len(big_cov)}; decoded == m: "
            f"{sum(r['decoded_ok'] for r in big)} (covered: {sum(r['decoded_ok'] for r in big_cov)}"
            f"/{len(big_cov)}); decode status {dict(Counter(r['decode_status'] for r in big))}",
            f"N < B: {len(small)} cases; with erasures: {sum(r['erasures'] > 0 for r in small)}; "
            f"decode status {dict(Counter(r['decode_status'] for r in small))}",
            f"wrong decoded messages: {sum(r['decoded_wrong'] for r in ok)} "
            f"(with no wrong name vote: "
            f"{sum(r['decoded_wrong'] for r in ok if r['wrong_names'] == 0)}; with wrong name "
            f"votes: {sum(r['decoded_wrong'] for r in ok if r['wrong_names'] > 0)})",
            *limit_lines(ok, PROFILES[profile].code_matrix),
        ]
        lines += coverage_lines(ok, PROFILES[profile].codeword_length)
        inv: dict[str, Counter] = {}
        for r in ok:
            for name, res in r.get("invariance", {}).items():
                inv.setdefault(name, Counter())[str(res)] += 1
        for name, c in sorted(inv.items()):
            lines.append(f"formatting invariance {name}: identical readings {c.get('True', 0)}"
                         f"/{sum(c.values())} (not available: {c.get('None', 0)})")  # fmt: skip
        lines.append("")
    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Runs the self-validation and prints the summary.

    Args:
        argv: Command-line arguments; ``None`` reads ``sys.argv``.

    Returns:
        The exit code, 0.

    Raises:
        SystemExit: If the file of ``--log`` already exists (logs are never overwritten).
    """
    p = argparse.ArgumentParser(prog="multimark-selftest", description=__doc__.splitlines()[0])
    p.add_argument("--fragments", type=int, default=500)
    p.add_argument("--keys", type=int, default=100)
    p.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    p.add_argument("--log", type=Path)
    p.add_argument("--bits-per-name", type=int, choices=BITS_PER_NAME, default=1,
                   help="names.bits_per_name of the multimark profile (default: 1)")  # fmt: skip
    p.add_argument("--same-kind", choices=SAME_KIND_MODES, default="off",
                   help="canonical.same_kind of the multimark profile (default: off)")  # fmt: skip
    p.add_argument("--natural-forms", choices=NATURAL_FORMS_MODES, default="off",
                   help="canonical.natural_forms of multimark (default: off)")  # fmt: skip
    p.add_argument("--suffix-by-type", choices=SUFFIX_BY_TYPE_MODES, default="off",
                   help="names.suffix_by_type of the multimark profile (default: off)")  # fmt: skip
    args = p.parse_args(argv)
    opts = (args.bits_per_name, args.same_kind, args.natural_forms, args.suffix_by_type)
    tasks = [(prof, f, k, *opts) for prof in PROFILES for f in range(args.fragments)
             for k in range(args.keys)]  # fmt: skip
    t0 = time.perf_counter()
    if args.workers > 1:
        with Pool(args.workers) as pool:
            results = pool.map(run_case, tasks, chunksize=20)
    else:
        results = [run_case(t) for t in tasks]
    text = summarize(results, args, time.perf_counter() - t0)
    tm = timing(
        bits_per_name=args.bits_per_name,
        same_kind=args.same_kind,
        natural_forms=args.natural_forms,
        suffix_by_type=args.suffix_by_type,
    )
    text += (
        f"timing: file of {tm['lines']:.0f} lines, embed + detect (registry 1/16/1024): "
        f"multimark {tm['multimark']:.3f} s, mcss {tm['mcss']:.3f} s (criterion < 1 s)\n"
    )
    if args.log:
        if args.log.exists():
            raise SystemExit(f"{args.log} already exists (logs are never overwritten)")
        args.log.parent.mkdir(parents=True, exist_ok=True)
        args.log.write_text(text, encoding="utf-8")
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
