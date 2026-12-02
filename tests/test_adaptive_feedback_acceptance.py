import json

import pytest

from friday import adaptive_policy as policy
from friday.security import privacy_guard


@pytest.fixture
def workspace(monkeypatch, tmp_path):
    monkeypatch.setenv("FRIDAY_MODE", "offline")
    monkeypatch.delenv("FRIDAY_PRIVATE_SESSION", raising=False)
    monkeypatch.setenv("FRIDAY_MEMORY_ENABLED", "true")
    root = tmp_path / "friday workspace"
    monkeypatch.setattr(privacy_guard, "WORKSPACE_ROOT", root)
    return root


@pytest.mark.parametrize(
    ("feedback", "hint"),
    [
        ("Keep your responses short.", "brief"),
        ("Give me more detailed explanations.", "detailed"),
        ("That answer was too long.", "brief"),
        ("Speak in Hinglish.", "Hinglish"),
        ("Answer in English.", "English"),
        ("Talk to me in Hindi.", "Hindi"),
        ("Use simple language.", "simple"),
        ("Be more conversational.", "conversational"),
        ("Don't call me boss every time.", "boss"),
        ("Don't ask unnecessary follow-up questions.", "follow-up"),
    ],
)
def test_explicit_feedback_changes_prompt_hints(workspace, feedback, hint):
    assert policy.record_feedback(feedback)
    assert hint in policy.get_policy_hints()
    assert any(workspace.rglob("adaptive_policy.json"))


def test_current_turn_instruction_overrides_learned_settings(workspace):
    policy.record_feedback("Speak in Hinglish.")
    policy.record_feedback("That answer was too long.")
    policy.record_feedback("Use simple language.")
    hint = policy.get_policy_hints("This time, explain in detailed technical English.")
    assert "Hinglish" not in hint
    assert "brief" not in hint
    assert "simple" not in hint


def test_new_explicit_preferences_replace_conflicting_weights(workspace):
    policy.record_feedback("Keep your responses short.")
    policy.record_feedback("Give me more detailed explanations.")
    hint = policy.get_policy_hints()
    assert "detailed" in hint
    assert "brief" not in hint


def test_positive_feedback_reinforces_only_existing_preferences(workspace):
    assert policy.record_feedback("That's better.") is None
    policy.record_feedback("Keep your responses short.")
    initial = policy.load_weights()["concise"]
    assert initial > 0
    policy.record_feedback("That's better.")
    assert policy.load_weights()["concise"] > initial
    for _ in range(10):
        policy.record_feedback("That's better.")
    assert policy.load_weights()["concise"] == 1
    assert not any(value for key, value in policy.load_weights().items() if key != "concise")


def test_quoted_or_embedded_feedback_does_not_change_preferences(workspace):
    assert policy.record_feedback("Translate 'speak in Hinglish' into French.") is None
    assert policy.record_feedback("My roommate said that answer was too long.") is None
    assert not workspace.exists()


@pytest.mark.parametrize("disabled", ["private", "no-memory"])
def test_disabled_sessions_neither_read_nor_write_policy(workspace, monkeypatch, disabled):
    policy.record_feedback("Speak in Hinglish.")
    weights_before = policy.load_weights()
    with monkeypatch.context() as restricted:
        if disabled == "private":
            restricted.setenv("FRIDAY_MODE", "private")
        else:
            restricted.setenv("FRIDAY_MEMORY_ENABLED", "false")
        restricted.setattr(policy, "_policy_path", lambda: pytest.fail("adaptive storage was accessed"))
        assert policy.get_policy_hints() == ""
        assert "disabled" in policy.record_feedback("Keep your responses short.").lower()
    assert policy.load_weights() == weights_before


def test_reset_and_corrupt_state_are_safe(workspace):
    policy.record_feedback("Speak in Hinglish.")
    path = next(workspace.rglob("adaptive_policy.json"))
    payload = json.loads(path.read_text())
    payload.update(concise=200, hinglish=-5, simple_language="invalid")
    path.write_text(json.dumps(payload))
    assert policy.load_weights()["concise"] == 1
    assert policy.load_weights()["hinglish"] == 0
    assert policy.record_feedback("Reset preferences.")
    assert policy.get_policy_hints() == ""


def test_current_preferences_are_inspectable_without_raw_feedback(workspace):
    policy.record_feedback("Use simple language.")
    summary = policy.record_feedback("Show response preferences.")
    assert summary == policy.get_policy_hints()
    path = workspace / "adaptive_policy.json"
    assert "Use simple language." not in path.read_text()


def test_workspace_policy_cannot_follow_an_external_file(workspace):
    assert policy.record_feedback("Speak in Hinglish.")
    path = workspace / "adaptive_policy.json"
    path.unlink()
    outside = workspace.parent / "outside.json"
    outside.write_text('{"hindi": 1}')
    path.symlink_to(outside)
    assert policy.get_policy_hints() == ""
    assert "couldn't save" in policy.record_feedback("Use simple language.")
    assert outside.read_text() == '{"hindi": 1}'


def test_concurrent_feedback_does_not_lose_updates(workspace):
    from concurrent.futures import ThreadPoolExecutor

    policy.record_feedback("Keep your answers short.")
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert all(pool.map(policy.record_feedback, ["That's better."] * 4))
    assert policy.load_weights()["concise"] == 0.9
