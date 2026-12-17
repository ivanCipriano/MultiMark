"""Neural proposer of the names (deviation MD31 from the MCSS paper).

Reference: §3.6.4 and point 1 of phase P3 of ``PIPELINE_metodo.md`` (the specification of the
method); MD31 is listed in ``docs/mcss_deviations.md``.

``NeuralProposer`` asks a chat model (default ``Qwen/Qwen2.5-Coder-0.5B-Instruct``) for a list
of alternative names for a variable. Rules:

- prompt of §3.6.4: a system message with the number of requested names (``N_CANDIDATES =
  16``, chosen by Ivan on 21 November for ``names.bits_per_name = 2``) and a user message with
  the code of the function, the variable highlighted as ``<<var_name>>`` and the line
  ``Variable to rename: var_name``;
- greedy decoding, ``MAX_NEW_TOKENS`` new tokens; only valid identifiers are kept (§3.6.4,
  ``names.valid_new_name`` against the names of the function), in the order of the model;
- the code of the prompt is the **normalized** one (``ast.unparse``: no comments or spacing),
  and the cache is per (normalized code, function, variable): for the same code read, the
  candidates are the same, call after call and worker after worker;
- the model is loaded only once, at the first request (``shared_proposer`` per worker);
- the fallback to ``StaticProposer`` is done by the embedding (``embed._choose_name``): if no
  neural candidate has the right bits, the static candidates are used for that name, and the
  log counts the name in ``n_names_neural_fallback``.

Reading does not use the model: the bit comes from the name (``names.name_bits``). ``torch``
and ``transformers`` are needed only by ``HFGenerator`` (extra ``[neural]``) and are imported
there.

Attributes:
    DEFAULT_MODEL: Hugging Face identifier of the default model.
    N_CANDIDATES: Names requested from the model per variable (§3.6.4 says 8; 16 for
        ``bits_per_name = 2``, MD31).
    MAX_NEW_TOKENS: Token budget of a generation; §3.6.4 sets 64 tokens for 8 names, and with
        16 names the budget doubles (MD31).
    SYSTEM_PROMPT: System message, with ``{k}`` for the number of names.
    CACHE_SIZE: Largest number of entries of the cache of a proposer.
    BATCH_SIZE: Prompts per call to the model (a code with more variables is split into
        consecutive batches).
    Messages: Chat messages ``[{"role": ..., "content": ...}, ...]``.
    Generator: Function from a batch of chat messages to one generated text per prompt.
"""

from __future__ import annotations

import ast
import json
import re
from collections import OrderedDict
from collections.abc import Sequence
from functools import lru_cache
from typing import Callable, Optional

from multimark._astindex import FUNCTION_TYPES, AstIndex, iter_preorder
from multimark.names import _scope_identifiers_of, name_sites, valid_new_name

DEFAULT_MODEL = "Qwen/Qwen2.5-Coder-0.5B-Instruct"
N_CANDIDATES = 16
MAX_NEW_TOKENS = 128
SYSTEM_PROMPT = (
    "You rename one variable in Python code. Answer with a JSON list of {k} alternative "
    "snake_case names, most natural first, no explanations."
)
CACHE_SIZE = 200_000
BATCH_SIZE = 32

Messages = list[dict[str, str]]
Generator = Callable[[Sequence[Messages]], list[str]]

_QUOTED = re.compile(r"[\"']([A-Za-z_][A-Za-z0-9_]*)[\"']")


def normalize_code(code: str) -> str:
    """Normalizes code for the cache key and the prompt.

    Args:
        code: Python source code.

    Returns:
        ``ast.unparse`` of the module.
    """
    return ast.unparse(ast.parse(code))


