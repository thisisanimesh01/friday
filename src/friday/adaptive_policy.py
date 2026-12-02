"""Lightweight local reward-based response preference policy (no LLM weight training)."""

import json
import os
from pathlib import Path
from typing import Optional

_DEFAULT_WEIGHTS = {
    "concise": 0.0,
    "less_honorifics": 0.0,
    "hinglish": 0.0,
    "no_followup": 0.0,
}


def _policy_path() -> Path:
    return Path(os.path.expanduser("~")) / ".friday" / "adaptive_policy.json"


def load_weights() -> dict[str, float]:
    path = _policy_path()
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return {k: float(max(0.0, min(1.0, data.get(k, 0.0)))) for k in _DEFAULT_WEIGHTS}
        except Exception:
            pass
    return dict(_DEFAULT_WEIGHTS)


def save_weights(weights: dict[str, float]) -> None:
    if os.getenv("FRIDAY_PRIVATE_SESSION", "0") == "1":
        return
    path = _policy_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    bounded = {k: round(float(max(0.0, min(1.0, weights.get(k, 0.0)))), 2) for k in _DEFAULT_WEIGHTS}
    path.write_text(json.dumps(bounded, indent=2), encoding="utf-8")


def record_feedback(user_input: str) -> Optional[str]:
    """Update bounded preference weights from explicit user feedback."""
    lower = user_input.lower().strip()
    weights = load_weights()

    if "reset preferences" in lower or "reset adaptive" in lower:
        save_weights(dict(_DEFAULT_WEIGHTS))
        return "Got it, I've reset my response preferences."

    updated = False
    if any(p in lower for p in ("keep your responses short", "keep your answers short", "be concise")):
        weights["concise"] = min(1.0, weights["concise"] + 0.5)
        updated = True
    if any(p in lower for p in ("don't call me boss", "stop calling me boss", "don't call me sir")):
        weights["less_honorifics"] = min(1.0, weights["less_honorifics"] + 0.5)
        updated = True
    if any(p in lower for p in ("speak in hinglish", "talk to me in hinglish", "talk in hinglish")):
        weights["hinglish"] = min(1.0, weights["hinglish"] + 0.5)
        updated = True
    if "don't ask unnecessary follow-up" in lower or "no follow-up" in lower:
        weights["no_followup"] = min(1.0, weights["no_followup"] + 0.5)
        updated = True

    if updated:
        save_weights(weights)
        return "Got it, I'll adjust how I respond."
    return None


def get_policy_hints() -> str:
    """Return active behavioral hints from learned preference weights."""
    weights = load_weights()
    hints = []
    if weights["concise"] >= 0.5:
        hints.append("Keep your reply brief (1-2 sentences).")
    if weights["less_honorifics"] >= 0.5:
        hints.append("Do not call the user 'boss' or 'sir'.")
    if weights["hinglish"] >= 0.5:
        hints.append("Respond in natural Hinglish.")
    if weights["no_followup"] >= 0.5:
        hints.append("Do not ask unnecessary follow-up questions.")
    return " ".join(hints)
