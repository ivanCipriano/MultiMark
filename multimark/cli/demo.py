"""Command-line demonstrator (step P7.d of the development plan; decision N).

Reference: version 1.3.18 of ``PIPELINE_metodo.md`` (the specification of the method). Three
subcommands on a Python file, with one of the three configurations frozen in phase P6 of the
benchmark as preset (``--preset``):

- ``mark``: embeds a 24-bit message and writes the marked file next to the original
  (``<name>.marked.py``, or ``--output``); it never overwrites the original nor an existing
  file.
- ``verify``: detects the mark; with the expected message (``--message``) it gives the main
  score (``N_reg = 1``), the frozen threshold of the configuration and of the model
  (``--model``) and the decision ``score >= τ``; in every case the message of the open
  decoding, if any.
- ``show``: lists the sites read in the marked file (function, channel, rank, bit) and prints
  the diff between original and marked file.
- ``web``: starts locally (``127.0.0.1:8765``) the Streamlit page ``demo_web.py`` (extra
  ``[demo]``), with the same computing functions (``mark_code``, ``verify_code``,
  ``side_by_side``).

Files are read as ``utf-8-sig``: the BOM that PowerShell writes with
``Out-File -Encoding utf8`` does not make the code unreadable.

The key (64-bit integer, decimal or ``0x…``) is read from a file (``--key-file``) or from an
environment variable (``--key-env``, default ``MULTIMARK_KEY``), never from the command line in
clear; a key file inside the repository is refused.

The demonstrator uses only the public API of the library (``Config``, ``embed``, ``detect``):
no logic of the method is here. Examples of use are in the demonstrator section of
``README.md``.

The computing functions (``mark_code``, ``verify_code``, ``site_rows``, ``side_by_side``,
``unified_diff``) are pure, without I/O or Streamlit, and are used by the command line and by
the web page; their results never contain the key.

Attributes:
    DEFAULT_KEY_ENV: Default environment variable of the key.
    MESSAGE_BITS: Message length.
    MARKED_SUFFIX: Suffix of the marked file before the extension.
    DESCRIPTION: Description shown by ``--help`` (visible text, in English).
    REPO_ROOT: Root of the repository of the library (with ``.git``): key files inside it
        are refused.
    PRESETS: The three configurations frozen in phase P6, by name.
    MODELS: Models with a frozen threshold.
    BOM: The byte order mark removed from the start of the code.
    REASON_TEXT: Readable explanations of the failure reasons of the library (web page:
        warnings, not tracebacks).
    MESSAGE_HEX_DIGITS: Largest number of hexadecimal digits of the message of the web page.
    DIFF_CSS: Style of a column of the side-by-side diff.
    DIFF_BG: Background of the changed lines, by side.
    WEB_SCRIPT: The Streamlit page.
    WEB_KEY_FILE_ENV: Environment variable with which ``web`` tells the page the path of the
        key file (never the key itself).
    WEB_KEY_ENV_ENV: Environment variable with which ``web`` tells the page the name of the
        variable of the key.
    INSTALL_HINT: How to install the extra ``[demo]``.
    _MCSS: Native hyperparameters (fields of ``Config``) of the frozen point of ``mcss``, as
        the adapter of the wm-bench benchmark passes them with the library at ``b2b6c18``
        (``message_bits`` = 24; ``registry_seed`` is used only for the decoys, which the
        demonstrator does not use).
    _MULTIMARK_BASE: Native hyperparameters of the base configuration of ``multimark``.
    _PRUDENT: Native hyperparameters of the frozen point ``multimark_prudent``.
    _HIGH_CAPACITY: Native hyperparameters of the frozen point ``multimark_high_capacity``.
"""

from __future__ import annotations

import argparse
import difflib
import html
import importlib.util
import os
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from multimark.config import Config
from multimark.detect import detect
from multimark.embed import embed

