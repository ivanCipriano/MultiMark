"""Reference cases of the equivalence tests (fixed inputs, configurations, computation).

The expected outputs in ``fixtures/expected_p8.json`` were produced by running this module on the
library of the ``p8`` branch (commit ``3ffc8ff``, the library used by the P8 runs of wm-bench).
The tests in this package check that the current code gives exactly the same outputs, so that
cleanup and refactoring do not change the behaviour of the library.

Two groups of cases:

- ``p6``: the three configurations frozen in P6 (wm-bench ``configs/freeze/posthoc.yaml``, library
  ``b2b6c18``): ``mcss`` main and ``multimark`` B (prudent) and D (high capacity), 24 bits. This
  group uses only names that also exist at ``b2b6c18``, so it can be run on that commit too.
- ``p8``: the P8 configurations (wm-bench adapter ``multimark_p8.py``): message length m = 4, 8,
  ..., 24 with the parity bits and the matrix of each length, B and D with and without names;
  plus the code matrices, encoding and decoding, the error messages of invalid inputs and the two
  profiles of the library.

The native hyperparameters are written out field by field, as the wm-bench adapters pass them to
``multimark.config.Config`` (``registry_seed`` included), instead of being imported from
``multimark.cli.demo``, which does not exist at ``b2b6c18``.

Inputs: the ten programs of ``fixtures/programs.jsonl`` (a byte copy of
``tests/fixtures/golden_programs.jsonl``: five small ones, one of them without sites, and five long
CodeNet programs) with a fixed key, message and registry seed (not a key in real use).

To regenerate the expected outputs (only on the ``p8`` library, never to make a test pass):
``python -m tests.equivalence.cases --write``.

Attributes:
    FIXTURES: Directory of the files of the equivalence tests.
    PROGRAMS: The ten input programs, one JSON object per line.
    EXPECTED: Expected outputs, produced on the ``p8`` library.
    KEY: Watermark key, fixed and used only by these tests.
    MESSAGE: The 24-bit message; the P8 cases of length m use its last m digits.
    REGISTRY_SEED: Seed of the decoys of the registry.
    MCSS_MAIN: Native hyperparameters (fields of ``Config``) of the P6 ``mcss`` main
        configuration, as the wm-bench adapter builds them with library ``b2b6c18``:
        ``message_bits`` = 24 and ``registry_seed`` = the global seed.
    MULTIMARK_BASE: Native hyperparameters of the ``multimark`` base of P6, built in the same way.
    B_CHANGES: Changes of the frozen configuration B (prudent) with respect to the base.
    D_CHANGES: Changes of the frozen configuration D (high capacity) with respect to the base.
    P6_CONFIGS: ``label -> (method, native hyperparameters)`` of the three P6 configurations; the
        method is the name used by ``detect`` for the decoys of the registry.
    P8_LENGTHS: ``m -> (parity_bits, code matrix)`` of the P8 lengths; ``parity_bits`` ``None``
        means ``4t`` (as in P6) and the field is left out of ``Config``.
    P8_CHANGES: The four P8 configurations of each length (wm-bench ``P8_CONFIGS``), as changes of
        the fields of ``Config`` with respect to the base.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import random
import sys
from pathlib import Path
from typing import Any, Callable, Optional

from multimark.config import Config
from multimark.detect import detect
from multimark.embed import embed

FIXTURES = Path(__file__).parent / "fixtures"
PROGRAMS = FIXTURES / "programs.jsonl"
EXPECTED = FIXTURES / "expected_p8.json"

KEY = 0x5A17C0DE2026BEEF
MESSAGE = "101100111000111100001010"
REGISTRY_SEED = 2026

MCSS_MAIN: dict[str, Any] = {
    "t": 2,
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
    "message_bits": 24,
    "registry_seed": REGISTRY_SEED,
}
MULTIMARK_BASE: dict[str, Any] = {
    "t": 2,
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
    "message_bits": 24,
    "registry_seed": REGISTRY_SEED,
}
B_CHANGES: dict[str, Any] = {"names_bits_per_name": 2}
D_CHANGES: dict[str, Any] = {
    "names_bits_per_name": 2,
    "names_single_letter": "extend_except_loop",
    "canonical_same_kind": "binding_order",
    "names_include_params": True,
}
P6_CONFIGS: dict[str, tuple[str, dict[str, Any]]] = {
    "mcss_main": ("mcss", MCSS_MAIN),
    "multimark_B": ("multimark", {**MULTIMARK_BASE, **B_CHANGES}),
    "multimark_D": ("multimark", {**MULTIMARK_BASE, **D_CHANGES}),
}

P8_LENGTHS: dict[int, tuple[Optional[int], str]] = {
    4: (2, "maxdist"),
    8: (4, "maxdist"),
    12: (6, "dmin4"),
    16: (None, "dmin4"),
    20: (None, "dmin4"),
    24: (None, "dmin4"),
}
P8_CHANGES: dict[str, dict[str, Any]] = {
    "B_names": B_CHANGES,
    "B_nonames": {"names_variant": "V0"},
    "D_names": D_CHANGES,
    "D_nonames": {"names_variant": "V0", "canonical_same_kind": "binding_order"},
}


def p8_configs() -> dict[str, tuple[str, dict[str, Any], str]]:
    """Returns the 24 P8 configurations.

    The message of length m is the last m digits of the 24-bit message, as in wm-bench (value
    modulo 2**m). The detect method is ``multimark`` for every length, as in the P8 shim.

    Returns:
        ``label -> (method, native hyperparameters, message)``, with labels
        ``m<m>_<configuration>``.
    """
    out: dict[str, tuple[str, dict[str, Any], str]] = {}
    for m, (parity_bits, matrix) in P8_LENGTHS.items():
        for name, changes in P8_CHANGES.items():
            native = {**MULTIMARK_BASE, **changes, "message_bits": m, "code_matrix": matrix}
            if parity_bits is not None:
                native["parity_bits"] = parity_bits
            out[f"m{m}_{name}"] = ("multimark", native, MESSAGE[-m:])
    return out


def plain(value: Any) -> Any:
    """Returns the JSON form of a value, without ``library_version``.

    Args:
        value: Value to convert; for a dictionary the key ``library_version`` is dropped.

    Returns:
        The value after a JSON round trip with sorted keys (tuples become lists).
    """
    if isinstance(value, dict):
        value = {k: v for k, v in value.items() if k != "library_version"}
    return json.loads(json.dumps(value, sort_keys=True))


def _random_digest() -> str:
    """Returns the SHA-256 of the state of the global ``random`` generator."""
    return hashlib.sha256(repr(random.getstate()).encode("ascii")).hexdigest()


def guarded(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> tuple[Any, bool]:
    """Calls a function and tells whether it left the global ``random`` generator untouched.

    Args:
        fn: Function to call.
        *args: Positional arguments of ``fn``.
        **kwargs: Keyword arguments of ``fn``.

    Returns:
        The result of ``fn`` and ``True`` if the state of the global generator is the same as before
        the call.
    """
    before = _random_digest()
    result = fn(*args, **kwargs)
    return result, _random_digest() == before


def outcome(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> dict[str, Any]:
    """Returns the result of a function in JSON form, or the exception it raises.

    Args:
        fn: Function to call.
        *args: Positional arguments of ``fn``.
        **kwargs: Keyword arguments of ``fn``.

    Returns:
        ``{"value": ...}`` with the result in JSON form, or
        ``{"error": ..., "message": ...}`` with the type and the message of the exception.
    """
    try:
        return {"value": plain(fn(*args, **kwargs))}
    except Exception as exc:  # noqa: BLE001 - the exception itself is the expected output
        return {"error": type(exc).__name__, "message": str(exc)}


def _asdict(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> dict[str, Any]:
    """Returns the fields of the dataclass returned by a function (a configuration or a result).

    Args:
        fn: Function that returns a dataclass instance.
        *args: Positional arguments of ``fn``.
        **kwargs: Keyword arguments of ``fn``.

    Returns:
        The fields as a dictionary.
    """
    return dataclasses.asdict(fn(*args, **kwargs))


def load_programs() -> list:
    """Returns the ten input programs, in the order of ``PROGRAMS``.

    Returns:
        The rows of ``PROGRAMS``, with ``program_id`` and ``code``.
    """
    return [json.loads(line) for line in PROGRAMS.read_text(encoding="utf-8").splitlines()]


def _detect_view(code: str, message: str, cfg: Config, method: str) -> dict[str, Any]:
    """Runs ``detect`` and returns the fields compared by the tests.

    Args:
        code: Code to check.
        message: Expected message.
        cfg: Configuration of the library.
        method: Method name used for the decoys of the registry.

    Returns:
        Status, score, reason, decoded message, native decision and extra fields of the detection,
        and whether the global ``random`` generator was left untouched.
    """
    d, untouched = guarded(
        detect, code, message, KEY, cfg, registry_seed=REGISTRY_SEED, method=method
    )
    return {
        "status": d.status,
        "score": d.score,
        "reason": d.reason,
        "decoded_message": d.decoded_message,
        "native_decision": d.native_decision,
        "extra": plain(d.extra),
        "global_random_untouched": untouched,
    }


def run_case(method: str, native: dict[str, Any], message: str, code: str) -> dict[str, Any]:
    """Runs one case: embedding, then detection on the marked and on the original code.

    Args:
        method: Method name used for the decoys of the registry.
        native: Native hyperparameters (fields of ``Config``).
        message: Message to embed.
        code: Original code.

    Returns:
        The outputs of the embedding (code, status, reason, extra fields) and of the two detections,
        each with whether the global ``random`` generator was left untouched.
    """
    cfg = Config(**native)
    e, untouched = guarded(embed, code, message, KEY, cfg)
    return {
        "embed": {
            "code": e.code,
            "status": e.status,
            "reason": e.reason,
            "extra": plain(e.extra),
            "global_random_untouched": untouched,
        },
        "detect_marked": _detect_view(e.code, message, cfg, method),
        "detect_original": _detect_view(code, message, cfg, method),
    }


def compute_p6() -> dict[str, Any]:
    """Computes the cases of the three P6 configurations on the ten programs.

    Returns:
        ``"<label>|<program_id>" -> case``, in JSON form.
    """
    cases: dict[str, Any] = {}
    for prog in load_programs():
        for label, (method, native) in P6_CONFIGS.items():
            key = f"{label}|{prog['program_id']}"
            cases[key] = run_case(method, native, MESSAGE, prog["code"])
    return plain(cases)


def compute_p8_cases() -> dict[str, Any]:
    """Computes the cases of the 24 P8 configurations on the ten programs.

    Returns:
        ``"<label>|<program_id>" -> case``, in JSON form.
    """
    cases: dict[str, Any] = {}
    for prog in load_programs():
        for label, (method, native, message) in p8_configs().items():
            cases[f"{label}|{prog['program_id']}"] = run_case(method, native, message, prog["code"])
    return plain(cases)


def compute_codec() -> dict[str, Any]:
    """Computes matrices, encoding and erasure decoding for every matrix, ``t`` and P8 length.

    For every P8 length the codeword of the message is decoded with: no erasure, one erased bit
    at each position, the first two bits erased, all bits erased, one flipped bit (inconsistent or
    wrong message) and a wrong length.

    Returns:
        The outcome (value or error) of every call, in JSON form.
    """
    from multimark.codec import ALL_MATRICES, ERASURE, decode_erasures, encode, matrix_digest
    from multimark.config import T_VALUES

    out: dict[str, Any] = {}
    for matrix in ALL_MATRICES:
        for t in T_VALUES:
            out[f"digest|24|t={t}|{matrix}"] = outcome(matrix_digest, 24, t, matrix)
    for m, (parity_bits, matrix) in P8_LENGTHS.items():
        bits = [int(c) for c in MESSAGE[-m:]]
        out[f"digest|{m}|p={parity_bits}|{matrix}"] = outcome(
            matrix_digest, m, 2, matrix, parity_bits
        )
        res = outcome(encode, bits, 2, matrix, parity_bits)
        out[f"encode|{m}|p={parity_bits}|{matrix}"] = res
        cw = res.get("value")
        if cw is None:
            continue
        tallies: dict[str, list] = {"none": list(cw)}
        for i in range(len(cw)):
            tallies[f"erase{i}"] = [ERASURE if j == i else v for j, v in enumerate(cw)]
        tallies["erase0_1"] = [ERASURE if j < 2 else v for j, v in enumerate(cw)]
        tallies["erase_all"] = [ERASURE] * len(cw)
        tallies["flip0"] = [1 - v if j == 0 else v for j, v in enumerate(cw)]
        tallies["short"] = list(cw[:-1])
        for name, tally in tallies.items():
            out[f"decode|{m}|p={parity_bits}|{matrix}|{name}"] = outcome(
                decode_erasures, tally, m, 2, matrix, parity_bits
            )
    return plain(out)


def compute_errors() -> dict[str, Any]:
    """Computes the type and message of the errors raised by invalid inputs.

    The inputs are invalid fields of ``Config``, invalid code or messages for ``embed`` and
    ``detect``, and invalid bits for ``encode`` and ``decode_erasures``.

    Returns:
        The outcome (value or error) of every call, in JSON form.
    """
    from multimark.codec import decode_erasures, encode

    base = dict(MULTIMARK_BASE)
    configs: dict[str, dict[str, Any]] = {
        "t=3": {"t": 3},
        "linking": {"linking": "nope"},
        "mask": {"mask": "nope"},
        "canonical": {"canonical": "nope"},
        "names_variant": {"names_variant": "V9"},
        "names_proposer": {"names_proposer": "gpt"},
        "names_single_letter": {"names_single_letter": "nope"},
        "names_bits_per_name=3": {"names_bits_per_name": 3},
        "bits_per_name=2 with V1": {"names_bits_per_name": 2, "names_variant": "V1"},
        "same_kind with paper": {"canonical_same_kind": "binding_order", "canonical": "paper"},
        "natural_forms with paper": {"canonical_natural_forms": "const_left", "canonical": "paper"},
        "suffix_by_type with paper": {"names_suffix_by_type": "on", "canonical": "paper"},
        "voting": {"voting": "nope"},
        "weighted without weights": {"voting": "weighted"},
        "channels": {"channels": "nope"},
        "code_matrix": {"code_matrix": "nope"},
        "message_bits=0": {"message_bits": 0},
        "parity_bits=17": {"parity_bits": 17},
        "parity_bits=-1": {"parity_bits": -1},
        "parity_bits=True": {"parity_bits": True},
        "parity_bits=2.0": {"parity_bits": 2.0},
        "parity_bits=2 dmin4 m=24": {"parity_bits": 2},
        "parity_bits=4 dmin4 m=24": {"parity_bits": 4},
        "parity_bits=6 dmin4 m=24": {"parity_bits": 6},
        "parity_bits=0": {"parity_bits": 0, "code_matrix": "random"},
    }
    out: dict[str, Any] = {}
    for name, changes in configs.items():
        out[f"config|{name}"] = outcome(_asdict, Config, **{**base, **changes})
    cfg = Config(**MULTIMARK_BASE)
    bad_code = "def f(:\n    return 1\n"
    out["embed|syntax_error"] = outcome(_asdict, embed, bad_code, MESSAGE, KEY, cfg)
    out["embed|null_byte"] = outcome(_asdict, embed, "x = 1\0\n", MESSAGE, KEY, cfg)
    out["embed|short_message"] = outcome(_asdict, embed, "x = 1\n", MESSAGE[:-1], KEY, cfg)
    out["embed|bad_message"] = outcome(_asdict, embed, "x = 1\n", "2" * 24, KEY, cfg)
    out["detect|syntax_error"] = outcome(
        _asdict, detect, bad_code, MESSAGE, KEY, cfg, registry_seed=REGISTRY_SEED
    )
    out["detect|short_message"] = outcome(_asdict, detect, "x = 1\n", MESSAGE[:-1], KEY, cfg)
    out["encode|bad_bits"] = outcome(encode, [0, 2, 1], 2, "random")
    out["decode|bad_values"] = outcome(decode_erasures, [5] * 32, 24, 2, "random")
    return plain(out)


def compute_profiles() -> dict[str, Any]:
    """Returns all the fields of the two profiles of the library, in JSON form."""
    from multimark.config import mcss_profile, multimark_base

    return plain(
        {
            "mcss_profile": dataclasses.asdict(mcss_profile()),
            "multimark_base": dataclasses.asdict(multimark_base()),
        }
    )


def compute() -> dict[str, Any]:
    """Computes all the expected outputs.

    Returns:
        The ``p6`` cases, and the ``p8`` cases, codec, errors and profiles.
    """
    return {
        "p6": compute_p6(),
        "p8": {
            "cases": compute_p8_cases(),
            "codec": compute_codec(),
            "errors": compute_errors(),
            "profiles": compute_profiles(),
        },
    }


def load_expected() -> dict[str, Any]:
    """Returns the expected outputs read from ``EXPECTED``."""
    return json.loads(EXPECTED.read_text(encoding="utf-8"))


if __name__ == "__main__" and "--write" in sys.argv:
    text = json.dumps(compute(), indent=1, sort_keys=True, ensure_ascii=False) + "\n"
    EXPECTED.write_bytes(text.encode("utf-8"))
    print(f"written {EXPECTED}")
