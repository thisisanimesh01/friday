"""Exercise the production desktop follow-up route with synthetic observations."""

import json
import os
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from friday.cognition.contracts import SessionContext
from friday.cognition.core import CognitiveCore
from friday.macos import desktop_context
from friday.macos.router import classify_context_query


@pytest.fixture
def observer(monkeypatch, tmp_path):
    binary = tmp_path / "synthetic-observer"
    binary.touch(mode=0o700)
    monkeypatch.setattr(desktop_context, "get_desktop_context_helper_path", lambda: binary)
    state = SimpleNamespace(calls=[], width=300, app=1, window=1, status=None, displays=2, offset=0, bad_nonce=False)

    class Observer:
        def __init__(self):
            source, sink = os.pipe()
            self.stdout = os.fdopen(source, "rb", buffering=0)
            self._output = os.fdopen(sink, "wb", buffering=0)
            self.stdin = SimpleNamespace(write=self.send, close=self._output.close)
            self.reference = None

        def poll(self):
            return None

        def wait(self, timeout=None):
            return 0

        def send(self, wire):
            mode, scope, nonce = wire.decode("ascii").strip().split()
            state.calls.append((mode, scope, nonce))
            status = state.status or "success"
            window = state.window if scope != "app" else None
            if mode == "follow":
                if not self.reference:
                    status = "missing_reference"
                elif self.reference[0] != state.app or self.reference[1] not in (None, window):
                    status = "changed_reference"
            self.reference = (state.app, window) if status == "success" else None
            data = dict(version=1, nonce="wrong" if state.bad_nonce else nonce, scope=scope, status=status)
            if status == "success":
                bundle = "com.apple.calculator" if state.app == 1 else "com.apple.TextEdit"
                data.update(bundle=bundle, pid=state.app)
                if window is not None:
                    data["window"] = dict(owner_pid=state.app, x=100 - state.width / 2 + state.offset, y=0,
                                          width=state.width, height=400)
                    if scope != "associated":
                        data["window"].update(fullscreen=False, minimized=False)
                if scope == "associated":
                    data["displays"] = [
                        dict(id=index, primary=index == 1, x=(index - 1) * 100, y=0,
                             width=100, height=600, pixel_width=200, pixel_height=1200)
                        for index in range(1, state.displays + 1)
                    ]
            self._output.write(json.dumps(data).encode("ascii") + b"\n")
            return len(wire)

    def launch(argv, **kwargs):
        assert argv == [str(binary), "--observe-session"]
        assert kwargs["stdin"] == kwargs["stdout"] == desktop_context.subprocess.PIPE
        return Observer()

    monkeypatch.setattr(
        desktop_context, "subprocess",
        SimpleNamespace(Popen=launch, PIPE=-1, DEVNULL=-3, TimeoutExpired=desktop_context.subprocess.TimeoutExpired),
    )
    return state


@pytest.fixture
def turn():
    session = SessionContext(desktop_session=desktop_context.DesktopSession())
    core = CognitiveCore()
    try:
        yield lambda text: core.process_turn(text, session)
    finally:
        session.desktop_session.close()


def test_live_typed_entry_uses_fresh_scoped_observations(observer, monkeypatch, capsys):
    from friday import app, model_residency

    monkeypatch.setattr(model_residency, "get_residency_manager", lambda: Mock())
    monkeypatch.setattr(app, "load_plugins", lambda: None)
    monkeypatch.setattr(app, "ask_friday_stream", Mock(side_effect=AssertionError("Model called")))
    persist = Mock()
    layouts = Mock(return_value={"status": "success", "displays": [
        {"number": 1, "primary": True, "pixel_width": 1000, "pixel_height": 800},
    ]})
    monkeypatch.setattr(desktop_context, "observe_desktop_context", layouts)
    conversation = iter([
        "Which application am I using?", "Show me current display information", "Is it fullscreen?", "What are its dimensions?",
        "How large is it?", "What about it?", "Which monitor hosts it?", "exit",
    ])

    def next_input(_):
        phrase = next(conversation)
        if phrase == "How large is it?":
            observer.width = 80
        return phrase

    monkeypatch.setattr("builtins.input", next_input)
    app._run_session(False, persist, None, 10, "auto", False)
    output = capsys.readouterr().out
    assert "foreground app is Calculator" in output
    assert "Active displays: 1" in output
    layouts.assert_called_once_with("displays")
    assert "Fullscreen state is no" in output
    assert "300 × 400 points" in output
    assert "80 × 400 points" in output
    assert "Which desktop detail" in output
    assert "couldn’t verify a unique" in output
    assert [scope for _, scope, _ in observer.calls] == ["app", "window", "window", "window", "associated"]
    assert len({nonce for _, _, nonce in observer.calls}) == len(observer.calls)
    assert all(prompt == "exit" for prompt, _ in (call.args for call in persist.call_args_list))