DEFAULT_KEY_ENV = "MULTIMARK_KEY"
MESSAGE_BITS = 24
MARKED_SUFFIX = ".marked"
DESCRIPTION = (
    "MultiMark demonstrator: mark, verify and show a Python file with the frozen "
    "configurations, or start the local web page."
)
REPO_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Preset:
    """Configuration frozen in phase P6, with the frozen thresholds per model.

    The configuration comes from ``configs/freeze/posthoc.yaml`` of the wm-bench benchmark, with
    the library at ``b2b6c18``; the thresholds from ``docs/milestone_logs/P6_freeze_*.txt`` of the
    benchmark (main score ``N_reg = 1``, decision ``score >= τ``).

    Attributes:
        method: Name of the method in the benchmark (``mcss`` or ``multimark``).
        config_hash: Hash of the configuration in the benchmark.
        hparams: Fields of ``Config``.
        thresholds: Frozen threshold ``τ`` by model.
    """

    method: str
    config_hash: str
    hparams: dict[str, Any]
    thresholds: dict[str, float]

    def config(self) -> Config:
        """Builds the configuration of the preset.

        Returns:
            The configuration.
        """
        return Config(**self.hparams)


_MCSS = {
    "t": 2,
    "message_bits": 24,
    "linking": "positional",
    "mask": "off",
    "canonical": "paper",
    "names_variant": "V1",
    "names_proposer": "static",
    "names_include_params": True,
    "channels": "mcss8",
    "names_module_level": True,
    "code_matrix": "random",
    "names_single_letter": "extend_except_loop",
    "names_bits_per_name": 1,
    "canonical_same_kind": "off",
    "voting": "simple",
    "channel_weights": None,
}
_MULTIMARK_BASE = {
    "t": 2,
    "message_bits": 24,
    "linking": "function_channel",
    "mask": "on",
    "canonical": "kind",
    "names_variant": "V2",
    "names_proposer": "static",
    "names_include_params": False,
    "channels": "extended",
    "names_module_level": True,
    "code_matrix": "dmin4",
    "names_single_letter": "exclude",
    "names_bits_per_name": 1,
    "canonical_same_kind": "off",
    "voting": "simple",
    "channel_weights": None,
}
_PRUDENT = {**_MULTIMARK_BASE, "names_bits_per_name": 2}
_HIGH_CAPACITY = {
    **_PRUDENT,
    "names_single_letter": "extend_except_loop",
    "canonical_same_kind": "binding_order",
    "names_include_params": True,
}

PRESETS: dict[str, Preset] = {
    "mcss_main": Preset(
        "mcss",
        "1d3087c73439",
        _MCSS,
        {"qwen25_coder_7b": 1.2621119296336116, "deepseek_coder_6p7b": 1.2621119296336116},
    ),
    "multimark_prudent": Preset(
        "multimark",
        "e52b040770df",
        _PRUDENT,
        {"qwen25_coder_7b": 1.2274243995713552, "deepseek_coder_6p7b": 1.3358981437945303},
    ),
    "multimark_high_capacity": Preset(
        "multimark",
        "3fed1f1c1e24",
        _HIGH_CAPACITY,
        {"qwen25_coder_7b": 1.5423220813600191, "deepseek_coder_6p7b": 1.6104640538603547},
    ),
}
MODELS = ("qwen25_coder_7b", "deepseek_coder_6p7b")


class DemoError(Exception):
    """Usage error: message on stderr and exit code 2."""


def parse_int(text: str, what: str) -> int:
    """Parses a decimal or ``0x`` hexadecimal integer.

    Args:
        text: The text.
        what: What the text is, for the error message.

    Returns:
        The integer.

    Raises:
        DemoError: If the text is not an integer.
    """
    text = text.strip()
    try:
        return int(text, 16) if text.lower().startswith("0x") else int(text, 10)
    except ValueError:
        raise DemoError(f"{what} is not an integer (decimal or 0x hex)") from None


