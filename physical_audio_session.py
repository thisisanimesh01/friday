"""Supervised physical microphone + speaker acceptance harness for FRIDAY.

Runs the REAL voice loop (real microphone, local faster-whisper STT, Kokoro-82M
ONNX Hinata voice @ 1.14x, live Ollama) in automatic HYBRID mode and records
per-turn timing:

  - speech_end -> transcript_done         (recognition latency)
  - transcript_done -> first visible text (first visible response)
  - first visible text -> first audio     (text-to-audio skew; target < 300 ms)
  - audio start -> audio end              (complete playback)
  - audio end -> next capture open        (listening resumption)

Every turn is recorded (voice OR keyboard fallback) with its source, plus
microphone-open diagnostics so a CoreAudio failure is visible in the results.

Run (supervised, real hardware) -- no PYTHONPATH required:
  cd ~/Desktop/project/friday-development
  .venv/bin/python physical_audio_session.py

Privacy: records only text and monotonic timestamps (never raw audio), never
touches production memory, and writes results exclusively inside
``~/Desktop/friday workspace/``.
"""

import builtins
import json
import os
import re
import sys
import threading
import time

# Permanent local package resolution: make ``import friday`` work without PYTHONPATH.
_SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "src")
if os.path.isdir(_SRC) and _SRC not in sys.path:
    sys.path.insert(0, _SRC)

# Normal entry points default to automatic hybrid operation.
os.environ.setdefault("FRIDAY_MODE", "hybrid")

RESULTS_DIR = os.path.expanduser("~/Desktop/friday workspace")
RESULTS = os.path.join(RESULTS_DIR, "physical_audio_results.json")

events = []          # list of dicts with monotonic timestamps
lock = threading.Lock()
visible_logged = False


def _log(kind, **extra):
    with lock:
        events.append({"kind": kind, "t": time.perf_counter(), **extra})


def _mark_visible():
    global visible_logged
    with lock:
        if not visible_logged:
            visible_logged = True
            events.append({"kind": "visible_response", "t": time.perf_counter()})


def _install_hooks():
    from friday.audio.engines import neural
    from friday.audio.lifecycle import AudioLifecycle
    from friday.audio.streaming_tts import StreamingTTSCoordinator
    from friday.audio.stt import WhisperEngine
    from friday.audio.tts import TTSEngine

    orig_transcribe = WhisperEngine.transcribe_pcm16

    def transcribe(self, pcm, sample_rate=16000, **kwargs):
        global visible_logged
        with lock:
            visible_logged = False
        t0 = time.perf_counter()
        res = orig_transcribe(self, pcm, sample_rate, **kwargs)
        _log("transcript_done", text=getattr(res, "text", ""), source="voice",
             dur=round(time.perf_counter() - t0, 3))
        return res

    WhisperEngine.transcribe_pcm16 = transcribe

    orig_speak = TTSEngine.speak

    def speak(self, text, *a, **k):
        _log("audio_start", text=str(text)[:60])
        try:
            return orig_speak(self, text, *a, **k)
        finally:
            _log("audio_end", text=str(text)[:60])

    TTSEngine.speak = speak

    if hasattr(neural.NeuralTTSEngine, "play_segment"):
        orig_play = neural.NeuralTTSEngine.play_segment

        def play(self, samples, cancelled):
            _log("audio_start", via="stream")
            try:
                return orig_play(self, samples, cancelled)
            finally:
                _log("audio_end", via="stream")

        neural.NeuralTTSEngine.play_segment = play

    # Coordinated streaming path: visible text is released when audio starts.
    orig_sync = StreamingTTSCoordinator.stream_and_speak_synchronized

    def sync(self, token_stream, *a, **k):
        for chunk in orig_sync(self, token_stream, *a, **k):
            if chunk and chunk.strip():
                _mark_visible()
            yield chunk

    StreamingTTSCoordinator.stream_and_speak_synchronized = sync

    # Microphone-open diagnostics: reveal CoreAudio/PortAudio failures.
    orig_open = AudioLifecycle._open_stream

    def open_stream(self, mic, callback):
        try:
            stream = orig_open(self, mic, callback)
            _log("mic_open_ok")
            return stream
        except Exception as exc:  # noqa: BLE001
            code = None
            if getattr(exc, "args", None) and isinstance(exc.args[0], int):
                code = exc.args[0]
            elif isinstance(getattr(exc, "errno", None), int):
                code = exc.errno
            _log("mic_open_fail",
                 error=f"{type(exc).__name__}: {exc}",
                 code=code)
            raise

    AudioLifecycle._open_stream = open_stream

    # Record keyboard-fallback turns so no turn is lost.
    orig_input = builtins.input

    def recording_input(prompt=""):
        line = orig_input(prompt)
        _log("keyboard_turn", text=line, source="keyboard")
        return line

    builtins.input = recording_input

    # Mic-mode typed input is read via sys.stdin.readline (not input()), so wrap
    # sys.stdin to record those turns too. Delegates fileno/select/isatty.
    real_stdin = sys.stdin

    class StdinProxy:
        def readline(self, *a):
            line = real_stdin.readline(*a)
            if line:
                _log("keyboard_turn", text=line.rstrip("\n"), source="keyboard")
            return line

        def __getattr__(self, name):
            return getattr(real_stdin, name)

    sys.stdin = StdinProxy()


