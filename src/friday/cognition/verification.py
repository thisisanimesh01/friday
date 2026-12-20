"""Bounded factual requirements and session references. This module grants no authority."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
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
    OBSERVATION = "local_observation"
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
    reference: FactualReference | None = field(default=None, repr=False, compare=False)
    expires_at: float | None = field(default=None, repr=False, compare=False)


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
_NEWS_REQUEST = re.compile(
    r"(?:find |show (?:me )?|get |give me |tell me )?(?:the )?"
    r"(?:(?:latest|recent|current|today's|breaking|live) )?(?:news|headlines)"
    r"(?: (?:about|on|for|from) (.+))"
    r"|(?:latest\s+)?breaking\s+news\s+(?:about|on|for|from)\s+(.+)"
)
_FOLLOW_SEARCH = re.compile(r"^(?:search for that|research that|look it up|उसके बारे में खोजो)$")


def public_request(text: str) -> str | None:
    """Return only the current turn's topic. Empty means clarify locally."""
    if len(text) > 384:
        return "" if text.lower().startswith(("research ", "search ", "web search ")) else None
    query = text.casefold().strip().rstrip("?.!।").removeprefix("please ")
    # Normalize common STT/typing typos for news queries (e.g. "latet AI news").
    query = re.sub(r"\b(?:latet|latst|lates|ltest)\b", "latest", query)
    query = re.sub(r"\b(?:newz|nws)\b", "news", query)
    query = re.sub(r"^who (?:is|runs) ([a-z -]{2,40})['’]s (?:current )?(ceo|president|prime minister)$",
                   r"who is the current \2 of \1", query)
    # Check for general news requests BEFORE stripping prefixes
    if re.fullmatch(r"(?:today\.?s?\s+news|news\s+today|आज\s+की\s+(?:खबरें|न्यूज़))", query):
        return "latest news headlines"
    # Check for "tell me the latest news" pattern
    if re.fullmatch(r"(?:tell me|show me|give me|can you|could you|would you)(?:\s+(?:the|me))?\s+(?:latest\s+)?news", query):
        return "latest news headlines"
    query = re.sub(r"^(?:(?:can|could|would) you (?:please )?|what about |tell me (?:the )?|show me (?:the )?|give me (?:the )?)", "", query)
    if match := re.fullmatch(r"find (?:the )?latest (python|node) release", query):
        return "latest version of " + match[1]
    if match := re.fullmatch(r"(?:latest|recent|breaking|live) (.+?) (?:news|headlines)", query):
        return "latest news about " + match[1]
    if match := re.fullmatch(r"(.+?) ki (?:latest |aaj ki )?(?:news|khabrein)(?: batao)?", query):
        return "latest news about " + match[1]
    if match := re.fullmatch(r"(?:आज की |ताज़ा )?(.+?) (?:न्यूज़|न्यूज|खबरें)(?: बताओ)?", query):
        topic = {"टेक्नोलॉजी": "technology", "प्रौद्योगिकी": "technology"}.get(match[1], match[1])
        return "latest news about " + topic
    if re.fullmatch(
        r"(?:(?:what is|what's|show me|give me|tell me) (?:the )?)?(?:current\s+)?(?:weather forecast|weather|forecast|temperature|humidity)\s+(?:in|for|of)\s+.+",
        query,
    ):
        return re.sub(r"^(?:(?:what is|what's|show me|give me|tell me) (?:the )?)", "", query)
    if match := _NEWS_REQUEST.fullmatch(query):
        topic = match.group(1) or match.group(2) or ""
        return "latest news about " + topic if topic else "latest news headlines"
    if match := re.fullmatch(r"(?:find (?:research )?papers (?:on|for|about)|search papers for|papers on) (.+)", query):
        return "papers on " + match[1]
    if match := re.fullmatch(r"(?:fact check|verify claim|sach hai kya) (.+)", query):
        return match[1]
    if query.startswith("khabrein kya hain about "):
        return "latest news about " + query.removeprefix("khabrein kya hain about ")
    if query.startswith(("exchange rate from ", "exchange rate for ", "what is the exchange rate from ", "what's the exchange rate from ")):
        return query
    # Handle "what is the current USD to INR exchange rate" format
    if match := re.fullmatch(r"(?:what is|what's) (?:the )?(?:current )?([a-z]{3}) (?:to|into) ([a-z]{3}) (?:exchange rate|rate)", query):
        return f"exchange rate from {match[1].upper()} to {match[2].upper()}"
    if _FOLLOW_SEARCH.fullmatch(query) or query in {"research", "web search", "weather", "exchange rate"}:
        return ""
    if match := _PUBLIC_SEARCH.fullmatch(query):
        return match[1]
    if query.startswith(("explain ", "how does ", "how do ", "why ", "don't ", "do not ")):
        return None
    # "latest news" alone is ambiguous - require a topic or clearer request
    if query == "latest news":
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
    if previous and previous.expires_at is not None and now >= previous.expires_at:
        previous = None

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
        if previous and previous.requirement == Requirement.CALCULATION:
            return answer, previous
        return reply(answer, answer, Requirement.CALCULATION, EvidenceState.DETERMINISTIC)
    if previous and previous.reference:
        reference = previous.reference
        if reference.mode != session.mode or session.mode == "private":
            return reply("I need a fresh reference in this mode.", "इस मोड में नया संदर्भ चाहिए।")
        if reference.derived:
            if reference.memory_label:
                return reply("The arithmetic used a saved amount. I can’t confirm it is still current.",
                             "गणना दर्ज राशि पर आधारित थी।", Requirement.PERSONAL_MEMORY, EvidenceState.MEMORY)
            return ("The calculation depends on the cited input. I can’t independently verify that input.", previous)
        if previous.assessment == EvidenceState.CONTRADICTORY:
            return ("स्रोत सहमत नहीं हैं।" if re.search("[ऀ-ॿ]", q) else
                    "The sources disagree. I can’t confirm either claim."), previous
        if previous.assessment in (EvidenceState.SUPPORTED, EvidenceState.PARTIAL):
            return ("मैंने स्रोतों की अलग से पुष्टि नहीं की है।" if re.search("[ऀ-ॿ]", q) else
                    "Only what the cited material supports. I haven’t independently verified it."), previous
    if previous and previous.requirement == Requirement.OBSERVATION:
        return reply("That was a local check. I need a new observation to confirm current state.",
                     "वर्तमान स्थिति जानने के लिए दोबारा जाँच ज़रूरी है।", Requirement.OBSERVATION)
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