def _function_node(tree: ast.Module, function_name: str, var_name: str) -> Optional[ast.AST]:
    """Finds the function of a variable.

    Args:
        tree: The module.
        function_name: Name of the function; ``""`` for a module variable.
        var_name: Name of the variable.

    Returns:
        The first function ``function_name`` that uses ``var_name`` (as a name or a parameter),
        otherwise the first one with that name; ``None`` for module variables or if there is none.
    """
    if not function_name:
        return None
    first = None
    for node in iter_preorder(tree):
        if isinstance(node, FUNCTION_TYPES) and node.name == function_name:
            first = first or node
            for sub in ast.walk(node):
                if (isinstance(sub, ast.Name) and sub.id == var_name) or (
                    isinstance(sub, ast.arg) and sub.arg == var_name
                ):
                    return node
    return first


def _binds_locally(fn: ast.AST, var_name: str) -> bool:
    """Checks whether a function binds a name locally.

    Args:
        fn: A function or ``lambda`` node.
        var_name: The name.

    Returns:
        ``True`` if the function has a parameter ``var_name``, or stores or deletes ``var_name``
        without declaring it ``global`` or ``nonlocal``.
    """
    args = fn.args  # type: ignore[attr-defined]
    params = [*args.posonlyargs, *args.args, *args.kwonlyargs, args.vararg, args.kwarg]
    if any(a is not None and a.arg == var_name for a in params):
        return True
    body = fn.body if isinstance(fn.body, list) else [fn.body]  # type: ignore[attr-defined]
    stores = declared = False
    for stmt in body:
        for sub in ast.walk(stmt):
            if isinstance(sub, (ast.Global, ast.Nonlocal)) and var_name in sub.names:
                declared = True
            elif (
                isinstance(sub, ast.Name)
                and sub.id == var_name
                and not isinstance(sub.ctx, ast.Load)
            ):
                stores = True
    return stores and not declared


def _occurrences(scope: ast.AST, var_name: str, module: bool) -> list[ast.AST]:
    """Collects the occurrences of a variable in a scope.

    Args:
        scope: Function or module node.
        var_name: Name of the variable.
        module: ``True`` for a module variable: functions and ``lambda`` that bind their own local
            ``var_name`` are skipped, since that is another variable.

    Returns:
        The ``Name`` and parameter nodes named ``var_name``.
    """
    out: list[ast.AST] = []
    stack = [scope]
    while stack:
        node = stack.pop()
        if (
            module
            and isinstance(node, (*FUNCTION_TYPES, ast.Lambda))
            and _binds_locally(node, var_name)
        ):
            continue
        if (isinstance(node, ast.Name) and node.id == var_name) or (
            isinstance(node, ast.arg) and node.arg == var_name
        ):
            out.append(node)
        stack.extend(ast.iter_child_nodes(node))
    return out


def highlighted_source(normalized: str, function_name: str, var_name: str) -> str:
    """Returns the source of the function of a variable, with the variable highlighted.

    Args:
        normalized: Normalized code.
        function_name: Name of the function; ``""`` for a module variable.
        var_name: Name of the variable.

    Returns:
        The lines of the function (decorators included), or the whole module for a module
        variable, with each occurrence of the variable (``Name`` and parameters) written
        ``<<var_name>>``. Columns are UTF-8 byte offsets, as given by ``ast``.
    """
    tree = ast.parse(normalized)
    node = _function_node(tree, function_name, var_name)
    lines = normalized.split("\n")
    scope: ast.AST = tree
    first, last = 1, len(lines)
    if isinstance(node, FUNCTION_TYPES):
        scope = node
        first, last = node.lineno, node.end_lineno or node.lineno
        if node.decorator_list:
            first = min(first, *(d.lineno for d in node.decorator_list))
    spots: dict[int, list[int]] = {}
    for sub in _occurrences(scope, var_name, module=node is None):
        assert isinstance(sub, (ast.Name, ast.arg))
        spots.setdefault(sub.lineno, []).append(sub.col_offset)
    for lineno, cols in spots.items():
        raw = lines[lineno - 1].encode("utf-8")
        width = len(var_name.encode("utf-8"))
        for col in sorted(cols, reverse=True):
            raw = raw[:col] + b"<<" + raw[col : col + width] + b">>" + raw[col + width :]
        lines[lineno - 1] = raw.decode("utf-8")
    return "\n".join(lines[first - 1 : last])


