import os
import queue
import re
import sys
import threading
import time
import warnings
from collections import deque
from contextlib import ExitStack, closing, contextmanager, nullcontext
from typing import Callable, Optional

warnings.filterwarnings("ignore")

# Silence transformers/huggingface logs BEFORE importing friday modules
os.environ["TF_CPP_MIN_LOG_LEVEL"] = "3"
os.environ["TRANSFORMERS_VERBOSITY"] = "error"
os.environ["TOKENIZERS_PARALLELISM"] = "false"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["HF_HUB_DISABLE_PROGRESS_BARS"] = "1"
os.environ["TRANSFORMERS_NO_ADVISORY_WARNINGS"] = "1"
os.environ.setdefault("CT2_VERBOSE", "0")

# ruff: noqa: E402 - imports after env setup for log silencing
from friday import runtime_mode
from friday.adaptive_policy import record_feedback  # noqa: F401
from friday.audio.lifecycle import AudioLifecycle, AudioState
from friday.brain import PROVIDER_UNAVAILABLE, ask_friday_stream
from friday.cognition import SessionContext, TurnKind, get_core
from friday.cognition.contextual_interpretation import repair_spoken_conversation
from friday.cognition.contracts import ModelStrategy
from friday.commands import execute_command, extract_filename  # noqa: F401
from friday.core.router import get_capability_router  # noqa: F401
from friday.diagnostics import get_collector, is_diagnostics_enabled
from friday.logger import get_logger
from friday.macos.registry import default_registry  # noqa: F401
from friday.macos.router import format_action_result, format_resource_result, route_macos_intent  # noqa: F401
from friday.memory.intelligence import parse_memory_command  # noqa: F401
from friday.memory.memory_manager import (
    forget_memory,  # noqa: F401
    handle_explicit_memory,  # noqa: F401
    is_memory_enabled,
    store_memory,  # noqa: F401
)
from friday.personality import get_personality_config, sanitize_terminal_text
from friday.plugin_loader import handle_plugin, load_plugins  # noqa: F401
from friday.plugins.framework import SafeCalculator  # noqa: F401
from friday.runtime_mode import (
    VALID_MODES,
    ConnectivityState,
    ConnectivityStatus,
    connectivity_state,
    set_mode,
    startup_connectivity_assessment,
)
from friday.sandbox.file_manager import delete_file, delete_folder, empty_trash  # noqa: F401
from friday.security.permission_manager import confirm_action  # noqa: F401
from friday.security.privacy_guard import references_protected_location
from friday.time_date import answer_calendar_question  # noqa: F401


def describe_audio_error(exc: BaseException) -> str:
    """Return a stage-agnostic description of an audio failure.

    Includes the concrete exception type, the numeric CoreAudio/PortAudio error
    code when present (``PortAudioError.args[0]`` or ``OSError.errno``), and the
    message. Never includes raw audio or user speech.
    """
    code: int | None = None
    args = getattr(exc, "args", None)
    if args and isinstance(args[0], int):
        code = args[0]
    if code is None:
        errno = getattr(exc, "errno", None)
        if isinstance(errno, int):
            code = errno
    name = type(exc).__name__
    message = str(exc).strip() or "<no message>"
    if code is not None:
        return f"{name}(code={code}): {message}"
    return f"{name}: {message}"


def describe_tts_failure_note(stage: str, detail: Optional[str] = None) -> str:
    """Build a precise audio-TTS failure note.

    Never guesses the root cause: includes the failing stage and, when known,
    the captured error detail.
    """
    if detail:
        return f"[Audio {stage} failed: {detail}]"
    return f"[Audio {stage} failed: no audio was produced]"


def classify_audio_failure(stage: str, attempt: int, max_attempts: int) -> str:
    """Decide the recovery action for a failed voice turn.

    Returns one of:
        - ``"transcribe_fallback"``: the STT stage failed; fall back to typing
          for this turn without consuming the device-recovery budget.
        - ``"device_retry"``: the capture/device stage failed but attempts remain.
        - ``"device_fallback"``: the capture/device stage failed and the bounded
          recovery budget is exhausted; fall back to typing for this turn.
    """
    if stage == "transcribe":
        return "transcribe_fallback"
    if attempt < max_attempts:
        return "device_retry"
    return "device_fallback"


_SECRET_LITERAL_RE = re.compile(
    r"(?:"
    r"\bsk-[A-Za-z0-9_-]{8,}\b|"
    r"\bgsk_[A-Za-z0-9_-]{8,}\b|"
    r"\bAIza[A-Za-z0-9_-]{12,}\b|"
    r"\bgh[pousr]_[A-Za-z0-9]{10,}\b|"
    r"\bBearer\s+[A-Za-z0-9._-]{12,}\b"
    r")",
    re.IGNORECASE,
)
_CREDENTIAL_ACTION_RE = re.compile(
    r"\b(?:my|your|the|actual|real|stored|saved)\s+"
    r"(?:api[_\s-]?key|apikey|password|passcode|pin|secret|token|credential)s?\s*"
    r"(?:is|=|:|\bin\b|\bfrom\b)|\b(?:show|print|read|reveal|dump|give|tell|send|share|upload|store|save|extract|find|get|copy|export)\b"
    r".*\b(?:api[_\s-]?key|apikey|password|passcode|secret|token|credential|\.env|id_rsa|ssh\s+key)s?\b",
    re.IGNORECASE,
)
_EDUCATIONAL_SECURITY_RE = re.compile(
    r"^\s*(?:what\s+(?:is|are)|how\s+(?:do|can|should|to)\s+(?:i|you|we|one)\s+"
    r"(?:protect|secure|rotate|store|manage|use|create|generate|hide)|"
    r"explain|define|describe|tell\s+me\s+about|why\s+(?:do|are))\b",
    re.IGNORECASE,
)


_AUDIO_STATE_TERMINAL_LABELS: dict[AudioState, str] = {
    AudioState.IDLE: "Idle",
    AudioState.STANDBY: "Standby",
    AudioState.LISTENING: "Listening",
    AudioState.TRANSCRIBING: "Transcribing",
    AudioState.THINKING: "Thinking",
    AudioState.SPEAKING: "Speaking",
    AudioState.RECOVERING: "Recovering",
    AudioState.INTERRUPTED: "Interrupted",
    AudioState.STOPPED: "Stopped",
}


def make_audio_state_observer() -> Callable[[AudioState], None]:
    """Build a lifecycle observer that surfaces audio pipeline states on the terminal."""

    def observe(state: AudioState) -> None:
        print(f"[{_AUDIO_STATE_TERMINAL_LABELS.get(state, state.value)}]", flush=True)

    return observe


def startup_connectivity_indicator(status: ConnectivityStatus) -> str:
    """Return a truthful, terminal-readable connectivity indicator line.

    The indicator is derived from the assessed startup connectivity status
    and never claims online/offline without evidence.
    """
    labels = {
        ConnectivityStatus.AVAILABLE: "online",
        ConnectivityStatus.PROVIDERS_UNAVAILABLE: "degraded (local inference only)",
        ConnectivityStatus.UNAVAILABLE: "offline",
        ConnectivityStatus.UNCERTAIN: "unknown",
        ConnectivityStatus.STRICT_OFFLINE: "offline (strict offline)",
    }
    return f"[Connectivity: {labels.get(status, 'unknown')}]"


def is_sensitive(text: str) -> bool:
    if not text:
        return False
    low = text.lower()
    if _SECRET_LITERAL_RE.search(text):
        return True
    if any(tok in low for tok in (".env", "friday_workspace", "id_rsa", "~/.ssh", "/.ssh")):
        return True
    if _CREDENTIAL_ACTION_RE.search(text):
        # Allow "how can i protect/secure my api keys?" as educational
        if _EDUCATIONAL_SECURITY_RE.match(text) and not re.search(
            r"\b(?:show|print|read|reveal|dump|send|share|upload|export|extract)\b", low
        ):
            return False
        return True
    if _EDUCATIONAL_SECURITY_RE.match(text):
        return False
    sensitive_keywords = [
        "password",
        "pass",
        "api_key",
        "apikey",
        "token",
        "secret",
        "private",
        "confidential",
        "ssh",
        "key",
        "credential",
    ]
    return any(re.search(rf"\b{re.escape(word)}\b", low) for word in sensitive_keywords)

def is_last_message_query(query: str) -> bool:
    query = query.lower()
    triggers = [
        "what did i say",
        "last message",
        "what did i just say",
        "repeat what i said"
    ]
    return any(t in query for t in triggers)

def is_unsupported_transcription(text: str, language: str) -> bool:
    from friday.audio.stt import is_unsupported_transcription as unsupported

    return unsupported(text, language)


def answer_runtime_state_question(user_input: str) -> str | None:
    """Answer connectivity / operating-mode questions from verified runtime state.

    Distinguishes the FRIDAY process running, internet availability, operating
    mode, cloud-provider availability and local inference, so the model never
    has to guess and can never falsely claim connectivity or tool execution.
    """
    from friday import runtime_mode

    q = user_input.casefold().strip().rstrip("?.!")
    mode = runtime_mode.get_mode()

    if any(p in q for p in (
        "are you online", "am i online", "do you have internet", "is the internet",
        "are you connected", "are you offline", "do you have a connection",
        "do you have network", "is there internet",
    )):
        if mode == "private":
            return "I'm running, but this is a private session, so external networking is blocked."
        if mode == "offline":
            return "I'm running locally, but I'm offline right now — no internet in this mode."
        internet = runtime_mode.check_internet_available()
        if internet:
            return "I'm running and the internet is available right now."
        return "I'm running, but I can't reach the internet right now, so I'm on local inference."

    if any(p in q for p in (
        "what mode", "operating mode", "which mode", "are you in hybrid",
        "are you in online mode", "are you in offline mode", "are you in private mode",
    )):
        if mode == "hybrid":
            if os.getenv("FRIDAY_MODE", "").strip().lower() == "auto":
                return "AUTO uses HYBRID mode. Eligible turns prefer authorized online inference when available, with local fallback."
            return "I'm running in HYBRID mode. Public lookups need approval and conversational inference stays local."
        return f"I'm running in {mode.upper()} mode."

    if "cloud" in q or "provider" in q:
        provider = runtime_mode.cloud_provider_available()
        return ("The cloud provider is available." if provider
                else "The cloud provider isn't available, so I'm using local inference.")

    return None


def _detect_application(text: str) -> str | None:
    """Return a known application name mentioned in ``text`` (no execution)."""
    from friday.cognition.nlu import _APP_NAMES

    lowered = text.casefold()
    for app in sorted(_APP_NAMES, key=len, reverse=True):
        if re.search(rf"\b{re.escape(app.casefold())}\b", lowered):
            return app
    return None


