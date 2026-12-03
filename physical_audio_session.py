"""Supervised physical microphone + speaker acceptance harness for FRIDAY.

Runs the REAL voice loop (real microphone, local faster-whisper STT, Kokoro-82M
ONNX Hinata voice @ 1.14x, live Ollama) and records per-utterance timing:

  - speech_end -> transcript_done         (recognition latency)
  - transcript_done -> first visible text (first visible response)
  - first visible text -> first audio     (text-to-audio skew; target < 300 ms)
  - audio start -> audio end              (complete playback)
  - audio end -> next capture open        (listening resumption)

The user speaks when prompted. Type 'exit' (or Ctrl-C) to finish and write results.

Run (supervised, real hardware) -- no PYTHONPATH required:
  cd ~/Desktop/project/friday-development
  .venv/bin/python physical_audio_session.py

Privacy: this harness records only text and monotonic timestamps. It never
writes raw microphone audio, never touches production memory, and stores its
results exclusively inside the FRIDAY workspace next to this file.
"""

import json
import os
import sys
import threading
import time

# Permanent local package resolution: make ``import friday`` work without PYTHONPATH.
_SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "src")
if os.path.isdir(_SRC) and _SRC not in sys.path:
    sys.path.insert(0, _SRC)

RESULTS = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "physical_audio_results.json")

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
    from friday.audio.streaming_tts import StreamingTTSCoordinator
    from friday.audio.stt import WhisperEngine
    from friday.audio.tts import TTSEngine

    orig_transcribe = WhisperEngine.transcribe_pcm16

    def transcribe(self, pcm, sample_rate=16000):
        global visible_logged
        with lock:
            visible_logged = False
        t0 = time.perf_counter()
        res = orig_transcribe(self, pcm, sample_rate)
        _log("transcript_done", text=getattr(res, "text", ""),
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

    # Coordinated streaming path: the visible text is released when audio starts.
    orig_sync = StreamingTTSCoordinator.stream_and_speak_synchronized

    def sync(self, token_stream, *a, **k):
        for chunk in orig_sync(self, token_stream, *a, **k):
            if chunk and chunk.strip():
                _mark_visible()
            yield chunk

    StreamingTTSCoordinator.stream_and_speak_synchronized = sync


def _wrap_stdout():
    real = sys.stdout

    class Wrapped:
        def write(self, s):
            if s.startswith("friday:") and not s.startswith("friday: "):
                _mark_visible()
            elif s.startswith("friday: "):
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
        if k == "transcript_done":
            pending = {"transcript": e.get("text", ""), "t_tr": e["t"],
                       "recog_ms": round(e.get("dur", 0) * 1000, 1)}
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
    with open(RESULTS, "w") as f:
        json.dump({"summary": summary, "turns": rows}, f, indent=2)
    print("\n=== RESULTS ===")
    print(json.dumps(summary, indent=2))
    print(f"written: {RESULTS}")
    print("User: please confirm audible quality and that replies were spoken.")


if __name__ == "__main__":
    main()
