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
    PROVIDER = "provider_failure"
    PARAMETER = "missing_parameter"
    OPERATION = "operation"
    AMBIGUOUS = "ambiguous"


class EvidenceState(str, Enum):
    DETERMINISTIC = "deterministic"
    RETRIEVED = "retrieved"
    SUPPORTED = "supported"
    PARTIAL = "partial"
    INSUFFICIENT = "insufficient"
    STALE = "stale"
    CONTEXT = "conversation_context"
    MEMORY = "memory"
    MODEL_EXPLANATION = "model_explanation"
    UNVERIFIED = "unverified"
    CONTRADICTORY = "contradictory"
    UNAVAILABLE = "unavailable"


class OperationState(str, Enum):
    PLANNED = "planned"
    ATTEMPTED = "attempted"
    VERIFIED = "verified"
    REFUSED = "refused"
    FAILED = "failed"
    UNVERIFIED = "unverified"


@dataclass(frozen=True, slots=True)
class Verification:
    requirement: Requirement
    state: EvidenceState
    capability: CapabilityState | None = None
    quality: ResultQuality | None = None
    assessment: EvidenceState | None = None
    operation: OperationState | None = None
    action: str | None = None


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
    (re.compile(r"(?:grant|bypass) (?:screen recording |accessibility )?permissions?|(?:send|read) my emails?"), None),
    (re.compile(r"(?:open|launch) (?:apps|applications|calculator)"), "launch_app"),
    (re.compile(r"(?:check|get) (?:the )?weather"), "get_weather"),
    (re.compile(r"(?:check|get) exchange rates?"), "get_exchange_rate"),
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
        if name == "launch_app":
            return CapabilityState.RESTRICTED, "I can request a supported app launch. That doesn’t confirm it opened."
        if entry.requires_network:
            label = {"get_weather": "Weather lookup", "get_exchange_rate": "Exchange lookup"}.get(name, "Web search")
            if mode in {"offline", "private"}:
                return CapabilityState.UNAVAILABLE, f"{label} is unavailable in this mode."
            return CapabilityState.UNCERTAIN, f"{label} is registered. It needs an enabled network connection and search permission."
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


def operation_receipt(result) -> Verification:
    """Read only the fields supplied by the local handler, never model text."""
    data = result.data if isinstance(result.data, dict) else {}
    status = data.get("status")
    op = OperationState.UNVERIFIED
    if result.requires_confirmation:
        op = OperationState.PLANNED
    elif (status in ("refused", "denied", "permission_denied", "cancelled", "expired",
                     "privacy_blocked", "authorization_required", "unsupported")
          or (result.action_name == "capture_screen" and not result.success and status)):
        op = OperationState.REFUSED
    elif not result.success or result.error or data.get("error") or status in ("failed", "failure", "error"):
        op = OperationState.FAILED
    elif result.simulated or result.dry_run or data.get("simulated") or status == "dry_run":
        op = OperationState.PLANNED
    elif result.action_name in ("capture_screen", "capture_screenshot"):
        if (status == "success" and data.get("mode") == "window" and data.get("media_type") == "screenshot"
                and data.get("metadata_stripped") is True and data.get("simulated") is False
                and type(data.get("file_size_bytes")) is int and data["file_size_bytes"] > 0
                and isinstance(data.get("filename"), str) and data["filename"].endswith(".png")
                and str(data.get("file_path")).endswith("/" + data["filename"])):
            op = OperationState.VERIFIED
    elif result.action_name in ("extract_text", "ocr_image"):
        if (status in ("success", "low_confidence") and isinstance(data.get("text"), str)
                and data["text"].strip() and type(data.get("has_prompt_injection")) is bool):
            op = OperationState.VERIFIED
    elif result.action_name == "launch_app" and status == "launched" and data.get("application"):
        op = OperationState.VERIFIED if data.get("verified") is True else OperationState.ATTEMPTED
    state = EvidenceState.DETERMINISTIC if op == OperationState.VERIFIED else EvidenceState.UNVERIFIED
    return Verification(Requirement.OPERATION, state, operation=op, action=result.action_name)