def _inside(path: Path, root: Path) -> bool:
    """Checks whether a path is inside a folder.

    Args:
        path: The path.
        root: The folder.

    Returns:
        ``True`` if ``path`` is under ``root``.
    """
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def read_key(key_file: Optional[Path], key_env: str, repo_root: Path = REPO_ROOT) -> int:
    """Reads the key from the file, if given, or from the environment variable; never prints it.

    Args:
        key_file: Key file, or ``None`` to read the environment variable.
        key_env: Environment variable of the key.
        repo_root: Root of the repository: key files inside it are refused.

    Returns:
        The key.

    Raises:
        DemoError: If the key file is inside the repository or missing, the variable is not set,
            or the key is not an unsigned 64-bit integer.
    """
    if key_file is not None:
        path = key_file.expanduser().resolve()
        if (repo_root / ".git").exists() and _inside(path, repo_root.resolve()):
            raise DemoError(f"refusing a key file inside the repository ({repo_root})")
        if not path.is_file():
            raise DemoError(f"key file not found: {key_file}")
        key = parse_int(path.read_text(encoding="utf-8"), "the key file content")
    else:
        value = os.environ.get(key_env)
        if not value:
            raise DemoError(f"no key: pass --key-file or set the environment variable {key_env}")
        key = parse_int(value, f"the environment variable {key_env}")
    if not 0 <= key < 2**64:
        raise DemoError("the key must be an unsigned 64-bit integer")
    return key


def parse_message(text: str) -> str:
    """Parses a 24-bit message.

    Args:
        text: A string of 24 zeros and ones, ``0x`` with at most 6 hexadecimal digits, or a
            decimal integer in ``[0, 2^24)``.

    Returns:
        The message as a string of bits.

    Raises:
        DemoError: If the text is not an integer or does not fit in 24 bits.
    """
    t = text.strip().replace("_", "")
    if len(t) == MESSAGE_BITS and set(t) <= {"0", "1"}:
        return t
    value = parse_int(t, "the message")
    if not 0 <= value < 2**MESSAGE_BITS:
        raise DemoError(f"the message must fit in {MESSAGE_BITS} bits")
    return format(value, f"0{MESSAGE_BITS}b")


def bits_hex(bits: str) -> str:
    """Writes a string of bits followed by its hexadecimal value.

    Args:
        bits: The string of bits.

    Returns:
        The text.
    """
    return f"{bits} (0x{int(bits, 2):06x})"


BOM = "﻿"


def strip_bom(code: str) -> str:
    """Removes the initial BOM (``Out-File -Encoding utf8`` writes it on Windows).

    Args:
        code: The code.

    Returns:
        The code without the BOM.
    """
    return code[1:] if code.startswith(BOM) else code


@dataclass(frozen=True)
class MarkOutcome:
    """Result of ``mark_code``.

    Attributes:
        preset: Name of the preset.
        message: The message, as 24 bits.
        status: Status of the embedding.
        reason: Reason of a failure or of a partial embedding, or ``None``.
        code: The marked code; ``None`` if the embedding fails.
        n_sites: Number of sites written.
        codeword_length: Codeword length, or ``None``.
        by_channel: Sites written per channel, only the channels with sites.
        n_renamed: Number of renamed variables.
        skipped_sites: Number of skipped sites.
    """

    preset: str
    message: str
    status: str
    reason: Optional[str]
    code: Optional[str]
    n_sites: int
    codeword_length: Optional[int]
    by_channel: dict[str, int]
    n_renamed: int
    skipped_sites: int


@dataclass(frozen=True)
class VerifyOutcome:
    """Result of ``verify_code``; score, threshold and decision only with the expected message.

    Attributes:
        preset: Name of the preset.
        model: Model of the threshold.
        status: Status of the detection.
        reason: Reason of a failure, or ``None``.
        n_sites: Number of sites read.
        n_votes: Number of votes.
        decoded: Message of the open decoding, or ``None``.
        decode_status: Status of the decoding, or ``None``.
        n_erasures: Number of erased bits, or ``None``.
        expected: Expected message, or ``None``.
        agreement: Agreement ``A`` with the expected message, or ``None``.
        bits_correct: Number of message bits decoded correctly, or ``None``.
        score: Main score, or ``None``.
        threshold: Frozen threshold, or ``None``.
        detected: Decision ``score >= τ``; ``None`` without the expected message.
    """

    preset: str
    model: str
    status: str
    reason: Optional[str]
    n_sites: int
    n_votes: int
    decoded: Optional[str]
    decode_status: Optional[str]
    n_erasures: Optional[int]
    expected: Optional[str]
    agreement: Optional[float]
    bits_correct: Optional[int]
    score: Optional[float]
    threshold: Optional[float]
    detected: Optional[bool]


