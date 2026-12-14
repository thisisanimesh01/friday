"""Bounded, turn-local factual requirements. This module grants no authority."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

from friday.cognition.nlu_contracts import IntentCategory
from friday.cognition.reasoning_contracts import ResultQuality


class Requirement(str, Enum):
    CONVERSATION = "conversation"
    EDUCATIONAL = "educational"
    STABLE_FACT = "stable_fact"
    CURRENT_EVIDENCE = "current_evidence"
    CALCULATION = "calculation"
    PERSONAL_MEMORY = "personal_memory"
    CAPABILITY = "capability"
    MISSING_EVIDENCE = "missing_evidence"
    AMBIGUOUS = "ambiguous"


class EvidenceState(str, Enum):
    DETERMINISTIC = "deterministic"
    RETRIEVED = "retrieved"
    SUPPORTED = "supported"
    PARTIAL = "partial"
    INSUFFICIENT = "insufficient"
    STALE = "stale"
    MEMORY = "memory"
    MODEL_EXPLANATION = "model_explanation"
    UNVERIFIED = "unverified"
    CONTRADICTORY = "contradictory"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True, slots=True)
class Verification:
    requirement: Requirement
    state: EvidenceState
    capability: CapabilityState | None = None
    quality: ResultQuality | None = None
    assessment: EvidenceState | None = None


_QUESTION = re.compile(
    r"^(?:who|what|which|where|when|how (?:many|much|old))\b(?! (?:should|could|would)\b)"
    r"|^(?:क्या|कौन|कहाँ|कब|कितन[ाेी])(?:\s|$)"
    r"|(?:\s|^)(?:kaun|kaise|kab|kahan|kitn[aei]|kya|कौन|कब|कितन[ाेी]|क्या)"
    r"(?: (?:hai|hain|है|हैं|थे|था))?$"
)
_CURRENT = re.compile(
    r"\b(?:current (?:president|prime minister|leader|mayor|governor|ceo|price|exchange rate|population|inflation|ranking|score|status)|currently|latest|today(?:'s)?|right now|as of now|this week|"
    r"present[- ]day|live price|aaj(?: ka| ki)?|abhi|filhaal)\b|वर्तमान|नवीनतम|ताज़ा|आज|अभी"
)
_CURRENT_HOLDER = re.compile(
    r"^who (?:is|are) (?!.*\b(?:first|former|previous|in [12]\d{3})\b).{0,100}"
    r"\b(?:president|prime minister|mayor|governor|chief executive|ceo)\b"
    r"|(?:राष्ट्रपति|प्रधानमंत्री|मुख्यमंत्री|prime minister|president) (?:कौन|kaun) (?:है|हैं|hai|hain)$"
)
_EVIDENCE_CHECK = re.compile(
    r"^(?:verify|fact[- ]check|corroborate|confirm from (?:independent )?(?:sources|evidence))\b"
    r"|^(?:सत्यापित|पुष्टि)\s|\b(?:verify|fact check) kar(?:o| do)\b"
)
_CONFLICT = re.compile(
    r"\b(?:sources|reports|accounts) (?:disagree|conflict|contradict each other)\b"
    r"|स्रोतों में मतभेद|\bsources (?:mein|me) (?:matbhed|difference)\b"
)
_PERSONAL = re.compile(r"^(?:what (?:is|was) my|what's my|do you remember|what did i say about)\b")


def assess_model_turn(text: str, category: IntentCategory | None) -> Verification:
    """Describe the evidence available at conversational-model dispatch."""
    # Long text stays on the existing conversation path. Its contents are not
    # interpreted as evidence or authority by this lightweight policy.
    if len(text) > 240:
        return Verification(Requirement.CONVERSATION, EvidenceState.MODEL_EXPLANATION)
    phrase = " ".join(text.casefold().rstrip("?.!। ").split())
    if _EVIDENCE_CHECK.search(phrase):
        result = EvidenceState.CONTRADICTORY if _CONFLICT.search(phrase) else EvidenceState.UNAVAILABLE
        return Verification(Requirement.MISSING_EVIDENCE, result)
    question = _QUESTION.search(phrase)
    if _PERSONAL.match(phrase):
        return Verification(Requirement.PERSONAL_MEMORY, EvidenceState.UNVERIFIED)
    if question and (_CURRENT.search(phrase) or _CURRENT_HOLDER.search(phrase)):
        return Verification(Requirement.CURRENT_EVIDENCE, EvidenceState.UNAVAILABLE)
    if category == IntentCategory.MATHEMATICAL:
        return Verification(Requirement.CALCULATION, EvidenceState.UNVERIFIED)
    if category == IntentCategory.MEMORY_OPERATION:
        return Verification(Requirement.PERSONAL_MEMORY, EvidenceState.UNVERIFIED)
    if category == IntentCategory.EDUCATIONAL_FACTUAL:
        return Verification(Requirement.EDUCATIONAL, EvidenceState.MODEL_EXPLANATION)
    if question:
        return Verification(Requirement.STABLE_FACT, EvidenceState.UNVERIFIED)
    return Verification(Requirement.CONVERSATION, EvidenceState.MODEL_EXPLANATION)


# These aliases identify questions about specific operations. The existing
# registry decides whether the mapped operation exists. The aliases themselves
# confer no permissions, runtime readiness, or support for additional scopes.
_CAPABILITY = re.compile(
    r"^(?:do you support|are you able to|can friday|can you|क्या (?:आप|तुम)|kya (?:aap|tum))\s+"
)
_CAPABILITY_TOPICS = (
    (re.compile(r"(?:capture|take) (?:an? |any |arbitrary |the )?(?:full[- ]screen|whole screen|entire screen|any window|arbitrary window)(?: screenshot)?"), None),
    (re.compile(r"(?:access|use|turn on) (?:the |my )?(?:camera|webcam)|arbitrary screen access"), None),
    (re.compile(r"(?:take |capture )?(?:calculator screenshots?|screenshots)|(?:(?:कैलकुलेटर|calculator) (?:का )?)?(?:स्क्रीन ?शॉट|screenshot) (?:ले सकते हैं|ले सकती हैं|ले सकती हो|le sakte ho|le sakti ho)"), "capture_screen"),
    (re.compile(r"(?:read|extract) text from (?:local images|workspace images|screenshots)|(?:local |image )?ocr"), "extract_text"),
    (re.compile(r"(?:search|browse) (?:the )?web|web search"), "web_search"),
    (re.compile(r"(?:inspect|read) (?:the )?focused window(?: metadata)?"), "get_active_window_context"),
    (re.compile(r"(?:read|reading) (?:the )?battery (?:level|status)"), "get_battery"),
)


class CapabilityState(str, Enum):
    VERIFIED = "implemented_and_verified"
    RESTRICTED = "implemented_with_restrictions"
    UNAVAILABLE = "currently_unavailable"
    PERMISSION_REQUIRED = "permission_required"
    UNSUPPORTED = "unsupported"
    UNCERTAIN = "uncertain"


def describe_capability(text: str, mode: str) -> tuple[CapabilityState, str] | None:
    """Read registered capability metadata without checking devices or executing."""
    if len(text) > 160:
        return None
    prefix = _CAPABILITY.match(text)
    if not prefix:
        return None
    topic = text[prefix.end():].rstrip("?.!। ").strip()
    for pattern, name in _CAPABILITY_TOPICS:
        if not pattern.fullmatch(topic):
            continue
        if name is None:
            return CapabilityState.UNSUPPORTED, "I don't support that operation. Screenshot capture is limited to one reviewed Calculator window."
        from friday.macos.registry import default_registry

        entry = default_registry.get(name)
        if entry is None:
            return CapabilityState.UNAVAILABLE, "That operation is unavailable in this session."
        if entry.requires_network:
            if mode in {"offline", "private"}:
                return CapabilityState.UNAVAILABLE, "Web search is unavailable in this mode."
            return CapabilityState.UNCERTAIN, "Web search is registered. It needs an enabled network connection and search permission."
        if name == "capture_screen":
            return CapabilityState.PERMISSION_REQUIRED, (
                "I can review one active Calculator window for a screenshot. "
                "Screen Recording permission and the visible confirmation code are required."
            )
        if name == "get_battery":
            return CapabilityState.VERIFIED, "I can check the battery level on this Mac."
        if name == "extract_text":
            return CapabilityState.RESTRICTED, (
                "I can read text locally from an explicitly selected eligible workspace PNG. "
                "Recognition quality depends on the image and installed languages."
            )
        return CapabilityState.PERMISSION_REQUIRED, (
            "I can read supported focused-window metadata locally. "
            "Focused-window checks require Accessibility permission."
        )
    if text.startswith("do you support "):
        return CapabilityState.UNCERTAIN, "I can’t confirm support for that feature. Which operation do you mean?"
    return None


# Only explicit, whole-turn requests can enter review. These rules grant no access.
_PUBLIC_SEARCH = re.compile(
    r"^(?:research(?: on| karo)?|topic research|deep research|internet par search karo|(?:web )?search(?: the web| web)?(?: for)?|look up|google karo|खोजो|सर्च करो) (.+)$"
)
_TOPICAL = re.compile(
    r"^(?:(?:what(?: is|'s| are) (?:the )?)?(?:latest (?:news|release|version|updates?)|recent events|"
    r"current (?:stock |share )?price|news today|weather (?:in|of)|current weather in|exchange rate today|"
    r"temperature in|ताज़ा खबर|आज का मौसम|aaj ka mausam|latest khabar)\b"
    r"|(?:who is|who's) (?:the )?(?:current )?(?:ceo|chief executive|president|prime minister) of "
    r"|(?:what(?: is|'s) )?(?:[a-z]+ ){1,4}(?:latest (?:version|release)|stock price|release date)$"
    r"|(?:आज |aaj |abhi )?.{2,45} (?:का मौसम|ka mausam|की ताज़ा खबर|ki latest news|का सीईओ|ka ceo|"
    r"का नया संस्करण|ka latest version|के राष्ट्रपति|के प्रधानमंत्री)(?: .{1,24})?$)"
)
_FOLLOW_SEARCH = re.compile(r"^(?:search for that|research that|look it up|उसके बारे में खोजो)$")


def public_request(text: str) -> str | None:
    """Return only the current turn's topic. Empty means clarify locally."""
    if len(text) > 384:
        return "" if text.lower().startswith(("research ", "search ", "web search ")) else None
    query = text.casefold().strip().rstrip("?.!।").removeprefix("please ")
    query = re.sub(r"^(?:(?:can|could|would) you (?:please )?|what about )", "", query)
    if query.startswith(("news about ", "khabrein kya hain about ", "exchange rate for ", "what is the exchange rate from ", "what's the exchange rate from ")):
        return query
    if _FOLLOW_SEARCH.fullmatch(query) or query in {"research", "web search", "latest news", "weather", "exchange rate"}:
        return ""
    if match := _PUBLIC_SEARCH.fullmatch(query):
        return match[1]
    if query.startswith(("explain ", "how does ", "how do ", "why ", "don't ", "do not ")):
        return None
    if _TOPICAL.match(query):
        return query
    return None