@pytest.mark.parametrize("attribute", ["app", "window"])
def test_identity_changes_invalidate_the_reference(observer, turn, attribute):
    assert "focused window" in turn("Tell me about this window").response
    setattr(observer, attribute, 2)
    assert "changed" in turn("Is it fullscreen?").response
    assert "Which app or window" in turn("Its size?").response
    expected = "TextEdit" if attribute == "app" else "Calculator"
    assert expected in turn("Which application am I using?").response
    assert "points" in turn("What is its size?").response


def test_missing_ambiguous_expired_and_topic_change(observer, turn, monkeypatch):
    clock = [40.0]
    monkeypatch.setattr(desktop_context.time, "monotonic", lambda: clock[0])
    assert "Which app or window" in turn("Is it minimized?").response
    assert "Which desktop detail" in turn("What about it?").response
    assert not observer.calls
    turn("Which application am I using?")
    clock[0] += 61
    assert "expired" in turn("What is its size?").response
    assert len(observer.calls) == 1
    turn("Which application am I using?")
    turn("Explain a rainbow.")
    assert "Which app or window" in turn("Is it minimized?").response


@pytest.mark.parametrize(("status", "message"), [
    ("missing_permission", "Accessibility permission"),
    ("protected_application", "restricted"),
    ("unsupported_metadata", "outside the supported scope"),
    ("stale_context", "changed during verification"),
])
def test_native_refusals_are_local_and_invalidate(observer, turn, status, message):
    turn("Which application am I using?")
    observer.status = status
    result = turn("Ye fullscreen hai?")
    assert message in result.response
    assert result.effects.local_only and not result.record and result.effects.public_speech is None
    assert "Which app or window" in turn("What is its size?").response


@pytest.mark.parametrize(("width", "displays", "offset", "expected"), [
    (80, 1, 0, "display 1"),
    (80, 2, 20, "display 2"),
    (80, 2, 0, "couldn’t verify a unique"),
    (80, 2, 300, "couldn’t verify a unique"),
    (0, 2, 0, "couldn’t verify desktop context"),
    (80, 0, 0, "unavailable"),
])
def test_display_followup_requires_valid_geometry_and_unique_overlap(observer, turn, width, displays, offset, expected):
    turn("Which application am I using?")
    observer.width, observer.displays, observer.offset = width, displays, offset
    assert expected in turn("यह किस डिस्प्ले पर है?").response


def test_replayed_nonce_is_rejected(observer, turn):
    turn("Which application am I using?")
    observer.bad_nonce = True
    assert "changed during verification" in turn("इसका आकार क्या है?").response
    assert "Which app or window" in turn("Its size?").response


@pytest.mark.parametrize("text", [
    'Explain "Is it fullscreen?"', "If it were fullscreen, what would happen?",
    "Don't check if it is fullscreen", "How do I minimize this window?",
])
def test_non_observation_phrases_never_open_observer(observer, turn, text):
    turn(text)
    assert not observer.calls


@pytest.mark.parametrize(("text", "scope"), [
    ("Friday, can you check whether this window is pinned?", "unsupported"),
    ("Is window ka size kya hai?", "size"),
    ("Ye kis display par hai?", "follow_associated"),
    ("Which monitor contains it?", "follow_associated"),
    ("Show me current display information", "displays"),
])
def test_held_out_routes(text, scope):
    assert classify_context_query(text)[1] == scope


def test_voice_pipeline_keeps_details_out_of_history_and_tts(observer, monkeypatch):
    from friday.audio.speech_pipeline import MultilingualSpeechPipeline

    session = SessionContext()
    stt = Mock()
    tts = Mock()
    tts.synthesize.return_value = None
    stt.transcribe_pcm16.side_effect = [
        SimpleNamespace(text="Which application am I using?", confidence=0.99, language="en"),
        SimpleNamespace(text="Ye fullscreen hai?", confidence=0.62, language="hi"),
        SimpleNamespace(text="इसका आकार क्या है?", confidence=0.98, language="hi"),
    ]
    pipeline = MultilingualSpeechPipeline(stt_engine=stt, tts=tts)
    try:
        initial, unclear, followup = (pipeline.process(b"synthetic", session=session) for _ in range(3))
        assert "Calculator" in initial.response_text
        assert unclear.reason == "uncertain"
        assert "300 × 400 points" in followup.response_text
        assert session.conversation_history == [] and session.last_input is None
        assert len(observer.calls) == 2
        assert [call.args[0] for call in tts.synthesize.call_args_list] == [
            "I’ve shown which app is active.",
            "The window dimensions are in the terminal.",
        ]
        assert initial.model_calls == followup.model_calls == 0
    finally:
        session.desktop_session.close()


def test_simulation_and_unsupported_queries_do_not_observe(observer):
    core = CognitiveCore()
    session = SessionContext(desktop_session=desktop_context.DesktopSession())
    preview = core.process_turn("Its size?", session, dry_run=True)
    assert "No desktop metadata was read" in preview.response
    unsupported = core.process_turn("Is this window pinned?", session)
    assert unsupported.effects.local_only and "outside the supported scope" in unsupported.response
    assert not observer.calls