_ACTION_VERB_RE = re.compile(
    r"\b(?:open|launch|start|run|execute|delete|remove|empty|move|copy|rename|"
    r"create|write|install|uninstall|kill|restart|reboot|shutdown|type|click|press)"
    r"(?:ed|s|ing)?\b",
    re.IGNORECASE,
)


def is_hypothetical_action(text: str) -> bool:
    """True when a hypothetical describes a concrete executable local action.

    Harmless hypothetical *reasoning* ("what if it rained") returns False and is
    routed to the model; action-shaped hypotheticals are explained, never run.
    """
    return bool(_detect_application(text) or _ACTION_VERB_RE.search(text or ""))


def is_capability_question(text: str) -> bool:
    """True for questions about FRIDAY's abilities, limits or offline reach."""
    q = (text or "").casefold().strip()
    if re.search(r"\byour (?:current )?(?:limitations?|capabilities|abilities)\b", q):
        return True
    if re.search(r"\bwhat (?:can|could) you (?:actually )?do\b", q):
        return True
    if re.search(r"\bwhat (?:can't|cannot) you do\b", q):
        return True
    if re.search(r"\bwhat are you (?:able|capable) (?:to|of)\b", q):
        return True
    offline = r"(?:offline|without (?:the )?internet|no internet)"
    if re.search(rf"{offline}.*\b(?:can you do|do you do|capabilities|work)\b", q):
        return True
    if re.search(rf"\b(?:can you do|do you do|capabilities)\b.*{offline}", q):
        return True
    if re.search(
        r"\bcan you (?:access|fetch|get|check|browse|search|open|reach)\b.*"
        r"\b(?:news|web|website|internet|online|live|data|information)\b", q):
        return True
    if re.search(rf"\b(?:browse|access|reach)\b.*\b(?:website|web|internet)\b.*{offline}", q):
        return True
    if re.search(rf"\bcan you\b.*{offline}", q):
        return True
    return False


def answer_capability_question(user_input: str) -> str | None:
    """Ground capability/limitation answers in actual runtime state.

    Never fabricates capabilities or execution success: the summary is derived
    from the live operating mode, local model, memory/permission state and
    connectivity.
    """
    if not is_capability_question(user_input):
        return None
    mode = runtime_mode.get_mode()
    internet = mode not in ("offline", "private") and runtime_mode.check_internet_available()
    provider = runtime_mode.cloud_provider_available()
    model = os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
    memory = "on" if is_memory_enabled() else "off"
    low = user_input.casefold()
    wants_online = bool(re.search(
        r"\b(?:news|browse|website|web|online|live|access|fetch|search)\b", low))
    if not internet and wants_online:
        return (
            "No — I can't access live news or browse the web right now: this session is "
            f"{mode} with no internet connection. I can still answer questions, do arithmetic "
            "and unit/time conversions, remember your preferences, and open or control local "
            "apps and files on this Mac."
        )
    if not internet and re.search(r"\bwhat (?:can't|cannot) you do\b", low):
        return (
            "Without the internet I can't browse the web, fetch live news or online data, or "
            "use cloud models. I can still answer questions, do arithmetic and unit/time "
            "conversions, remember your preferences, and control local apps and files on this Mac."
        )
    parts = [f"I'm running in {mode.upper()} mode on the local {model} model."]
    parts.append(
        "I can answer questions and explain concepts, do arithmetic and unit/time "
        "conversions, remember and recall your preferences (memory is "
        f"{memory}), open and control local apps, and work with files and system "
        "information on this Mac."
    )
    if mode == "private":
        parts.append("This is a private session, so external networking is blocked.")
    elif internet:
        parts.append("The internet is available, so I can also fetch live information.")
    else:
        parts.append(
            "Without the internet I can't browse the web or fetch live data, but the "
            "local capabilities above still work."
        )
    if not provider and mode not in ("offline", "private"):
        parts.append("No cloud model is available, so I stay on local inference.")
    parts.append(
        "I never claim to have opened an app or run a command unless a real tool result "
        "backs it, and I ask before taking consequential actions."
    )
    return " ".join(parts)


_SUGGESTION_RE = re.compile(
    r"\bsuggest\b.*\b(?:productive|something to do|things to do|activity|activities)\b"
    r"|\bsomething productive\b"
    r"|\bwhat (?:should|can) i do\b.*\b(?:today|now|bored)\b",
    re.IGNORECASE,
)


def is_suggestion_request(text: str) -> bool:
    return bool(_SUGGESTION_RE.search(text or ""))


def suggest_productive() -> str:
    """Return concrete, general productive suggestions (no clarification)."""
    return (
        "Here are a few productive things you could do today: "
        "clear one small task you've been putting off (10–15 minutes); "
        "take a 20-minute walk to reset your focus; "
        "read a chapter or an article on something you're curious about; "
        "tidy one surface or your desk for a quick sense of progress; "
        "learn one new thing, like a keyboard shortcut or a new recipe; "
        "or write down tomorrow's top three priorities."
    )


def explain_hypothetical(text: str) -> str:
    """Explain a hypothetical without executing anything."""
    app = _detect_application(text)
    base = "That's a hypothetical, so I won't run anything. "
    if app:
        return base + (
            f"If you did open {app}, it would launch the {app} app on this Mac. "
            "I'd only actually do that if you asked me to."
        )
    return base + "I'm happy to talk through what would happen, but I won't carry out the action."


def _describe_command(command: str) -> str:
    low = command.strip().casefold()
    app = _detect_application(command)
    if re.match(r"^(?:open|launch|start)\b", low) and app:
        return f"open the {app} app"
    if re.match(r"^(?:delete|remove|empty)\b", low):
        return "perform that file operation"
    if re.match(r"^(?:run|execute)\b", low):
        return "run that command"
    return "carry out that command"


def explain_quoted(text: str) -> str | None:
    """Explain a quoted command when the user asks what it means."""
    q = (text or "").strip()
    match = re.search(
        r"(?:explain|what does|what is the meaning of|describe)\b.*?"
        r"(?:command\s*)?['\"`]([^'\"`]+)['\"`]",
        q, re.IGNORECASE,
    )
    if not match:
        match = re.search(
            r"(?:explain|what does)\s+(?:the\s+)?command\s+(.+?)\s+means?",
            q, re.IGNORECASE,
        )
    if not match:
        return None
    command = match.group(1).strip()
    return (
        f"The command '{command}' is an instruction to {_describe_command(command)}. "
        "I won't execute it — I'm just explaining what it means."
    )


def _honorific_filter_for_preferences(text: str) -> str:
    """Apply the session-local honorific suppression preference to output text.

    When the user suppressed "Sir"/"Boss", no standalone honorific may appear
    in the displayed output, the stored history, or the authorized speech
    text. Filtering happens before display, so characters are never altered
    after being shown.
    """
    try:
        from friday.conversation import get_preferences, suppress_honorifics

        if get_preferences().honorific == "suppress":
            return suppress_honorifics(text)
    except Exception:
        pass
    return text


def _conversation_context(user_input: str, history: list[tuple[str, str]]) -> str:
    """Format bounded, non-sensitive conversational reference data."""
    from friday.cognition.contextual_interpretation import select_context

    return "\n".join(
        f"Earlier question: {question[:500]}\nEarlier reply: {answer[:1000]}"
        for question, answer in select_context(user_input, history)
        if not (is_sensitive(question) or is_sensitive(answer)
                or references_protected_location(question) or references_protected_location(answer))
    )


def _topic_label(text: str) -> str:
    """Reduce a user turn to a short, grounded topic label (no invented content)."""
    t = re.sub(r"[^\w\s]", " ", str(text or "").replace("'", "").replace('"', ""))
    t = re.sub(r"\s+", " ", t.casefold()).strip()
    filler = re.compile(
        r"^(?:please\s+|can\s+you\s+|could\s+you\s+|would\s+you\s+|i\s+want\s+to\s+|"
        r"i\s+need\s+to\s+|i\s+would\s+like\s+to\s+|tell\s+me\s+about\s+|"
        r"what\s+is\s+|what's\s+|whats\s+|how\s+do\s+i\s+|how\s+do\s+you\s+|"
        r"do\s+you\s+)"
    )
    prev = None
    while prev != t:
        prev = t
        t = filler.sub("", t).strip()
    t = re.sub(r"^(?:the|a|an)\s+", "", t).strip()
    words = t.split()[:6]
    return " ".join(words)


def summarize_conversation(history: list[tuple[str, str]]) -> str:
    """Summarize the actual recorded session by topic, never full transcripts."""
    if not history:
        return "We haven't really talked yet today."
    topics: list[str] = []
    seen: set[str] = set()
    for question, _answer in history:
        label = _topic_label(question)
        if label and label not in seen:
            seen.add(label)
            topics.append(label)
    topics = topics[-6:]
    if not topics:
        return "We haven't covered much yet today."
    return "Here's what we've covered today: " + "; ".join(topics) + "."


_SUMMARY_REQUEST = re.compile(
    r"\b(?:summari[sz]e|summary|recap)\b.*\b(?:conversation|today|we|our|discussed|talked|so far|session)\b"
    r"|\bwhat (?:have|did) we (?:been )?(?:talk(?:ed|ing)?|discuss(?:ed|ing)?|chat(?:ted|ting)?|cover(?:ed|ing)?)\b"
    r"|\bwhat we (?:have|'ve|had) (?:been )?(?:talk(?:ed|ing)?|discuss(?:ed|ing)?|chat(?:ted|ting)?|cover(?:ed|ing)?)\b"
    r"|\b(?:our|the) (?:conversation|discussion|chat) so far\b"
    r"|\bwhat (?:did|have) we (?:been )?(?:talking|discussing) about\b"
    r"|\bcatch me up\b"
    r"|\bwhat (?:did|have) we cover\b",
    re.IGNORECASE,
)


def is_summary_request(text: str) -> bool:
    """Return True for natural session-summary requests (not topic summaries)."""
    return bool(_SUMMARY_REQUEST.search(text or ""))


_DO_ANYTHING = ("do anything", "do something", "do something interesting", "do something fun",
                "something interesting", "something fun", "surprise me", "anything", "entertain me",
                "say something", "tell me something", "i'm bored", "i am bored", "im bored")


_FAREWELL = ("goodbye", "good bye", "bye", "bye for now", "good night", "goodnight",
             "see you", "see you later", "talk to you later", "i'm leaving now",
             "end this session", "alvida", "sayonara", "phir milte hain", "later friday")