@dataclass(frozen=True)
class SiteRow:
    """A site read in a marked file.

    Attributes:
        function: Identifier of the function.
        channel: Channel (``names_b1`` is the second bit of a name).
        rank: Rank of the site, or ``None``.
        bit: Voted bit; ``None`` if the name cannot be read.
    """
    function: str
    channel: str
    rank: Optional[int]
    bit: Optional[int]


@dataclass(frozen=True)
class DiffRow:
    """A row of the side-by-side diff.

    Attributes:
        left_no: Line number on the left (original), or ``None`` for a missing line.
        left: Text on the left.
        right_no: Line number on the right (marked), or ``None`` for a missing line.
        right: Text on the right.
        tag: ``equal``, ``replace``, ``delete`` or ``insert`` (``difflib.SequenceMatcher``).
    """

    left_no: Optional[int]
    left: str
    right_no: Optional[int]
    right: str
    tag: str


def mark_code(code: str, message: str, key: int, preset_name: str) -> MarkOutcome:
    """Embeds a message into a code with a preset.

    Args:
        code: Python source code.
        message: The message, as 24 bits.
        key: Secret key.
        preset_name: Name of the preset.

    Returns:
        The result; ``FAILED`` with reason ``empty`` for an empty code.
    """
    code = strip_bom(code)
    if not code.strip():
        return MarkOutcome(preset_name, message, "FAILED", "empty", None, 0, None, {}, 0, 0)
    res = embed(code, message, key, PRESETS[preset_name].config())
    ex = res.extra
    return MarkOutcome(
        preset=preset_name,
        message=message,
        status=res.status,
        reason=res.reason,
        code=None if res.status == "FAILED" else res.code,
        n_sites=int(ex.get("n_sites") or 0),
        codeword_length=ex.get("codeword_length"),
        by_channel={c: n for c, n in (ex.get("n_sites_by_channel") or {}).items() if n},
        n_renamed=int(ex.get("n_renamed") or 0),
        skipped_sites=int(ex.get("skipped_sites") or 0),
    )


def _detect(code: str, key: int, preset: Preset, message: Optional[str]) -> Any:
    """Runs the detection with a preset.

    The expected message is used only by the score: votes, sites and open decoding do not depend
    on it, so without a message any message is passed and the score is not shown.

    Args:
        code: Python source code.
        key: Secret key.
        preset: The preset.
        message: Expected message, or ``None``.

    Returns:
        The result of ``detect``.
    """
    expected = message if message is not None else "0" * MESSAGE_BITS
    return detect(code, expected, key, preset.config(), registry_sizes=(1,), method=preset.method)


def verify_code(
    code: str, key: int, preset_name: str, model: str, message: Optional[str] = None
) -> VerifyOutcome:
    """Detects the mark; with a message, scores it against the frozen threshold.

    Args:
        code: Python source code.
        key: Secret key.
        preset_name: Name of the preset.
        model: Model of the threshold.
        message: Expected message as 24 bits, or ``None``.

    Returns:
        The result; ``FAILED`` with reason ``empty`` for an empty code.
    """
    preset = PRESETS[preset_name]
    code = strip_bom(code)
    if not code.strip():
        no = False if message is not None else None
        return VerifyOutcome(preset_name, model, "FAILED", "empty", 0, 0, None, None, None,
                             message, None, None, None, None, no)  # fmt: skip
    res = _detect(code, key, preset, message)
    ex = res.extra
    ok = res.status == "OK"
    scored = ok and message is not None
    tau = preset.thresholds[model] if message is not None else None
    score = res.score if scored else None
    detected: Optional[bool] = None
    if message is not None:
        detected = score is not None and tau is not None and score >= tau
    return VerifyOutcome(
        preset=preset_name,
        model=model,
        status=res.status,
        reason=res.reason,
        n_sites=int(ex.get("n_sites") or 0),
        n_votes=int(ex.get("n_votes") or 0),
        decoded=res.decoded_message if ok else None,
        decode_status=ex.get("decode_status") if ok else None,
        n_erasures=ex.get("n_erasures") if ok else None,
        expected=message,
        agreement=ex.get("agreement") if scored else None,
        bits_correct=ex.get("bits_correct") if scored else None,
        score=score,
        threshold=tau,
        detected=detected,
    )


