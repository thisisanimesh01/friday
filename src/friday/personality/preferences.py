"""Three-tier personality preference management for FRIDAY (Phase 11.5).

Manages configurable style preferences with strict precedence:
    turn override > session preference > approved persistent preference > default

Persistent preferences are stored exclusively in ``memory_manager`` under the
``personality:`` namespace, only for allowlisted keys and values, only when
explicitly approved by the owner, and never when memory persistence is
disabled (e.g. ``--no-memory``, ``FRIDAY_MEMORY_ENABLED=false``, or private mode).
Ephemeral emotional states and sensitive personal data are never persisted.
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from typing import Mapping, Optional

from friday.personality.profile import PersonalityConfig, get_personality_config

PERSONALITY_PREF_PREFIX = "personality:"

PREFERENCE_SCHEMA: dict[str, tuple[str, ...]] = {
    "response_length": ("default", "concise", "detailed"),
    "technical_depth": ("default", "concise", "balanced", "deep"),
    "formality": ("default", "formal", "casual", "balanced"),
    "humour": ("default", "off", "subtle", "light"),
    "warmth": ("default", "calm", "warm", "supportive"),
    "honorific_frequency": ("default", "normal", "reduce", "suppress"),
    "speech_delivery_speed": ("default", "slower", "normal", "faster"),
}

SPEECH_SPEED_DELTAS: dict[str, float] = {
    "default": 0.0,
    "normal": 0.0,
    "slower": -0.06,
    "faster": 0.05,
}

_KEY_ALIASES: dict[str, str] = {
    "length": "response_length",
    "response length": "response_length",
    "verbosity": "response_length",
    "detail": "response_length",
    "technical depth": "technical_depth",
    "explanation depth": "technical_depth",
    "depth": "technical_depth",
    "formality": "formality",
    "tone": "formality",
    "humour": "humour",
    "humor": "humour",
    "jokes": "humour",
    "joking": "humour",
    "warmth": "warmth",
    "friendliness": "warmth",
    "honorific": "honorific_frequency",
    "honorifics": "honorific_frequency",
    "honorific frequency": "honorific_frequency",
    "address": "honorific_frequency",
    "boss": "honorific_frequency",
    "speech speed": "speech_delivery_speed",
    "voice speed": "speech_delivery_speed",
    "delivery speed": "speech_delivery_speed",
    "speaking speed": "speech_delivery_speed",
    "pacing": "speech_delivery_speed",
}


@dataclass(frozen=True)
class ResolvedPreferencesSnapshot:
    """Effective personality preferences and the tier each value came from."""

    values: dict[str, str]
    sources: dict[str, str]  # "turn" | "session" | "persistent" | "default"

    def get(self, key: str, fallback: str = "default") -> str:
        return self.values.get(key, fallback)

    def format_summary(self, *, memory_enabled: bool = True) -> str:
        lines = ["Here are your current FRIDAY style preferences:"]
        for key in PREFERENCE_SCHEMA:
            label = key.replace("_", " ")
            val = self.values.get(key, "default")
            src = self.sources.get(key, "default")
            lines.append(f"- {label}: {val} ({src})")
        if not memory_enabled:
            lines.append("Persistent memory is disabled; changes apply to this session only.")
        return "\n".join(lines)


def _memory_helpers():
    from friday.memory import memory_manager

    return memory_manager


def _sync_conversation_pref(key: str, value: str) -> None:
    """Keep legacy ConversationalPreferences aligned with session changes."""
    try:
        from friday.conversation import get_preferences

        prefs = get_preferences()
        if key == "formality":
            prefs.formality = value if value in {"formal", "casual"} else "default"
        elif key == "humour":
            if value == "off":
                prefs.stop_joking = True
                prefs.tone = "serious"
            elif value == "light":
                prefs.stop_joking = False
                prefs.tone = "playful"
            else:
                prefs.stop_joking = False
                prefs.tone = "default"
        elif key == "honorific_frequency":
            prefs.honorific = value if value in {"reduce", "suppress"} else "default"
    except Exception:
        pass


class PersonalityPreferenceStore:
    """Thread-safe 3-tier personality preference store."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._session: dict[str, str] = {}
        self._turn: dict[str, str] = {}
        self._persistent_cache: Optional[dict[str, str]] = None

    @staticmethod
    def validate(key: str, value: str) -> tuple[bool, str]:
        if key not in PREFERENCE_SCHEMA:
            return False, f"Unknown personality preference '{key}'."
        norm_val = (value or "").strip().lower()
        allowed = PREFERENCE_SCHEMA[key]
        if norm_val not in allowed:
            return False, f"Invalid value '{value}' for {key.replace('_', ' ')}. Allowed: {', '.join(allowed)}."
        return True, norm_val

    def load_persistent(self, *, force: bool = False) -> dict[str, str]:
        """Load allowlisted persistent personality preferences when memory is enabled."""
        mm = _memory_helpers()
        if not mm.is_memory_enabled():
            with self._lock:
                self._persistent_cache = {}
            return {}
        with self._lock:
            if self._persistent_cache is not None and not force:
                return dict(self._persistent_cache)
        loaded: dict[str, str] = {}
        try:
            raw = mm.get_all_preferences() or {}
        except Exception:
            raw = {}
        for raw_key, raw_val in raw.items():
            if not isinstance(raw_key, str) or not raw_key.startswith(PERSONALITY_PREF_PREFIX):
                continue
            key = raw_key[len(PERSONALITY_PREF_PREFIX):]
            ok, norm_val = self.validate(key, str(raw_val))
            if ok and norm_val != "default":
                loaded[key] = norm_val
        with self._lock:
            self._persistent_cache = dict(loaded)
        return loaded

    def reload(self) -> dict[str, str]:
        """Force-reload persistent preferences from the backing store."""
        return self.load_persistent(force=True)

    def set_preference(self, key: str, value: str, *, scope: str = "session") -> tuple[bool, str]:
        """Set a validated preference in turn, session, or persistent scope."""
        ok, norm_val = self.validate(key, value)
        if not ok:
            return False, norm_val
        if scope == "turn":
            with self._lock:
                self._turn[key] = norm_val
            return True, f"For this turn, {key.replace('_', ' ')} is set to {norm_val}."

        if scope == "session":
            with self._lock:
                if norm_val == "default":
                    self._session.pop(key, None)
                else:
                    self._session[key] = norm_val
            _sync_conversation_pref(key, norm_val)
            return True, f"For this session, {key.replace('_', ' ')} is set to {norm_val}."

        if scope == "persistent":
            mm = _memory_helpers()
            if not mm.is_memory_enabled():
                return (
                    False,
                    "Persistent memory is disabled, so I can't save preferences across sessions.",
                )
            pref_key = f"{PERSONALITY_PREF_PREFIX}{key}"
            if norm_val == "default":
                mm.delete_preference(pref_key)
            else:
                if not mm.set_preference(pref_key, norm_val):
                    return False, f"Couldn't save {key.replace('_', ' ')} preference."
            with self._lock:
                if self._persistent_cache is None:
                    self._persistent_cache = {}
                if norm_val == "default":
                    self._persistent_cache.pop(key, None)
                else:
                    self._persistent_cache[key] = norm_val
                # Latest explicit persistent instruction clears stale conflicting session override.
                self._session.pop(key, None)
            _sync_conversation_pref(key, norm_val)
            return True, f"Saved your preference: {key.replace('_', ' ')} set to {norm_val}."

        return False, f"Unsupported preference scope '{scope}'."

    def set_turn_overrides(self, overrides: Mapping[str, str]) -> None:
        """Apply validated turn-scoped overrides."""
        cleaned: dict[str, str] = {}
        for key, value in overrides.items():
            ok, norm_val = self.validate(key, value)
            if ok and norm_val != "default":
                cleaned[key] = norm_val
        with self._lock:
            self._turn = cleaned

    def clear_turn_overrides(self) -> None:
        with self._lock:
            self._turn.clear()

    def delete_preference(self, key: str, *, include_persistent: bool = True) -> tuple[bool, str]:
        """Delete a preference from turn/session and optionally persistent storage."""
        if key not in PREFERENCE_SCHEMA:
            return False, f"Unknown personality preference '{key}'."
        removed_any = False
        with self._lock:
            if key in self._turn:
                self._turn.pop(key, None)
                removed_any = True
            if key in self._session:
                self._session.pop(key, None)
                removed_any = True
        _sync_conversation_pref(key, "default")
        if include_persistent:
            mm = _memory_helpers()
            if mm.is_memory_enabled():
                if mm.delete_preference(f"{PERSONALITY_PREF_PREFIX}{key}"):
                    removed_any = True
                with self._lock:
                    if self._persistent_cache is not None:
                        self._persistent_cache.pop(key, None)
        if removed_any:
            return True, f"Cleared your {key.replace('_', ' ')} preference and restored the default."
        return False, f"No custom {key.replace('_', ' ')} preference was set."

    def reset(self, *, include_persistent: bool = False) -> str:
        """Reset turn and session preferences; optionally clear saved persistent ones."""
        with self._lock:
            self._turn.clear()
            self._session.clear()
            if include_persistent:
                self._persistent_cache = {}
        try:
            from friday.conversation import reset_preferences

            reset_preferences()
        except Exception:
            pass
        if include_persistent:
            mm = _memory_helpers()
            if mm.is_memory_enabled():
                for key in PREFERENCE_SCHEMA:
                    mm.delete_preference(f"{PERSONALITY_PREF_PREFIX}{key}")
                return "All session and saved personality preferences have been reset to defaults."
            return "Session personality preferences reset to defaults (persistent memory is disabled)."
        return "Session personality preferences have been reset to defaults."

    def resolve(self, config: Optional[PersonalityConfig] = None) -> ResolvedPreferencesSnapshot:
        """Resolve effective preferences: turn > session > persistent > config default."""
        cfg = config or get_personality_config()
        persistent = self.load_persistent()
        config_defaults = {
            "response_length": cfg.verbosity if getattr(cfg, "verbosity", None) in {"concise", "detailed"} else "default",
            "technical_depth": "default",
            "formality": cfg.formality if getattr(cfg, "formality", None) in {"formal", "casual", "balanced"} else "default",
            "humour": cfg.humor if getattr(cfg, "humor", None) in {"off", "subtle", "light"} else "default",
            "warmth": "calm" if getattr(cfg, "friendliness", None) == "neutral" else "default",
            "honorific_frequency": "default",
            "speech_delivery_speed": "default",
        }
        with self._lock:
            session_copy = dict(self._session)
            turn_copy = dict(self._turn)

        values: dict[str, str] = {}
        sources: dict[str, str] = {}
        for key in PREFERENCE_SCHEMA:
            if key in turn_copy:
                values[key] = turn_copy[key]
                sources[key] = "turn"
            elif key in session_copy:
                values[key] = session_copy[key]
                sources[key] = "session"
            elif key in persistent:
                values[key] = persistent[key]
                sources[key] = "persistent"
            else:
                values[key] = config_defaults[key]
                sources[key] = "default"
        return ResolvedPreferencesSnapshot(values=values, sources=sources)


