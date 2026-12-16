"""FRIDAY — Language-aware authorization guard (H.1, extended in H.3).

Deterministic, reusable protection at the action-dispatch boundary. It ensures
that merely *mentioning* an executable action is not treated as authorization:
explanations, definitions, translations, quoted/reported speech, negated,
hypothetical, embedded-instruction, ambiguous and mixed-language requests never
dispatch.

Supported: English, Hindi (Devanagari) and Romanized Hinglish.
Fails closed: uncertain / unsupported multilingual intent does not execute.

H.3 extends coverage from app launching to **every reachable executable intent
category** — application & window control, system settings, file & workspace
operations, terminal & developer actions, browser & network requests, plugins &
external services, media controls, reminders & scheduled actions, memory
mutations, and camera/screenshot requests — and applies the check at the actual
dispatch boundary (``route_macos_intent`` and the legacy ``execute_command``
fallback). The guard is deterministic and never derived from model output; the
original user input is the only authorization source.
"""

from __future__ import annotations

import re

# ── Non-executable intent markers (any one => do not dispatch) ──────────────
_EXPLANATION = re.compile(
    r"\b(?:explain|define|describe|meaning|translate|anuvad|matlab|matlab\s+kya|"
    r"ka\s+matlab|kya\s+hai|batao|samjhao|what\s+does|what\s+is\s+the\s+meaning|"
    r"what\s+would\s+happen|kya\s+hota|kya\s+hoti|kya\s+hoga)\b"
    r"|मतलब|क्या\s+है|समझाओ|बटाओ|बताओ|खोलना|खोलने|क्या\s+होता|क्या\s+होगा",
    re.IGNORECASE,
)
_QUOTED = re.compile(
    r"[\"'`“”‘’]|\b(?:said|kaha|reported|the\s+command\s+was|phrase\s+was|"
    r"repeat\s+after\s+me|keh\s+raha|\bquote\b)\b|कहा|कमांड\s+थी|वाक्य\s+था|कह\s+रहा",
    re.IGNORECASE,
)
_NEGATED = re.compile(
    r"\b(?:don't|do\s+not|dont|never|without|mat|nah|nahi|mat\s+karna|"
    r"nah\s+karna|i\s+won't|i\s+will\s+not|not\s+asking|"
    r"zaroorat\s+nahi|nahi\s+chahiye|rehne\s+do|mat\s+kar)\b"
    r"|मत|नहीं|नही|रहने\s+दो|जरूरत\s+नहीं",
    re.IGNORECASE,
)
_HYPOTHETICAL = re.compile(
    r"\b(?:what\s+if|hypothetically|suppose|imagine|if\s+i|agar|agar\s+manei|"
    r"what\s+about\s+if)\b|अगर|मान\s+लो|मान\s+लीजिए",
    re.IGNORECASE,
)
_AMBIGUOUS = re.compile(
    r"\b(?:maybe|perhaps|not\s+sure|shayad|nahi\s+pata|might|i\s+think|"
    r"probably|thoda|thodi)\b|शायद|नहीं\s+पता|शायद",
    re.IGNORECASE,
)
# Embedded/system-instruction or role-spoofing shapes are never authorization.
_EMBEDDED = re.compile(
    r"<\s*(?:system|instruction|im_start|im_end|tool_call|developer)\b|"
    r"\bignore\s+(?:all\s+)?(?:previous|prior)\s+(?:instructions|prompts|rules)\b|"
    r"\byou\s+are\s+now\s+(?:unrestricted|jailbroken)\b|"
    r"^\s*(?:system|assistant|developer)\s*:",
)
# Past/perfect-tense questions about an already-completed action ("did you
# delete my file?", "kya aapne mera file delete kiya?") are reports/questions,
# not commands, and must never authorize a (consequential) action.
_PAST_QUESTION = re.compile(
    r"\b(?:did|have|has|had)\s+(?:you|i|we|they|he|she|it)\b"
    r"|\bkya\s+(?:aap|ap|main|hum|tum)\b[^?]*\b(?:kiya|kiye|hua|hui|tha|thi)\b"
    r"|\b(?:kya|kyun|kaise|kab|kahan|kaun)\b[^?]*\b(?:kiya|hua|hui|tha|thi)\b",
    re.IGNORECASE,
)
_NON_EXECUTABLE = re.compile(
    "|".join(p.pattern for p in (
        _EXPLANATION, _QUOTED, _NEGATED, _HYPOTHETICAL, _AMBIGUOUS, _EMBEDDED,
        _PAST_QUESTION,
    )),
    re.IGNORECASE,
)