def site_rows(code: str, key: int, preset_name: str) -> list[SiteRow]:
    """Lists the sites read in a code.

    Args:
        code: Python source code.
        key: Secret key.
        preset_name: Name of the preset.

    Returns:
        One row per site.
    """
    res = _detect(strip_bom(code), key, PRESETS[preset_name], None)
    return [
        SiteRow(str(fid), str(channel), rank, vote)
        for fid, _n_params, channel, rank, _value_read, vote in res.extra.get("sites") or []
    ]


def side_by_side(original: str, marked: str) -> list[DiffRow]:
    """Aligns two codes line by line for a two-column diff.

    Args:
        original: Original code.
        marked: Marked code.

    Returns:
        The rows; missing lines are empty strings.
    """
    a, b = original.splitlines(), marked.splitlines()
    rows: list[DiffRow] = []
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        for k in range(max(i2 - i1, j2 - j1)):
            i, j = i1 + k, j1 + k
            left_no, left = (i + 1, a[i]) if i < i2 else (None, "")
            right_no, right = (j + 1, b[j]) if j < j2 else (None, "")
            rows.append(DiffRow(left_no, left, right_no, right, tag))
    return rows


def unified_diff(original: str, marked: str, from_name: str, to_name: str) -> str:
    """Writes the unified diff of two codes.

    Args:
        original: Original code.
        marked: Marked code.
        from_name: Name of the original file.
        to_name: Name of the marked file.

    Returns:
        The diff, every line ending with a newline.
    """
    lines = difflib.unified_diff(
        original.splitlines(keepends=True),
        marked.splitlines(keepends=True),
        fromfile=from_name,
        tofile=to_name,
    )
    return "".join(line if line.endswith("\n") else line + "\n" for line in lines)


REASON_TEXT: dict[str, str] = {
    "empty": "The code is empty: paste some Python code or upload a file.",
    "syntax_error": "The code is not valid Python (syntax error): fix it and try again.",
    "no_sites": "The code has no site to write or read bits on: it is too short or has no "
    "markable constructs (it needs functions with variables, comparisons, assignments).",
    "rewrite_mismatch": "The rewritten code does not read back consistently: this code "
    "cannot carry the mark with this configuration.",
}
MESSAGE_HEX_DIGITS = 6


def explain(reason: Optional[str]) -> str:
    """Returns the readable explanation of a failure reason.

    Args:
        reason: The reason, or ``None``.

    Returns:
        The explanation.
    """
    return REASON_TEXT.get(reason or "", f"Operation failed ({reason}).")


def parse_hex_message(text: str) -> str:
    """Parses the hexadecimal message of the web page into 24 bits.

    Args:
        text: At most 6 hexadecimal digits, ``0x`` optional.

    Returns:
        The message as a string of bits.

    Raises:
        DemoError: If the text is not 1 to 6 hexadecimal digits.
    """
    t = text.strip().replace("_", "").replace(" ", "")
    t = t[2:] if t.lower().startswith("0x") else t
    if not t or len(t) > MESSAGE_HEX_DIGITS or any(c not in "0123456789abcdefABCDEF" for c in t):
        raise DemoError(f"the message must have 1 to {MESSAGE_HEX_DIGITS} hex digits")
    return format(int(t, 16), f"0{MESSAGE_BITS}b")


