"""Pagina web del dimostratore (P7.d), con Streamlit (extra ``[demo]``).

Si avvia con ``multimark-demo web`` (``streamlit run`` su ``127.0.0.1:8765``). Tutto il calcolo è in
``multimark.cli.demo`` (``mark_code``, ``verify_code``, ``side_by_side``, ``diff_html``): qui c'è
solo la parte Streamlit. Streamlit si importa solo in questo file, quindi la libreria e wm-bench
non ne dipendono.

- La chiave si legge solo lato server, una volta (``st.cache_resource``), dal file indicato da
  ``multimark-demo web --key-file`` (variabile ``MULTIMARK_DEMO_KEY_FILE``) o dalla variabile
  d'ambiente della chiave (``MULTIMARK_KEY`` o ``--key-env``). Non va mai in ``st.session_state``,
  non si mostra e non si stampa: ``ServerKey`` la nasconde anche in ``repr``.
- ``st.session_state`` tiene solo codice originale, codice marcato e ultimi risultati (che non
  contengono la chiave).
- Nessuna risorsa esterna: niente font, immagini o icone da URL (niente emoji, che Streamlit
  scaricherebbe come favicon).
- Riquadro «Attacco» fra inserimento e verifica: attacchi deterministici ricopiati dal benchmark
  (``demo_attacks.py``, seme fisso ``DEMO_SEED``) applicati uno dopo l'altro al codice del
  riquadro modificabile, e la ri-marcatura T3.1 con una seconda chiave casuale tenuta solo nella
  memoria del server (``load_remark_key``), mai mostrata né messa in ``st.session_state``.
"""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import streamlit as st

from multimark.cli import demo
from multimark.cli import demo_attacks as da


@dataclass(frozen=True)
class ServerKey:
    """Chiave tenuta solo nella memoria del server; ``repr`` non la mostra."""

    value: int = field(repr=False)

    def __repr__(self) -> str:
        return "ServerKey(<hidden>)"

    __str__ = __repr__


@dataclass(frozen=True)
class Resources:
    presets: dict[str, demo.Preset]
    key: Optional[ServerKey]
    key_error: Optional[str]


@st.cache_resource(show_spinner=False)
def load_resources(key_file: Optional[str], key_env: str) -> Resources:
    """Preimpostazioni congelate e chiave, caricate una sola volta per processo."""
    try:
        key = demo.read_key(Path(key_file) if key_file else None, key_env)
    except demo.DemoError as exc:
        return Resources(dict(demo.PRESETS), None, str(exc))
    return Resources(dict(demo.PRESETS), ServerKey(key), None)


@st.cache_resource(show_spinner=False)
def load_remark_key() -> ServerKey:
    """Seconda chiave della ri-marcatura (T3.1): casuale, una per processo, solo in memoria."""
    return ServerKey(secrets.randbits(64))


STATUS_TEXT = {
    da.APPLIED: "attack applied",
    da.UNCHANGED: "no change (the attack finds nothing to change)",
    da.NOT_APPLICABLE: "attack not applicable to this code",
    da.TOOL_ERROR: "attack failed: the code is left unchanged",
}


def _params_text(result: da.AttackResult) -> str:
    return ", ".join(f"{k}={v}" for k, v in result.params.items())


