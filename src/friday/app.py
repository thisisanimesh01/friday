import os
import queue
import re
import sys
import threading
import time
import warnings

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
from friday.audio.streaming_tts import StreamingTTSCoordinator
from friday.brain import PROVIDER_UNAVAILABLE, ask_friday_stream
from friday.commands import execute_command, extract_filename
from friday.core.router import CapabilityType, get_capability_router
from friday.macos.registry import default_registry
from friday.macos.router import format_action_result, route_macos_intent
from friday.memory.intelligence import parse_memory_command
from friday.memory.memory_manager import (
    forget_memory,
    is_memory_enabled,
    handle_explicit_memory,
    store_memory,
)
from friday.personality import get_personality_config, sanitize_terminal_text
from friday.plugin_loader import handle_plugin, load_plugins
from friday.plugins.builtin import default_plugin_manager
from friday.plugins.framework import SafeCalculator
from friday.runtime_mode import is_offline_mode, set_mode
from friday.sandbox.file_manager import delete_file, delete_folder, empty_trash
from friday.security.permission_manager import confirm_action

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

def _conversation_context(user_input: str, history: list[tuple[str, str]]) -> str:
    """Send only relevant successful dialogue from the current session."""
    query = user_input.casefold().strip().rstrip("?.!")
    if not history:
        return ""
    if re.match(r"^(?:why$|continue$|tell me more\b|give (?:me )?another example\b|"
                r"(?:how|why|what) (?:does|is|did) (?:that|it)\b|(?:make|explain) (?:that|it)\b)", query):
        selected = history[-2:]
    else:
        stop = {"about", "could", "explain", "please", "should", "their", "there", "these",
                "thing", "those", "using", "would", "which"}
        tokens = set(re.findall(r"[^\W\d_]{4,}", query)) - stop
        selected = [
            (question, answer) for question, answer in history
            if len(tokens & set(re.findall(r"[^\W\d_]{4,}", question.casefold()))) >= 2
        ][-2:]
    return "\n".join(f"Earlier question: {question[:500]}\nEarlier reply: {answer[:1000]}"
                     for question, answer in selected)


def run_friday(voice_mode: bool = False):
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
        _run_session(voice_mode, persist_turn)
    finally:
        stop_connectivity_monitor()
        if memory_worker is not None:
            memory_queue.put(None)
            memory_worker.join()