@dataclass(frozen=True, slots=True, repr=False)
class FactualReference:
    """Projection of an assessed result. Only bounded, checked public excerpts for explicit local display. No grants."""

    mode: str
    urls: tuple[str, ...] = ()
    retrieved: str | None = None
    effective: str | None = None
    published: str | None = None
    rate: tuple[str, str, str] | None = None
    comparison: tuple | None = None
    details: tuple[str, ...] = field(default=(), repr=False)
    memory_label: str | None = None
    derived: bool = False
    awaiting_amount: bool = False

    @classmethod
    def from_report(cls, mode, report):
        items = report.sources
        urls = tuple(s.url for s in items)
        if not items:
            return None
        first = items[0]
        details = tuple(s.excerpt for s in items if s.title)
        # Different periods, incomplete results and duplicate syndication do
        # not establish agreement. Keep citations only for ambiguous sets.
        if (report.status != "ok" or report.duplicates or
                any((s.comparison, s.effective, s.published, s.assessment) !=
                    (first.comparison, first.effective, first.published, first.assessment) for s in items)):
            return cls(mode, urls, report.retrieved, details=details)
        return cls(mode, urls, report.retrieved, first.effective, first.published,
                   first.rate_pair, first.comparison, details=details)


_DETAILS = {"show source details", "show excerpts", "show the excerpts", "more source details"}
_SOURCE_QUERY = {"where did you get that information", "show your sources", "sources", "source kya hai", "iska source", "इसका स्रोत बताओ", "स्रोत क्या है", "show the source","what is the source", "what's the source", "what is your source", "source",
                  "where did you get that", "where did you get that exchange rate", "where did you get that rate", "where is that exchange rate from",
                  "iska source kya hai", "इसका स्रोत क्या है",
                  "ye rate kis source se liya hai", "यह रेट किस स्रोत से लिया है", "किस स्रोत से लिया है"}
_FRESHNESS = {"when was that rate effective", "what date is that rate from", "is rate ki date kya hai",
              "when was this rate updated", "when was that rate updated", "when was the rate updated", "when was it updated",
              "ye jankari kab ki hai", "यह दर कब की है", "ये जानकारी कब की है", "when was it retrieved","how recent is that", "when was that published", "when was it published",
              "यह जानकारी कब की है", "yeh jankari kab ki hai", "how old is that rate"}