DIFF_CSS = (
    "font-family: ui-monospace, SFMono-Regular, Consolas, 'Liberation Mono', monospace; "
    "font-size: 0.82rem; line-height: 1.45; overflow-x: auto; white-space: pre; "
    "border: 1px solid rgba(128,128,128,0.35); border-radius: 6px; padding: 6px 0;"
)
DIFF_BG = {"left": "rgba(220, 70, 70, 0.22)", "right": "rgba(40, 170, 90, 0.22)"}


def diff_html(rows: Sequence[DiffRow], side: str) -> str:
    """Writes one column of the side-by-side diff in HTML.

    The text is escaped and there is no external resource. Changed lines have a red background on
    the left and green on the right; missing lines are empty, so the two columns stay aligned.

    Args:
        rows: Rows of ``side_by_side``.
        side: ``left`` or ``right``.

    Returns:
        The HTML.
    """
    out = [f'<div style="{DIFF_CSS}">']
    for r in rows:
        no, text = (r.left_no, r.left) if side == "left" else (r.right_no, r.right)
        bg = DIFF_BG[side] if r.tag != "equal" and no is not None else "transparent"
        if r.tag != "equal" and no is None:
            bg = "rgba(128,128,128,0.10)"
        num = "" if no is None else str(no)
        out.append(
            f'<div style="background:{bg}; padding:0 8px;">'
            f'<span style="opacity:0.5; display:inline-block; width:3.2em; user-select:none;">'
            f"{num}</span>{html.escape(text) or '&nbsp;'}</div>"
        )
    out.append("</div>")
    return "".join(out)


def marked_path(source: Path) -> Path:
    """Returns the default path of the marked file.

    Args:
        source: The original file.

    Returns:
        ``<name>.marked<extension>`` next to it (``.py`` without extension).
    """
    return source.with_name(f"{source.stem}{MARKED_SUFFIX}{source.suffix or '.py'}")


def _read(path: Path) -> str:
    """Reads a code file.

    ``utf-8-sig`` removes the BOM that PowerShell writes with ``Out-File -Encoding utf8``.

    Args:
        path: The file.

    Returns:
        Its text.

    Raises:
        DemoError: If the file does not exist.
    """
    try:
        return path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        raise DemoError(f"file not found: {path}") from None


def _write_new(path: Path, text: str) -> None:
    """Writes a new file, never overwriting an existing one.

    Args:
        path: The file.
        text: Its text.

    Raises:
        DemoError: If the file exists.
    """
    try:
        with path.open("x", encoding="utf-8", newline="") as f:
            f.write(text)
    except FileExistsError:
        raise DemoError(f"{path} exists: remove it or pass another --output") from None


def cmd_mark(args: argparse.Namespace, out: Any) -> int:
    """Runs the subcommand ``mark``.

    Args:
        args: Parsed command-line options.
        out: Output stream.

    Returns:
        The exit code: 0 if the marked file was written, 1 otherwise.

    Raises:
        DemoError: If the key, the message or a file is not valid, or the marked file would
            overwrite the original.
    """
    preset = PRESETS[args.preset]
    key = read_key(args.key_file, args.key_env)
    message = parse_message(args.message)
    code = _read(args.file)
    target = args.output or marked_path(args.file)
    if target.resolve() == args.file.resolve():
        raise DemoError("the marked file must not overwrite the original")
    res = mark_code(code, message, key, args.preset)
    print(f"preset   {args.preset} ({preset.method}, config_hash {preset.config_hash})", file=out)
    print(f"message  {bits_hex(message)}", file=out)
    print(f"status   {res.status}" + (f" ({res.reason})" if res.reason else ""), file=out)
    if res.codeword_length is not None:
        print(f"sites    {res.n_sites} bits written of {res.codeword_length} "
              f"(codeword); by channel {res.by_channel}", file=out)  # fmt: skip
        print(f"renamed  {res.n_renamed} variables; skipped sites {res.skipped_sites}", file=out)
    if res.code is None:
        print("nothing written: the code cannot carry the mark", file=out)
        return 1
    _write_new(target, res.code)
    print(f"written  {target}", file=out)
    return 0


