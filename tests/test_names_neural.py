"""Tests of the neural proposer of names (§3.6.4, §P3 item 1, MD31).

The sections are those of ``PIPELINE_metodo.md``, the specification of the method; MD31 is a
deviation from the MCSS paper, listed in ``docs/mcss_deviations.md``. The tests do not load the
model: ``NeuralProposer`` gets a fake generator with the same interface as ``HFGenerator``. The
test with the real model runs only if ``MULTIMARK_NEURAL_MODEL`` names the model (a Hugging Face
name or a local directory) and the extra ``[neural]`` is installed.

Attributes:
    FIXTURE: The 20 small functions of the fixture ``tiny``.
    TINY: Code of the functions of ``FIXTURE``.
    WORDS: Words used by ``FakeGenerator`` to build the suffixes of its names.
    B: The ``multimark`` base with 2 bits per name and the neural proposer.
    D: ``B`` with single-letter names, ``binding_order`` and parameters as name sites.
"""

from __future__ import annotations

import hashlib
import json
import keyword
import os
import random
import sys
import textwrap
import types
from collections.abc import Sequence
from pathlib import Path

import pytest

from multimark.config import Config, multimark_base
from multimark.detect import detect
from multimark.embed import default_proposer, embed
from multimark.names import _BUILTINS, StaticProposer
from multimark.names_neural import (
    N_CANDIDATES,
    SYSTEM_PROMPT,
    HFGenerator,
    NeuralProposer,
    build_messages,
    highlighted_source,
    normalize_code,
    parse_names,
    shared_proposer,
)
from multimark.rename_check import check_renaming
from multimark.synthetic import generate

FIXTURE = Path(__file__).parent / "fixtures" / "tiny_functions.jsonl"
TINY = [json.loads(line)["code"] for line in FIXTURE.read_text(encoding="utf-8").splitlines()]
WORDS = ("amount", "acc", "result", "current", "item", "entry", "data", "part", "step", "value",
         "count", "sum", "total", "first", "last", "best", "seen", "tmp", "out",
         "node")  # fmt: skip

B = multimark_base().with_(names_bits_per_name=2, names_proposer="neural")
D = B.with_(
    names_single_letter="extend_except_loop",
    canonical_same_kind="binding_order",
    names_include_params=True,
)


def _var(messages: list[dict[str, str]]) -> str:
    """Returns the variable to rename named at the end of a prompt.

    Args:
        messages: The messages of the prompt (system, then user).

    Returns:
        The name after ``Variable to rename:``.
    """
    return messages[1]["content"].rsplit("Variable to rename: ", 1)[1].strip()


class FakeGenerator:
    """Fake generator with a deterministic answer computed from the prompt.

    The answer, as JSON, has ``n`` names ``<var>_<word>`` plus some invalid ones: reserved words,
    builtins, camel case, the original name and a duplicate.

    Attributes:
        n: Number of valid names in each answer.
        extra: Invalid names put at the start of each answer.
        calls: Number of prompts answered.
    """

    def __init__(self, n: int = N_CANDIDATES, extra: Sequence[str] = ("class", "len", "fooBar")):
        """Initializes the generator.

        Args:
            n: Number of valid names in each answer.
            extra: Invalid names put at the start of each answer.
        """
        self.n = n
        self.extra = extra
        self.calls = 0

    def __call__(self, batch: Sequence[list[dict[str, str]]]) -> list[str]:
        """Answers a batch of prompts.

        The words are a permutation of ``WORDS`` seeded by the SHA-256 of the user message.

        Args:
            batch: The prompts, each a list of messages.

        Returns:
            One JSON list of names per prompt.
        """
        out = []
        for messages in batch:
            self.calls += 1
            var = _var(messages)
            seed = int.from_bytes(
                hashlib.sha256(messages[1]["content"].encode()).digest()[:4], "big"
            )
            words = random.Random(seed).sample(WORDS, len(WORDS))[: self.n]
            base = var.lower()
            names = [*self.extra, var, *(f"{base}_{w}" for w in words), f"{base}_{words[0]}"]
            out.append(json.dumps(names))
        return out


class ConstGenerator:
    """Fake generator that always answers the same text.

    Attributes:
        text: The answer.
        calls: Number of prompts answered.
    """

    def __init__(self, text: str) -> None:
        """Initializes the generator.

        Args:
            text: The answer to every prompt.
        """
        self.text = text
        self.calls = 0

    def __call__(self, batch: Sequence[list[dict[str, str]]]) -> list[str]:
        """Answers every prompt of a batch with the same text.

        Args:
            batch: The prompts.

        Returns:
            ``text`` once per prompt.
        """
        self.calls += len(batch)
        return [self.text for _ in batch]