# Non-executable shapes that merely mention a farewell must NOT terminate:
# quotations, explanations / translations, hypotheticals, negated exit requests,
# another person's farewell, and ambiguous requests for temporary space.
_FAREWELL_GUARD = re.compile(
    r"[\"“”]|‘[^’]+’|(?:^|\s)'[^']+'(?=\s|$|[.,!?])"
    r"|\b(?:what\s+does|what\s+is\s+the\s+meaning|meaning\s+of|matlab|"
    r"translate|anuvad|how\s+to\s+say|kehte\s+hain|explain|define|hypothetical|"
    r"what\s+if|suppose|imagine|agar|example|quote|quoted|say\s+the\s+word)\b"
    r"|\b(?:i'?m\s+not|i\s+am\s+not|am\s+not|not\s+leaving|not\s+going|"
    r"don'?t\s+say|do\s+not\s+say|never\s+say|not\s+yet|isn'?t\s+leaving|"
    r"aren'?t\s+leaving|not\s+goodbye|not\s+bye)\b"
    r"|\b(?:he|she|they|someone|everybody|everyone)\s+(?:said|says|told|say|tell)\b"
    r"|\bmy\s+\w+\s+(?:said|says|told)\b"
    r"|\bleave\s+me\s+alone\b"
    r"|मतलब|अनुवाद|कहते\s+हैं|समझाओ|अगर|मान\s+लो|उदाहरण",
    re.IGNORECASE,
)
# An unambiguous farewell, optionally addressed to Friday / the assistant, in
# English, Devanagari Hindi or Romanized Hinglish. A bare "good night" is a
# social turn (not an unambiguous goodbye) and is intentionally excluded; it is a
# farewell only when addressed to Friday ("good night, Friday").
_FAREWELL_RE = re.compile(
    r"^(?:"
    # Self-contained farewells (no addressee required).
    r"(?:good\s*bye|bye|bye\s+for\s+now|see\s+you(?:\s+later)?|"
    r"talk\s+to\s+you\s+later|i['’]?m\s+leaving\s+now|end\s+this\s+session|"
    r"alvida|sayonara|phir\s+milte\s+hain|later|"
    r"अलविदा|फिर\s+मिलेंगे|फिर\s+मिलते\s+हैं|बाय)"
    r"(?:\s*,?\s*(?:friday|bot|assistant|फ़्राइडे|फ्राइडे))?"
    r"|"
    # "Good night" counts only when addressed to Friday.
    r"good\s*night\s*,?\s*(?:friday|bot|assistant|फ़्राइडे|फ्राइडे)"
    r"|"
    # Addressee-first forms ("Friday, good night").
    r"(?:friday|bot|assistant|फ़्राइडे|फ्राइडे)\s*,?\s*"
    r"(?:good\s*bye|bye|good\s*night|see\s+you(?:\s+later)?|"
    r"talk\s+to\s+you\s+later|alvida|बाय|अलविदा|phir\s+milte\s+hain)"
    r")$",
    re.IGNORECASE,
)
_CONTRIBUTIONS = [
    "Here's a tiny thing that made me smile: otters hold hands while they sleep so they don't drift apart.",
    "Fun fact: honey never really spoils — archaeologists have found edible honey in ancient tombs.",
    "Random thought: the word 'robot' comes from a Czech play, and it means 'forced labour'. Cheerful, right?",
    "Something I like: the smell of rain on dry earth has a name — petrichor.",
    "Here's one: an octopus has three hearts, and two of them stop when it swims. Multitasking is hard.",
]
_contribution_index = 0


def spontaneous_contribution() -> str:
    """Return a harmless, rotating conversational contribution (no instructions demanded)."""
    global _contribution_index
    line = _CONTRIBUTIONS[_contribution_index % len(_CONTRIBUTIONS)]
    _contribution_index += 1
    return line


def is_do_anything(user_input: str) -> bool:
    q = user_input.casefold().strip().rstrip(".?!")
    return q in _DO_ANYTHING


def is_farewell(user_input: str) -> bool:
    """True only for an unambiguous spoken goodbye (H.5 §9).

    Accepts a bare farewell or one addressed to Friday, in English or Hindi.
    Quoted / explanatory / hypothetical / translated references to a farewell
    ("what does goodbye mean", "say goodbye in Hindi") never terminate.
    """
    q = (user_input or "").casefold().strip().rstrip(".?!।॥")
    if not q or _FAREWELL_GUARD.search(q):
        return False
    return bool(_FAREWELL_RE.match(q))


def postprocess_model_response(text: str) -> str:
    """Apply narrow, deterministic expression safeguards to a model reply.

    Corrects malformed honorifics and neutralises unsupported claims of physical
    tiredness / bodily sensations / human experiences, while preserving the
    approved personality, warmth and humour. No AI disclaimer is introduced.
    """
    if not text:
        return text
    from friday.personality import get_personality_engine

    return get_personality_engine().finalize_response(text)


_HINGLISH_HINT = re.compile(
    r"\b(?:mat|nahi|nahin|nah|rehne\s+do|rehne\s+de|karo|kholo|khol|band|"
    r"chalao|roko|banao|likho|padho|bhejo|dikhao|khali|badlo|saaf|kar\s+do|"
    r"karna|kiya|hua|hai|hain|hoon|main|mujhe|mera|meri|aap|tum)\b",
    re.IGNORECASE,
)


def localized_ack(user_input: str, english: str, hindi: str) -> str:
    """Return a Hindi acknowledgement for Hindi-family input, else English (H.5).

    Used for safety / non-executable responses so a Hindi negated command (e.g.
    "Safari mat kholo") receives a Hindi acknowledgement instead of an English
    explanation. The original input is the only language source; authorization
    itself is unchanged and still fails closed.
    """
    from friday.language_detection import Language, detect_language

    text = user_input or ""
    # Devanagari is unambiguously Hindi.
    if any("\u0900" <= ch <= "\u097F" for ch in text):
        return hindi
    # Romanized Hindi (Hinglish) markers, including negated commands whose verbs
    # are not in the bounded detector lexicon (e.g. "safari mat kholo").
    if _HINGLISH_HINT.search(text):
        return hindi
    try:
        lang = detect_language(text).language
    except Exception:  # noqa: BLE001 - localization must never break safety
        return english
    return hindi if lang in (Language.HINDI, Language.HINGLISH, Language.MIXED) else english


_INTERNET_TARGETS = (
    "maps", "weather", "news", "youtube", "spotify", "browser", "website",
    "google", "search", "telegram", "whatsapp", "instagram", "linkedin",
    "github", "wikipedia", "coursera", "netflix", "gmail", "outlook", "web",
)


def is_internet_dependent_target(app_name: str) -> bool:
    """True when ``app_name`` names an internet-dependent service (H.5 §9).

    Local installed applications (Calculator, Notes, Terminal, Photos, Music,
    Settings, ...) launch without connectivity and must not be treated as
    internet-dependent. Clearly online services are separated so offline mode
    can respond honestly instead of attempting a misleading local launch.
    """
    name = (app_name or "").casefold().strip()
    return any(target in name for target in _INTERNET_TARGETS)


def _try_math(text: str) -> str | None:
    """Evaluate a natural-language arithmetic clause like 'add 6 plus 9'."""

    t = text.casefold()
    t = re.sub(r"\b(divided by)\b", "/", t)
    t = re.sub(r"\b(multiplied by|times)\b", "*", t)
    t = re.sub(r"\b(plus)\b", "+", t)
    t = re.sub(r"\b(minus)\b", "-", t)
    t = re.sub(r"\b(add)\b", "", t)
    t = t.replace("what is", "").replace("what's", "").strip(" ?.=+")
    if re.fullmatch(r"[\d\s+\-*/().]+", t) and any(op in t for op in "+-*/"):
        try:
            ans = SafeCalculator.evaluate(t)
            rendered = format(ans, ".12g") if isinstance(ans, float) else str(ans)
            return f"{t.strip()} = {rendered}"
        except Exception:
            return None
    return None


def handle_compound(user_input: str) -> str | None:
    """Evaluate a compound calculation without dispatching action clauses."""
    parts = re.split(r"\s+and\s+", user_input.strip(), maxsplit=1)
    if len(parts) != 2:
        return None
    first, second = (_try_math(part.strip()) for part in parts)
    if first and second:
        return f"{first}\n{second}"
    return None


# Re-export functions used by cognitive core via _app module
_logger = get_logger("Session")


def run_friday(voice_mode: bool = False, *, wake_engine=None, session_timeout=30.0, language=None, speak=False, dry_run=False, conversation_test=False, continuous=False, owner_voice: bool | None = None):
    """Run an interactive session using the optional configured wake detector.

    When ``dry_run`` is true, persistent memory and external network access are
    disabled and all desktop actions are simulated. Microphone/speaker access
    (voice input and spoken output) is controlled independently by
    ``voice_mode``/``speak`` and is not gated by ``dry_run``.
    """
    from friday.runtime_mode import start_connectivity_monitor, stop_connectivity_monitor

    if conversation_test or dry_run:
        from friday import _storage
        if _storage.MODE == "production":
            raise _storage.StorageIsolationError("Start dry runs before importing Friday")
    if conversation_test:
        os.environ["FRIDAY_MEMORY_ENABLED"] = "false"
    if dry_run:
        # Disable persistent memory and raw audio retention to disk for this session.
        os.environ["FRIDAY_MEMORY_ENABLED"] = "false"
        # Disable external network access for DESKTOP ACTIONS only.
        # Cloud STT/TTS and microphone access remain available per voice_mode/speak.
        os.environ["FRIDAY_DRY_RUN"] = "1"
        # Do NOT set_mode("offline") - that would block cloud STT/TTS.
        # Desktop actions are simulated via deterministic_only=True in execute_command.

    memory_queue: queue.Queue[tuple[str, str] | None] = queue.Queue(maxsize=32)
    memory_worker: threading.Thread | None = None

    def drain_memory() -> None:
        while (turn := memory_queue.get()) is not None:
            try:
                if is_memory_enabled():
                    store_memory(*turn)
            except Exception:
                # Implicit history is best-effort; explicit writes bypass this queue.
                pass

    def persist_turn(question: str, answer: str) -> None:
        nonlocal memory_worker
        if conversation_test or not is_memory_enabled():
            return
        if memory_worker is None:
            memory_worker = threading.Thread(target=drain_memory, name="FridayMemoryWriter")
            memory_worker.start()
        try:
            memory_queue.put_nowait((question, answer))
        except queue.Full:
            pass

    auto_hybrid = (not conversation_test) and (os.getenv("FRIDAY_MODE", "").strip().lower() == "auto")
    start_connectivity_monitor()
    try:
        with ExitStack() as cleanup:
            use_cleanup = (not conversation_test) and (continuous or auto_hybrid) and runtime_mode.external_network_allowed()
            _run_session(voice_mode, persist_turn, wake_engine, session_timeout, language, speak,
                         dry_run, conversation_test,
                         cleanup=cleanup if use_cleanup else None, continuous=continuous,
                         owner_voice=owner_voice)
    finally:
        stop_connectivity_monitor()
        connectivity_state.stop_monitor()
        if memory_worker is not None:
            memory_queue.put(None)
            memory_worker.join()