_TURN_SCOPE_RE = re.compile(
    r"\b(?:for\s+this\s+(?:answer|response|reply|turn|question)|just\s+this\s+once|right\s+now)\b",
    re.IGNORECASE,
)
_PERSIST_SCOPE_RE = re.compile(
    r"\b(?:always|permanently|from\s+now\s+on|remember\s+(?:that|my\s+preference)|save\s+(?:that|my\s+preference))\b",
    re.IGNORECASE,
)
_SESSION_SCOPE_RE = re.compile(
    r"\b(?:for\s+this\s+session|this\s+session|for\s+now|temporarily)\b",
    re.IGNORECASE,
)

_REVIEW_RE = re.compile(
    r"^(?:show|list|review|what\s+are)\s+(?:my\s+)?(?:personality|style|tone|response)\s+preferences\b[?.!]*$",
    re.IGNORECASE,
)
_RESET_RE = re.compile(
    r"^(?:reset|restore)\s+(?:all\s+)?(?:my\s+)?(?:saved\s+)?(?:personality|style)\s+(?:preferences|settings)(?:\s+to\s+defaults?)?[?.!]*$",
    re.IGNORECASE,
)
_DELETE_PREF_RE = re.compile(
    r"^(?:forget|delete|remove|clear)\s+(?:my\s+)?(?:saved\s+)?(?:personality\s+)?(?:preference\s+(?:for|about)\s+|"
    r"(?P<before>[\w\s]{2,32}?)\s+preference)\s*(?P<after>[\w\s]{0,32})[?.!]*$",
    re.IGNORECASE,
)