def cmd_verify(args: argparse.Namespace, out: Any) -> int:
    """Runs the subcommand ``verify``.

    Args:
        args: Parsed command-line options.
        out: Output stream.

    Returns:
        The exit code: 1 if the detection fails or the mark is not detected, 0 otherwise.

    Raises:
        DemoError: If the key, the message or the file is not valid.
    """
    preset = PRESETS[args.preset]
    key = read_key(args.key_file, args.key_env)
    message = parse_message(args.message) if args.message is not None else None
    res = verify_code(_read(args.file), key, args.preset, args.model, message)
    print(f"preset    {args.preset} ({preset.method}, config_hash {preset.config_hash})", file=out)
    print(f"status    {res.status}" + (f" ({res.reason})" if res.reason else ""), file=out)
    if res.status != "OK":
        print("detected  no", file=out)
        return 1
    print(f"sites     {res.n_sites} ({res.n_votes} votes)", file=out)
    decoded = bits_hex(res.decoded) if res.decoded else "none"
    print(f"decoded   {decoded} ({res.decode_status}, {res.n_erasures} erased bits)", file=out)
    if message is None or res.score is None or res.threshold is None:
        print("score     needs the expected message (--message)", file=out)
        return 0
    print(f"expected  {bits_hex(message)}", file=out)
    print(f"agreement {res.agreement:g} of {res.n_votes}; bits correct {res.bits_correct}"
          f"/{MESSAGE_BITS}", file=out)  # fmt: skip
    print(f"score     {res.score:.4f} (-log10 P[Bin(N, 1/2) >= A])", file=out)
    print(f"threshold {res.threshold:.4f} (frozen, {args.model})", file=out)
    print(f"detected  {'yes' if res.detected else 'no'}", file=out)
    return 0 if res.detected else 1


def cmd_show(args: argparse.Namespace, out: Any) -> int:
    """Runs the subcommand ``show``.

    Args:
        args: Parsed command-line options.
        out: Output stream.

    Returns:
        The exit code, 0.

    Raises:
        DemoError: If the key or a file is not valid.
    """
    key = read_key(args.key_file, args.key_env)
    marked_file = args.marked or marked_path(args.file)
    original, marked = _read(args.file), _read(marked_file)
    rows = site_rows(marked, key, args.preset)
    print(f"preset {args.preset}; sites read in {marked_file}: {len(rows)}", file=out)
    print(f"{'function':<24} {'channel':<20} {'rank':>4} {'bit':>3}", file=out)
    for r in rows:
        bit = "-" if r.bit is None else str(r.bit)
        print(f"{r.function:<24} {r.channel:<20} {r.rank!s:>4} {bit:>3}", file=out)
    print("", file=out)
    out.write(unified_diff(original, marked, str(args.file), str(marked_file)))
    return 0


WEB_SCRIPT = Path(__file__).with_name("demo_web.py")
WEB_KEY_FILE_ENV = "MULTIMARK_DEMO_KEY_FILE"
WEB_KEY_ENV_ENV = "MULTIMARK_DEMO_KEY_ENV"
INSTALL_HINT = 'pip install "multimark[demo]"   (from a checkout: pip install -e ".[demo]")'


def web_command(host: str, port: int) -> list[str]:
    """Builds the ``streamlit run`` command of the page, local only and without usage statistics.

    Args:
        host: Address of the server.
        port: Port of the server.

    Returns:
        The command.
    """
    return [
        sys.executable, "-m", "streamlit", "run", str(WEB_SCRIPT),
        "--server.address", host,
        "--server.port", str(port),
        "--server.fileWatcherType", "none",
        "--browser.gatherUsageStats", "false",
        "--global.developmentMode", "false",
        "--client.toolbarMode", "minimal",
    ]  # fmt: skip


