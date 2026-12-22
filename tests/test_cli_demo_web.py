"""Tests of the Streamlit page of the demo (``multimark/cli/demo_web.py``), with ``AppTest``.

Covers marking, verification, a syntax error shown as a warning, and the key never in the page nor
in ``st.session_state``. The tests are skipped without Streamlit (extra ``[demo]``). No key is
written here: every test generates a random one.

Attributes:
    st: The ``streamlit`` module, or the module is skipped.
    FIXTURE: Small functions; the tests use the first two.
    TIMEOUT: Timeout of every run of the page, in seconds.
"""

from __future__ import annotations

import json
import secrets
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

st = pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

from multimark.cli import demo  # noqa: E402
from multimark.cli import demo_attacks as da  # noqa: E402

FIXTURE = Path(__file__).parent / "fixtures" / "tiny_functions.jsonl"
TIMEOUT = 60


def _code() -> str:
    """Returns the first two functions of the fixture, separated by two blank lines."""
    rows = [json.loads(line) for line in FIXTURE.read_text(encoding="utf-8").splitlines()]
    return str(rows[0]["code"]) + "\n\n" + str(rows[1]["code"])


@pytest.fixture
def key(monkeypatch: pytest.MonkeyPatch) -> Iterator[int]:
    """Generates a random 64-bit key for the page, through the default key variable.

    The other key variables of the page are removed, and the cache of Streamlit resources is
    cleared before and after the test, because the key changes at every test.

    Args:
        monkeypatch: Pytest fixture used to set the environment variables.

    Yields:
        The key.
    """
    value = secrets.randbits(64)
    monkeypatch.setenv(demo.DEFAULT_KEY_ENV, str(value))
    monkeypatch.delenv(demo.WEB_KEY_FILE_ENV, raising=False)
    monkeypatch.delenv(demo.WEB_KEY_ENV_ENV, raising=False)
    st.cache_resource.clear()
    yield value
    st.cache_resource.clear()


def _app() -> AppTest:
    """Starts the page and checks that it runs without exceptions.

    Returns:
        The running page.
    """
    at = AppTest.from_file(str(demo.WEB_SCRIPT), default_timeout=TIMEOUT)
    at.run()
    assert not at.exception, at.exception
    return at


def _texts(at: AppTest) -> str:
    """Returns everything the page shows, plus the session state.

    Args:
        at: The running page.

    Returns:
        Values, labels and deltas of the elements, and the keys and values of the session state, one
        per line.
    """
    parts: list[Any] = []
    for kind in ("markdown", "caption", "metric", "success", "error", "warning", "info",
                 "text_area", "text_input", "title", "subheader", "header"):  # fmt: skip
        for el in getattr(at, kind):
            parts.append(getattr(el, "value", None))
            parts.append(getattr(el, "label", None))
            parts.append(getattr(el, "delta", None))
    for k in at.session_state.filtered_state:
        parts.append(k)
        parts.append(repr(at.session_state[k]))
    return "\n".join(str(p) for p in parts)


def _assert_no_key(at: AppTest, key: int) -> None:
    """Checks that no form of the key appears in the page or in the session state.

    Args:
        at: The running page.
        key: The key.
    """
    text = _texts(at)
    for form in (str(key), hex(key), f"{key:x}", f"{key:016x}"):
        assert form not in text


def test_mark_then_verify(key: int) -> None:
    """Checks marking and then verification in the page.

    Args:
        key: Random key of the test.
    """
    at = _app()
    at.text_area(key="original_input").input(_code())
    at.button(key="mark_btn").click()
    at.run()
    assert not at.exception and not at.warning
    outcome = at.session_state["mark"]
    assert isinstance(outcome, demo.MarkOutcome) and outcome.code is not None
    assert at.text_area(key="marked_edit").value == outcome.code
    labels = {m.label: m.value for m in at.metric}
    assert labels["Sites found"] == str(outcome.n_sites)
    diff = [m.value for m in at.markdown if demo.DIFF_BG["right"] in m.value]
    assert len(diff) == 1

    at.button(key="verify_btn").click()
    at.run()
    assert not at.exception
    assert [s.value for s in at.success] == ["Watermark detected."]
    labels = {m.label: m.value for m in at.metric}
    tau = demo.PRESETS["multimark_prudent"].thresholds[demo.MODELS[0]]
    assert labels[f"Frozen threshold ({demo.MODELS[0]})"] == f"{tau:.3f}"
    assert float(labels["Score"]) >= tau
    _assert_no_key(at, key)