def parse_turn_preference_overrides(text: str) -> dict[str, str]:
    """Extract temporary turn-level preference overrides from a user prompt."""
    if not text:
        return {}
    low = text.lower()
    has_scope = bool(_TURN_SCOPE_RE.search(text))
    inline_concise = bool(
        re.search(r"\b(?:briefly|concisely|in\s+short|in\s+brief|tl;?dr)\b", low)
        or (
            re.search(r"\bkeep\s+it\s+(?:short|brief|concise)\b", low)
            and ("?" in text or len(low.split()) > 4)
        )
    )
    if not has_scope and not inline_concise:
        return {}
    overrides: dict[str, str] = {}
    if inline_concise or (has_scope and re.search(r"\b(?:short|brief|concise|tl;?dr)\b", low)):
        overrides["response_length"] = "concise"
    elif has_scope and re.search(r"\b(?:detail(?:ed)?|thorough|in[- ]depth|deep)\b", low):
        overrides["response_length"] = "detailed"
    if has_scope:
        if re.search(r"\b(?:formal|professional)\b", low):
            overrides["formality"] = "formal"
        elif re.search(r"\b(?:casual|relaxed|informal)\b", low):
            overrides["formality"] = "casual"
        if re.search(r"\b(?:serious|no\s+jokes|stop\s+joking)\b", low):
            overrides["humour"] = "off"
        elif re.search(r"\b(?:playful|witty|light\s+humou?r)\b", low):
            overrides["humour"] = "light"
        if re.search(r"\b(?:no\s+honorifics?|don'?t\s+call\s+me\s+(?:boss|sir))\b", low):
            overrides["honorific_frequency"] = "suppress"
    return overrides


