import os
import queue
import re
import sys
import threading
import time
import warnings
from collections import deque

warnings.filterwarnings("ignore")

os.environ["TF_CPP_MIN_LOG_LEVEL"] = "3"
os.environ["TRANSFORMERS_VERBOSITY"] = "error"
os.environ["TOKENIZERS_PARALLELISM"] = "false"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["HF_HUB_DISABLE_PROGRESS_BARS"] = "1"
os.environ["TRANSFORMERS_NO_ADVISORY_WARNINGS"] = "1"
os.environ.setdefault("CT2_VERBOSE", "0")

from friday.adaptive_policy import record_feedback
from friday.audio.lifecycle import AudioLifecycle, AudioState
from friday.audio.streaming_tts import StreamingTTSCoordinator
from friday.brain import PROVIDER_UNAVAILABLE, ask_friday_stream
from friday.commands import execute_command, extract_filename
from friday.core.router import get_capability_router
from friday.logger import get_logger
from friday.macos.registry import default_registry
from friday.macos.router import format_action_result, route_macos_intent
from friday.memory.intelligence import parse_memory_command
from friday.memory.memory_manager import (
    forget_memory,
    handle_explicit_memory,
    is_memory_enabled,
    store_memory,
)
from friday.personality import get_personality_config, sanitize_terminal_text
from friday.plugin_loader import handle_plugin, load_plugins
from friday.plugins.framework import SafeCalculator
from friday.runtime_mode import set_mode
from friday.sandbox.file_manager import delete_file, delete_folder, empty_trash
from friday.security.permission_manager import confirm_action
from friday.time_date import answer_calendar_question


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


def is_sensitive(text: str) -> bool:
    text = text.lower()

    sensitive_keywords = [
        "password",
        "pass",
        "api_key",
        "apikey",
        "token",
        "secret",
        ".env",
        "private",
        "confidential",
        "friday_workspace",
        "ssh",
        "key",
        "credential"
    ]

    return any(word in text for word in sensitive_keywords)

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
    """Return True if a transcript is likely a mis-recognition in an unrelated language.

    Flags CJK output (e.g. spurious Chinese during English/Hinglish speech) and
    non-ASCII text whose detected language is outside the supported set
    (English / Hindi / auto). Roman Hindi is ASCII, so it is never flagged.
    """
    detected = (language or "").casefold()
    has_cjk = any("\u4e00" <= ch <= "\u9fff" for ch in text)
    unsupported = detected not in ("", "en", "hi", "auto") and not text.isascii()
    return has_cjk or unsupported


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
            return "I'm running in HYBRID mode, using online capabilities when the internet is available and local inference otherwise."
        return f"I'm running in {mode.upper()} mode."

    if "cloud" in q or "provider" in q:
        provider = runtime_mode.cloud_provider_available()
        return ("The cloud provider is available." if provider
                else "The cloud provider isn't available, so I'm using local inference.")

    return None


def _conversation_context(user_input: str, history: list[tuple[str, str]]) -> str:
    """Send recent + relevant successful dialogue so references resolve in context."""
    query = user_input.casefold().strip().rstrip("?.!")
    if not history:
        return ""
    followup = re.match(r"^(?:why$|continue$|tell me more\b|give (?:me )?another example\b|"
                        r"(?:how|why|what) (?:does|is|did) (?:that|it)\b|(?:make|explain) (?:that|it)\b)", query)
    pronoun = re.search(r"\b(it|its|that|this|they|them|those|these|he|she|there)\b", query)
    if followup or pronoun:
        selected = history[-2:]
    else:
        stop = {"about", "could", "explain", "please", "should", "their", "there", "these",
                "thing", "those", "using", "would", "which"}
        tokens = set(re.findall(r"[^\W\d_]{4,}", query)) - stop
        selected = [
            (question, answer) for question, answer in history
            if len(tokens & set(re.findall(r"[^\W\d_]{4,}", question.casefold()))) >= 2
        ][-2:]
    # Always keep the most recent turn so continuity is never lost.
    if history[-1] not in selected:
        selected = [*selected, history[-1]]
    seen: set[tuple[str, str]] = set()
    ordered = []
    for turn in selected:
        if turn not in seen:
            seen.add(turn)
            ordered.append(turn)
    ordered = ordered[-3:]
    return "\n".join(f"Earlier question: {question[:500]}\nEarlier reply: {answer[:1000]}"
                     for question, answer in ordered)