def _wrap_stdout():
    real = sys.stdout
    ansi = re.compile(r"\x1b\[[0-9;]*m")

    class Wrapped:
        def write(self, s):
            if ansi.sub("", s).lstrip().startswith("friday:"):
                _mark_visible()
            return real.write(s)

        def flush(self):
            return real.flush()

        def __getattr__(self, name):
            return getattr(real, name)

    sys.stdout = Wrapped()


def _summarize():
    rows = []
    pending = None
    for e in events:
        k = e["kind"]
        if k in ("transcript_done", "keyboard_turn"):
            pending = {"transcript": e.get("text", ""), "source": e.get("source", "voice"),
                       "t_tr": e["t"]}
            if k == "transcript_done":
                pending["recog_ms"] = round(e.get("dur", 0) * 1000, 1)
        elif k == "visible_response" and pending is not None and "t_vis" not in pending:
            pending["t_vis"] = e["t"]
            pending["first_visible_ms"] = round((e["t"] - pending["t_tr"]) * 1000, 1)
        elif k == "audio_start" and pending is not None:
            pending.setdefault("t_aud", e["t"])
            pending["first_audible_ms"] = round((e["t"] - pending["t_tr"]) * 1000, 1)
            if "t_vis" in pending:
                pending["visible_to_audible_ms"] = round((e["t"] - pending["t_vis"]) * 1000, 1)
        elif k == "audio_end" and pending is not None:
            pending["t_end"] = e["t"]
            if "t_aud" in pending:
                pending["playback_ms"] = round((e["t"] - pending["t_aud"]) * 1000, 1)
            rows.append(pending)
            pending = None
    if pending is not None:
        rows.append(pending)

    mic = {
        "open_ok": sum(1 for e in events if e["kind"] == "mic_open_ok"),
        "open_fail": sum(1 for e in events if e["kind"] == "mic_open_fail"),
        "errors": [e["error"] for e in events if e["kind"] == "mic_open_fail"],
    }

    def stats(key):
        vals = [r[key] for r in rows if key in r]
        if not vals:
            return None
        vals = sorted(vals)
        n = len(vals)
        return {"n": n, "median": round(vals[n // 2], 1),
                "p95": round(vals[min(n - 1, int(n * 0.95))], 1),
                "max": round(max(vals), 1)}

    summary = {k: stats(k) for k in
               ("recog_ms", "first_visible_ms", "first_audible_ms",
                "visible_to_audible_ms", "playback_ms")}
    summary["mic"] = mic
    summary["turns_recorded"] = len(rows)
    return rows, summary


def main():
    _install_hooks()
    _wrap_stdout()
    from friday.app import run_friday

    print("=== FRIDAY physical audio acceptance ===", flush=True)
    print("Speak each scripted turn when prompted. Type 'exit' to finish.", flush=True)
    try:
        run_friday(voice_mode=True, language="auto")
    except KeyboardInterrupt:
        pass

    rows, summary = _summarize()
    os.makedirs(RESULTS_DIR, exist_ok=True)
    with open(RESULTS, "w") as f:
        json.dump({"summary": summary, "turns": rows}, f, indent=2)
    print("\n=== RESULTS ===")
    print(json.dumps(summary, indent=2))
    print(f"written: {RESULTS}")
    print("User: please confirm audible quality and that replies were spoken.")


if __name__ == "__main__":
    main()