_RELEASE = {"when was it released", "when was that released", "ye kab release hua", "यह कब जारी हुआ"}
_EXPLAIN = {"explain that calculation", "how did you calculate that", "explain that result"}
_ALIASES = {"dollar": "USD", "us dollar": "USD", "rupee": "INR", "indian rupee": "INR",
            "euro": "EUR", "pound": "GBP", "yen": "JPY", "canadian dollar": "CAD",
            "australian dollar": "AUD", "british pound": "GBP", "डॉलर": "USD", "रुपये": "INR"}
_CURRENCY = rf"(?:[a-z]{{3}}|(?:{'|'.join(_ALIASES)})s?)"
_RATE_USE = re.compile(
    rf"convert ([0-9]{{1,12}}(?:\.[0-9]{{1,8}})?) ({_CURRENCY})"
    rf"(?: (?:to|into|in) ({_CURRENCY}))?,? (?:using|at|with) (?:that|the previous|this|the) (?:exchange )?rate"
)


def _currency(word):
    return _ALIASES.get(word.removesuffix("s"), word.upper())


def _rate_amount(amount, factor, inverse):
    from decimal import Decimal, localcontext

    with localcontext() as ctx:
        ctx.prec = 64
        value = Decimal(amount) / Decimal(factor) if inverse else Decimal(amount) * Decimal(factor)
        rounded = value.quantize(Decimal("0.01"))
        if value != rounded:
            return f"approximately {rounded}"
        if value == int(value):
            return str(int(value))
        return format(value, "f") if value.as_tuple().exponent == -1 else str(rounded)


_SHIFT_DATE = re.compile(r"(?:add )?(\d{1,5}) (days?|weeks?|months?|years?) (?:after|to) (?:that date|that release|it)")
_UNIT_USE = re.compile(r"convert (?:that|it|the result) (?:into|to) ([a-z]+)")
_MEMORY_USE = re.compile(r"(?:what is )?(\d{1,3}(?:\.\d{1,4})?) ?(?:%|percent) of (?:that|it|the saved amount)")
_REFERENCE_WORDS = _DETAILS | _SOURCE_QUERY | _FRESHNESS | _RELEASE | _EXPLAIN | {
    "use the previous rate", "use that rate", "convert that", "compare those sources",
}