def _msg(seed: int) -> list[int]:
    """Returns a random 24-bit message.

    Args:
        seed: Seed of the random generator.

    Returns:
        24 random bits.
    """
    return [random.Random(seed).getrandbits(1) for _ in range(24)]


def _sites(code: str, cfg: Config) -> list[tuple[str, str]]:
    """Returns the name sites of a code under a configuration.

    Args:
        code: Source code.
        cfg: Configuration.

    Returns:
        ``(function name, variable name)`` of every name site.
    """
    from multimark._astindex import AstIndex
    from multimark.layout import build_layout

    layout = build_layout(AstIndex.from_code(code), cfg, 0)
    return [(s.name.unit.name, s.name.name) for s in layout.names if s.name is not None]


def test_prompt_follows_the_spec() -> None:
    """Checks the prompt: system message, normalized code, highlighted variable."""
    code = (
        "def f(items, rate):\n    # nota\n    total = 0\n    for it in items:\n"
        "        total += it * rate\n    return total\n"
    )
    msgs = build_messages(normalize_code(code), "f", "total", N_CANDIDATES)
    assert msgs[0] == {"role": "system", "content": SYSTEM_PROMPT.format(k=16)}
    assert "JSON list of 16 alternative snake_case names" in msgs[0]["content"]
    user = msgs[1]["content"]
    assert user.endswith("\n\nVariable to rename: total")
    assert user.count("<<total>>") == 3 and "nota" not in user
    assert "items" in user and "<<items>>" not in user


def test_highlight_only_the_function_and_parameters() -> None:
    """Checks that only the variable of the function, and its parameters, are highlighted.

    For a module variable, the functions with a local variable of the same name are not highlighted.
    """
    code = "x = 1\n\ndef g(x):\n    return x\n\ndef f(x, y):\n    z = x + y\n    return z\n"
    src = highlighted_source(normalize_code(code), "f", "x")
    assert src.startswith("def f(<<x>>, y):") and "def g" not in src and src.count("<<x>>") == 2
    module = highlighted_source(normalize_code(code), "", "x")
    assert module.count("<<x>>") == 1 and module.startswith("<<x>> = 1") and "def g" in module


def test_highlight_with_non_ascii_text() -> None:
    """Checks the highlighting in code with non-ASCII text."""
    code = "def f(s):\n    t = 'è' + s\n    return t\n"
    assert "t = 'è' + <<s>>" in highlighted_source(normalize_code(code), "f", "s")


def test_parse_names() -> None:
    """Checks the parsing of the answer of the model.

    An answer truncated by ``MAX_NEW_TOKENS`` gives the complete strings between quotes.
    """
    assert parse_names('Sure: ["a_b", "c", 3, "d_e"]') == ["a_b", "c", "d_e"]
    assert parse_names('["total_sum", "acc_value", "run') == ["total_sum", "acc_value"]
    assert parse_names("no list here") == []


def test_candidates_are_valid_on_twenty_fixture_functions() -> None:
    """Checks the candidates on the 20 functions of the fixture ``tiny`` (§P3 item 1).

    They are valid identifiers, different from the original name, not reserved and not builtins;
    there are 53 name sites with the options of ``D``.
    """
    assert len(TINY) == 20
    proposer = NeuralProposer(generate=FakeGenerator())
    checked = 0
    for code in TINY:
        for func, var in _sites(code, D):
            cands = proposer.propose(code, func, var, k=N_CANDIDATES)
            assert cands and len(cands) <= N_CANDIDATES and len(set(cands)) == len(cands)
            for c in cands:
                assert c.isidentifier() and c != var and not keyword.iskeyword(c)
                assert c not in _BUILTINS and c == c.lower()
            checked += 1
    assert checked == 53


def test_deterministic_and_cached_by_normalized_code() -> None:
    """Checks that the candidates are deterministic and cached by normalized code.

    There is one batch per code: the three variables (``a``, ``b``, ``total``) together, then
    everything from the cache. A new proposer (another worker) with the same model gives the same
    candidates; a variable outside the set of sites is asked for alone.
    """
    gen = FakeGenerator()
    proposer = NeuralProposer(generate=gen)
    code = "def f(a, b):\n    total = a + b\n    return total\n"
    same = "def f(a, b):   # commento\n\n    total = (a + b)\n    return total\n"
    first = proposer.propose(code, "f", "total", k=16)
    assert proposer.propose(same, "f", "total", k=16) == first
    assert proposer.propose(code, "f", "total", k=4) == first[:4]
    assert gen.calls == 3 and proposer.n_generated == 3
    proposer.propose(code, "f", "a", k=16)
    assert gen.calls == 3
    assert NeuralProposer(generate=FakeGenerator()).propose(same, "f", "total", k=16) == first
    proposer.propose(code, "f", "zz", k=16)
    assert gen.calls == 4