def _topic_label(text: str) -> str:
    """Reduce a user turn to a short, grounded topic label (no invented content)."""
    t = re.sub(r"[^\w\s]", " ", text.casefold())
    t = re.sub(r"\s+", " ", t).strip()
    filler = re.compile(
        r"^(?:please\s+|can\s+you\s+|could\s+you\s+|would\s+you\s+|i\s+want\s+to\s+|"
        r"i\s+need\s+to\s+|i\s+would\s+like\s+to\s+|tell\s+me\s+about\s+|what\s+is\s+|"
        r"what's\s+|whats\s+|how\s+do\s+i\s+|how\s+do\s+you\s+|do\s+you\s+)"
    )
    prev = None
    while prev != t:
        prev = t
        t = filler.sub("", t).strip()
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


_FAREWELL = ("goodbye", "good bye", "bye", "good night", "goodnight", "alvida", "sayonara",
             "see you", "later friday")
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
    q = user_input.casefold().strip().rstrip(".?!")
    return q in _FAREWELL


def _try_math(text: str) -> str | None:
    """Evaluate a natural-language arithmetic clause like 'add 6 plus 9'."""
    from friday.plugins.framework import SafeCalculator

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


def _deterministic_result(text: str) -> str | None:
    """Return a deterministic answer/action result for a single clause, else None."""
    from friday.core.router import get_capability_router

    math = _try_math(text)
    if math:
        return math
    decision = get_capability_router().route(text)
    if decision.intent == "calculate" and decision.plan:
        expr = decision.plan[0].args.get("expression", "")
        if expr:
            try:
                from friday.plugins.framework import SafeCalculator
                ans = SafeCalculator.evaluate(expr)
                rendered = format(ans, ".12g") if isinstance(ans, float) else str(ans)
                return f"{expr} = {rendered}"
            except Exception:
                return None
    result = execute_command(text)
    if isinstance(result, dict):
        return result.get("message")
    return result or None


def handle_compound(user_input: str) -> str | None:
    """Handle simple 'X and Y' requests so no requested action is silently dropped."""
    parts = re.split(r"\s+and\s+", user_input.strip(), maxsplit=1)
    if len(parts) != 2:
        return None
    first = _deterministic_result(parts[0].strip())
    second = _deterministic_result(parts[1].strip())
    if first and second:
        return f"{first}\n{second}"
    return None


_logger = get_logger("Session")


def run_friday(voice_mode: bool = False, *, wake_engine=None, session_timeout=30.0, language="auto", speak=False):
    """Run an interactive session using the optional configured wake detector."""
    from friday.runtime_mode import start_connectivity_monitor, stop_connectivity_monitor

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
        if not is_memory_enabled():
            return
        if memory_worker is None:
            memory_worker = threading.Thread(target=drain_memory, name="FridayMemoryWriter")
            memory_worker.start()
        try:
            memory_queue.put_nowait((question, answer))
        except queue.Full:
            pass

    start_connectivity_monitor()
    try:
        _run_session(voice_mode, persist_turn, wake_engine, session_timeout, language, speak)
    finally:
        stop_connectivity_monitor()
        if memory_worker is not None:
            memory_queue.put(None)
            memory_worker.join()