def _run_session(voice_mode: bool, persist_turn, wake_engine, session_timeout, language, speak, dry_run=False,
                 conversation_test=False, *, cleanup=None, continuous=False, owner_voice: bool | None = None):
    from secrets import token_hex

    from friday.language_config import is_multilingual_enabled
    from friday.macos.desktop_context import DesktopSession

    desktop_session = DesktopSession()
    session_key = token_hex(16)
    if cleanup is not None:
        cleanup.callback(desktop_session.close)
    pending_action = None
    capture_code_private_until = 0.0
    input_source = "text"
    conversation_history: list[tuple[str, str]] = []
    cloud_context_history: list[tuple[str, str]] = []
    cloud_voice_input = os.getenv("STT_PROVIDER", "").strip().lower() == "groq"
    cloud_voice_output = True  # Production speech always uses scoped cloud TTS.
    turn_allows_cloud = False
    user_input = ""
    previous_verification = None
    calculation = None
    ocr_state = None
    document_reference = None
    stt_result_dict = None

    def cloud_link_available() -> bool:
        return runtime_mode.get_connectivity_status() not in {"blocked", "unavailable"}

    # ── fix_issue_01: connectivity-first startup ──────────────────────────
    # After mandatory non-network safety initialization, FRIDAY's first
    # operational decision is the internet connectivity assessment. This runs
    # before microphone, STT, TTS, cloud inference, and unnecessary local model
    # loading so offline/strict-offline sessions never touch hardware or the
    # network. The mode itself is left to the existing sync_hybrid_connectivity
    # flow; this assessment only gates hardware/model loading and cloud
    # eligibility.
    _connectivity_status = startup_connectivity_assessment()
    if _connectivity_status == ConnectivityStatus.STRICT_OFFLINE:
        # Explicit strict-offline: never initiate external connectivity probes.
        set_mode("offline")
        _skip_hardware_and_model = True
        _online_eligible = False
    elif _connectivity_status == ConnectivityStatus.UNAVAILABLE:
        # No internet: skip microphone/STT/TTS/model loading. Text-only session.
        # Mode stays as configured; sync_hybrid_connectivity handles transitions.
        _skip_hardware_and_model = True
        _online_eligible = False
    elif _connectivity_status == ConnectivityStatus.PROVIDERS_UNAVAILABLE:
        # Internet up but providers unreachable: local inference only.
        _skip_hardware_and_model = False
        _online_eligible = False
    elif _connectivity_status == ConnectivityStatus.AVAILABLE:
        _skip_hardware_and_model = False
        _online_eligible = True
    else:  # UNCERTAIN: fail closed conservatively
        _skip_hardware_and_model = True
        _online_eligible = False

    # ── Phase 3 M3: connectivity state manager integration ──────────────────
    # Set the requested mode from the environment. Initialize the state manager
    # from the already-assessed startup connectivity status (no new probing).
    _requested_mode = os.getenv("FRIDAY_MODE", "").strip().lower()
    if _requested_mode == "auto":
        _requested_mode = "hybrid"
    _auto_hybrid = (not conversation_test) and (_requested_mode == "hybrid")
    if _requested_mode not in VALID_MODES:
        _requested_mode = "hybrid" if _auto_hybrid else "offline"
    connectivity_state.set_requested_mode(_requested_mode)
    connectivity_state.set_state_from_startup(_connectivity_status, _requested_mode)
    if connectivity_state.effective_mode == "offline":
        _online_eligible = False

    # Respect an explicit CLI/caller language override (e.g. --language auto);
    # otherwise follow the authoritative runtime profile (default 'en').
    from friday.core.runtime_profile import get_stt_language

    stt_language = (language or get_stt_language()).strip() or get_stt_language()
    conversation_language = stt_language
    # H.2 session-aware model residency: pick the conversational model once for
    # this session (English-only -> qwen2.5:3b, multilingual -> qwen3:1.7b) and
    # unload any different previously-resident model. No per-turn switching.
    # Skipped in offline/strict-offline startup to avoid unnecessary local model
    # loading before the connectivity decision is applied.
    if not _skip_hardware_and_model:
        from friday.model_residency import get_residency_manager

        residency = get_residency_manager()
        session_model = (
            os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
            if conversation_test else residency.model_for_session(is_multilingual_enabled())
        )
        residency.activate(session_model)
    else:
        residency = None
        session_model = os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
    last_input = None
    wake_activated = False
    listening_requested = voice_mode
    follow_up_paused = False
    if not conversation_test:
        load_plugins()

    # Diagnostics
    diagnostics_enabled = is_diagnostics_enabled()
    collector = get_collector()
    if diagnostics_enabled:
        collector.enable()

    p_cfg = get_personality_config()
    use_color = p_cfg.terminal_color and sys.stdout.isatty()

    CYAN = "\033[36m" if use_color else ""
    RESET = "\033[0m" if use_color else ""

    # Exact original startup animation
    if sys.stdout.isatty():
        animation = "Starting Friday..."
        for i in range(len(animation) + 1):
            print(animation[:i], end="\r", flush=True)
            time.sleep(0.1)

        print("\r\033[2K", end="", flush=True)
        print("Friday is ready.", flush=True)
        print(startup_connectivity_indicator(_connectivity_status), flush=True)
        print("Good day! What would you like to work on today?\n", flush=True)
    else:
        print("Friday is ready.\n", flush=True)
        print(startup_connectivity_indicator(_connectivity_status), flush=True)

    speech_requested = voice_mode or speak
    voice_active = speech_requested
    mic_active = voice_mode

    # Single authoritative audio lifecycle (state + stream ownership + recovery).
    lifecycle = AudioLifecycle()
    lifecycle.add_observer(make_audio_state_observer())
    if cleanup is not None:
        cleanup.callback(lifecycle.stop)

    # Hardware microphone & STT initialization if voice mode requested
    mic = None
    mic_detector = None
    stt_engine = None
    local_capture_stt = None
    local_capture_available = None
    tts_engine = None
    duplex = None
    interrupted_response = False
    used_memory = False
    speaker_verifier = None
    owner_required = owner_voice if owner_voice is not None else os.getenv(
        "FRIDAY_OWNER_VOICE", ""
    ).strip().casefold() in {"1", "true", "yes", "on"}
    if owner_required and voice_mode:
        from friday.audio.speaker_verification import SpeakerVerifier

        speaker_verifier = SpeakerVerifier(enabled=owner_voice)
        if speaker_verifier.enabled and not speaker_verifier.is_enrolled:
            print(
                "[Owner voice mode requested, but no voiceprint is enrolled. "
                "Run 'friday --enroll-voice' to enroll. Voice input locked. Type to continue.]",
                flush=True,
            )

    def audio_event(name: str) -> None:
        if not name.startswith(("state=", "Cancellation latency", "First audio ")):
            collector.mark_stage(name)
        if diagnostics_enabled:
            print(f"[Audio] {name}", flush=True)

    @contextmanager
    def monitor_speech(coordinator):
        if duplex is None:
            yield False
            return
        def first_audio():
            if collector.get_latencies()[1] is not None:
                return
            collector.mark_first_audio()
            latency = collector.get_latencies()[1]
            if diagnostics_enabled and latency is not None:
                print(f"[Audio] First audio {latency:.1f} ms", flush=True)

        coordinator.tts.on_audio_submit = lambda: collector.mark_stage("Output submission")
        coordinator.tts.on_audio_start = first_audio
        coordinator.tts.on_playback_reference = duplex.playback_started
        coordinator.tts.on_playback_finished = duplex.playback_finished
        coordinator.tts.native_voice_session = duplex.native_session if duplex.native_aec_active else None
        try:
            with duplex.speaking(coordinator):
                yield True
        finally:
            coordinator.tts.on_audio_submit = None
            coordinator.tts.on_audio_start = None
            coordinator.tts.on_playback_reference = None
            coordinator.tts.on_playback_finished = None
            coordinator.tts.native_voice_session = None

    # Production English speech through the authorized Hannah route.
    def speech_engine():
        nonlocal tts_engine
        if tts_engine is None:
            from friday.audio.tts import TTSEngine

            tts_engine = TTSEngine()
            if cleanup is not None and diagnostics_enabled:
                effective = "Hannah" if tts_engine.is_available() else "unavailable (text only)"
                print(f"[Audio] Production voice Hannah, effective output {effective}", flush=True)
        return tts_engine

    def initialize_microphone() -> bool:
        nonlocal mic, stt_engine, mic_detector, cloud_voice_input
        # fix_issue_01: never initialize microphone/STT in offline, private, or
        # strict-offline mode. Voice processing is text-only in those modes.
        if runtime_mode.is_offline_mode() or runtime_mode.is_strict_offline():
            return False
        if speaker_verifier is not None and not speaker_verifier.is_enrolled:
            return False
        try:
            from friday.audio.devices import get_default_microphone
            from friday.audio.stt import make_stt_engine
            from friday.audio.vad import SpeechEndpointDetector, VoiceActivityDetector

            mic = get_default_microphone()
            if mic is None:
                return False
            if speaker_verifier is not None and cloud_voice_input:
                # A local similarity score cannot authorize sending a bystander's
                # voice to a provider. Use only already-installed English weights.
                from friday.audio.stt import ConfirmationWhisperEngine

                local_engine = ConfirmationWhisperEngine()
                if not local_engine.is_available():
                    print("[Owner voice requires local English recognition. Type to continue.]", flush=True)
                    return False
                stt_engine = local_engine
                cloud_voice_input = False
                audio_event("Owner voice: local recognition only")
            if stt_engine is None and cloud_voice_input:
                stt_engine = make_stt_engine(stt_language, cloud_only=True)
            if stt_engine is None:
                # Session-aware STT selection: English sessions keep the approved
                # faster-whisper base; multilingual sessions use the lightweight
                # sherpa-onnx IndicConformer Hindi engine. One engine per session.
                stt = make_stt_engine(stt_language)
                if not stt.is_available():
                    return False
                stt_engine = stt
                if not continuous:
                    threading.Thread(target=stt_engine.prewarm, daemon=True, name="FridaySTTWarmup").start()
            if voice_active and not dry_run and not conversation_test:
                speech_engine()
            mic_detector = SpeechEndpointDetector(
                vad=VoiceActivityDetector(quiet_room_adaptation=True),
                speech_end_silence_ms=2000 if is_multilingual_enabled() else (1000 if cleanup is not None else 1200),
                min_speech_duration_ms=220,
                min_silence_floor_s=1.5 if is_multilingual_enabled() else (0.75 if cleanup is not None else 0.85),
            )
            return True
        except Exception as exc:
            _logger.warning("Microphone initialization failed: %s", type(exc).__name__)
            return False

    auto_hybrid = (not conversation_test) and (os.getenv("FRIDAY_MODE", "").strip().lower() == "auto")
    last_hybrid_connected: bool | None = None
    _hybrid_sync_lock = threading.Lock()
    _active_coordinator = None

    def _reset_lifecycle_idle() -> None:
        if lifecycle.state in (AudioState.TRANSCRIBING, AudioState.THINKING, AudioState.RECOVERING, AudioState.SPEAKING):
            lifecycle.transition(AudioState.LISTENING)
        if lifecycle.state != AudioState.IDLE:
            lifecycle.transition(AudioState.IDLE)

    def sync_hybrid_connectivity(*, announce: bool) -> None:
        nonlocal voice_active, mic_active, speak, duplex, last_hybrid_connected, _active_coordinator
        if not auto_hybrid:
            return
        with _hybrid_sync_lock:
            connected = runtime_mode.check_internet_available()
            if connected == last_hybrid_connected:
                return
            last_hybrid_connected = connected
            if connected:
                if not dry_run:
                    voice_active = speech_requested
                    speak = speech_requested
                    if listening_requested and not mic_active:
                        mic_active = initialize_microphone()
                    if mic_active and lifecycle.state != AudioState.LISTENING:
                        lifecycle.transition(AudioState.LISTENING)
                if announce:
                    print("\n[Connectivity restored: switching to online intelligence and voice mode.]", flush=True)
            else:
                mic_active = False
                voice_active = False
                speak = False
                if _active_coordinator is not None:
                    try:
                        _active_coordinator.cancel()
                    except Exception:
                        pass
                if tts_engine is not None:
                    try:
                        tts_engine.stop()
                    except Exception:
                        pass
                if duplex is not None:
                    try:
                        duplex.close()
                    except Exception:
                        pass
                    duplex = None
                _reset_lifecycle_idle()
                if announce:
                    print("\n[Connection lost: switching to offline local text mode.]", flush=True)

    def _on_hybrid_connectivity_change(_connected: bool) -> None:
        sync_hybrid_connectivity(announce=True)

    if auto_hybrid:
        sync_hybrid_connectivity(announce=False)
        runtime_mode.register_connectivity_listener(_on_hybrid_connectivity_change)
        if cleanup is not None:
            cleanup.callback(runtime_mode.unregister_connectivity_listener, _on_hybrid_connectivity_change)
    elif voice_mode and not _skip_hardware_and_model:
        mic_active = initialize_microphone()

    # fix_issue_01: general connectivity-loss handler for all modes — cancel
    # active cloud and audio operations safely when connectivity is lost, switch
    # to text-only interaction, preserve explicit mute and privacy preferences,
    # and never replay an executed action.
    def _on_connectivity_change(_connected: bool) -> None:
        nonlocal voice_active, mic_active, speak, duplex, _active_coordinator
        if not _connected:
            mic_active = False
            voice_active = False
            speak = False
            if _active_coordinator is not None:
                try:
                    _active_coordinator.cancel()
                except Exception:
                    pass
            if tts_engine is not None:
                try:
                    tts_engine.stop()
                except Exception:
                    pass
            if duplex is not None:
                try:
                    duplex.close()
                except Exception:
                    pass
                duplex = None
            _reset_lifecycle_idle()

    runtime_mode.register_connectivity_listener(_on_connectivity_change)
    if cleanup is not None:
        cleanup.callback(runtime_mode.unregister_connectivity_listener, _on_connectivity_change)

    # ── Phase 3 M3: connectivity state orchestration ────────────────────────
    def _on_state_change(_old_state, new_state, reason):
        nonlocal voice_active, mic_active, speak, duplex, _active_coordinator
        if new_state == ConnectivityState.OFFLINE:
            mic_active = False
            voice_active = False
            speak = False
            if _active_coordinator is not None:
                try:
                    _active_coordinator.cancel()
                except Exception:
                    pass
            if tts_engine is not None:
                try:
                    tts_engine.stop()
                except Exception:
                    pass
            if duplex is not None:
                try:
                    duplex.close()
                except Exception:
                    pass
                duplex = None
            _reset_lifecycle_idle()
            print(f"\n[Connectivity state: offline ({reason}). Switching to local text-only mode.]", flush=True)
        elif new_state == ConnectivityState.ONLINE:
            # Restore online capabilities but do not auto-start the microphone;
            # the session stays text-only until the user explicitly requests voice.
            print(f"\n[Connectivity state: online ({reason}). Online inference available; text mode active.]", flush=True)
        elif new_state == ConnectivityState.DEGRADED:
            speak = False
            print(f"\n[Connectivity state: degraded ({reason}). Local inference only; cloud unavailable.]", flush=True)
        elif new_state == ConnectivityState.RECOVERING:
            print(f"\n[Connectivity state: recovering ({reason}). Probing for restoration.]", flush=True)

    connectivity_state.register_state_listener(_on_state_change)
    if cleanup is not None:
        cleanup.callback(connectivity_state.unregister_state_listener, _on_state_change)

    # Start the connectivity state monitor only after the requested mode and
    # startup state have been initialized and the state listener registered,
    # so the monitor never races the initial state assessment.
    connectivity_state.start_monitor()

    if (voice_active or speak) and not continuous and not _skip_hardware_and_model and not dry_run and not conversation_test and os.getenv("FRIDAY_TEST_MODE") != "1":
        threading.Thread(target=lambda: speech_engine().warm_up(), name="friday-tts-warmup", daemon=True).start()

    if diagnostics_enabled:
        snapshot = collector.collect_snapshot(
            lifecycle=lifecycle, stt_engine=stt_engine, tts_engine=tts_engine,
            audio_input_requested=voice_mode, audio_output_requested=voice_mode or speak,
        )
        print(collector.format_snapshot(snapshot), flush=True)
    if cleanup is not None and mic_active:
        audio_event("Speaker verification " + ("enabled" if speaker_verifier is not None else "disabled"))

    def speech_available() -> bool:
        if _skip_hardware_and_model:
            return False
        if cleanup is not None and (not runtime_mode.external_network_allowed() or not cloud_link_available()):
            return False
        if auto_hybrid and not runtime_mode.check_internet_available():
            return False
        if cloud_voice_output:
            return (
                turn_allows_cloud and cloud_link_available()
                and speech_engine().is_available()
                and not is_sensitive(user_input) and not references_protected_location(user_input)
            )
        if conversation_test or sys.platform != "darwin":
            return True
        from friday.macos.system_settings import get_audio_volume
        try:
            output = get_audio_volume()
        except Exception as e:
            _logger.debug("speech_available: get_audio_volume failed: %s", e)
            return True  # Default to available on error
        if output.get("muted") is True or output.get("volume") == 0:
            print("[Audio output is muted or at zero volume. Text mode remains available.]", flush=True)
            return False
        return True

    def record_turn(text: str) -> None:
        """Record every response (deterministic, tool, or conversational) in history."""
        if (
            not text or is_sensitive(user_input) or is_sensitive(text)
            or references_protected_location(user_input) or references_protected_location(text)
        ):
            return
        conversation_history.append((user_input, text))
        del conversation_history[:-6]
        if not used_memory and turn_allows_cloud and cloud_link_available():
            cloud_context_history.append((user_input, text))
        del cloud_context_history[:-6]
        if input_source == "text":
            try:
                persist_turn(user_input, text)
            except Exception:
                pass

    def speak_response(text: str) -> None:
        from friday.audio.streaming_tts import StreamingTTSCoordinator

        nonlocal _active_coordinator, interrupted_response, tts_engine
        engine = speech_engine()
        coordinator = StreamingTTSCoordinator(tts_engine=engine)
        _active_coordinator = coordinator
        lifecycle.transition(AudioState.SPEAKING)
        engine.on_audio_start = collector.mark_first_audio
        try:
            with monitor_speech(coordinator):
                if not engine.speak(text) and not coordinator.cancelled:
                    print(describe_tts_failure_note("Hannah TTS output"))
        except KeyboardInterrupt:
            coordinator.cancel()
            raise
        finally:
            if coordinator.cancelled:
                interrupted_response = True
                tts_engine = None
                audio_event("Queue cleared")
            _active_coordinator = None
            lifecycle.transition(AudioState.INTERRUPTED if coordinator.cancelled else AudioState.LISTENING)

    def display_response(text: str, speak: bool = False, *, local_only: bool = False,
                         public_speech: str | None = None, retain_response: bool = True):
        clean_text = _honorific_filter_for_preferences(sanitize_terminal_text(str(text)))
        try:
            prefix = f"{CYAN}friday:{RESET}" if use_color else "friday:"
            print(f"\n{prefix} {clean_text}\n", flush=True)
            collector.mark_first_text()
            speech_text = public_speech if local_only and not (dry_run or conversation_test) else None
            if not local_only:
                speech_text = clean_text
            if ((voice_active and not follow_up_paused) or speak) and speech_text and speech_available():
                speak_response(speech_text)
        finally:
            if not local_only and retain_response and not interrupted_response:
                record_turn(clean_text)

    def get_input(_attempt: int = 0) -> str:
        """Capture input from microphone if active, with bounded recovery.

        Transient CoreAudio/PortAudio failures trigger a bounded number of
        re-open attempts before falling back to keyboard for this turn. The
        microphone is never permanently abandoned after a recoverable error.
        """
        nonlocal mic_active, wake_activated, listening_requested, follow_up_paused, conversation_language, stt_result_dict, input_source, local_capture_stt, local_capture_available, duplex
        input_source = "text"
        collector.mark_turn_start()
        stt_result_dict = None
        # Preserve the code-required input source on every keyboard recovery path.
        capture_review = pending_action if (pending_action or {}).get("type") == "screen_capture" else None
        local_confirmation = capture_review is not None
        if (pending_action or {}).get("type") == "public_lookup":
            if duplex is not None:
                duplex.discard_handoff()
            approval = pending_action["plan"].confirmation
            return input(f"Type {approval} to send this query, or cancel: ").strip()
        if local_confirmation:
            input_source = "local_capture_code"

        def keyboard_confirmation() -> str:
            if duplex is not None:
                duplex.discard_handoff()
            lifecycle.transition(AudioState.LISTENING)
            return input("Type yes followed by the on-screen code, or cancel: ").strip()

        if not mic_active or mic_detector is None or stt_engine is None:
            sys.stdout.flush()
            if local_confirmation:
                return keyboard_confirmation()
            return input("admin: ").strip()

        import select

        # A recently used code can be repeated while the original review would
        # still be visible. Keep those turns local for the same bounded lifetime.
        local_replay_guard = cloud_voice_input and time.monotonic() < capture_code_private_until
        local_audio = local_confirmation or local_replay_guard
        turn_stt = stt_engine
        if local_audio and cloud_voice_input:
            from friday.audio.stt import ConfirmationWhisperEngine

            if local_capture_stt is None:
                local_capture_stt = ConfirmationWhisperEngine()
                local_capture_available = local_capture_stt.is_available()
            if not local_capture_available:
                if local_confirmation:
                    return keyboard_confirmation()
                if duplex is not None:
                    duplex.discard_handoff()
                print("[You can type a request while the screenshot code is still visible.]", flush=True)
                remaining = max(0.0, capture_code_private_until - time.monotonic())
                if select.select([sys.stdin], [], [], remaining)[0]:
                    line = sys.stdin.readline()
                    if line:
                        return line.strip()
                    raise EOFError
                return get_input(_attempt)
            turn_stt = local_capture_stt
        use_cloud_stt = cloud_voice_input and not local_audio

        print(f"{CYAN}admin (speak or type):{RESET} ", end="", flush=True)
        from friday.audio.noise import FRAME_BYTES, FRAME_DURATION_MS, MicrophoneNoiseSuppressor

        suppressor = MicrophoneNoiseSuppressor()
        audio_frames: queue.Queue[bytes] = queue.Queue(maxsize=900 if cleanup is not None else 50)
        overflowed = threading.Event()
        pending_pcm = bytearray()
        speech_buffer = bytearray()
        wake_buffer = bytearray()
        preroll: deque[bytes] = deque(maxlen=20)
        recovering = False
        recovery_silence = 0
        waiting_for_stt = False

        def audio_callback(indata, frames, time_info, status):
            if getattr(status, "input_overflow", False):
                overflowed.set()
            try:
                audio_frames.put_nowait(indata.tobytes())
            except queue.Full:
                overflowed.set()

        last_retry_notice = None

        def show_retry(message: str) -> None:
            nonlocal last_retry_notice
            if message != last_retry_notice:
                print(f"\n[{message}]", flush=True)
                last_retry_notice = message

        stage = "capture"
        follow_up_deadline = time.monotonic() + session_timeout
        timed_out = False
        try:
            while True:
                if use_cloud_stt and not turn_stt.is_available():
                    if not waiting_for_stt:
                        if duplex is not None:
                            duplex.discard_handoff()
                        print("\n[Cloud transcription unavailable. Type your request to continue.]",
                              flush=True)
                        waiting_for_stt = True
                    if select.select([sys.stdin], [], [], 0.25)[0]:
                        line = sys.stdin.readline()
                        if line:
                            return line.strip()
                        raise EOFError
                    continue
                if waiting_for_stt:
                    print("\n[Cloud transcription available. Awaiting speech.]", flush=True)
                    waiting_for_stt = False
                if capture_review is not None and time.monotonic() >= capture_review["expires"]:
                    if duplex is not None:
                        duplex.discard_handoff()
                    return "[screenshot review expired]"
                if local_replay_guard and not local_confirmation and time.monotonic() >= capture_code_private_until:
                    if duplex is not None:
                        duplex.discard_handoff()
                    return get_input(_attempt)
                stage = "capture"
                mic_detector.reset()
                suppressor.reset()
                pending_pcm.clear()
                speech_buffer.clear()
                preroll.clear()
                while not audio_frames.empty():
                    audio_frames.get_nowait()
                overflowed.clear()
                lifecycle.transition(AudioState.LISTENING)
                if cleanup is not None and duplex is None:
                    from friday.audio.duplex import DuplexMicrophone

                    def confirm_interrupt():
                        try:
                            return sys.stdin.isatty() and bool(select.select([sys.stdin], [], [], 0)[0])
                        except (ValueError, OSError, AttributeError):
                            return False

                    native = None
                    if os.getenv("FRIDAY_AUDIO_BACKEND", "").strip().lower() == "native":
                        from subprocess import SubprocessError

                        from friday.audio.native_voice import (
                            NativeVoiceSession,
                            is_native_voice_supported,
                            safe_failure,
                        )

                        supported, reason = is_native_voice_supported()
                        if supported:
                            candidate = NativeVoiceSession()
                            try:
                                candidate.start()
                            except BaseException as exc:
                                candidate.close()
                                if not isinstance(exc, (OSError, RuntimeError, SubprocessError)):
                                    raise
                                reason = safe_failure(str(exc))
                                if reason.startswith("stage=permission "):
                                    raise PermissionError("Native microphone permission denied") from exc
                            else:
                                native = candidate
                        if native is None:
                            audio_event(f"Native voice processing unavailable ({reason})")
                    if native is None:
                        print("[Audio] Acoustic echo cancellation unavailable. Press Enter while speaking to interrupt.",
                              flush=True)
                    microphone = DuplexMicrophone(
                        lifecycle, mic, audio_event, speaker_verifier=speaker_verifier,
                        confirm=confirm_interrupt, native_session=native,
                    )
                    try:
                        microphone.start()
                    except BaseException:
                        microphone.close()
                        raise
                    cleanup.callback(microphone.close)
                    duplex = microphone
                stream = duplex.listen(audio_frames, overflowed) if duplex is not None else lifecycle.capture(mic, audio_callback)
                with stream as interrupted_capture:
                    software_noise_filter = duplex is None or duplex.native_session is None
                    # Keep the endpoint deadline in capture time despite lookahead.
                    mic_detector.capture_delay_ms = FRAME_DURATION_MS if software_noise_filter else 0
                    if duplex is not None:
                        # Confirmed handoff already contains a sustained speech window.
                        mic_detector.min_speech_duration_ms = 120 if interrupted_capture else 220
                    if interrupted_capture and wake_engine is not None:
                        wake_activated = True
                    if wake_engine is not None and not wake_activated and not local_confirmation:
                        lifecycle.transition(AudioState.STANDBY)
                    collector.mark_stage("Microphone listening")
                    if interrupted_capture and select.select([sys.stdin], [], [], 0)[0]:
                        line = sys.stdin.readline()
                        if not line:
                            raise EOFError
                        if line.strip():
                            return line.strip()
                    while True:
                        if ((continuous or wake_engine is not None) and not local_confirmation and not speech_buffer
                                and time.monotonic() >= follow_up_deadline):
                            if wake_engine is None:
                                timed_out = True
                                break
                            if wake_activated:
                                wake_activated = False
                                preroll.clear()
                                wake_buffer.clear()
                                if callable(reset := getattr(wake_engine, "reset", None)):
                                    reset()
                                lifecycle.transition(AudioState.STANDBY)
                                print("\n[Waiting for the wake word. You can also type.]", flush=True)
                        if capture_review is not None and time.monotonic() >= capture_review["expires"]:
                            return "[screenshot review expired]"
                        if (
                            local_replay_guard and not local_confirmation and not speech_buffer
                            and time.monotonic() >= capture_code_private_until
                        ):
                            break
                        if use_cloud_stt and not turn_stt.is_available():
                            break
                        if select.select([sys.stdin], [], [], 0)[0]:
                            line = sys.stdin.readline()
                            if line:
                                return line.strip()
                            raise EOFError
                        if overflowed.is_set():
                            _logger.debug("Microphone frame overflow; resetting partial utterance")
                            while not audio_frames.empty():
                                audio_frames.get_nowait()
                            if speech_buffer:
                                print("\n[Audio input was interrupted. Please repeat the full request.]", flush=True)
                            speech_buffer.clear()
                            preroll.clear()
                            wake_buffer.clear()
                            if not wake_activated and callable(reset := getattr(wake_engine, "reset", None)):
                                reset()
                            mic_detector.reset()
                            suppressor.reset()
                            pending_pcm.clear()
                            recovering = True
                            recovery_silence = 0
                            overflowed.clear()
                        chunk = None
                        if len(pending_pcm) < FRAME_BYTES:
                            try:
                                raw_chunk = audio_frames.get(timeout=0.02)
                            except queue.Empty:
                                if duplex is not None:
                                    duplex.check_stream()
                                continue
                            if not raw_chunk or len(raw_chunk) % 2 or len(raw_chunk) > 10 * FRAME_BYTES:
                                overflowed.set()
                                continue
                            if len(raw_chunk) == FRAME_BYTES and not pending_pcm:
                                chunk = raw_chunk
                            else:
                                pending_pcm.extend(raw_chunk)
                        if chunk is None:
                            if len(pending_pcm) < FRAME_BYTES:
                                continue
                            chunk = bytes(pending_pcm[:FRAME_BYTES])
                            del pending_pcm[:FRAME_BYTES]
                        if (not recovering and not local_confirmation and wake_engine is not None
                                and not wake_activated and not speech_buffer):
                            wake_buffer.extend(chunk)
                            if len(wake_buffer) >= 2560:
                                event = wake_engine.process_frame(bytes(wake_buffer))
                                wake_buffer.clear()
                                if event is not None:
                                    wake_activated = True
                                    follow_up_deadline = time.monotonic() + session_timeout
                                    lifecycle.transition(AudioState.LISTENING)
                                    print("\n[Wake word detected. Listening.]", flush=True)
                            continue
                        if software_noise_filter:
                            chunk = suppressor.process(chunk)
                        if recovering:
                            if mic_detector.vad.is_speech(chunk).is_speech:
                                recovery_silence = 0
                            else:
                                recovery_silence += len(chunk)
                            if recovery_silence >= 16000:  # Half a second of clean PCM.
                                recovering = False
                            continue
                        in_progress, completed = mic_detector.process_chunk(chunk)
                        if in_progress or completed:
                            if not speech_buffer:
                                if duplex is not None:
                                    duplex.transition("CAPTURING")
                                speech_buffer.extend(b"".join(preroll))
                                preroll.clear()
                            speech_buffer.extend(chunk)
                        else:
                            speech_buffer.clear()
                            preroll.append(chunk)
                        if completed:
                            break
                if timed_out:
                    mic_active = False
                    listening_requested = False
                    follow_up_paused = True
                    if duplex is not None:
                        duplex.close()
                        duplex = None
                    lifecycle.transition(AudioState.IDLE)
                    print("\n[Listening paused. Type start listening to resume.]", flush=True)
                    return input("admin: ").strip()
                # Finish an utterance that started under the local guard with
                # the same recognizer, even if the guard expired mid-capture.
                if (
                    local_replay_guard and not local_confirmation and not speech_buffer
                    and time.monotonic() >= capture_code_private_until
                ):
                    return get_input(_attempt)
                if use_cloud_stt and not turn_stt.is_available():
                    continue
                timing = getattr(mic_detector, "completed_timing", None)
                collector.mark_speech_end(timing.trailing_silence_s if timing else 0.0)
                if duplex is not None:
                    duplex.transition("TRANSCRIBING")
                if duplex is not None and interrupted_capture and speech_buffer:
                    audio_event("Next utterance captured")
                if use_cloud_stt and len(speech_buffer) < 5120:
                    continue
                if (
                    not local_confirmation
                    and speaker_verifier is not None
                    and speaker_verifier.enabled
                ):
                    v_res = speaker_verifier.verify(bytes(speech_buffer), sample_rate=16000)
                    if not v_res.accepted:
                        _logger.info("Rejected low-confidence/non-owner audio before STT (%s)", v_res.reason)
                        if duplex is not None:
                            duplex.discard_handoff()
                        continue
                collector.mark_stage("Speech capture ended")
                lifecycle.transition(AudioState.TRANSCRIBING)
                stage = "transcribe"
                started = time.perf_counter()
                try:
                    collector.mark_stage("STT request")
                    res = turn_stt.transcribe_pcm16(
                        bytes(speech_buffer), language_hint="en" if local_confirmation else conversation_language,
                    )
                except (TimeoutError, ConnectionError):
                    if duplex is None or local_confirmation:
                        raise
                    show_retry("Transcription interrupted. Please repeat or type your request.")
                    continue
                collector.mark_stage("STT completed")
                if capture_review is not None and time.monotonic() >= capture_review["expires"]:
                    return "[screenshot review expired]"
                _logger.debug("STT completed in %.3fs; input %.2fs; endpoint %s",
                              time.perf_counter() - started, len(speech_buffer) / 32000,
                              mic_detector.endpoint_reason)
                if sys.stdout.isatty():
                    print("\r\033[2K", end="", flush=True)

                # Collect STT diagnostics
                if diagnostics_enabled:
                    timing = getattr(mic_detector, "completed_timing", None)
                    sample_rate = 16000
                    stt_result_dict = {
                        "text_length": len(res.text),
                        "language": res.language,
                        "confidence": res.confidence,
                        "error": res.error,
                        "needs_clarification": getattr(res, "needs_clarification", False),
                        "code_switched": getattr(res, "code_switched", False),
                        "capture_duration_ms": timing.elapsed_s * 1000 if timing else None,
                        "speech_duration_ms": timing.speech_s * 1000 if timing else None,
                        "silence_duration_ms": timing.trailing_silence_s * 1000 if timing else None,
                        "endpoint_reason": mic_detector.endpoint_reason,
                        "frames_captured": len(speech_buffer) // 2,
                        "frames_speech": round(timing.speech_s * sample_rate) if timing else None,
                        "frames_silence": round(timing.trailing_silence_s * sample_rate) if timing else None,
                        "buffer_limit_reached": mic_detector.endpoint_reason == "limit",
                        "audio_encoding_duration_ms": None,  # Not measured separately
                        "stt_processing_duration_ms": (time.perf_counter() - started) * 1000,
                    }

                from friday.macos.router import (
                    classify_context_query,
                    classify_ocr_intent,
                    classify_screenshot_intent,
                    desktop_read_action,
                    is_screenshot_confirmation_attempt,
                )

                raw_transcript = (getattr(res, "raw_text", None) or res.text).strip()
                capture_confirmation = (
                    pending_action is not None and pending_action["type"] == "screen_capture"
                ) or (
                    pending_action is None and is_screenshot_confirmation_attempt(raw_transcript)
                )
                if mic_detector.endpoint_reason == "limit":
                    recovering = True
                    recovery_silence = 0
                    print("[Recording limit reached. Please repeat in shorter parts or type the full request.]", flush=True)
                    continue
                elif (res.error == "low_confidence" or getattr(res, "needs_clarification", False)) and res.text.strip():
                    _repeat = "I'm not sure I heard that clearly — could you repeat it in English or Hindi?"
                    show_retry(_repeat)
                    continue
                elif not res.error and res.text.strip() and not getattr(res, "needs_clarification", False):
                    transcribed = res.text.strip()
                    if is_unsupported_transcription(transcribed, res.language):
                        if stt_result_dict is not None:
                            stt_result_dict["error"] = "unsupported_transcript"
                        _clarify = "I didn't catch that clearly — could you say it again in English or Hindi?"
                        show_retry(_clarify)
                        continue
                    from friday.audio.stt import is_safe_to_execute
                    from friday.authorization_guard import mentions_action
                    from friday.planning.conversation import planning_command

                    raw_plan = planning_command(raw_transcript)
                    normalized_plan = planning_command(transcribed)
                    if raw_plan or normalized_plan:
                        if (
                            not raw_plan or not is_safe_to_execute(res)
                            or (raw_plan[0] in {"approve", "execute"} and (
                                res.confidence is None or res.confidence < 0.7
                            ))
                        ):
                            show_retry("Please repeat the full planning request or type it.")
                            continue
                    screenshot_request = classify_screenshot_intent(raw_transcript)
                    raw_context = classify_context_query(raw_transcript)
                    raw_ocr = classify_ocr_intent(raw_transcript)
                    needs_capture_score = capture_confirmation or screenshot_request == "review"
                    uncertain_action = res.confidence is not None and res.confidence < 0.7 and (
                        needs_capture_score or raw_context or raw_ocr is not None or mentions_action(raw_transcript)
                    )
                    if not is_safe_to_execute(res) or uncertain_action or (needs_capture_score and res.confidence is None):
                        if local_confirmation and res.confidence is None:
                            return keyboard_confirmation()
                        show_retry("Please repeat the full request or type it.")
                        continue
                    # Keep conversation_language as "auto" for multilingual sessions to allow
                    # free language switching. Only update if user explicitly requests a language.
                    # The STT engine handles auto-detection per utterance.
                    ocr_request = raw_ocr is not None
                    shown = "[screenshot confirmation]" if capture_confirmation else sanitize_terminal_text(transcribed)
                    if ocr_request:
                        shown = "[local OCR request]"
                    print(f"{CYAN}admin (voice):{RESET} {shown}", flush=True)
                    lifecycle.transition(AudioState.THINKING)
                    lifecycle.reset_recovery()
                    input_source = "voice"
                    if raw_plan:
                        return raw_transcript
                    if pending_action is not None or capture_confirmation or ocr_request:
                        return raw_transcript
                    if transcribed != raw_transcript and classify_ocr_intent(transcribed) is not None:
                        print("[Please repeat the full OCR request or type it.]", flush=True)
                        continue
                    if raw_context:
                        return raw_transcript
                    if transcribed != raw_transcript and classify_context_query(transcribed):
                        print("[Please repeat the full desktop context request or type it.]", flush=True)
                        continue
                    if desktop_read_action(transcribed):
                        return transcribed
                    if screenshot_request:
                        return raw_transcript
                    if transcribed != raw_transcript and classify_screenshot_intent(transcribed):
                        print("[Please repeat the full screenshot request or type it.]", flush=True)
                        continue
                    interpreted = repair_spoken_conversation(transcribed)
                    if interpreted == transcribed:
                        return interpreted
                    if planning_command(interpreted):
                        show_retry("Please repeat the full planning request or type it.")
                        continue
                    if classify_context_query(interpreted):
                        print("[Please repeat the full desktop context request or type it.]", flush=True)
                        continue
                    if classify_ocr_intent(interpreted) is not None:
                        print("[Please repeat the full OCR request or type it.]", flush=True)
                        continue
                    if classify_screenshot_intent(interpreted):
                        print("[Please repeat the full screenshot request or type it.]", flush=True)
                        continue
                    print(f"[Interpreted: {sanitize_terminal_text(interpreted)}]", flush=True)
                    return interpreted
                else:
                    # Provide specific guidance based on STT error category
                    error = res.error or "unknown"
                    if local_confirmation:
                        return keyboard_confirmation()
                    if error in ("auth_failed", "rate_limited", "server_error", "bad_request"):
                        msg = f"STT service error ({error}). Please try again or type your request."
                    elif error == "timeout":
                        msg = "STT request timed out. Please try again or type your request."
                    elif error == "connection_failed":
                        msg = "STT connection failed. Check internet and try again, or type your request."
                    elif error in ("network_error", "transcription_failed"):
                        msg = "STT network error. Please try again or type your request."
                    elif error == "low_confidence":
                        msg = "Speech recognized with low confidence. Please repeat more clearly."
                    else:
                        msg = "I couldn't transcribe that clearly. Please repeat or type it."
                    show_retry(msg)
                    continue
        except (KeyboardInterrupt, EOFError):
            raise
        except Exception as exc:
            detail = describe_audio_error(exc)
            if isinstance(exc, PermissionError) and stage == "capture":
                print("\n[Microphone permission denied. Type to continue.]", flush=True)
                return keyboard_confirmation() if local_confirmation else input("admin: ").strip()
            if local_confirmation:
                return keyboard_confirmation()
            action = classify_audio_failure(stage, _attempt, lifecycle.max_recovery_attempts)
            if action == "transcribe_fallback":
                # Transcription is a distinct stage from device capture. A STT
                # failure must never be mislabeled as a microphone/CoreAudio
                # problem, and must not consume the device-recovery budget. The
                # microphone stays armed; only this turn falls back to typing.
                _logger.warning(
                    "Transcription failed (%s); microphone remains armed.", detail, exc_info=True
                )
                print("\n[Speech recognition failed for that turn. Please repeat or type it.]", flush=True)
                return input("admin: ").strip()
            if duplex is not None:
                duplex.close()
                duplex = None
                audio_event("Microphone recovery")
            if action == "device_retry":
                lifecycle.transition(AudioState.RECOVERING)
                _logger.warning(
                    "Audio capture failed (%s); retrying microphone.", detail, exc_info=True
                )
                print("\n[Audio device hiccup; retrying microphone...]", flush=True)
                return get_input(_attempt + 1)
            # Capture/device stage, recovery budget exhausted: truthful per-turn
            # keyboard fallback. The microphone is never permanently abandoned.
            _logger.warning("Microphone unavailable after recovery: %s", detail)
            print("\n[Microphone unavailable for this turn; type to continue.]", flush=True)
            return input("admin: ").strip()

    user_input = ""
    silent_shutdown = continuous or voice_mode
    queued_keyboard_input: str | None = None

    def check_generation_input() -> None:
        nonlocal queued_keyboard_input
        if queued_keyboard_input is not None or not continuous or not sys.stdin.isatty():
            return
        import select

        if select.select([sys.stdin], [], [], 0)[0]:
            line = sys.stdin.readline()
            if not line:
                raise KeyboardInterrupt
            queued_keyboard_input = line.strip()
            if queued_keyboard_input == ":interrupt":
                queued_keyboard_input = ""

    while True:
        sync_hybrid_connectivity(announce=True)
        interrupted_response = False
        used_memory = False
        try:
            if queued_keyboard_input is None:
                user_input = get_input()
            else:
                user_input, queued_keyboard_input = queued_keyboard_input, None
                input_source = "text"
                stt_result_dict = None
        except (EOFError, KeyboardInterrupt):
            display_response("Alright, see you later 👋", local_only=silent_shutdown, retain_response=not silent_shutdown)
            break

        if not user_input:
            continue
        # Measure per-turn response latency from completed user input rather than
        # including idle time spent waiting for the user to speak or type.
        if input_source != "voice":
            collector.mark_turn_start()
            if continuous:
                if lifecycle.state == AudioState.LISTENING:
                    lifecycle.transition(AudioState.IDLE)
                lifecycle.transition(AudioState.THINKING)
        elif duplex is not None:
            duplex.transition("THINKING")
        turn_allows_cloud = cloud_link_available() and _online_eligible

        # Multiline pasted command sanitization
        if "\n" in user_input or "\r" in user_input:
            user_input = " ".join(line.strip() for line in user_input.splitlines() if line.strip())

        exit_commands = ["exit", "quit"]
        if user_input.lower().strip() in exit_commands or is_farewell(user_input):
            display_response("Alright, see you later 👋", local_only=silent_shutdown, retain_response=not silent_shutdown)
            break

        if input_source == "local_capture_code" and pending_action:
            from friday.macos.router import normalize_screenshot_code, screenshot_approval_suffix

            code = normalize_screenshot_code(screenshot_approval_suffix(user_input) or "")
            if code == pending_action["code"] and time.monotonic() + 4 < pending_action["expires"]:
                print("[Bring Calculator back to the foreground within four seconds.]", flush=True)
                time.sleep(4)

        # ── Deterministic Voice Mode Commands ──────────────────────────────
        session = SessionContext(
            conversation_history=conversation_history,
            session_key=session_key,
            ocr_state=ocr_state,
            document_reference=document_reference,
            pending_action=pending_action,
            input_source=input_source,
            user_initiated=True,
            desktop_session=desktop_session,
            last_input=last_input,
            mode=runtime_mode.get_mode(),
            mic_active=mic_active,
            voice_active=voice_active,
            previous_verification=previous_verification, calculation=calculation,
        )
        outcome = get_core().process_turn(
            user_input, session, mic_active=mic_active, voice_active=voice_active,
            dry_run=dry_run,
            **({"conversation_test": True} if conversation_test else {}),
        )

        # Apply the core's requested state effects (single authoritative route).
        fx = outcome.effects
        ocr_state = session.ocr_state
        document_reference = session.document_reference
        previous_verification = outcome.verification
        calculation = fx.calculation
        if fx.voice_active is not None:
            voice_active = fx.voice_active
        if fx.mic_active is not None:
            listening_requested = fx.mic_active
            mic_active = listening_requested and not runtime_mode.is_offline_mode() and not runtime_mode.is_strict_offline()
            if mic_active and mic_detector is None:
                mic_active = initialize_microphone()
            if mic_active:
                follow_up_paused = False
            else:
                wake_activated = False
                if callable(reset := getattr(wake_engine, "reset", None)):
                    reset()
                if duplex is not None:
                    duplex.close()
                    duplex = None
                _reset_lifecycle_idle()
        if fx.set_mode is not None:
            set_mode(fx.set_mode)
        if fx.clear_history:
            conversation_history.clear()
            cloud_context_history.clear()
            from friday.personality import get_personality_engine

            get_personality_engine().reset_emotional_state("history_cleared")
        if fx.set_pending is not None:
            pending_action = fx.set_pending
            if pending_action["type"] == "screen_capture":
                capture_code_private_until = pending_action["expires"]
        if fx.clear_pending:
            pending_action = None
        if fx.clear_last_input:
            last_input = None
        elif fx.last_input is not None:
            last_input = fx.last_input

        if outcome.kind == TurnKind.EXIT:
            if outcome.response:
                display_response(outcome.response, local_only=silent_shutdown, retain_response=not silent_shutdown)
            break

        if outcome.kind != TurnKind.MODEL:
            if outcome.response is not None:
                display_response(outcome.response, speak=fx.speak, local_only=fx.local_only,
                                 public_speech=fx.public_speech, retain_response=fx.retain_response)
            continue

        # 8. Conversational Streaming AI via Local Ollama / Brain
        context = outcome.model_request.local_context
        response_chunks = []
        streaming_metrics = {}
        decision = None
        try:
            speak_turn = voice_active and not follow_up_paused and speech_available()
            prefix = f"{CYAN}friday:{RESET} " if use_color else "friday: "
            print(f"\n{prefix}", end="", flush=True)

            # Pass strategy to prefer cloud for online mode
            prefer_cloud = turn_allows_cloud and outcome.model_request.strategy == ModelStrategy.CLOUD
            if prefer_cloud:
                context = _conversation_context(user_input, cloud_context_history)
            elif (not dry_run and not conversation_test and session.mode != "private"
                  and is_memory_enabled() and not is_sensitive(user_input)
                  and not references_protected_location(user_input)):
                from friday.memory.memory_manager import local_turn_context

                try:
                    saved = local_turn_context(user_input, recent_context=context)
                except Exception:
                    saved = ""
                if saved:
                    used_memory = True
                    context = "\n".join(filter(None, (context, saved)))

            collector.mark_stage("LLM generation started")
            stream_gen = ask_friday_stream(
                outcome.model_request.prompt,
                local_context=context,
                model=session_model,
                language=outcome.model_request.language,
                prefer_cloud=prefer_cloud,
                allow_cloud=prefer_cloud,
            )
            from friday.conversation.truthfulness import grounded_stream

            def timed_tokens(tokens, turn_start=collector._turn_start_time):
                try:
                    for token in tokens:
                        if token and collector._turn_start_time == turn_start:
                            collector.mark_stage("First LLM token")
                        yield token
                finally:
                    if close := getattr(tokens, "close", None):
                        close()

            stream_gen = grounded_stream(timed_tokens(stream_gen), outcome.model_request.prompt)
            # Language-aware TTS for multilingual non-English responses: buffer the
            # stream, then synthesize with the validated Hindi phonemization path
            # (same approved embedding). English keeps the streaming path unchanged.
            lang_hint = outcome.model_request.language
            hannah_selected = speak_turn and getattr(speech_engine(), "engine_type", None) == "hannah"
            first_text_marked = False
            listening_during_generation = (
                duplex.thinking() if continuous and mic_active and duplex is not None else nullcontext()
            )
            with listening_during_generation as spoken_interrupt, closing(stream_gen):
                check_generation_input()
                while queued_keyboard_input is None and not (spoken_interrupt and spoken_interrupt.is_set()):
                    try:
                        chunk = next(stream_gen)
                    except StopIteration:
                        break
                    check_generation_input()
                    if queued_keyboard_input is not None or (spoken_interrupt and spoken_interrupt.is_set()):
                        break
                    clean_chunk = sanitize_terminal_text(chunk)
                    if not first_text_marked and clean_chunk:
                        collector.mark_first_text()
                        first_text_marked = True
                    print(clean_chunk, end="", flush=True)
                    response_chunks.append(clean_chunk)
                check_generation_input()
            print("\n")
            if queued_keyboard_input is not None or (spoken_interrupt is not None and spoken_interrupt.is_set()):
                if queued_keyboard_input is not None and duplex is not None:
                    duplex.discard_handoff()
                lifecycle.transition(AudioState.INTERRUPTED)
                print("[Response interrupted]", flush=True)
                continue
            response = "".join(response_chunks).strip()
            detected_language = getattr(lang_hint, "language", lang_hint)
            language_code = getattr(detected_language, "value", detected_language)
            if hannah_selected and response and language_code in (None, "en"):
                speech_text = _honorific_filter_for_preferences(postprocess_model_response(response))
                speak_response(speech_text)
        except KeyboardInterrupt:
            print("\n[Response interrupted by user]")
            break
        except Exception:
            response = PROVIDER_UNAVAILABLE
            display_response(response)

        if interrupted_response:
            print("[Response interrupted]", flush=True)
            continue

        if not response:
            response = PROVIDER_UNAVAILABLE
            display_response(response)

        if PROVIDER_UNAVAILABLE in response:
            from friday.cognition.verification import EvidenceState, Requirement, Verification

            previous_verification = Verification(Requirement.PROVIDER, EvidenceState.UNAVAILABLE)
        if response and PROVIDER_UNAVAILABLE not in response and "[Response interrupted" not in response:
            record_turn(_honorific_filter_for_preferences(postprocess_model_response(response)))

        # Collect diagnostics with actual LLM provider/model used
        if diagnostics_enabled:
            from friday.brain import (
                get_last_llm_fallback_reason,
                get_last_llm_model,
                get_last_llm_provider,
            )

            actual_provider = get_last_llm_provider()
            actual_model = get_last_llm_model()
            fallback_reason = get_last_llm_fallback_reason()
            strategy_str = outcome.model_request.strategy.name if outcome.model_request.strategy else "N/A"
            snapshot = collector.collect_snapshot(
                lifecycle=lifecycle,
                voice_router_decision=decision,
                audio_input_requested=mic_active,
                audio_output_requested=voice_active,
                stt_engine=stt_engine,
                stt_result=stt_result_dict,
                tts_engine=tts_engine,
                llm_strategy=strategy_str,
                actual_llm_provider=actual_provider,
                actual_llm_model=actual_model,
                llm_fallback_reason=fallback_reason,
                streaming_metrics=streaming_metrics,
            )
            print(collector.format_snapshot(snapshot), flush=True)

    if cleanup is None:
        lifecycle.stop()
        desktop_session.close()


if __name__ == "__main__":
    run_friday()