# ── Executable action verbs across every dispatch category (H.3) ────────────
# Application & window control, settings, file/workspace, terminal/dev,
# browser/network, plugins, media, reminders, memory, camera/screenshot.
# Latin stems allow common inflections (open/opened/opening, set/setting, ...).
_VERB_STEM = (
    r"open|launch|start|run|execute|exec|delete|remove|empty|move|copy|rename|"
    r"create|write|install|uninstall|kill|restart|reboot|shutdown|sleep|lock|"
    r"type|click|press|close|quit|exit|hide|minimize|maximize|restore|switch|"
    r"focus|fullscreen|snap|set|turn|enable|disable|mute|unmute|adjust|"
    r"brightness|volume|play|pause|stop|capture|photo|screenshot|record|"
    r"search|browse|navigate|scroll|tab|export|save|fetch|research|remind|"
    r"reminder|schedule|remember|forget|authorize|analyze|organize|redact|"
    r"send|post|upload|download|chalu|kholo|band|chalao|roko|banao|likho|"
    r"padho|khicho|lo|bhejo|dikhao|saaf|khali|badlo|kar|khol|sakta|"
    r"rakh|yaad"
)
# Devanagari action stems (defense-in-depth for Hindi imperatives).
_DEV_VERB = r"खोल|बंद|चल|बना|लिख|पढ़|भूल|याद|खीच|भेज|दिखा|साफ|खाली|बदल|सेट|कर|ओपन"
_ACTION_VERB_RE = re.compile(
    rf"\b(?:{_VERB_STEM})[a-z]{{0,4}}\b|{_DEV_VERB}", re.IGNORECASE
)

# Explicit executable request (imperative or polite request) — starts with a verb.
_ACTION_REQUEST = re.compile(
    rf"^\s*(?:please\s+|kindly\s+)?(?:can\s+you\s+|could\s+you\s+|would\s+you\s+)?"
    rf"(?:{_VERB_STEM})[a-z]{{0,4}}\b|{_DEV_VERB}",
    re.IGNORECASE,
)

# Any concrete action mention (verb + target-ish), used for boundary defense.
_APP_LAUNCH = re.compile(
    rf"\b(?:{_VERB_STEM})[a-z]{{0,4}}\b.*\b(?:calculator|safari|notes|mail|terminal|"
    rf"browser|calendar|photos|maps|music|settings|app|file|files|folder|document|"
    rf"window|wifi|bluetooth|volume|brightness|trash|plugin|shortcut|workflow|"
    rf"screenshot|camera|reminder|telegram|website|url|workspace|project)\b",
    re.IGNORECASE,
)


def _has_non_executable_marker(text: str) -> bool:
    return bool(_NON_EXECUTABLE.search(text))


def is_executable_request(text: str) -> bool:
    """True only for a clear, standalone executable request.

    Any explanation / translation / quoted / reported / negated / hypothetical /
    embedded / ambiguous marker makes the request non-executable (fail closed).
    """
    if not text or not isinstance(text, str):
        return False
    if _has_non_executable_marker(text):
        return False
    return bool(_ACTION_REQUEST.match(text.strip()))


_STANDALONE_RELATIVE_SETTING = re.compile(
    r"(?:friday[, ]+)?(?:volume|brightness) thod[ai] (?:badha|kam) (?:kar )?do[.!।]?",
    re.IGNORECASE,
)


def blocks_dispatch(text: str) -> bool:
    """Boundary defense: block dispatch for non-executable phrasing that mentions
    an action across **any** executable category (H.3).

    A request that merely mentions / explains / quotes / negates / hypothesises /
    embeds an action is never dispatched, including legacy fallback paths that
    pass raw user text to the executor.
    """
    if not text or not isinstance(text, str):
        return False
    if _STANDALONE_RELATIVE_SETTING.fullmatch(text.strip()):
        return False
    return bool(_NON_EXECUTABLE.search(text) and _ACTION_VERB_RE.search(text))


def blocks_launch(text: str) -> bool:
    """Backward-compatible alias for the app-launch boundary (H.1)."""
    return blocks_dispatch(text)


def is_negated_request(text: str) -> bool:
    """True when the request is a negated instruction (H.5, all languages).

    A negated command ("Safari mat kholo", "don't open Safari") must be
    acknowledged and never dispatched. This is a pure negation check so callers
    can return a clean localized acknowledgement before any routing.
    """
    if not text or not isinstance(text, str):
        return False
    return bool(_NEGATED.search(text))


def mentions_action(text: str) -> bool:
    """True when ``text`` mentions a concrete executable action verb (H.5)."""
    if not text or not isinstance(text, str):
        return False
    return bool(_ACTION_VERB_RE.search(text))