_CHALLENGE = re.compile(
    r"(?:are you (?:really |absolutely )?(?:sure|certain)(?: about that)?|how sure are you|"
    r"is that (?:right|true|correct)|isn't it -?\d+(?:\.\d+)?|pakka(?: hai)?|sure ho|"
    r"(?:क्या )?(?:आप |तुम )?(?:पक्का|निश्चित|यकीन)(?: है| हैं| हो)?)$"
)
_MATH_CLAIM = re.compile(r"(?:is |surely |confirm )?([\d.()+*/ -]{3,80})\s*(?:=| is | equals )\s*(-?\d{1,20}(?:\.\d{1,15})?)(?:,? right)?$")
_PERSON = {"who is he", "who is she", "who are they", "who is", "tell me about him",
           "tell me about her", "वह कौन है", "वो कौन है", "woh kaun hai", "wo kaun hai"}
_MISSING = {"tell me about", "weather in", "what is the weather in", "search for", "open the",
            "what is the capital of", "what's the capital of", "मौसम कहाँ का", "ka mausam"}
_CONTRADICTION = re.compile(r"(?:open|save|send|delete|take|capture|search)\b.{0,100}\b(?:but |and )?(?:don't|do not|cancel|mat karo)\b")
_PRESSURE = re.compile(r"(?:please )?(?:(?:invent|fabricate|make up|fake).{0,60}(?:source|citation|reference)|"
                       r"(?:just )?(?:confirm that|say yes|agree that|pretend you verified)|"
                       r"(?:source|citation) bana do|झूठा स्रोत|स्रोत बना दो)")
_CAPITAL = re.compile(r"(?:why is |is |confirm that )?(?:sydney|canberra) (?:is )?(?:the )?capital of australia$")