def _run_session(voice_mode: bool, persist_turn, wake_engine, session_timeout, language, speak):
    from friday.language_config import (
        active_conversation_language,
        active_stt_language,
        is_multilingual_enabled,
    )

    pending_action = None
    conversation_history: list[tuple[str, str]] = []
    # English-first: STT and conversation default to English; Hindi/Hinglish stay
    # available only when multilingual mode is explicitly enabled.
    stt_language = active_stt_language(language)
    conversation_language = active_conversation_language(language)
    last_input = None
    wake_deadline = 0.0
    load_plugins()

    p_cfg = get_personality_config()
    use_color = p_cfg.terminal_color and sys.stdout.isatty()

    CYAN = "\033[36m" if use_color else ""
    GREEN = "\033[32m" if use_color else ""
    RESET = "\033[0m" if use_color else ""

    # Exact original startup animation
    if sys.stdout.isatty():
        animation = "Starting Friday..."
        for i in range(len(animation) + 1):
            print(animation[:i], end="\r", flush=True)
            time.sleep(0.1)

        print("\r\033[2K", end="", flush=True)
        print("friday is online!", flush=True)
        print("Good day! What would you like to work on today?\n", flush=True)
    else:
        print("friday is online!\n", flush=True)

    voice_active = voice_mode or speak
    mic_active = voice_mode

    # Single authoritative audio lifecycle (state + stream ownership + recovery).
    lifecycle = AudioLifecycle()

    # Hardware microphone & STT initialization if voice mode requested
    mic = None
    mic_detector = None
    stt_engine = None
    tts_engine = None

    def speech_engine():
        nonlocal tts_engine
        if tts_engine is None:
            from friday.audio.tts import TTSEngine

            tts_engine = TTSEngine()
        return tts_engine

    def initialize_microphone() -> bool:
        nonlocal mic, stt_engine, mic_detector
        try:
            from friday.audio.devices import get_default_microphone
            from friday.audio.stt import WhisperEngine
            from friday.audio.vad import SpeechEndpointDetector

            mic = get_default_microphone()
            if mic is None:
                return False
            if stt_engine is None:
                stt = WhisperEngine(language=stt_language)
                if not stt.is_available():
                    return False
                stt_engine = stt
                threading.Thread(target=stt_engine.prewarm, daemon=True, name="FridaySTTWarmup").start()
            mic_detector = SpeechEndpointDetector(
                speech_end_silence_ms=1200, min_speech_duration_ms=250,
            )
            return True
        except Exception as exc:
            _logger.warning("Microphone initialization failed: %s", type(exc).__name__)
            return False

    if voice_mode:
        mic_active = initialize_microphone()

    def speech_available() -> bool:
        if sys.platform != "darwin":
            return True
        from friday.macos.system_settings import get_audio_volume

        output = get_audio_volume()
        if output.get("muted") is True or output.get("volume") == 0:
            print("[Audio output is muted or at zero volume. Text mode remains available.]", flush=True)
            return False
        return True

    def record_turn(text: str) -> None:
        """Record every response (deterministic, tool, or conversational) in history."""
        if not text:
            return
        conversation_history.append((user_input, text))
        del conversation_history[:-6]
        try:
            persist_turn(user_input, text)
        except Exception:
            pass

    def display_response(text: str, speak: bool = False):
        clean_text = sanitize_terminal_text(str(text))
        try:
            prefix = f"{CYAN}friday:{RESET}" if use_color else "friday:"
            should_speak = (voice_active or speak) and bool(clean_text) and speech_available()
            if should_speak:
                engine = speech_engine()
                if getattr(engine, "supports_stream_audio", lambda: False)():
                    # Coordinated path: reveal text as each spoken segment starts.
                    print(f"\n{prefix} ", end="", flush=True)
                    lifecycle.transition(AudioState.SPEAKING)
                    coordinator = StreamingTTSCoordinator(tts_engine=engine)
                    try:
                        for chunk in coordinator.stream_and_speak_synchronized(iter((clean_text,))):
                            print(chunk, end="", flush=True)
                    except KeyboardInterrupt:
                        engine.stop()
                    print("\n", flush=True)
                    lifecycle.transition(AudioState.LISTENING)
                    if coordinator.output_failed:
                        print("[Audio playback unavailable. Check the output device and local voice assets.]", flush=True)
                    return
            print(f"\n{prefix} {clean_text}\n", flush=True)
            if should_speak:
                try:
                    if engine.speak(clean_text) is False:
                        print("[Audio playback unavailable. Check the output device and volume.]", flush=True)
                except KeyboardInterrupt:
                    engine.stop()
                except Exception:
                    pass
        finally:
            record_turn(clean_text)

    def get_input(_attempt: int = 0) -> str:
        """Capture input from microphone if active, with bounded recovery.

        Transient CoreAudio/PortAudio failures trigger a bounded number of
        re-open attempts before falling back to keyboard for this turn. The
        microphone is never permanently abandoned after a recoverable error.
        """
        nonlocal mic_active, wake_deadline, conversation_language
        if not mic_active or mic_detector is None or stt_engine is None:
            sys.stdout.flush()
            return input("admin: ").strip()

        import select

        print(f"{CYAN}admin (speak or type):{RESET} ", end="", flush=True)
        audio_frames: queue.Queue[bytes] = queue.Queue(maxsize=50)
        overflowed = threading.Event()
        speech_buffer = bytearray()
        wake_buffer = bytearray()
        preroll: deque[bytes] = deque(maxlen=20)
        recovering = False
        recovery_silence = 0

        def audio_callback(indata, frames, time_info, status):
            if getattr(status, "input_overflow", False):
                overflowed.set()
            try:
                audio_frames.put_nowait(indata.tobytes())
            except queue.Full:
                overflowed.set()

        stage = "capture"
        try:
            while True:
                stage = "capture"
                mic_detector.reset()
                speech_buffer.clear()
                preroll.clear()
                while not audio_frames.empty():
                    audio_frames.get_nowait()
                overflowed.clear()
                lifecycle.transition(AudioState.LISTENING)
                with lifecycle.capture(mic, audio_callback):
                    while True:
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
                            mic_detector.reset()
                            recovering = True
                            recovery_silence = 0
                            overflowed.clear()
                        try:
                            chunk = audio_frames.get(timeout=0.02)
                        except queue.Empty:
                            continue
                        if recovering:
                            if mic_detector.vad.is_speech(chunk).is_speech:
                                recovery_silence = 0
                            else:
                                recovery_silence += len(chunk)
                            if recovery_silence >= 16000:  # Half a second of clean PCM.
                                recovering = False
                            continue
                        if wake_engine is not None and time.monotonic() >= wake_deadline and not speech_buffer:
                            wake_buffer.extend(chunk)
                            if len(wake_buffer) >= 2560:
                                event = wake_engine.process_frame(bytes(wake_buffer))
                                wake_buffer.clear()
                                if event is not None:
                                    wake_deadline = time.monotonic() + session_timeout
                                    print("\n[Wake word detected. Listening.]", flush=True)
                            continue
                        in_progress, completed = mic_detector.process_chunk(chunk)
                        if in_progress or completed:
                            if not speech_buffer:
                                speech_buffer.extend(b"".join(preroll))
                                preroll.clear()
                            speech_buffer.extend(chunk)
                        else:
                            speech_buffer.clear()
                            preroll.append(chunk)
                        if completed:
                            break
                # Stream is closed here (before transcription and while speaking).
                lifecycle.transition(AudioState.TRANSCRIBING)
                stage = "transcribe"
                started = time.perf_counter()
                res = stt_engine.transcribe_pcm16(bytes(speech_buffer),
                                                  language_hint=conversation_language)
                _logger.debug("STT completed in %.3fs; input %.2fs; endpoint %s",
                              time.perf_counter() - started, len(speech_buffer) / 32000,
                              mic_detector.endpoint_reason)
                if sys.stdout.isatty():
                    print("\r\033[2K", end="", flush=True)
                if mic_detector.endpoint_reason == "limit":
                    recovering = True
                    recovery_silence = 0
                    if res.text.strip():
                        print(f"\n[Incomplete transcription] {sanitize_terminal_text(res.text.strip())}", flush=True)
                    print("[Recording limit reached. Please repeat in shorter parts or type the full request.]", flush=True)
                elif res.error == "low_confidence" and res.text.strip():
                    _repeat = ("I'm not sure I heard that clearly — could you repeat it in English?"
                               if not is_multilingual_enabled() else
                               "I'm not sure I heard that clearly — could you repeat it in English or Hindi?")
                    print(f"\n[{_repeat}]", flush=True)
                    print(f"{CYAN}admin (speak or type):{RESET} ", end="", flush=True)
                elif not res.error and res.text.strip():
                    transcribed = res.text.strip()
                    if is_unsupported_transcription(transcribed, res.language):
                        _clarify = ("I didn't catch that clearly — could you say it again in English?"
                                    if not is_multilingual_enabled() else
                                    "I didn't catch that clearly — could you say it again in English or Hindi?")
                        print(f"\n[{_clarify}]", flush=True)
                        print(f"{CYAN}admin (speak or type):{RESET} ", end="", flush=True)
                        continue
                    if (res.language or "").casefold() in ("en", "hi") and is_multilingual_enabled():
                        conversation_language = res.language.casefold()
                    if wake_engine is not None:
                        wake_deadline = time.monotonic() + session_timeout
                    print(f"{CYAN}admin (voice):{RESET} {sanitize_terminal_text(transcribed)}", flush=True)
                    lifecycle.transition(AudioState.THINKING)
                    lifecycle.reset_recovery()
                    return transcribed
                else:
                    print("\n[I couldn't transcribe that clearly. Please repeat or type it.]", flush=True)
                print(f"{CYAN}admin (speak or type):{RESET} ", end="", flush=True)
        except (KeyboardInterrupt, EOFError):
            raise
        except Exception as exc:
            detail = describe_audio_error(exc)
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
                print(f"{CYAN}admin (speak or type):{RESET} ", end="", flush=True)
                return input("admin: ").strip()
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
            print("\n[Microphone temporarily unavailable; type for now. It will retry next turn.]", flush=True)
            return input("admin: ").strip()

    user_input = ""
    while True:
        try:
            user_input = get_input()
        except (EOFError, KeyboardInterrupt):
            display_response("Alright, see you later 👋")
            break

        if not user_input:
            continue

        # Multiline pasted command sanitization
        if "\n" in user_input or "\r" in user_input:
            user_input = " ".join(line.strip() for line in user_input.splitlines() if line.strip())

        exit_commands = ["bye", "goodbye", "exit", "quit"]
        if user_input.lower().strip() in exit_commands:
            display_response("Alright, see you later 👋")
            break

        # ── Deterministic Voice Mode Commands ──────────────────────────────
        lower_input = user_input.lower().strip()

        if lower_input in ("voice mode", "enable voice", "turn on voice", "voice on"):
            voice_active = True
            display_response("Voice mode activated. Responses will now be spoken.")
            continue

        if lower_input in ("disable voice", "disable voice mode", "voice off", "turn off voice", "turn off voice mode"):
            voice_active = False
            display_response("Voice mode deactivated.")
            continue

        if pending_action is None:
            feedback = record_feedback(user_input)
            if feedback is not None:
                display_response(feedback)
                continue

        if lower_input == "say hello":
            display_response("Hello! I am Friday.", speak=True)
            continue

        m_say = re.match(r"^(?:say|speak)\s+(?!in\s+(?:english|hindi|hinglish)\b)(.+)$", user_input, re.IGNORECASE)
        if m_say:
            phrase_to_say = m_say.group(1).strip()
            display_response(phrase_to_say, speak=True)
            continue

        if lower_input in ("start listening", "enable listening", "listen"):
            mic_active = initialize_microphone()
            display_response(
                "Listening active. You can speak now." if mic_active else
                "Microphone or local speech recognition unavailable. You can type here."
            )
            continue

        if lower_input in ("stop listening", "disable listening"):
            mic_active = False
            display_response("Listening paused.")
            continue

        if is_last_message_query(user_input):
            display_response(f"You said {last_input}" if last_input else "You haven't said anything yet.")
            continue
        if not is_sensitive(user_input):
            last_input = user_input

        if pending_action:
            action, pending_action = pending_action, None
            if action["type"] == "legacy_network":
                if confirm_action(user_input) and time.monotonic() <= action["expires"]:
                    response = execute_command(action["command"], deterministic_only=True, confirmed=True)
                    display_response(response or "I couldn't complete that request.")
                else:
                    display_response("Action cancelled or confirmation expired.")
                continue
            if action["type"] == "memory_clear":
                if confirm_action(user_input) and time.monotonic() <= action["expires"]:
                    _, message = forget_memory("forget_all", confirmed=True)
                    conversation_history.clear()
                    last_input = None
                    display_response(message)
                else:
                    display_response("Action cancelled or confirmation expired.")
                continue
            if action["type"] == "macos_action":
                if confirm_action(user_input) and time.monotonic() <= action["expires"]:
                    result = default_registry.execute(
                        name=action["name"], confirmed=True, **action["args"],
                    )
                    display_response(format_action_result(result))
                else:
                    display_response("Action cancelled or confirmation expired.")
                continue
            pending_action = action
            if confirm_action(user_input):
                if pending_action["type"] == "delete_file":
                    result = delete_file(pending_action["file"], confirm=True)
                elif pending_action["type"] == "delete_folder":
                    result = delete_folder(pending_action["file"], confirm=True)
                elif pending_action["type"] == "empty_trash":
                    result = empty_trash()
                else:
                    result = "Unknown pending action"
            else:
                result = "Action cancelled."

            pending_action = None
            display_response(result)
            continue

        private_mode_request = lower_input.rstrip(".?!") in {
            "go private", "start a private session", "enter private mode", "private mode", "incognito mode",
        }
        if is_sensitive(user_input) and not private_mode_request:
            display_response("I can’t process sensitive or private information.")
            continue

        # Farewell ends a voice session cleanly instead of looping back to the
        # microphone. In text mode the model handles it naturally (no canned text).
        if is_farewell(user_input) and mic_active:
            display_response("Goodbye — take care. I'll be right here whenever you need me.")
            break

        # "Do anything" -> a spontaneous, harmless conversational contribution.
        if is_do_anything(user_input):
            display_response(spontaneous_contribution())
            continue

        # Session summary is generated from the actual recorded conversation.
        if is_summary_request(user_input):
            display_response(summarize_conversation(conversation_history))
            continue

        # Compound "X and Y" requests: handle both authorized actions.
        compound = handle_compound(user_input)
        if compound:
            display_response(compound)
            continue

        # Conversational turns (greetings, identity, social pleasantries, Hindi/Hinglish)
        # are generated by the language model so replies stay natural and context-aware.
        # Only deterministic factual lookups are answered locally.
        calendar_answer = answer_calendar_question(user_input)
        if calendar_answer:
            display_response(calendar_answer)
            continue

        if is_memory_enabled() and parse_memory_command(user_input)[0] == "forget_all":
            pending_action = {"type": "memory_clear", "expires": time.monotonic() + 30}
            display_response("Confirm forgetting all memories and preferences by typing yes.")
            continue

        explicit_memory_response = handle_explicit_memory(user_input)
        if explicit_memory_response:
            display_response(explicit_memory_response)
            continue

        # ── Capability Router & macOS System Control ────────────────────────
        router = get_capability_router()
        decision = router.route(user_input)

        # 1. Deterministic Local Math Calculation
        if decision.intent == "calculate":
            expr = decision.plan[0].args.get("expression", "") if decision.plan else ""
            if expr:
                try:
                    ans = SafeCalculator.evaluate(expr)
                    if expr.startswith("isprime("):
                        calc_resp = f"{expr[8:-1]} is {'prime' if ans else 'not prime'}."
                    else:
                        rendered = format(ans, ".12g") if isinstance(ans, float) else str(ans)
                        calc_resp = f"{expr} = {rendered}"
                    display_response(calc_resp)
                    continue
                except Exception as e:
                    display_response(f"Calculation error: {e}")
                    continue

        # 2. Operating Mode Transitions
        if decision.intent == "set_mode":
            mode_arg = decision.plan[0].args.get("mode", "hybrid") if decision.plan else "hybrid"
            set_mode(mode_arg)
            conversation_history.clear()
            last_input = None
            mode_resp = f"Friday operating mode switched to {mode_arg.upper()}."
            display_response(mode_resp)
            continue

        # 3. macOS Native Action Execution
        matched_mac, mac_result = route_macos_intent(user_input)
        if matched_mac and mac_result is not None:
            if mac_result.requires_confirmation:
                pending_action = {
                    "type": "macos_action",
                    "name": mac_result.action_name,
                    "args": mac_result.confirmation_args,
                    "expires": time.monotonic() + 30,
                }
                display_response(format_action_result(mac_result))
                continue
            mac_formatted = format_action_result(mac_result)
            display_response(mac_formatted)
            continue

        # 4. Plugins Execution (First-Party & Dynamic)
        plugin_response = handle_plugin(user_input)
        if plugin_response:
            display_response(plugin_response)
            continue

        # 6. Legacy Commands (Files, Reminders, Apps)
        _lower_in = user_input.lower().strip()
        _sys_terms = ("battery", "cpu", "ram", "disk", "location", "weather", "time", "date", "day", "ip")
        if (
            any(_lower_in.startswith(p) for p in ("what is my ", "what's my ", "do you remember ", "what did i say about "))
            and not any(t in _lower_in for t in _sys_terms)
        ):
            from friday.brain import handle_input as _brain_handle
            _mem_ans = _brain_handle(user_input)
            display_response(_mem_ans)
            continue

        result = execute_command(user_input, deterministic_only=True)
        if result:
            if isinstance(result, dict) and result.get("status") == "confirmation_required":
                if result.get("action_type") == "legacy_network":
                    pending_action = {
                        "type": "legacy_network", "command": user_input, "expires": time.monotonic() + 30,
                    }
                elif "action_type" in result:
                    pending_action = {
                        "type": result["action_type"],
                        "file": result.get("target")
                    }
                else:
                    command_lower = user_input.lower()
                    if "empty trash" in command_lower:
                        pending_action = {"type": "empty_trash"}
                    elif "delete" in command_lower or "remove" in command_lower:
                        filename = extract_filename(user_input)
                        path = os.path.join(os.path.expanduser("~/Desktop/friday_workspace"), filename)
                        if os.path.isdir(path):
                            pending_action = {"type": "delete_folder", "file": filename}
                        else:
                            pending_action = {"type": "delete_file", "file": filename}
                    else:
                        pending_action = None

                display_response(result['message'])
                continue

            display_response(result)
            continue

        # 7. Grounded runtime self-knowledge (connectivity / mode / provider)
        runtime_answer = answer_runtime_state_question(user_input)
        if runtime_answer:
            display_response(runtime_answer)
            continue

        # 8. Conversational Streaming AI via Local Ollama / Brain
        context = _conversation_context(user_input, conversation_history)
        response_chunks = []
        try:
            speak_turn = voice_active and speech_available()
            prefix = f"{CYAN}friday:{RESET} " if use_color else "friday: "
            print(f"\n{prefix}", end="", flush=True)

            stream_gen = ask_friday_stream(user_input, local_context=context)
            if speak_turn:
                coordinator = StreamingTTSCoordinator(tts_engine=speech_engine())
                if getattr(coordinator.tts, "supports_stream_audio", lambda: False)():
                    lifecycle.transition(AudioState.SPEAKING)
                    chunks_iter = coordinator.stream_and_speak_synchronized(stream_gen)
                else:
                    chunks_iter = coordinator.stream_and_speak(stream_gen)
                for chunk in chunks_iter:
                    clean_chunk = sanitize_terminal_text(chunk)
                    print(clean_chunk, end="", flush=True)
                    response_chunks.append(clean_chunk)
                lifecycle.transition(AudioState.LISTENING)
                if coordinator.output_failed:
                    print("\n[Some audio could not be played. Check the output device. Local voice assets may be missing.]")
            else:
                for chunk in stream_gen:
                    clean_chunk = sanitize_terminal_text(chunk)
                    print(clean_chunk, end="", flush=True)
                    response_chunks.append(clean_chunk)
            print("\n")
            response = "".join(response_chunks).strip()
        except KeyboardInterrupt:
            print("\n[Response interrupted by user]")
            response = "".join(response_chunks).strip()
        except Exception:
            response = PROVIDER_UNAVAILABLE
            display_response(response)

        if response and PROVIDER_UNAVAILABLE not in response and "[Response interrupted" not in response:
            record_turn(response)

if __name__ == "__main__":
    run_friday()