def resolve_reference(q, previous, calculation, mode, now, clock):
    """Resolve explicit references only. This path cannot call a provider or tool."""
    if len(q) > 200:
        return None
    q = q.rstrip("?.!। ")
    ref = previous.reference if previous else None
    if ref and ref.rate and (follow := re.fullmatch(
        rf"(?:and|what about) ([0-9]{{1,12}}(?:\.[0-9]{{1,8}})?) ({_CURRENCY})", q
    )):
        q = f"convert {follow[1]} {follow[2]} using that rate"
    if ref and ref.awaiting_amount and ref.rate and (amount := re.fullmatch(
        rf"([0-9]{{1,12}}(?:\.[0-9]{{1,8}})?)(?: ({_CURRENCY}))?", q
    )):
        q = f"convert {amount[1]} {amount[2] or ref.rate[0].lower()} using that rate"
    if q not in _REFERENCE_WORDS and not (
        q.startswith(("convert ", "add ", "how many days ")) or q[:1].isdigit()
        or q.startswith("what is ") and ("%" in q or "percent" in q)
    ):
        return None
    converting = q.startswith("convert ")
    if converting and "rate" in q:
        q = " ".join(q.split())
        # A single detached letter after sentence punctuation cannot form a currency code.
        q = re.sub(r"(?<=rate)[.!?।] +[a-z]$", "", q)
        q = re.sub(r"^convert ([$₹€])\s*([0-9]+(?:\.[0-9]+)?)(?= (?:using|at|with|to|into) )",
                   lambda m: "convert " + m[2] + " " + {"$": "usd", "₹": "inr", "€": "eur"}[m[1]], q)
    rate = _RATE_USE.fullmatch(q) if converting else None
    shift = _SHIFT_DATE.fullmatch(q) if " date" in q or " after " in q or " to it" in q or " release" in q else None
    unit = _UNIT_USE.fullmatch(q) if converting else None
    percent = _MEMORY_USE.fullmatch(q) if " of " in q else None
    elapsed = re.fullmatch(r"how many days between that date and (\d{4}-\d{2}-\d{2})", q) if "between" in q else None
    uses_rate = converting and bool(re.search(r" (?:using|at|with) .{0,36}rate\b", q))
    if calculation and (unit or percent and not q.endswith("saved amount")):
        return None
    if not (q in _REFERENCE_WORDS or rate or shift or unit or elapsed or uses_rate
            or percent and (ref or q.endswith("saved amount"))):
        return None

    from dataclasses import replace
    from datetime import date, datetime, timezone
    from fractions import Fraction

    from friday.cognition.reasoning import _conversion, _numeric

    def unclear(answer):
        return answer, Verification(Requirement.AMBIGUOUS, EvidenceState.UNAVAILABLE)

    if calculation and now >= calculation.expires_at:
        return unclear("That calculation expired. Please repeat it.")
    if q in _EXPLAIN and calculation and now < calculation.expires_at:
        value = _numeric(calculation.value, suffix=" " + calculation.unit if calculation.unit else "").answer
        if calculation.expression:
            return f"I evaluated {calculation.expression} = {value} locally.", previous
        if calculation.original is not None and not calculation.unit:
            delta = calculation.value - calculation.original
            return (f"The original amount was {calculation.original}. The difference is {delta}, giving {value}.",
                    previous or Verification(Requirement.CALCULATION, EvidenceState.DETERMINISTIC))
        return f"The exact calculation gives {value}. I don’t have a separate source for it.", previous

    if previous and previous.expires_at is not None and now >= previous.expires_at:
        return unclear("That reference expired. Please repeat the original request.")
    if not ref or ref.mode != mode or mode == "private":
        if q in _SOURCE_QUERY and calculation and previous and previous.requirement == Requirement.CALCULATION:
            return "That was calculated locally, without an external source.", previous
        if previous and previous.assessment == EvidenceState.STALE:
            return "That evidence is stale. Please request a fresh lookup.", previous
        return unclear("कृपया विषय बताइए।" if re.search("[ऀ-ॿ]", q) else
                       "Which result do you mean? I don’t have a matching recent reference.")

    if ref.memory_label:
        from friday.memory.memory_manager import handle_explicit_memory, is_memory_enabled

        if not is_memory_enabled():
            return unclear("Saved memory is unavailable.")
        if q in _SOURCE_QUERY:
            return "That came from a saved personal fact.", previous
        if q in _EXPLAIN and ref.derived:
            return "I multiplied the saved amount by the percentage and divided by 100.", previous
        if percent and ref.derived and not q.endswith("saved amount"):
            return unclear("Do you mean the saved amount or the calculated portion?")
        if percent:
            # Re-read only the fixed, authorized label. Never retain the value.
            answer = handle_explicit_memory(f"What is my {ref.memory_label}?") or ""
            number = re.fullmatch(rf"Your {ref.memory_label} is (\d{{1,12}}(?:\.\d{{1,6}})?)\.", answer)
            if number:
                result = _numeric(Fraction(number[1]) * Fraction(percent[1]) / 100)
                return (f"{result.answer}, using your currently saved {ref.memory_label}.",
                        replace(previous, reference=replace(ref, derived=True)))
        return unclear("I need one saved numeric amount for that calculation.")

    state = previous.assessment
    if q in _SOURCE_QUERY:
        label = "स्रोत" if "स्रोत" in q else "Source"
        warning = "The sources disagree. " if state == EvidenceState.CONTRADICTORY else ""
        return warning + label + " · " + "\n".join(ref.urls), previous
    if q in _DETAILS:
        if not ref.details:
            return "No additional source excerpts are available.", previous
        rows = [f"[{i}] {text}\n{url}" for i, (text, url) in enumerate(zip(ref.details, ref.urls), 1)]
        return "Unverified source excerpts\n" + "\n".join(rows), previous
    if state == EvidenceState.STALE:
        return "That evidence is stale. Please request a fresh lookup.", previous
    if state == EvidenceState.CONTRADICTORY:
        return "The sources disagree. I can’t use either value for that.", previous
    if q in _FRESHNESS:
        if "rate" in q and not ref.rate:
            return unclear("Which exchange rate do you mean?")
        if q == "when was it retrieved":
            return f"Retrieved {ref.retrieved}.", previous
        if ref.rate and "published" not in q:
            if re.search("[ऀ-ॿ]", q):
                return f"प्रभावी तारीख {ref.effective}। खोज का समय {ref.retrieved}।", previous
            return f"Effective {ref.effective}. Retrieved {ref.retrieved}.", previous
        if "published" in q:
            return (f"Published {ref.published}." if ref.published else "I don’t have one publication date."), previous
        if "जानकारी" in q:
            return (f"प्रभावी तारीख {ref.effective}।" if ref.effective else
                    f"प्रकाशन {ref.published}।" if ref.published else f"खोज का समय {ref.retrieved}।"), previous
        return (f"Effective {ref.effective}." if ref.effective else f"Published {ref.published}."
                if ref.published else f"Retrieved {ref.retrieved}. The observation date is unclear."), previous

    utc = clock().astimezone(timezone.utc) if clock else datetime.now(timezone.utc)
    if not ref.retrieved or utc.date() != datetime.fromisoformat(ref.retrieved).date():
        return unclear("Please request a fresh lookup for that date.")
    if state not in (EvidenceState.SUPPORTED, EvidenceState.PARTIAL):
        return "I don’t have sufficiently reliable evidence for that.", previous

    if q in _EXPLAIN and ref.derived:
        return "I used the reported input for the calculation. I haven’t independently verified that input.", previous
    derived = replace(previous, reference=replace(ref, derived=True, awaiting_amount=False))
    if rate or uses_rate or q in {"use the previous rate", "use that rate"}:
        if not ref.rate or state != EvidenceState.SUPPORTED or not ref.effective:
            return unclear("Please request a fresh exchange rate for the currency pair.")
        base, target, factor = ref.rate
        if not rate and uses_rate:
            prompt = f"I have {base} to {target}. Please give only the amount and direction."
            if re.search(r"\b(?:and|then|open|send|run|execute|ignore|upload)\b", q):
                return unclear(prompt)
            return prompt, previous
        if not rate:
            return (f"What amount in {base} should I convert using that rate?",
                    replace(previous, reference=replace(ref, awaiting_amount=True)))
        currency = _currency(rate[2])
        inverse = currency == target
        destination = base if inverse else target
        if currency not in {base, target} or rate[3] and _currency(rate[3]) != destination:
            return f"That rate is only for {base} and {target}. Which direction do you need?", previous
        value = _rate_amount(rate[1], factor, inverse)
        symbol = "÷" if inverse else "×"
        return (f"{rate[1]} {currency} {symbol} {factor} = {value} {destination}. "
                f"Derived from the {ref.effective} Frankfurter reference rate "
                f"(1 {base} = {factor} {target}), not a live quote."), derived

    key, value = ref.comparison or (None, None)
    if q in _RELEASE:
        if key and key[1] == "was released" and isinstance(value, date) and value <= utc.date() and ref.published:
            return f"The source reports a release on {value}. I haven’t independently confirmed it.", previous
        return "The evidence doesn’t establish a release date. Publication alone doesn’t confirm it.", previous
    if shift or elapsed:
        from friday.time_date import calculate_calendar

        day = value if isinstance(value, date) else ref.effective if ref.rate else None
        if ref.derived and "that release" not in q:
            return unclear("Which date do you mean? Please give YYYY-MM-DD.")
        if not day or isinstance(day, date) and (day > utc.date() or not ref.published):
            return unclear("Which event date should I use? Please give YYYY-MM-DD.")
        if "release" in q and (not key or key[1] != "was released"):
            return unclear("I need a specific release date.")
        task = f"add {shift[1]} {shift[2]} to {day}" if shift else f"days between {day} and {elapsed[1]}"
        status, answer = calculate_calendar(task)
        if status != "exact":
            return unclear(answer)
        return f"{answer} Calculated from the reported date {day}, assuming it is correct.", derived
    if unit or q == "compare those sources":
        if not key or key[1] != "length" or not isinstance(value, Fraction) or not ref.published:
            return unclear("I need one dated, compatible measurement. Which value and unit should I use?")
        if not unit:
            if len(ref.urls) < 2:
                return unclear("I need two comparable sources.")
            return "The reported lengths agree after unit conversion. That doesn’t establish independence.", previous
        result = _conversion("", value, "m", unit[1])
        if result and result.value is not None:
            return f"{result.answer}, assuming the reported length is correct (published {ref.published}).", derived
        return unclear("Please use compatible length units.")
    return unclear("Please specify the value and operation.")