def build_messages(normalized: str, function_name: str, var_name: str, k: int) -> Messages:
    """Builds the chat prompt of §3.6.4 for a variable.

    Args:
        normalized: Normalized code.
        function_name: Name of the function; ``""`` for a module variable.
        var_name: Name of the variable.
        k: Number of names requested.

    Returns:
        The system message and the user message.
    """
    source = highlighted_source(normalized, function_name, var_name)
    return [
        {"role": "system", "content": SYSTEM_PROMPT.format(k=k)},
        {"role": "user", "content": f"{source}\n\nVariable to rename: {var_name}"},
    ]


def parse_names(text: str) -> list[str]:
    """Extracts the names from the answer of the model.

    Args:
        text: Generated text.

    Returns:
        The strings of the first JSON list, if it can be read; otherwise (for example when the
        answer is truncated by ``MAX_NEW_TOKENS``) the quoted strings that are identifiers, in
        order.
    """
    start = text.find("[")
    if start >= 0:
        end = text.find("]", start)
        if end > start:
            try:
                data = json.loads(text[start : end + 1])
            except ValueError:
                data = None
            if isinstance(data, list):
                return [x for x in data if isinstance(x, str)]
    return _QUOTED.findall(text)


def batch_variables(normalized: str) -> list[tuple[str, str]]:
    """Lists all the possible name sites of a code, with the widest options.

    The options include parameters, module variables and one-letter names, so the set contains the
    sites of every configuration.

    Args:
        normalized: Normalized code.

    Returns:
        The sorted ``(function, variable)`` pairs.
    """
    index = AstIndex.from_code(normalized)
    sites = name_sites(index, include_params=True, module_level=True, single_letter="extend_all")
    return sorted({(s.unit.name, s.name) for s in sites})


class NeuralProposer:
    """Neural proposer of names (§3.6.4).

    Attributes:
        n_candidates: Size of the neural list; the embedding uses it instead of the static steps
            from 8 to 32 candidates.
        model: Identifier of the model.
        n_generated: Number of prompts sent to the model (answers from the cache do not count).
    """

    n_candidates = N_CANDIDATES

    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        generate: Optional[Generator] = None,
        n_candidates: int = N_CANDIDATES,
    ) -> None:
        """Initializes the proposer, without loading the model.

        Args:
            model: Identifier of the model.
            generate: Function that receives a batch of chat prompts and returns one text per
                prompt; by default ``HFGenerator(model)``, created at the first request.
            n_candidates: Number of names requested per variable.
        """
        self.model = model
        self.n_candidates = n_candidates
        self._generate = generate
        self._cache: OrderedDict[tuple[str, str, str], tuple[str, ...]] = OrderedDict()
        self.n_generated = 0

    @property
    def generator(self) -> Generator:
        """Generation function, creating ``HFGenerator(model)`` at the first use."""
        if self._generate is None:
            self._generate = HFGenerator(self.model)
        return self._generate

    def _raw(self, code: str, function_name: str, var_name: str) -> tuple[str, ...]:
        """Returns the raw names proposed by the model for a variable, with a cache.

        There is one batch per code: all the variables of the normalized code
        (``batch_variables``), in a fixed order. The batch depends only on the code, so the
        answer of the model to each prompt (padding included) also depends only on the code, not
        on key, message or configuration. A variable outside that set gets a prompt of its own.
        The answers of the whole batch are cached; the oldest entries are dropped beyond
        ``CACHE_SIZE``.

        Args:
            code: Python source code.
            function_name: Name of the function; ``""`` for a module variable.
            var_name: Name of the variable.

        Returns:
            The names parsed from the answer, in the order of the model.
        """
        normalized = normalize_code(code)
        key = (normalized, function_name, var_name)
        hit = self._cache.get(key)
        if hit is not None:
            self._cache.move_to_end(key)
            return hit
        wanted = batch_variables(normalized)
        if (function_name, var_name) not in wanted:
            wanted = [(function_name, var_name)]
        prompts = [build_messages(normalized, f, v, self.n_candidates) for f, v in wanted]
        texts: list[str] = []
        for i in range(0, len(prompts), BATCH_SIZE):
            texts += self.generator(prompts[i : i + BATCH_SIZE])
        self.n_generated += len(prompts)
        out: tuple[str, ...] = ()
        for (f, v), text in zip(wanted, texts):
            names = tuple(parse_names(text))
            self._cache[(normalized, f, v)] = names
            if (f, v) == (function_name, var_name):
                out = names
        while len(self._cache) > CACHE_SIZE:
            self._cache.popitem(last=False)
        return out

    def propose(self, code: str, function_name: str, var_name: str, k: int = 8) -> list[str]:
        """Proposes new names for a variable.

        As for ``StaticProposer``, the embedding repeats the full scope check.

        Args:
            code: Python source code.
            function_name: Name of the function; ``""`` for a module variable.
            var_name: Current name of the variable.
            k: Number of candidates requested.

        Returns:
            The first ``k`` valid names (§3.6.4) proposed by the model, without duplicates.
        """
        used = set(_scope_identifiers_of(code, function_name))
        out: list[str] = []
        for cand in self._raw(code, function_name, var_name):
            if cand not in out and valid_new_name(cand, var_name, used):
                out.append(cand)
            if len(out) == k:
                break
        return out