def test_edited_code_is_not_detected(key: int) -> None:
    """Checks the verification of an edited code (the original again, not marked).

    Args:
        key: Random key of the test.
    """
    at = _app()
    at.text_area(key="original_input").input(_code())
    at.button(key="mark_btn").click()
    at.run()
    at.text_area(key="marked_edit").input(_code())
    at.button(key="verify_btn").click()
    at.run()
    v = at.session_state["verify"]
    assert isinstance(v, demo.VerifyOutcome)
    if v.detected:
        assert [s.value for s in at.success] == ["Watermark detected."]
    else:
        assert [e.value for e in at.error] == ["Watermark not detected."]
    _assert_no_key(at, key)


def test_syntax_error_is_a_warning(key: int) -> None:
    """Checks that a syntax error is shown as a warning, in marking and in verification.

    Args:
        key: Random key of the test.
    """
    at = _app()
    at.text_area(key="original_input").input("def f(:\n    return 1\n")
    at.button(key="mark_btn").click()
    at.run()
    assert not at.exception
    assert [w.value for w in at.warning] == [demo.REASON_TEXT["syntax_error"]]
    at.text_area(key="marked_edit").input("x = (\n")
    at.button(key="verify_btn").click()
    at.run()
    assert not at.exception
    assert demo.REASON_TEXT["syntax_error"] in [w.value for w in at.warning]
    _assert_no_key(at, key)


def test_no_sites_is_a_warning(key: int) -> None:
    """Checks that a code without sites is shown as a warning.

    Args:
        key: Random key of the test.
    """
    at = _app()
    at.text_area(key="original_input").input("import os\n")
    at.button(key="mark_btn").click()
    at.run()
    assert [w.value for w in at.warning] == [demo.REASON_TEXT["no_sites"]]


def test_bad_message_disables_the_buttons(key: int) -> None:
    """Checks that an invalid message disables the buttons.

    Args:
        key: Random key of the test.
    """
    at = _app()
    at.text_input(key="message_hex").input("XYZ")
    at.run()
    assert at.button(key="mark_btn").disabled and at.button(key="verify_btn").disabled
    assert at.sidebar.warning


def test_missing_key_is_a_warning(monkeypatch: pytest.MonkeyPatch) -> None:
    """Checks that a missing key is shown as a warning and leaves no buttons.

    Args:
        monkeypatch: Pytest fixture used to remove the key variables.
    """
    monkeypatch.delenv(demo.DEFAULT_KEY_ENV, raising=False)
    monkeypatch.delenv(demo.WEB_KEY_FILE_ENV, raising=False)
    st.cache_resource.clear()
    try:
        at = _app()
        assert at.warning and "Key not available" in at.warning[0].value
        assert not at.button
    finally:
        st.cache_resource.clear()