def test_embed_is_deterministic() -> None:
    """Checks that the embedding is deterministic and that the second time uses the cache."""
    code = generate(5, 30, 2)
    msg = _msg(1)
    a = embed(code, msg, 11, B, proposer=NeuralProposer(generate=FakeGenerator()))
    p = NeuralProposer(generate=FakeGenerator())
    b = embed(code, msg, 11, B, proposer=p)
    calls = p.n_generated
    c = embed(code, msg, 11, B, proposer=p)
    assert a.code == b.code == c.code and a.extra == b.extra == c.extra
    assert p.n_generated == calls


def test_shared_proposer_is_loaded_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """Checks that the shared proposer loads the model once, on first use.

    Args:
        monkeypatch: Pytest fixture used to replace ``HFGenerator``.
    """
    import multimark.names_neural as nn

    loaded: list[str] = []

    class Loader:
        """Fake ``HFGenerator`` that records the models loaded."""
        def __init__(self, model: str) -> None:
            """Records the loading of a model.

            Args:
                model: Name of the model.
            """
            loaded.append(model)

        def __call__(self, batch: Sequence[list[dict[str, str]]]) -> list[str]:
            """Answers a batch as ``FakeGenerator`` does.

            Args:
                batch: The prompts.

            Returns:
                One JSON list of names per prompt.
            """
            return FakeGenerator()(batch)

    monkeypatch.setattr(nn, "HFGenerator", Loader)
    shared_proposer.cache_clear()
    try:
        p = default_proposer(B)
        assert isinstance(p, NeuralProposer) and p is default_proposer(D) and loaded == []
        for seed in range(3):
            embed(generate(seed, 20, 2), _msg(seed), seed, B)
        assert loaded == [nn.DEFAULT_MODEL]
    finally:
        shared_proposer.cache_clear()
    assert isinstance(default_proposer(multimark_base()), StaticProposer)


def test_fallback_to_static_is_counted() -> None:
    """Checks the fallback to the static candidates when the model gives none.

    Without neural candidates every name to change falls back to the static candidates: the code
    is the same as with the static proposer, and the fallbacks are counted.
    """
    code = generate(3, 30, 2)
    msg = _msg(4)
    neural = embed(code, msg, 9, B, proposer=NeuralProposer(generate=ConstGenerator("[]")))
    static = embed(code, msg, 9, B.with_(names_proposer="static"), proposer=StaticProposer())
    assert neural.code == static.code
    assert (
        neural.extra["n_names_neural_fallback"]
        == neural.extra["n_renamed"] + (neural.extra["n_names_no_candidate"])
    )
    assert neural.extra["n_renamed"] > 0
    assert {k: v for k, v in neural.extra.items() if k != "n_names_neural_fallback"} == static.extra
    assert "n_names_neural_fallback" not in static.extra


def test_fallback_only_for_names_without_a_good_candidate() -> None:
    """Checks that only the names without a good neural candidate fall back.

    With one neural candidate per name, about 3/4 of the names to change (2 bits) fall back to the
    static candidates; the others use the name of the model.
    """
    gen = FakeGenerator(n=1, extra=())
    fallback = renamed = 0
    for seed in range(6):
        r = embed(generate(seed, 30, 2), _msg(seed), seed, B, proposer=NeuralProposer(generate=gen))
        fallback += r.extra["n_names_neural_fallback"]
        renamed += r.extra["n_renamed"]
    assert 0 < fallback < renamed


def test_wrong_votes_only_when_static_also_fails() -> None:
    """Checks that wrong votes come only from names without any candidate."""
    for seed in range(4):
        r = embed(generate(seed, 25, 2), _msg(seed), seed, B,
                  proposer=NeuralProposer(generate=FakeGenerator()))  # fmt: skip
        d = detect(r.code, _msg(seed), seed, B, registry_sizes=(1,))
        assert r.extra["n_names_wrong"] <= r.extra["n_names_no_candidate"] * 2
        assert d.extra["agreement"] == d.extra["n_votes"] - r.extra["n_names_wrong"]


@pytest.mark.parametrize("cfg", [B, D], ids=["B", "D"])
def test_embed_read_and_check_renaming(cfg: Config) -> None:
    """Checks embedding, reading and ``check_renaming`` with the neural proposer.

    The reading does not use the model: the static profile gives the same agreement.

    Args:
        cfg: Configuration ``B`` or ``D``.
    """
    codes = TINY + [generate(seed, 30, 2) for seed in range(8)]
    renamed = 0
    for i, code in enumerate(codes):
        msg = _msg(i)
        proposer = NeuralProposer(generate=FakeGenerator())
        r = embed(code, msg, 100 + i, cfg, proposer=proposer)
        if r.status == "FAILED":
            assert r.reason == "no_sites"
            continue
        chk = check_renaming(code, r.code)
        assert chk.ok, (i, chk.violations)
        d = detect(r.code, msg, 100 + i, cfg, registry_sizes=(1,))
        assert d.extra["agreement"] == d.extra["n_votes"] - r.extra["n_names_wrong"]
        assert r.extra["n_names_neural_fallback"] >= 0
        renamed += r.extra["n_renamed"]
        static_cfg = cfg.with_(names_proposer="static")
        s = detect(r.code, msg, 100 + i, static_cfg, registry_sizes=(1,))
        assert s.extra["agreement"] == d.extra["agreement"]
    assert renamed > 0