def _extract_preference_updates(text: str) -> list[tuple[str, str]]:
    """Parse explicit style preference assignments from natural language."""
    low = text.lower()
    updates: list[tuple[str, str]] = []

    if re.search(r"\b(?:concise|short|brief)\b", low) and re.search(r"\b(?:answer|response|reply|responses|replies|keep\s+it)\b", low):
        updates.append(("response_length", "concise"))
    elif re.search(r"\b(?:detailed|in\s+detail|thorough|comprehensive)\b", low) and re.search(r"\b(?:answer|response|reply|responses|explain|explanation)\b", low):
        updates.append(("response_length", "detailed"))

    if re.search(r"\b(?:deep|in[- ]depth|advanced)\b", low) and re.search(r"\b(?:technical|explanation|depth)\b", low):
        updates.append(("technical_depth", "deep"))
    elif re.search(r"\b(?:concise|high[- ]level|simple)\b", low) and re.search(r"\b(?:technical|explanation|depth)\b", low):
        updates.append(("technical_depth", "concise"))
    elif re.search(r"\bbalanced\b", low) and re.search(r"\b(?:technical|explanation|depth)\b", low):
        updates.append(("technical_depth", "balanced"))

    if re.search(r"\b(?:formal|more\s+formal)\b", low):
        updates.append(("formality", "formal"))
    elif re.search(r"\b(?:casual|relaxed|informal)\b", low):
        updates.append(("formality", "casual"))
    elif re.search(r"\bbalanced\b", low) and re.search(r"\b(?:formality|tone)\b", low):
        updates.append(("formality", "balanced"))

    if re.search(r"\b(?:no\s+jokes|stop\s+joking|no\s+humou?r|humou?r\s+off|be\s+serious)\b", low):
        updates.append(("humour", "off"))
    elif re.search(r"\b(?:subtle\s+wit|subtle\s+humou?r)\b", low):
        updates.append(("humour", "subtle"))
    elif re.search(r"\b(?:light\s+humou?r|playful|more\s+witty|banter)\b", low):
        updates.append(("humour", "light"))

    if re.search(r"\b(?:calm|neutral)\b", low) and re.search(r"\b(?:warmth|tone|demeanou?r)\b", low):
        updates.append(("warmth", "calm"))
    elif re.search(r"\bsupportive\b", low) and re.search(r"\b(?:warmth|tone|style)\b", low):
        updates.append(("warmth", "supportive"))
    elif re.search(r"\bwarm(?:er)?\b", low) and re.search(r"\b(?:warmth|tone|style|more)\b", low):
        updates.append(("warmth", "warm"))

    if re.search(r"\b(?:don'?t|never|stop)\s+call(?:ing)?\s+me\s+(?:boss|sir)\b|\bsuppress\s+honorifics?\b|\bno\s+honorifics?\b", low):
        updates.append(("honorific_frequency", "suppress"))
    elif re.search(r"\breduce\s+honorifics?\b|\bcall\s+me\s+(?:boss|sir)\s+less\b|\bless\s+(?:boss|sir)\b", low):
        updates.append(("honorific_frequency", "reduce"))
    elif re.search(r"\bnormal\s+honorifics?\b", low):
        updates.append(("honorific_frequency", "normal"))

    if re.search(r"\b(?:speak|talk|voice|speech|delivery)\b", low):
        if re.search(r"\bslow(?:er)?\b", low):
            updates.append(("speech_delivery_speed", "slower"))
        elif re.search(r"\bfast(?:er)?\b", low):
            updates.append(("speech_delivery_speed", "faster"))
        elif re.search(r"\bnormal\b", low) and re.search(r"\bspeed|pacing\b", low):
            updates.append(("speech_delivery_speed", "normal"))

    return updates


