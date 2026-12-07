"""Phase 1.5 terminal-path scenarios with a synthetic Ollama transport."""

import json

import pytest

from friday import app, brain
from friday.cognition import SessionContext, TurnKind, get_core
from friday.macos.registry import ActionResult


@pytest.fixture
def requests_sent(monkeypatch):
    sent = []

    class Reply:
        def raise_for_status(self):
            pass

        def iter_lines(self):
            yield b'{"message":{"content":"Synthetic fixture answer."},"done":true}'

        def close(self):
            pass

    def post(_url, *, json, **_kwargs):
        sent.append(json["messages"][-1]["content"])
        return Reply()

    monkeypatch.setattr(brain, "LLM_PROVIDER", "auto")
    monkeypatch.setattr(brain, "post_to_local_ollama", post)
    monkeypatch.setattr(brain, "_ask_cloud", lambda *_args: pytest.fail("Hosted inference used"))
    monkeypatch.setattr(brain, "get_policy_hints", lambda _prompt: "")
    return sent


@pytest.mark.parametrize(
    ("prompt", "carries_context"),
    [
        ("Why?", True),
        ("How so?", True),
        ("Continue", True),
        ("Go on", True),
        ("Tell me more", True),
        ("Give me another example", True),
        ("Can you elaborate?", True),
        ("What makes it useful?", True),
        ("Can you compare them?", True),
        ("Could you describe the latter?", True),
        ("What about the first one?", True),
        ("Please make that shorter", True),
        ("Actually, use a concrete example", True),
        ("I meant a diagram", True),
        ("Correction: use two paragraphs", True),
        ("Could you explain it and give an example?", True),
        ("New topic: can you explain it?", False),
        ("Unrelated question: how could they improve?", False),
        ("On another note, tell me about origami", False),
        ("Describe an imaginary coastal town", False),
        ("Write a short poem about winter", False),
        ("Why does the moon shine?", False),
    ],
)
def test_english_session_routes_one_model_request_per_turn(
    prompt, carries_context, requests_sent, monkeypatch
):
    first = "Describe two fictional transit plans"
    inputs = iter((first, prompt, "exit"))
    monkeypatch.setattr("builtins.input", lambda _prefix: next(inputs))
    app._run_session(False, lambda *_args: None, None, 30, "en", False)

    assert requests_sent[0] == first
    assert len(requests_sent) == 2
    if carries_context:
        envelope = json.loads(requests_sent[1])
        assert envelope["current_request"] == prompt
        assert first in envelope["earlier_conversation"]
    else:
        assert requests_sent[1] == prompt


@pytest.mark.parametrize(
    "prompt",
    ["Open it", "Could you delete that?", "Don't open Safari",
     "What if I open Safari?", '"Open Safari"',
     "Open Safari and then delete that", "Calculate 4+6 and open Safari"],
)
def test_context_never_authorizes_actions(prompt, requests_sent, monkeypatch):
    monkeypatch.setattr(app, "route_macos_intent", lambda *_args: pytest.fail("Action routed"))
    core = get_core()
    result = core.process_turn(prompt, SessionContext(conversation_history=[("Name an app", "Safari")]))
    assert result.kind == TurnKind.RESPOND
    assert result.effects.set_pending is None
    assert requests_sent == []


def test_contextual_request_stays_local_on_transport_failure(monkeypatch, requests_sent):
    def unavailable(*_args, **_kwargs):
        raise ConnectionError

    monkeypatch.setattr(brain, "post_to_local_ollama", unavailable)
    result = "".join(brain.ask_friday_stream("Why?", local_context="Synthetic earlier reply"))
    assert result == brain.PROVIDER_UNAVAILABLE


def test_session_never_reaches_back_across_topic_change(requests_sent, monkeypatch):
    inputs = iter(("Describe two transit plans", "New topic: explain cloud formation",
                   "Why does that happen?", "exit"))
    monkeypatch.setattr("builtins.input", lambda _prefix: next(inputs))
    app._run_session(False, lambda *_args: None, None, 30, "en", False)

    assert len(requests_sent) == 3
    assert requests_sent[1] == "New topic: explain cloud formation"
    context = json.loads(requests_sent[2])["earlier_conversation"]
    assert "cloud formation" in context
    assert "transit plans" not in context


def test_indirect_action_routes_only_explicit_current_target(requests_sent, monkeypatch):
    routed = []

    def route(command, **kwargs):
        routed.append(command)
        return True, object()

    monkeypatch.setattr(app, "route_macos_intent", route)
    monkeypatch.setattr(app, "format_action_result", lambda _result: "Fixture launch")
    session = SessionContext(conversation_history=[("Discuss an example app", "Calculator")])
    result = get_core().process_turn("Could you open Safari?", session)
    assert result.response == "Fixture launch"
    assert routed == ["open Safari"]
    assert not requests_sent


def test_close_command_is_never_rewritten_as_launch(requests_sent, monkeypatch):
    routed = []

    def route(command, **kwargs):
        routed.append(command)
        return True, ActionResult(success=True)

    monkeypatch.setattr(app, "route_macos_intent", route)
    monkeypatch.setattr(app, "format_action_result", lambda _result: "Fixture close")
    assert get_core().process_turn("close Safari", SessionContext()).response == "Fixture close"
    assert routed == ["close Safari"]
    assert not requests_sent