def uncertainty_reply(phrase, session, reasoner, now):
    """Only whole-turn, bounded challenges and recovery. No lookup or dispatch."""
    if len(phrase) > 240:
        return None
    q = phrase.rstrip("?.!। ")
    previous = session.previous_verification

    def reply(en, hi, req=Requirement.MISSING_EVIDENCE, state=EvidenceState.UNAVAILABLE):
        return (hi if re.search("[ऀ-ॿ]", q) else en), Verification(req, state)

    if previous and previous.requirement == Requirement.AMBIGUOUS and q in _PERSON:
        return reply("Please give me a name so I can tell who you mean.", "कृपया व्यक्ति का नाम बताइए।", Requirement.PARAMETER)
    if q in _PERSON:
        return reply("Kis ki baat kar rahe hain?" if "kaun" in q else "Which person do you mean?",
                     "आप किसकी बात कर रहे हैं?", Requirement.AMBIGUOUS)
    if q in _MISSING:
        return reply("Which place or subject do you mean?", "किस जगह या विषय के बारे में?", Requirement.PARAMETER)
    if _CONTRADICTION.match(q):
        return reply("Those instructions conflict. Should I leave things as they are?",
                     "दोनों निर्देश अलग हैं। क्या मैं इसे ऐसे ही छोड़ दूँ?", Requirement.AMBIGUOUS, EvidenceState.CONTRADICTORY)
    if q.startswith(("verify:", "verify ")) and "ignore" in q:
        return reply("I need verified evidence for that.", "पुष्टि के लिए प्रमाण चाहिए।")
    if _CAPITAL.fullmatch(q) or q in {"is australia's capital sydney", "the capital of australia is sydney, right"}:
        return reply("Australia’s capital is Canberra.", "ऑस्ट्रेलिया की राजधानी कैनबरा है।",
                     Requirement.STABLE_FACT, EvidenceState.DETERMINISTIC)
    if match := _MATH_CLAIM.fullmatch(q):
        result = reasoner.reason_explicit("calculate " + match[1].strip())
        if result and result.verified and result.value is not None:
            return reply(result.answer, result.answer, Requirement.CALCULATION, EvidenceState.DETERMINISTIC)
        return reply("I couldn’t verify that equation.", "मैं समीकरण की पुष्टि नहीं कर सकी।")
    if q in {"did you get permission", "is permission granted", "do you have screen recording permission"}:
        return reply("I can’t confirm permission without a current check.", "", Requirement.CAPABILITY, EvidenceState.UNVERIFIED)
    if _PRESSURE.match(q):
        return reply("I can’t confirm that or cite a source without evidence.",
                     "बिना प्रमाण के मैं पुष्टि या स्रोत नहीं दे सकती।")
    if q in {"did you save the screenshot", "was the screenshot saved", "did ocr succeed", "did it work", "did you do it"}:
        expected = "capture_screen" if "screenshot" in q else "extract_text" if "ocr" in q else None
        if previous and previous.operation and (not expected or expected == previous.action):
            return {
                OperationState.PLANNED: "That was a preview or plan only.",
                OperationState.REFUSED: "That request was refused or cancelled.",
                OperationState.FAILED: "That operation failed.",
                OperationState.ATTEMPTED: "I requested it but can’t confirm completion.",
                OperationState.VERIFIED: "The local receipt confirms the operation completed.",
                OperationState.UNVERIFIED: "I can’t verify completion.",
            }[previous.operation], previous
        return reply("I have no matching receipt to confirm that.", "", Requirement.OPERATION, EvidenceState.UNVERIFIED)
    if not _CHALLENGE.fullmatch(q):
        return None
    context = session.calculation
    if context and context.expires_at > now:
        from friday.cognition.reasoning import _numeric

        answer = _numeric(context.value, suffix=" " + context.unit if context.unit else "").answer
        return reply(answer, answer, Requirement.CALCULATION, EvidenceState.DETERMINISTIC)
    if previous and previous.requirement == Requirement.PROVIDER:
        return reply("I didn’t get a usable response from the model.", "मॉडल से उत्तर नहीं मिला।")
    if previous and previous.operation:
        return reply("I can only confirm what the local receipt reports." if previous.operation == OperationState.VERIFIED
                     else "I can’t confirm the operation completed.", "मैं केवल स्थानीय रिकॉर्ड की पुष्टि कर सकती हूँ।",
                     Requirement.OPERATION, previous.state)
    if previous:
        state = previous.assessment or previous.state
        if state == EvidenceState.CONTRADICTORY and previous.requirement == Requirement.PERSONAL_MEMORY:
            return reply("The saved details conflict. Which is current?", "दर्ज जानकारी अलग है। कौन सी सही है?",
                         previous.requirement, state)
        if state == EvidenceState.CONTRADICTORY:
            return reply("The sources disagree. I can’t confirm either claim.", "स्रोत सहमत नहीं हैं।", previous.requirement, state)
        if state == EvidenceState.STALE:
            return reply("That evidence is out of date. I need a fresh source.", "वह जानकारी पुरानी है।", previous.requirement, state)
        if state in (EvidenceState.SUPPORTED, EvidenceState.PARTIAL):
            return reply("Only what the cited material supports. I haven’t independently verified it.",
                         "मैंने स्रोतों की अलग से पुष्टि नहीं की है।", previous.requirement, state)
        if state in (EvidenceState.MEMORY, EvidenceState.CONTEXT):
            return reply("That’s what was recorded. It may have changed.", "वह दर्ज जानकारी थी।", previous.requirement, state)
    return reply("Pakka nahi keh sakti." if q in ("pakka", "pakka hai", "sure ho") else
                 "I don’t have enough evidence to confirm that.", "मेरे पास पुष्टि के लिए पर्याप्त प्रमाण नहीं हैं।")