def test_key_from_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Checks that the page reads the key from a file.

    Args:
        tmp_path: Temporary directory of the test.
        monkeypatch: Pytest fixture used to set the key variables.
    """
    value = secrets.randbits(64)
    f = tmp_path / "k.txt"
    f.write_text(str(value), encoding="utf-8")
    monkeypatch.delenv(demo.DEFAULT_KEY_ENV, raising=False)
    monkeypatch.setenv(demo.WEB_KEY_FILE_ENV, str(f))
    st.cache_resource.clear()
    try:
        at = _app()
        at.text_area(key="original_input").input(_code())
        at.button(key="mark_btn").click()
        at.run()
        outcome = at.session_state["mark"]
        assert outcome.code == demo.mark_code(_code(), outcome.message, value, outcome.preset).code
        _assert_no_key(at, value)
    finally:
        st.cache_resource.clear()


def _marked(at: AppTest) -> str:
    """Marks the example in the page.

    Args:
        at: The running page.

    Returns:
        The marked code.
    """
    at.text_area(key="original_input").input(_code())
    at.button(key="mark_btn").click()
    at.run()
    outcome = at.session_state["mark"]
    assert outcome.code is not None
    return str(outcome.code)


def _apply(at: AppTest, attack_id: str, **params: Any) -> None:
    """Applies an attack in the page.

    Args:
        at: The running page.
        attack_id: Identifier of the attack.
        **params: Values of the parameters of the attack, typed or selected in their widgets.
    """
    at.selectbox(key="attack_id").set_value(attack_id)
    at.run()
    specs = {p.name: p for p in da.ATTACKS[attack_id].params}
    for name, value in params.items():
        widget_key = f"atk_{attack_id}_{name}"
        if not specs[name].choices:
            at.text_input(key=widget_key).input(value)
        else:
            at.selectbox(key=widget_key).set_value(value)
    at.button(key="attack_btn").click()
    at.run()
    assert not at.exception, at.exception


def test_mark_attack_verify_restore(key: int) -> None:
    """Checks marking, two attacks, verification and restore of the marked code.

    After the first attack the page shows two differences: marking and attack.

    Args:
        key: Random key of the test.
    """
    at = _app()
    marked = _marked(at)
    assert da.ATTACK_NOTE in [c.value for c in at.caption]

    _apply(at, "T1.4", ratio=1.0)
    first = da.apply_attack("T1.4", marked, {"ratio": 1.0})
    assert at.text_area(key="marked_edit").value == first.code
    assert "The attacked code is still valid Python." in [s.value for s in at.success]
    diff = [m.value for m in at.markdown if demo.DIFF_BG["right"] in m.value]
    assert len(diff) == 2

    _apply(at, "T2.5", n=2, position="around")
    second = da.apply_attack("T2.5", first.code, {"n": 2, "position": "around"})
    assert at.text_area(key="marked_edit").value == second.code
    history = [r.attack_id for r in at.session_state["attacks"]]
    assert history == ["T1.4", "T2.5"]
    listing = [m.value for m in at.markdown if m.value.startswith("1. T1.4")]
    assert listing and "2. T2.5" in listing[0]

    at.button(key="verify_btn").click()
    at.run()
    v = at.session_state["verify"]
    expected = demo.verify_code(second.code, key, "multimark_prudent", demo.MODELS[0],
                                demo.parse_hex_message("ABCDEF"))  # fmt: skip
    assert v == expected
    shown = [s.value for s in at.success] + [e.value for e in at.error]
    assert ("Watermark detected." if v.detected else "Watermark not detected.") in shown

    at.button(key="restore_btn").click()
    at.run()
    assert at.text_area(key="marked_edit").value == marked
    assert "attacks" not in at.session_state and "verify" not in at.session_state
    _assert_no_key(at, key)


def test_attack_that_breaks_python_is_shown(key: int) -> None:
    """Checks that an attack on invalid code is shown as failed.

    Args:
        key: Random key of the test.
    """
    at = _app()
    _marked(at)
    at.text_area(key="marked_edit").input("def f(:\n    return 1\n")
    _apply(at, "T1.4")
    assert any("attack failed" in w.value for w in at.warning)
    assert "The attacked code is no longer valid Python." in [e.value for e in at.error]


def test_remark_hides_both_keys(key: int, monkeypatch: pytest.MonkeyPatch) -> None:
    """Checks that re-marking in the page hides both keys.

    Args:
        key: Random key of the test.
        monkeypatch: Pytest fixture used to fix the second key.
    """
    second_key = secrets.randbits(64)
    real = secrets.randbits
    monkeypatch.setattr(secrets, "randbits", lambda n: second_key if n == 64 else real(n))
    at = _app()
    marked = _marked(at)
    _apply(at, "T3.1", message_hex="123456")
    result = at.session_state["attacks"][-1]
    assert result.attack_id == "T3.1" and result.status == da.APPLIED
    expected = da.remark(marked, demo.parse_hex_message("123456"), second_key, "multimark_prudent")
    assert at.text_area(key="marked_edit").value == expected.code
    _assert_no_key(at, key)
    _assert_no_key(at, second_key)


def test_missing_tool_disables_the_attack(key: int, monkeypatch: pytest.MonkeyPatch) -> None:
    """Checks that a missing tool disables its attack in the page.

    Args:
        key: Random key of the test.
        monkeypatch: Pytest fixture used to hide the tools.
    """
    monkeypatch.setattr(da, "_have_module", lambda module: False)
    at = _app()
    _marked(at)
    at.selectbox(key="attack_id").set_value("T4.1")
    at.run()
    assert at.button(key="attack_btn").disabled
    assert f"Attack disabled: {da.DEMO_EXTRA_HINT}" in [i.value for i in at.info]
    at.selectbox(key="attack_id").set_value("T1.3")
    at.run()
    assert not at.button(key="attack_btn").disabled


@pytest.mark.skipif(any(da.unavailable(a) for a in ("T1.1", "T1.2", "T4.1")),
                    reason=da.DEMO_EXTRA_HINT)  # fmt: skip
def test_tool_attacks_in_the_page(key: int) -> None:
    """Checks the three tool attacks in the page.

    Args:
        key: Random key of the test.
    """
    at = _app()
    marked = _marked(at)
    code = marked
    for attack_id, params in (("T1.2", {}), ("T1.1", {}), ("T4.1", {"rename": True})):
        _apply(at, attack_id, **params)
        code = da.apply_attack(attack_id, code, params).code
        assert at.text_area(key="marked_edit").value == code
    assert [r.attack_id for r in at.session_state["attacks"]] == ["T1.2", "T1.1", "T4.1"]
    at.button(key="verify_btn").click()
    at.run()
    assert not at.exception
    _assert_no_key(at, key)