class HFGenerator:
    """Greedy generation with ``transformers`` (extra ``[neural]``).

    One batch of prompts per call, with left padding. For the same batch and machine the answer is
    the same; the batch is fixed by ``NeuralProposer`` from the code alone.

    Attributes:
        torch: The ``torch`` module, imported on construction.
        device: Device of the model.
        tokenizer: Tokenizer of the model.
        model: The causal language model, in evaluation mode.
    """

    def __init__(self, model: str, device: Optional[str] = None, dtype: str = "float32") -> None:
        """Loads the tokenizer and the model.

        The model is loaded with ``torch_dtype``, not ``dtype``: with transformers 4.46.3 (the
        ``posthoc`` environment of wm-bench) ``dtype`` reaches ``Qwen2ForCausalLM.__init__``
        and gives a ``TypeError``, while newer versions still accept ``torch_dtype`` (with a
        deprecation warning).

        Args:
            model: Identifier of the model.
            device: Device; ``"cuda"`` if available, otherwise ``"cpu"``, when ``None``.
            dtype: Name of the ``torch`` data type of the weights.
        """
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        self.torch = torch
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.tokenizer = AutoTokenizer.from_pretrained(model)
        self.model = AutoModelForCausalLM.from_pretrained(model, torch_dtype=getattr(torch, dtype))
        self.model.to(self.device).eval()
        self.tokenizer.padding_side = "left"
        if self.tokenizer.pad_token is None:
            self.tokenizer.pad_token = self.tokenizer.eos_token

    def __call__(self, batch: Sequence[Messages]) -> list[str]:
        """Generates one answer per prompt of a batch.

        Args:
            batch: Chat prompts.

        Returns:
            The generated texts, without the prompts and the special tokens.
        """
        if not batch:
            return []
        texts = [
            self.tokenizer.apply_chat_template(m, tokenize=False, add_generation_prompt=True)
            for m in batch
        ]
        enc = self.tokenizer(texts, return_tensors="pt", padding=True).to(self.device)
        with self.torch.inference_mode():
            gen = self.model.generate(
                **enc,
                do_sample=False,
                temperature=None,
                top_p=None,
                top_k=None,
                max_new_tokens=MAX_NEW_TOKENS,
                pad_token_id=self.tokenizer.pad_token_id,
            )
        new = gen[:, enc["input_ids"].shape[1] :]
        return self.tokenizer.batch_decode(new, skip_special_tokens=True)


@lru_cache(maxsize=4)
def shared_proposer(model: str = DEFAULT_MODEL) -> NeuralProposer:
    """Returns one ``NeuralProposer`` per model and per process (worker).

    Model and cache are shared by all the calls of ``embed`` in the worker.

    Args:
        model: Identifier of the model.

    Returns:
        The shared proposer.
    """
    return NeuralProposer(model)