def _attack_box(preset: str) -> None:
    st.subheader("Attack")
    st.caption(da.ATTACK_NOTE)
    missing = {i: da.unavailable(i) for i in da.ATTACKS}
    aid = st.selectbox(
        "Attack", list(da.ATTACKS), key="attack_id",
        format_func=lambda i: da.ATTACKS[i].label + (f" ({missing[i]})" if missing[i] else ""),
    )  # fmt: skip
    spec = da.ATTACKS[aid]
    hint = missing[aid]
    if hint:
        st.info(f"Attack disabled: {hint}")
    params: dict[str, object] = {}
    for col, p in zip(st.columns(max(len(spec.params), 1)), spec.params):
        wkey = f"atk_{aid}_{p.name}"
        if p.choices:
            choices = list(p.choices)
            params[p.name] = col.selectbox(p.label, choices, index=choices.index(p.default),
                                           key=wkey, disabled=bool(hint))  # fmt: skip
        else:
            params[p.name] = col.text_input(p.label, value=str(p.default), key=wkey)
    if aid == da.REMARK_ID:
        st.caption("Same preset, second random key kept only on the server.")
    else:
        st.caption(f"Fixed attack seed: {da.DEMO_SEED} (from wm-bench: {spec.source})")
    mark = st.session_state.get("mark")
    has_code = bool(str(st.session_state.get("marked_edit") or "").strip())
    c1, c2 = st.columns(2)
    apply = c1.button("Apply attack", key="attack_btn", disabled=not has_code or bool(hint))
    restore = c2.button("Restore marked code", key="restore_btn",
                        disabled=mark is None or mark.code is None)  # fmt: skip
    if apply:
        before = str(st.session_state.get("marked_edit") or "")
        try:
            if aid == da.REMARK_ID:
                bits = demo.parse_hex_message(str(params["message_hex"]))
                result = da.remark(before, bits, load_remark_key().value, preset)
            else:
                result = da.apply_attack(aid, before, params)
        except demo.DemoError as exc:
            st.warning(f"Invalid parameter: {exc}.")
        except Exception as exc:  # avviso leggibile, mai una traccia
            st.warning(f"Attack failed: {type(exc).__name__}: {exc}")
        else:
            st.session_state["attack_last"] = (before, result)
            st.session_state["attacks"] = [*st.session_state.get("attacks", []), result]
            st.session_state["marked_edit"] = result.code
            st.session_state.pop("verify", None)
    if restore and mark is not None and mark.code is not None:
        st.session_state["marked_edit"] = mark.code
        for k in ("attack_last", "attacks", "verify"):
            st.session_state.pop(k, None)
    last = st.session_state.get("attack_last")
    if last is not None:
        before, result = last
        text = f"{result.attack_id} ({_params_text(result)}): {STATUS_TEXT[result.status]}"
        error = result.detail.get("error") or result.detail.get("reason")
        if error:
            text += f" ({error})"
        if result.status == da.TOOL_ERROR:
            st.warning(text)
        else:
            st.info(text)
        tool, version = result.detail.get("tool"), result.detail.get("version")
        if tool and version and version != result.detail.get("pinned"):
            st.caption(f"{tool} {version} installed; the benchmark uses "
                       f"{result.detail.get('pinned')}: the result may differ.")  # fmt: skip
        if result.parses:
            st.success("The attacked code is still valid Python.")
        else:
            st.error("The attacked code is no longer valid Python.")
        rows = demo.side_by_side(before, result.code)
        left, right = st.columns(2)
        left.markdown("**Before the attack**")
        left.markdown(demo.diff_html(rows, "left"), unsafe_allow_html=True)
        right.markdown("**After the attack**")
        right.markdown(demo.diff_html(rows, "right"), unsafe_allow_html=True)
    history = st.session_state.get("attacks") or []
    if history:
        st.markdown("**Attacks applied, in order**")
        st.markdown("\n".join(
            f"{i}. {r.attack_id} ({_params_text(r)}): {r.status}"
            + ("" if r.parses else ", no longer valid Python")
            for i, r in enumerate(history, 1)
        ))  # fmt: skip


def _on_upload() -> None:
    up = st.session_state.get("upload")
    if up is not None:
        st.session_state["original_input"] = up.getvalue().decode("utf-8-sig", errors="replace")
        st.session_state["filename"] = up.name


def _sidebar(res: Resources) -> tuple[str, str, Optional[str]]:
    sb = st.sidebar
    sb.header("Configuration")
    preset = sb.selectbox(
        "Preset (frozen in P6)",
        list(res.presets),
        index=list(res.presets).index("multimark_prudent"),
        key="preset",
    )
    p = res.presets[preset]
    sb.caption(f"method {p.method}, config_hash {p.config_hash}")
    model = sb.selectbox("Model for the threshold", list(demo.MODELS), key="model")
    sb.caption(f"frozen threshold τ = {p.thresholds[model]:.4f}")
    sb.selectbox("Language", ["Python"], disabled=True, key="language",
                 help="The method marks Python code only.")  # fmt: skip
    text = sb.text_input("Message (hex, 24 bits)", value="ABCDEF", key="message_hex")
    try:
        message: Optional[str] = demo.parse_hex_message(text)
        sb.caption(f"bits: {message}")
    except demo.DemoError as exc:
        sb.warning(f"Invalid message: {exc}.")
        message = None
    return preset, model, message