def web_env(key_file: Optional[Path], key_env: str) -> dict[str, str]:
    """Builds the environment of the Streamlit process: where to read the key, not the key.

    Args:
        key_file: Key file, or ``None``.
        key_env: Environment variable of the key.

    Returns:
        The environment.
    """
    env = dict(os.environ)
    env[WEB_KEY_ENV_ENV] = key_env
    env.pop(WEB_KEY_FILE_ENV, None)
    if key_file is not None:
        env[WEB_KEY_FILE_ENV] = str(key_file.expanduser().resolve())
    return env


def cmd_web(args: argparse.Namespace, out: Any) -> int:
    """Runs the subcommand ``web``.

    The key is read once first, so that a missing or invalid key fails at once.

    Args:
        args: Parsed command-line options.
        out: Output stream.

    Returns:
        The exit code of Streamlit; 2 if Streamlit is not installed, 0 on Ctrl+C.

    Raises:
        DemoError: If the key is not valid.
    """
    if importlib.util.find_spec("streamlit") is None:
        print(f"streamlit is not installed: {INSTALL_HINT}", file=sys.stderr)
        return 2
    read_key(args.key_file, args.key_env)
    print(f"page on http://{args.host}:{args.port} (Ctrl+C to stop)", file=out, flush=True)
    try:
        return subprocess.call(
            web_command(args.host, args.port), env=web_env(args.key_file, args.key_env)
        )
    except KeyboardInterrupt:
        return 0


def _key_options(sp: argparse.ArgumentParser) -> None:
    """Adds the options of the key to a subparser.

    Args:
        sp: The subparser.
    """
    sp.add_argument("--key-file", type=Path, help="file with the key (outside the repository)")
    sp.add_argument(
        "--key-env",
        default=DEFAULT_KEY_ENV,
        help=f"environment variable with the key (default {DEFAULT_KEY_ENV})",
    )


def build_parser() -> argparse.ArgumentParser:
    """Builds the parser of the four subcommands.

    Returns:
        The parser.
    """
    p = argparse.ArgumentParser(prog="multimark-demo", description=DESCRIPTION)
    sub = p.add_subparsers(dest="command", required=True)

    def common(sp: argparse.ArgumentParser) -> None:
        """Adds the options shared by ``mark``, ``verify`` and ``show``.

        Args:
            sp: The subparser.
        """
        sp.add_argument("file", type=Path, help="Python file (the original for mark and show)")
        sp.add_argument("--preset", choices=sorted(PRESETS), default="multimark_prudent")
        _key_options(sp)

    m = sub.add_parser("mark", help="embed a 24-bit message")
    common(m)
    m.add_argument("--message", required=True, help="24 bits of 0/1, 0x hex or decimal")
    m.add_argument("--output", type=Path, help=f"default: <name>{MARKED_SUFFIX}.py")
    m.set_defaults(func=cmd_mark)

    v = sub.add_parser("verify", help="detect the mark")
    common(v)
    v.add_argument("--message", help="expected message (needed for the score)")
    v.add_argument("--model", choices=MODELS, default=MODELS[0],
                   help="model whose frozen threshold is used")  # fmt: skip
    v.set_defaults(func=cmd_verify)

    s = sub.add_parser("show", help="list the sites and print the diff")
    common(s)
    s.add_argument("--marked", type=Path, help=f"default: <name>{MARKED_SUFFIX}.py")
    s.set_defaults(func=cmd_show)

    w = sub.add_parser("web", help="local web page (Streamlit, extra [demo])")
    _key_options(w)
    w.add_argument("--host", default="127.0.0.1")
    w.add_argument("--port", type=int, default=8765)
    w.set_defaults(func=cmd_web)
    return p


def main(argv: Optional[Sequence[str]] = None, out: Any = None) -> int:
    """Runs the demonstrator.

    Args:
        argv: Command-line arguments; ``None`` reads ``sys.argv``.
        out: Output stream; ``None`` for standard output.

    Returns:
        The exit code; 2 after a usage error, printed on stderr.
    """
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args, out or sys.stdout))
    except DemoError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