def _run_session(voice_mode: bool, persist_turn):
    pending_action = None
    conversation_history: list[tuple[str, str]] = []
    last_input = None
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

    voice_active = voice_mode
    mic_active = voice_mode

    # Hardware microphone & STT initialization if voice mode requested
    mic = None
    mic_detector = None
    stt_engine = None
    tts_engine = None

    if voice_mode:
        try:
            from friday.audio.tts import TTSEngine
            tts_engine = TTSEngine()
        except Exception:
            tts_engine = None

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
                stt = WhisperEngine()
                if not stt.is_available():
                    return False
                stt_engine = stt
                threading.Thread(target=stt_engine._get_faster_whisper_model, daemon=True).start()
            mic_detector = SpeechEndpointDetector(
                speech_end_silence_ms=1200, min_speech_duration_ms=250,
            )
            return True
        except Exception:
            return False

    if voice_mode:
        mic_active = initialize_microphone()

    def display_response(text: str, speak: bool = False):
        clean_text = sanitize_terminal_text(str(text))
        prefix = f"{CYAN}friday:{RESET}" if use_color else "friday:"
        print(f"\n{prefix} {clean_text}\n", flush=True)
        if (voice_active or speak) and clean_text:
            try:
                engine = tts_engine
                if engine is None:
                    from friday.audio.tts import TTSEngine
                    engine = TTSEngine()
                try:
                    engine.speak(clean_text)
                except KeyboardInterrupt:
                    engine.stop()
            except Exception:
                pass

    def get_input() -> str:
        """Capture input from microphone if active, with seamless keyboard fallback."""
        nonlocal mic_active
        if not mic_active or mic_detector is None or stt_engine is None:
            sys.stdout.flush()
            return input("admin: ").strip()

        import select

        import sounddevice as sd

        print(f"{CYAN}admin (speak or type):{RESET} ", end="", flush=True)
        audio_frames: queue.Queue[bytes] = queue.Queue(maxsize=50)
        overflowed = threading.Event()
        speech_buffer = bytearray()

        def audio_callback(indata, frames, time_info, status):
            try:
                audio_frames.put_nowait(indata.tobytes())
            except queue.Full:
                overflowed.set()

        try:
            while True:
                mic_detector.reset()
                speech_buffer.clear()
                while not audio_frames.empty():
                    audio_frames.get_nowait()
                overflowed.clear()
                with sd.InputStream(
                    samplerate=16000, blocksize=320, channels=1, dtype="int16",
                    device=mic.index, callback=audio_callback,
                ):
                    while True:
                        if select.select([sys.stdin], [], [], 0)[0]:
                            line = sys.stdin.readline()
                            if line:
                                return line.strip()
                            raise EOFError
                        if overflowed.is_set():
                            while not audio_frames.empty():
                                audio_frames.get_nowait()
                            speech_buffer.clear()
                            mic_detector.reset()
                            overflowed.clear()
                        try:
                            chunk = audio_frames.get(timeout=0.02)
                        except queue.Empty:
                            continue
                        in_progress, completed = mic_detector.process_chunk(chunk)
                        if in_progress or completed:
                            speech_buffer.extend(chunk)
                        else:
                            speech_buffer.clear()
                        if completed:
                            break
                # Close the device during transcription and while speaking.
                res = stt_engine.transcribe_pcm16(bytes(speech_buffer))
                if sys.stdout.isatty():
                    print("\r\033[2K", end="", flush=True)
                if not res.error and res.text.strip():
                    transcribed = res.text.strip()
                    print(f"{CYAN}admin (voice):{RESET} {sanitize_terminal_text(transcribed)}", flush=True)
                    return transcribed
                print(f"{CYAN}admin (speak or type):{RESET} ", end="", flush=True)
        except (KeyboardInterrupt, EOFError):
            raise
        except Exception:
            mic_active = False
            return input("admin: ").strip()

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

        if lower_input in ("disable voice", "voice off", "turn off voice"):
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

        # Media play explicit intents
        m_youtube = re.match(r"(?is)^play\s+(.+?)\s+on\s+youtube\s*$", user_input)
        m_spotify = re.match(r"(?is)^play\s+(.+?)\s+on\s+spotify\s*$", user_input)

        is_explicit_url = (
            user_input.strip().startswith("http://") or
            user_input.strip().startswith("https://") or
            user_input.strip().startswith("www.")
        )

        m_open_site = None
        if not is_explicit_url:
            m_open_site = re.match(
                r"(?is)^(open|go to|visit)\s+"
                r"(youtube|spotify|github|coursera|wikipedia|google|leetcode|linkedin"
                r"|instagram|gmail|mail|outlook|whatsapp|chess|portfolio)\b",
                user_input
            )

        if m_youtube or m_spotify or m_open_site or is_explicit_url:
            result = execute_command(user_input, deterministic_only=True)
            if result:
                display_response(result)
            else:
                display_response("I couldn't complete that command.")
            continue

        if is_sensitive(user_input):
            display_response("Sorry Sir, I won’t process sensitive or private information.")
            continue

        conversational_turn = lower_input.rstrip(".?!")
        if conversational_turn in {"hey", "hi", "hello", "good morning", "good afternoon", "good evening"}:
            greeting = conversational_turn.capitalize() if conversational_turn.startswith("good ") else "Hey"
            display_response(f"{greeting}! How can I help?")
            continue
        if conversational_turn in {"who are you", "are you my personal assistant"}:
            display_response("I'm Friday, your personal AI assistant.")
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

        # 5. External Capabilities via Capability Router
        if decision.primary_capability == CapabilityType.EXTERNAL_API and decision.intent == "get_weather":
            city = decision.plan[0].args.get("city", "London") if decision.plan else "London"
            if is_offline_mode():
                display_response(f"Weather lookup is blocked in {decision.mode} mode.")
                continue
            else:
                res = default_plugin_manager.execute_action("weather", "current_weather", city=city)
                if res.success and res.data:
                    weather_summary = res.data.get("summary", f"{city}: Weather data retrieved.")
                    display_response(weather_summary)
                    continue
                else:
                    display_response(f"Weather lookup failed: {res.error or 'Service unavailable'}")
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
                if "action_type" in result:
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

        # 7. Conversational Streaming AI via Local Ollama / Brain
        context = _conversation_context(user_input, conversation_history)
        response_chunks = []
        try:
            prefix = f"{CYAN}friday:{RESET} " if use_color else "friday: "
            print(f"\n{prefix}", end="", flush=True)

            stream_gen = ask_friday_stream(user_input, local_context=context)
            if voice_active:
                coordinator = StreamingTTSCoordinator(tts_engine=tts_engine)
                for chunk in coordinator.stream_and_speak(stream_gen):
                    clean_chunk = sanitize_terminal_text(chunk)
                    print(clean_chunk, end="", flush=True)
                    response_chunks.append(clean_chunk)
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
            conversation_history.append((user_input, response))
            del conversation_history[:-6]
            persist_turn(user_input, response)

if __name__ == "__main__":
    run_friday()