def _show_mark(outcome: demo.MarkOutcome) -> None:
    if outcome.code is None:
        st.warning(demo.explain(outcome.reason))
        return
    c1, c2, c3 = st.columns(3)
    c1.metric("Sites found", outcome.n_sites)
    c2.metric("Bits embedded", f"{outcome.n_sites} / {outcome.codeword_length}")
    c3.metric("Variables renamed", outcome.n_renamed)
    if outcome.status == "PARTIAL":
        st.info(
            f"Partial embedding: {outcome.n_sites} of {outcome.codeword_length} codeword bits. "
            "The mark is still detectable; decoding the message may stay ambiguous."
        )
    if outcome.by_channel:
        st.caption(
            "Sites per channel: " + ", ".join(f"{c} {n}" for c, n in outcome.by_channel.items())
        )
    rows = demo.side_by_side(st.session_state.get("original", ""), outcome.code)
    left, right = st.columns(2)
    left.markdown("**Original**")
    left.markdown(demo.diff_html(rows, "left"), unsafe_allow_html=True)
    right.markdown("**Marked**")
    right.markdown(demo.diff_html(rows, "right"), unsafe_allow_html=True)
    stem = Path(st.session_state.get("filename") or "code.py").stem
    st.download_button(
        "Download the marked file",
        data=outcome.code.encode("utf-8"),
        file_name=f"{stem}{demo.MARKED_SUFFIX}.py",
        mime="text/x-python",
        key="download",
    )


def _show_verify(outcome: demo.VerifyOutcome) -> None:
    if outcome.status != "OK":
        st.warning(demo.explain(outcome.reason))
        return
    if outcome.detected:
        st.success("Watermark detected.")
    else:
        st.error("Watermark not detected.")
    if outcome.score is not None and outcome.threshold is not None:
        c1, c2, c3 = st.columns(3)
        margin = outcome.score - outcome.threshold
        c1.metric("Score", f"{outcome.score:.3f}", delta=f"{margin:+.3f} vs threshold")
        c2.metric(f"Frozen threshold ({outcome.model})", f"{outcome.threshold:.3f}")
        c3.metric("Sites read", outcome.n_votes)
    expected = demo.bits_hex(outcome.expected) if outcome.expected else "—"
    decoded = demo.bits_hex(outcome.decoded) if outcome.decoded else "none"
    st.markdown(
        f"- Expected message: `{expected}`\n"
        f"- Extracted message: `{decoded}` (decoding {outcome.decode_status}, "
        f"{outcome.n_erasures} erased bits)\n"
        f"- Message bits correct: {outcome.bits_correct} / {demo.MESSAGE_BITS}"
    )


def page() -> None:
    st.set_page_config(page_title="MultiMark demonstrator", layout="wide")
    res = load_resources(os.environ.get(demo.WEB_KEY_FILE_ENV),
                         os.environ.get(demo.WEB_KEY_ENV_ENV, demo.DEFAULT_KEY_ENV))  # fmt: skip
    st.title("MultiMark: post-hoc multi-bit watermarking for Python code")
    if res.key is None:
        st.warning(f"Key not available on the server: {res.key_error}. Start the page with "
                   "`multimark-demo web --key-file FILE` or set MULTIMARK_KEY.")  # fmt: skip
        return
    key = res.key.value
    preset, model, message = _sidebar(res)

    st.file_uploader("Upload a Python file", type=["py"], key="upload", on_change=_on_upload)
    original = st.text_area("Original code", height=260, key="original_input")
    if st.button("Embed watermark", key="mark_btn", disabled=message is None, type="primary"):
        try:
            outcome = demo.mark_code(original, message or "", key, preset)
        except Exception as exc:  # avviso leggibile, mai una traccia
            st.session_state.pop("mark", None)
            st.warning(f"Embedding failed: {type(exc).__name__}: {exc}")
        else:
            st.session_state["original"] = demo.strip_bom(original)
            st.session_state["mark"] = outcome
            st.session_state["marked_edit"] = outcome.code or ""
            for k in ("verify", "attack_last", "attacks"):
                st.session_state.pop(k, None)
    if "mark" in st.session_state:
        _show_mark(st.session_state["mark"])

    _attack_box(preset)

    st.subheader("Verify")
    marked = st.text_area(
        "Code to verify (editable; after an attack it is the attacked code)",
        height=260,
        key="marked_edit",
    )
    if st.button("Verify", key="verify_btn", disabled=message is None):
        try:
            st.session_state["verify"] = demo.verify_code(marked, key, preset, model, message)
        except Exception as exc:
            st.session_state.pop("verify", None)
            st.warning(f"Verification failed: {type(exc).__name__}: {exc}")
    if "verify" in st.session_state:
        _show_verify(st.session_state["verify"])


page()
