"""Apply bounded local preference rewards to future conversational turns."""

from __future__ import annotations

import json
import math
import os
import re
import sys
import tempfile
import threading
from pathlib import Path

from friday.runtime_mode import is_private_mode
from friday.security.privacy_guard import validate_workspace_path

_HINTS = {
    "concise": "Keep the reply brief, while still answering the question.",
    "detailed": "Give a detailed explanation with relevant examples.",
    "english": "Respond in natural English.",
    "hindi": "Respond in natural Hindi.",
    "hinglish": "Respond in natural Hinglish.",
    "simple_language": "Use simple language and explain necessary technical terms.",
    "conversational": "Use a warm, conversational tone.",
    "less_honorifics": "Do not call the user 'boss' or 'sir'.",
    "no_followup": "Avoid unnecessary follow-up questions.",
}
_DEFAULT_WEIGHTS = dict.fromkeys(_HINTS, 0.0)
_LOCK = threading.RLock()
_RESET_PHRASES = {"reset preferences", "reset adaptive", "reset response preferences"}
_SHOW_PHRASES = {"show response preferences", "show adaptive preferences"}
_POSITIVE_PHRASES = {"that's better", "that is better"}
_FEEDBACK = {
    "concise": r"keep your (?:responses|answers) short|be concise|that answer was too long",
    "detailed": r"give me more detailed explanations|explain in more detail|that answer was too short",
    "simple_language": r"use simple language|use simpler language|explain things simply",
    "conversational": r"be more conversational|use a conversational tone|talk to me like a friend",
    "less_honorifics": r"(?:don't call me|stop calling me) (?:boss|sir)(?: every time)?",
    "no_followup": r"don't ask unnecessary follow[- ]up(?: questions)?|no follow[- ]up(?: questions)?",
}
_LANGUAGE_FEEDBACK = re.compile(r"(?:speak|answer|respond|talk(?: to me)?) in (english|hindi|hinglish)")
_OVERRIDES = (
    ({"concise", "detailed"}, r"\b(?:briefly|concise|detailed|in detail|one sentence|short answer)\b"),
    ({"english", "hindi", "hinglish"}, r"\b(?:english|hindi|hinglish)\b|(?:अंग्रेज़ी|हिंदी|हिन्दी)"),
    ({"simple_language"}, r"\b(?:technical|simple language|plain language|advanced terminology)\b"),
    ({"conversational"}, r"\b(?:formal|professional tone|casual|conversational)\b"),
    ({"less_honorifics"}, r"\bcall me (?:boss|sir)\b"),
    ({"no_followup"}, r"\b(?:ask me|follow[- ]up questions)\b"),
)


def _learning_allowed() -> bool:
    if is_private_mode() or os.getenv("FRIDAY_MEMORY_ENABLED", "true").lower() not in {"1", "true", "yes"}:
        return False
    # The app already loads the memory manager. A standalone policy check need
    # not import it, because that module initializes SQLite on first import.
    manager = sys.modules.get("friday.memory.memory_manager")
    return manager is None or manager.is_memory_enabled()


def _policy_path() -> Path:
    return validate_workspace_path("adaptive_policy.json")


def _bounded_weight(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0.0
    if isinstance(value, float) and not math.isfinite(value):
        return 0.0
    return round(float(max(0, min(1, value))), 2)


def load_weights() -> dict[str, float]:
    """Return a bounded snapshot without reading persistent state in protected modes."""
    if not _learning_allowed():
        return dict(_DEFAULT_WEIGHTS)
    try:
        data = json.loads(_policy_path().read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return dict(_DEFAULT_WEIGHTS)
    if not isinstance(data, dict):
        return dict(_DEFAULT_WEIGHTS)
    return {key: _bounded_weight(data.get(key)) for key in _DEFAULT_WEIGHTS}


def save_weights(weights: dict[str, float]) -> bool:
    """Persist numeric preferences atomically and report whether storage accepted them."""
    with _LOCK:
        if not _learning_allowed():
            return False
        try:
            path = _policy_path()
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=path.parent, prefix=".adaptive-", delete=False
            ) as temporary:
                staged_path = Path(temporary.name)
                try:
                    json.dump({key: _bounded_weight(weights.get(key)) for key in _DEFAULT_WEIGHTS}, temporary)
                    temporary.close()
                    os.replace(staged_path, path)
                finally:
                    staged_path.unlink(missing_ok=True)
        except (OSError, ValueError):
            return False
    return True


def record_feedback(user_input: str) -> str | None:
    """Interpret whole-turn feedback only. Never save the user's literal input."""
    command = " ".join(user_input.casefold().replace("’", "'").split()).rstrip(".!?")
    preference = next((key for key, pattern in _FEEDBACK.items() if re.fullmatch(pattern, command)), None)
    if match := _LANGUAGE_FEEDBACK.fullmatch(command):
        preference = match[1]
    is_reset = command in _RESET_PHRASES
    is_positive = command in _POSITIVE_PHRASES
    is_show = command in _SHOW_PHRASES
    if not (preference or is_reset or is_positive or is_show):
        return None
    if not _learning_allowed():
        return "Saved response preferences are disabled in this session."

    with _LOCK:
        weights = load_weights()
        if is_show:
            active = [hint for key, hint in _HINTS.items() if weights[key] >= 0.5]
            return " ".join(active) if active else "No response preferences are saved."
        if is_reset:
            weights = dict(_DEFAULT_WEIGHTS)
        elif is_positive:
            active = {key: min(1.0, value + 0.1) for key, value in weights.items() if value >= 0.5}
            if not active:
                return None
            weights.update(active)
        else:
            for group in ({"concise", "detailed"}, {"english", "hindi", "hinglish"}):
                if preference in group:
                    for alternative in group - {preference}:
                        weights[alternative] = 0.0
            weights[preference] = min(1.0, weights[preference] + 0.5)
        if not save_weights(weights):
            return "I couldn't save the response preferences."
    if is_reset:
        return "I've reset my response preferences."
    return "I'll keep that preference in mind."


def get_policy_hints(user_input: str = "") -> str:
    """Return active hints, suppressing dimensions addressed in the current request."""
    weights = load_weights()
    overridden = {
        key
        for keys, pattern in _OVERRIDES
        if re.search(pattern, user_input, re.IGNORECASE)
        for key in keys
    }
    return " ".join(
        hint for key, hint in _HINTS.items() if weights[key] >= 0.5 and key not in overridden
    )