def handle_preference_command(
    text: str,
    *,
    store: Optional[PersonalityPreferenceStore] = None,
) -> Optional[str]:
    """Handle natural-language personality preference review, update, delete, and reset."""
    cleaned = (text or "").strip()
    if not cleaned:
        return None
    if store is None:
        from friday.personality.engine import get_personality_engine

        store = get_personality_engine().preference_store

    mm = _memory_helpers()

    if _REVIEW_RE.match(cleaned):
        snap = store.resolve()
        return snap.format_summary(memory_enabled=mm.is_memory_enabled())

    if re.fullmatch(
        r"(?:change|update|set|adjust)\s+(?:my\s+)?(?:personality|style|tone|response)\s+(?:preference|preferences|setting|settings)[?.!]*",
        cleaned,
        re.IGNORECASE,
    ):
        return (
            "Which style preference would you like to update: "
            "response length, formality, warmth, humour, or speech speed?"
        )

    if _RESET_RE.match(cleaned):
        include_persistent = bool(re.search(r"\b(?:all|saved|persistent|defaults?)\b", cleaned, re.IGNORECASE))
        return store.reset(include_persistent=include_persistent)

    del_match = _DELETE_PREF_RE.match(cleaned)
    if del_match:
        raw_target = (del_match.group("before") or del_match.group("after") or "").strip().lower()
        raw_target = re.sub(r"^(?:for|about)\s+", "", raw_target).strip()
        if raw_target in {"all", "personality", "style"}:
            return store.reset(include_persistent=True)
        mapped = _KEY_ALIASES.get(raw_target)
        if mapped:
            _, msg = store.delete_preference(mapped, include_persistent=True)
            return msg
        return None

    # Only intercept pure preference-setting instructions (not general questions that happen to contain words)
    is_persistent_cmd = bool(_PERSIST_SCOPE_RE.search(cleaned))
    is_session_cmd = bool(_SESSION_SCOPE_RE.search(cleaned))
    if not (is_persistent_cmd or is_session_cmd):
        return None
    # Avoid intercepting factual personal memory ("remember my favorite color is blue")
    if re.search(r"\b(?:my\s+(?:name|project|budget|goal|target|savings|favorite|favourite)|birthday|password)\b", cleaned, re.IGNORECASE):
        return None

    updates = _extract_preference_updates(cleaned)
    if not updates:
        return None

    scope = "persistent" if is_persistent_cmd else "session"
    messages: list[str] = []
    for key, val in updates:
        ok, msg = store.set_preference(key, val, scope=scope)
        if not ok and scope == "persistent" and not mm.is_memory_enabled():
            _, sess_msg = store.set_preference(key, val, scope="session")
            messages.append(f"Persistent memory is disabled; {sess_msg[0].lower()}{sess_msg[1:]}")
        else:
            messages.append(msg)
    return " ".join(messages)


__all__ = [
    "PERSONALITY_PREF_PREFIX",
    "PREFERENCE_SCHEMA",
    "SPEECH_SPEED_DELTAS",
    "PersonalityPreferenceStore",
    "ResolvedPreferencesSnapshot",
    "handle_preference_command",
    "parse_turn_preference_overrides",
]