def test_neural_names_are_used() -> None:
    """Checks that names of the model appear in the marked code."""
    code = textwrap.dedent(
        """
        def solve(values, limit):
            total = 0
            best = None
            for value in values:
                if value > limit:
                    total += value
                    best = value
            return total, best
        """
    )
    seen = set()
    for key in range(10):
        r = embed(code, _msg(key), key, B, proposer=NeuralProposer(generate=FakeGenerator()))
        seen |= {w for w in WORDS if f"_{w}" in r.code}
        assert check_renaming(code, r.code).ok
    assert seen


def test_config() -> None:
    """Checks the field ``names_proposer``; the static proposer stays the default."""
    assert Config(names_proposer="neural").names_proposer == "neural"
    with pytest.raises(ValueError):
        Config(names_proposer="gpt")
    assert multimark_base().names_proposer == "static"


@pytest.mark.skipif(
    not os.environ.get("MULTIMARK_NEURAL_MODEL"), reason="MULTIMARK_NEURAL_MODEL not set"
)
def test_real_model_on_twenty_fixture_functions() -> None:  # pragma: no cover - GPU/modello
    """Checks the real model on the 20 functions of the fixture ``tiny``.

    The candidates are valid and the same on a second proposer (greedy decoding). The quality (how
    many valid names are left) is measured elsewhere, not here.
    """
    model = os.environ["MULTIMARK_NEURAL_MODEL"]
    proposer = NeuralProposer(model)
    again = NeuralProposer(model, generate=proposer.generator)
    total = 0
    for code in TINY:
        for func, var in _sites(code, D):
            cands = proposer.propose(code, func, var, k=N_CANDIDATES)
            for c in cands:
                assert c.isidentifier() and c != var and not keyword.iskeyword(c)
                assert c not in _BUILTINS
            assert again.propose(code, func, var, k=N_CANDIDATES) == cands
            total += 1
    assert total == 53


def test_hf_generator_passes_torch_dtype(monkeypatch: pytest.MonkeyPatch) -> None:
    """Checks that ``from_pretrained`` receives ``torch_dtype``.

    With transformers 4.46.3, the version of the posthoc environment of wm-bench, ``dtype`` ends up
    in ``Qwen2ForCausalLM.__init__`` and raises ``TypeError``.

    Args:
        monkeypatch: Pytest fixture used to replace ``torch`` and ``transformers``.
    """
    calls: list[tuple[str, dict[str, object]]] = []

    class Model:
        """Fake model."""
        def to(self, device: str) -> Model:
            """Returns the model itself."""
            return self

        def eval(self) -> Model:
            """Returns the model itself."""
            return self

    class AutoModelForCausalLM:
        """Fake ``AutoModelForCausalLM`` that records the calls."""
        @staticmethod
        def from_pretrained(name: str, **kwargs: object) -> Model:
            """Records the call and returns a fake model."""
            calls.append((name, kwargs))
            return Model()

    class Tokenizer:
        """Fake tokenizer without a padding token."""
        pad_token = None
        eos_token = "<eos>"
        padding_side = "right"

    class AutoTokenizer:
        """Fake ``AutoTokenizer``."""
        @staticmethod
        def from_pretrained(name: str, **kwargs: object) -> Tokenizer:
            """Returns a fake tokenizer."""
            return Tokenizer()

    torch = types.ModuleType("torch")
    torch.float32 = "float32-dtype"  # type: ignore[attr-defined]
    torch.bfloat16 = "bfloat16-dtype"  # type: ignore[attr-defined]
    torch.cuda = types.SimpleNamespace(is_available=lambda: False)  # type: ignore[attr-defined]
    transformers = types.ModuleType("transformers")
    transformers.AutoModelForCausalLM = AutoModelForCausalLM  # type: ignore[attr-defined]
    transformers.AutoTokenizer = AutoTokenizer  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "torch", torch)
    monkeypatch.setitem(sys.modules, "transformers", transformers)

    g = HFGenerator("some/model")
    assert calls == [("some/model", {"torch_dtype": "float32-dtype"})]
    assert g.device == "cpu" and g.tokenizer.padding_side == "left"
    HFGenerator("other", dtype="bfloat16")
    assert calls[-1] == ("other", {"torch_dtype": "bfloat16-dtype"})
