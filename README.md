# MultiMark

MultiMark is a post-hoc multi-bit watermark for Python code. It hides a message (24 bits in the
benchmark) in code that already exists: structural channels choose between equivalent forms of a
construct (for example `a < b` or `b > a`), the names channel chooses the spelling of local
variable names, and a compact error-correcting code with erasure decoding spreads the message
over the sites. The same package contains a reimplementation of Multi-Channel Spread-Spectrum
(**MCSS**, arXiv 2607.06009v1) as the profile `mcss_profile()`.

The library is the submodule `third_party/multimark` of the benchmark `wm-bench`. The adapters,
shims and configurations of the benchmark live there, not here.

## Documentation

| Document | Content |
|---|---|
| [`docs/mcss_deviations.md`](docs/mcss_deviations.md) | the deviations MD1, MD2, … of the `mcss` profile from the MCSS paper |
| [`PROVENANCE.md`](PROVENANCE.md) | code and test data taken from other sources |
| [`docs/reports/`](docs/reports) | worked examples of phases P0, P0-bis, P1 and P8 (those of P0, P0-bis and P1 are checked by the `test_report_*` tests) |
| [`docs/milestone_logs/`](docs/milestone_logs) | outputs of the self-validation and of the codec matrix check |
| [`results/`](results) | results of the thesis experiments, added after the tag `thesis-release` |

