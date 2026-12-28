"""Focused regression cases for the final Phase 7 integration repairs."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from friday import app
from friday.cognition.contracts import SessionContext
from friday.cognition.core import CognitiveCore
from friday.macos import desktop_context, media_capture
from friday.macos.registry import ActionResult, default_registry
from friday.macos.router import classify_screenshot_intent, format_action_result


@pytest.mark.parametrize("phrase", [
    "types of machine learning बताओ",
    "Explain how a solar eclipse forms.",
    "ग्रहण के प्रकार बताइए।",
    "sorting algorithms ke examples samjhao",
    "How do I open Calculator?",
])
def test_educational_requests_have_one_conversational_route_and_no_dispatch(phrase, monkeypatch):
    run = Mock(side_effect=AssertionError("An educational question dispatched an action"))
    monkeypatch.setattr(default_registry, "execute", run)
    monkeypatch.setattr(app, "execute_command", run)
    outcome = CognitiveCore().process_turn(phrase, SessionContext())
    assert outcome.model_request is not None
    assert outcome.model_request.prompt == phrase
    assert outcome.effects.set_pending is None
    run.assert_not_called()


@pytest.mark.parametrize(("phrase", "expected"), [
    ("टेक वन स्क्रिन – शाट", "review"),
    ("प्लीज़ ग्रैब ए स्क्रीन शॉट ऑफ कैल्कुलेटर", "review"),
    ("कैल्कुलेटर का स्क्रिन-शूट ले लो", "review"),
    ("कैप्चर टू स्क्रीन शॉट्स", "clarify"),
    ("सेव ए स्क्रीन शॉट ऑफ सफारी", "unsupported"),
    ("अगर टेक ए स्क्रीनशॉट", None),
    ("‘टेक वन स्क्रीन शॉट’", None),
    ("टेक ए स्क्रीन शॉट मत लेना", None),
    ("हाउ टू टेक ए स्क्रीन शॉट", None),
])
def test_bounded_capture_normalization_keeps_authorization_separate(phrase, expected, monkeypatch):
    execute = Mock(return_value=ActionResult(
        success=True, action_name="capture_screen", simulated=True, dry_run=True,
    ))
    monkeypatch.setattr(default_registry, "execute", execute)
    assert classify_screenshot_intent(phrase) == expected
    CognitiveCore().process_turn(phrase, SessionContext(), dry_run=True)
    if expected == "review":
        execute.assert_called_once_with("capture_screen", mode="window", dry_run=True)
    else:
        execute.assert_not_called()


@pytest.mark.parametrize(("snapshot", "reason"), [
    ({"status": "protected_application"}, "protected_foreground_application"),
    ({"active_window_title": "[PROTECTED_OR_SENSITIVE]"}, "sensitive_active_title"),
    ({"visible_windows": [SimpleNamespace(is_protected_or_sensitive=True)]}, "sensitive_visible_title"),
])
def test_capture_privacy_reasons_are_fixed_and_redacted(snapshot, reason, monkeypatch):
    metadata = {"status": "success", "contains_sensitive_content": True,
                "active_window_title": "synthetic sensitive fixture", "visible_windows": []}
    metadata.update(snapshot)
    monkeypatch.setattr(desktop_context, "get_desktop_context", lambda **_: SimpleNamespace(**metadata))
    monkeypatch.setattr(media_capture, "os", SimpleNamespace(getenv=lambda _: None))
    monkeypatch.setattr(media_capture, "check_screen_recording_permission", lambda: {"granted": True})
    capture = Mock(side_effect=AssertionError("A privacy refusal reached screen capture"))
    monkeypatch.setattr(media_capture.subprocess, "run", capture)
    assert media_capture.diagnose_screen_capture() == reason
    result = media_capture.prepare_screen_capture(capture_session="fixture-session")
    assert result["status"] == "privacy_blocked" and result["reason"] == reason
    assert "synthetic sensitive fixture" not in str(result)
    assert "auth_token" not in result
    capture.assert_not_called()


def test_desktop_failures_hide_internal_execution_details():
    result = ActionResult(success=False, action_name="get_active_window_context", error="internal fixture")
    assert format_action_result(result) == desktop_context.CONTEXT_ERRORS["provider_failure"]