The method is described in the docstrings: each module of `multimark/` explains its part ("Package
layout" below says which module does what).

The phases named in the documents and docstrings are those of the thesis work: P0 inventory of the
sites, P1 embedding and detection, P2 integration in the benchmark, P3 neural proposer of names, P4
and P5 base configuration and ablations, P6 frozen configurations on the test set, P7 optional work
(the demo among it), P8 message lengths from 4 to 24 bits.

The documents above are in Italian; the code, docstrings and command-line messages are in English.
Some strings in the code and in the test data are in Italian (example code, comments inside the
examples, expected outputs): they are data, not documentation, and stay as they are because
changing them would change the behaviour or the expected results.

## Installation

Python ≥ 3.9. The only required dependency is `libcst`.

```bash
pip install -e .                # library
pip install -e ".[neural]"      # plus torch and transformers, for the neural name proposer
pip install -e ".[demo]"        # plus streamlit, black, ruff, python-minifier (demo web page and attacks)
pip install -e ".[dev]"         # plus pytest, hypothesis, ruff, mypy, black
```

## Usage

```python
from multimark.config import mcss_profile, multimark_base
from multimark.detect import detect
from multimark.embed import embed

code = "def f(values):\n    total = 0\n    for v in values:\n        total += v\n    return total < 10\n"
message = "101011001101111011110001"  # 24 bits, or a sequence of 0/1
key = 1234567890                       # 64-bit integer; keep real keys out of the code

cfg = multimark_base()
r = embed(code, message, key, cfg)     # r.code, r.status ("OK", "PARTIAL", "FAILED"), r.extra
d = detect(r.code, message, key, cfg, registry_seed=42)   # d.score, d.extra

cfg = mcss_profile()                   # the MCSS reimplementation
r = embed(code, message, key, cfg)
d = detect(r.code, message, key, cfg, registry_seed=42, method="mcss")
```

`multimark.config.Config` holds every option, with the names of the experimental protocol; its
docstring describes them. The main ones are `message_bits` (length of the message), `t` and `parity_bits` (parity bits of the compact code; `parity_bits` was added for P8),
`code_matrix`, `channels`, `linking`, `mask` and the `names_*` options. `multimark_base()` and
`mcss_profile()` return the two base profiles; `Config.with_(...)` derives a variant.

Command-line tools (installed as scripts; `--help` lists the options):

| Command | Module | What it does |
|---|---|---|
| `multimark-inventory` | `multimark.cli.inventory` | inventory of the sites per sample and per dataset (JSONL in, CSV or JSONL and a summary out) |
| `multimark-candidates` | `multimark.cli.candidates` | P0-bis: counts of 23 candidate patterns for new channels (read only) |
| `multimark-selftest` | `multimark.cli.selftest` | self-validation of P1 on synthetic snippets |
| `multimark-codec-matrices` | `multimark.cli.codec_matrices` | check of the matrices of the compact code |
| `multimark-demo` | `multimark.cli.demo` | the demonstrator (below) |

## Demo (P7.d)

`multimark-demo` (or `python -m multimark.cli.demo`) marks, verifies and shows a Python file with
one of the three configurations frozen in P6 (`--preset`):

| Preset | Method | `config_hash` | Threshold τ Qwen / DeepSeek |
|---|---|---|---|
| `mcss_main` | `mcss` | `1d3087c73439` | 1.2621 / 1.2621 |
| `multimark_prudent` (default) | `multimark`, options of B | `e52b040770df` | 1.2274 / 1.3359 |
| `multimark_high_capacity` | `multimark`, options of D | `3fed1f1c1e24` | 1.5423 / 1.6105 |

The thresholds are the frozen ones of the main score (`N_reg = 1`, decision `score ≥ τ`) for the
model chosen with `--model {qwen25_coder_7b,deepseek_coder_6p7b}`. The key is a 64-bit integer
read from `--key-file` (outside the repository) or from the environment variable `MULTIMARK_KEY`
(`--key-env` to change it); it is never passed on the command line. The message has 24 bits: 24
digits 0/1, `0x` with at most 6 hexadecimal digits, or a decimal. Exit codes: 0 done (for
`verify`: watermark detected), 1 embedding failed or watermark not detected, 2 usage error.

```bash
python -c "import secrets; print(secrets.randbits(64))" > ~/.multimark_key
multimark-demo mark example.py --key-file ~/.multimark_key --message 0xABCDEF   # writes example.marked.py
multimark-demo verify example.marked.py --key-file ~/.multimark_key --message 0xABCDEF
multimark-demo show example.py --key-file ~/.multimark_key   # sites of example.marked.py and the diff
```

`mark` never overwrites an existing file. Files are read as `utf-8-sig`, so files with a BOM (for
example written by Windows PowerShell with `Out-File -Encoding utf8`) are accepted.

`multimark-demo web --key-file ~/.multimark_key` starts the Streamlit page
`multimark/cli/demo_web.py` on `127.0.0.1:8765` (`--port` to change it; needs the extra `demo`).
The page loads no external resource, and the key is read only on the server: it never appears in
the page or in the session state. The page embeds, verifies and applies demonstration attacks one
after the other (`multimark/cli/demo_attacks.py`, fixed seed 2026):

| Attack | Differences from the benchmark |
|---|---|
| T1.1 formatting (`black` 24.10.0), T1.6 `snake_case`, T2.4k keep k functions | none |
| T1.2 lint with fixes (`ruff check --fix` 0.7.4) | one file at a time instead of batches |
| T1.3 comment removal | comments found with `tokenize`; mode `remove` only |
| T1.4 renaming | `name_kind = random` only |
| T1.5 localised edits | analysis with `ast`; `a and b and c` is a single node |
| T2.1 refactoring | the AST catalogue only, without the Ruff rules |
| T2.4 truncation | the target is the chosen function (default: the first) |
| T2.5 dilution | a pool of 4 MBPP functions instead of `function_pools` |
| T3.1 re-marking | the second key is random and kept only in the memory of the server |
| T4.1 minification (`python-minifier` 2.11.3) | none (`rename_globals` false) |

The attacks are copies of the logic of the deterministic attacks of `wm-bench`
(`src/bench/attacks/`), rewritten with `ast`, `tokenize` and `libcst` and importing nothing from
the benchmark. T2.2 and T2.3 (LLM) and T4.2 (JavaScript only) are not included. The results of the
thesis come from the benchmark, not from this page.

## Package layout

| Module | Content |
|---|---|
| `_astindex.py` | index of the `ast`: pre-order visit, function units and their `fid` |
| `sites.py`, `channels.py` | search of the structural sites; the structural channels (recognition and reading) |
| `scopes.py` | resolution of the scopes, for `canonical.same_kind = binding_order` |
| `names.py`, `names_neural.py` | names channel and the static proposer (`data/name_synonyms.json`); neural proposer (MD31) |
| `rewrite.py`, `rename_check.py` | writing with LibCST (forms of the sites, renaming); read-only check of a renaming |
| `layout.py`, `linking.py` | positions in the codeword and mask of every site; linking of sites to bits |
| `prf.py`, `codec.py`, `codec_check.py` | keyed PRF and seed derivation; message, 6-bit alphabet and compact code; check of the code matrices |
| `config.py` | the options and the profiles `multimark_base()` and `mcss_profile()` |
| `embed.py`, `detect.py` | embedding and detection |
| `inventory.py`, `candidates.py` | inventory of the sites (P0) and of the candidate channels (P0-bis) |
| `synthetic.py` | synthetic snippets for the property tests and the self-validation |
| `cli/` | the command-line tools above, the demo web page and the demo attacks |

## Tests

```bash
pytest
ruff check .
```

The suite has 1508 tests. One is skipped unless `MULTIMARK_NEURAL_MODEL` points to a local model
(it needs the extra `neural` and, in practice, a GPU). The property tests use Hypothesis; the
reference runs of the cleanup used `pytest --hypothesis-seed=0`. mypy is configured in
`pyproject.toml` (Python 3.9, `mypy<1.16`).

`tests/equivalence/` fixes the exact behaviour of the library. `cases.py` runs embedding,
detection and message decoding on ten fixed programs with a fixed key, for:

- the three configurations frozen in P6 (`mcss` main, MultiMark B and D, 24 bits);
- the P8 configurations: message length m = 4, 8, …, 24 with the `parity_bits` and code matrix
  of each length, B and D with and without names;
- the code matrices, encoding and decoding, the error messages of invalid inputs and the two
  profiles; and the outputs of `multimark.candidates`.

The expected outputs (`tests/equivalence/fixtures/`) were generated on the `p8` branch and must
never be regenerated to make a test pass. The tests also check that embedding and detection leave
the global `random` generator untouched.

## Versions used in the thesis

The tag `thesis-release` contains the final version of the library in a single commit. The results
of the experiments (`results/`) were added in a later commit and do not change the code.
The development history and the tags `p6-freeze`, `thesis-p8` and `thesis-final` of the table are in
the repository
[MultiMark-frozen](https://github.com/ivanCipriano/MultiMark-frozen).

| Version | Used for | What it is |
|---|---|---|
| tag `p6-freeze` = `b2b6c18` in MultiMark-frozen | P6 | the commit of the submodule `third_party/multimark` of wm-bench, which stays there |
| tag `thesis-p8` = `3ffc8ff` in MultiMark-frozen (called `p8` below) | P8 | `b2b6c18` plus the patches 0001–0015 of `wm-bench/patches/multimark_p8/`; its tree is identical to the one recorded there (`tree_3ffc8ff.txt`) |
| tag `thesis-final` = `38218c4` in MultiMark-frozen | — | the `p8` library with documentation, English docstrings, tests and one refactoring without effects on behaviour; the code of this repository is identical to it; only this README, the documents, the docstrings and one descriptive comment in `data/name_synonyms.json` differ |

How the equivalence was checked:

- **`b2b6c18` and `p8` give the same outputs on the P6 configurations.** The P6 group of the
  equivalence tests uses only names that exist at `b2b6c18`; run on `b2b6c18`, it passes with the
  expected outputs generated on `p8`. Apart from the demo (`multimark/cli/demo*.py`, P7.d), the
  patches of P8 change the library in two places: the free number of parity bits `parity_bits`
  (patch 0012) and `codec_check.analyse` with B < 9 (patch 0014).
- **`thesis-final` behaves like `p8`.** The full suite, equivalence tests included, gives the same
  result, test by test, as on `p8` plus the new tests (checked after the refactoring and at the
  end of every block of docstrings); the public interface (names and signatures of modules,
  classes and functions, default values) is identical to `p8`; every commit of docstrings and
  comments leaves the AST of every file unchanged.

To use the library as in the thesis, clone
[MultiMark-frozen](https://github.com/ivanCipriano/MultiMark-frozen) and check out `p6-freeze`
for P6 or `thesis-p8` for P8. The version in this repository gives the same outputs and is the one
to read.
