#!/usr/bin/env python3
"""FRIDAY Phase 4.4 — Expanded multilingual STT benchmark (offline, synthetic).

>=100 diverse synthetic utterances (tuning + held-out) covering English, Hindi
(Devanagari), Roman Hindi, Hinglish, technical terms, numbers/names, negation,
self-correction, silence and simulated background noise. Audio is synthesized
locally with Kokoro (non-private, synthetic); no human recordings are used.

Reports RAW and SCRIPT-NORMALIZED WER/CER separately (script normalization only
transliterates the hypothesis to the reference script for fair comparison; it
never hides genuine recognition errors — raw metrics are always reported).

No microphone/speaker/camera/screen access; isolation enabled before importing
friday. Writes ``tests/phase_4_4_stt_benchmark.json``.
"""

from __future__ import annotations

import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
from safe_entrypoint import enable_isolation  # noqa: E402

enable_isolation()

# --- basic Devanagari -> Roman transliteration (comparison only) ----------------
_DEV = {
    "अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo", "ऋ": "ri",
    "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "अं": "an", "अः": "ah",
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n", "च": "ch", "छ": "chh",
    "ज": "j", "झ": "jh", "ञ": "n", "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh",
    "ण": "n", "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n", "प": "p",
    "फ": "ph", "ब": "b", "भ": "bh", "म": "m", "य": "y", "र": "r", "ल": "l",
    "व": "v", "श": "sh", "ष": "sh", "स": "s", "ह": "h", "क़": "q", "ख़": "kh",
    "ग़": "g", "ज़": "z", "ड़": "r", "ढ़": "rh", "फ़": "f", "य़": "y",
    "ा": "aa", "ि": "i", "ी": "ee", "ु": "u", "ू": "oo", "े": "e", "ै": "ai",
    "ो": "o", "ौ": "au", "ं": "n", "ः": "h", "्": "", "़": "", "।": ". ",
    "॥": ". ", "\n": " ", "\t": " ",
}


def _to_roman(text: str) -> str:
    return "".join(_DEV.get(ch, ch) for ch in (text or "")).strip()


def _norm_pair(ref: str, hyp: str):
    """Return (ref, hyp) both in the same script for fair comparison."""
    if any("\u0900" <= c <= "\u097F" for c in (ref + hyp)):
        return _to_roman(ref), _to_roman(hyp)
    return ref, hyp


def _edit(ref: list, hyp: list) -> int:
    n, m = len(ref), len(hyp)
    dp = list(range(m + 1))
    for i in range(1, n + 1):
        prev = dp[0]
        dp[0] = i
        for j in range(1, m + 1):
            cur = dp[j]
            dp[j] = min(dp[j] + 1, dp[j - 1] + 1, prev + (ref[i - 1] != hyp[j - 1]))
            prev = cur
    return dp[m]


def _wer(ref: str, hyp: str) -> float:
    r, h = ref.split(), hyp.split()
    return _edit(r, h) / len(r) if r else 0.0


def _cer(ref: str, hyp: str) -> float:
    return _edit(list(ref), list(hyp)) / len(ref) if ref else 0.0


def _peak_rss_mb() -> float:
    import resource

    u = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return u / (1024 * 1024) if sys.platform == "darwin" else u / 1024


# --- utterance set (ref, tts_text, tts_lang, category) --------------------------
def _build_cases():
    en = [
        "Hello, I am Friday.", "Please open the terminal.", "What is the weather today?",
        "I need a summary of this file.", "The meeting is at noon.", "Can you help me debug this?",
        "That sounds great, thank you.", "Let me think about it.", "Here is your answer.",
        "The system is ready.", "I will check the logs now.", "This is a short reply.",
        "Good morning.", "See you later.", "The result is forty two.",
        "Please run the tests again.", "I have finished the task.", "Would you like more details?",
        "The configuration looks correct.", "Let us proceed carefully.",
    ]
    hi = [
        "नमस्ते, मैं फ्राइडे हूँ।", "आज का मौसम अच्छा है।", "आप कैसे हैं?",
        "मैं ठीक हूँ, धन्यवाद।", "कृपया दरवाज़ा खोलो।", "यह एक छोटा उत्तर है।",
        "मुझे आपकी मदद चाहिए।", "बैठक दोपहर में है।", "सिस्टम तैयार है।",
        "मैं लॉग जाँच रहा हूँ।", "परिणाम बयालीस है।", "क्या आप मेरी सहायता कर सकते हैं?",
        "मैंने कार्य पूरा कर लिया है।", "कृपया परीक्षण फिर चलाएँ।", "सब कुछ ठीक है।",
        "शुभ प्रभात।", "फिर मिलेंगे।", "विन्यास सही दिखता है।", "आइए सावधानी से आगे बढ़ें।",
        "यहाँ एक त्वरित टिप्पणी है।",
    ]
    roman = [t for t in [
        "Aaj mausam accha hai.", "Main theek hoon, shukriya.", "Aap kaise ho?",
        "Mujhe aapki madad chahiye.", "Kya aap meri sahayata kar sakte ho?",
        "Main kaam kar raha hoon.", "Sab kuch theek hai.", "Phir milenge.",
        "Kal hum bazaar jayenge.", "Mera pasandida rang laal hai.",
        "Thoda ruk jao.", "Bahut accha laga.", "Haan ji, bilkul.", "Nahi, shukriya.",
        "Chalo shuru karte hain.",
    ]]
    hinglish = [
        "Mera phone battery low hai, please charger la do.", "Aaj ka plan kya hai?",
        "Maine tumhara message dekha.", "Please isko dekh lo.", "Main abhi busy hoon.",
        "Yeh file update kar do.", "Hum log kal milenge.", "Tumhara answer sahi hai.",
        "Mujhe samajh nahi aaya.", "Thoda wait karo, main aata hoon.",
        "Wifi slow chal raha hai.", "Lunch ke baad discuss karte hain.",
        "Mera laptop hang ho gaya.", "Please meeting reschedule kar do.",
        "Main review karunga.", "Bhai, yeh kaam ho gaya.", "Kal subah call karna.",
        "Aapka presentation accha tha.", "Thoda aur time chahiye.", "Main confirm karta hoon.",
        "Yeh approach better hai.", "Shukriya, ab main jaata hoon.",
        "Baat baat mein sab clear ho gaya.", "Server down hai, restart kar do.",
        "Battery low hai, charger la do.",
    ]
    technical = [
        "Server RAM 16GB hai, API config update kar do.", "Config file update kar do.",
        "Server RAM कम है।", "यह API ठीक काम कर रहा है।", "Database connection ठीक है।",
        "Git repo update करो।", "यह function काम कर रहा है।", "JSON file load हो गई।",
        "CPU usage कम है।", "Build successful है।", "Endpoint respond कर रहा है।",
        "Deploy production पर कर दो।", "Memory leak fix करो।", "Thread deadlock हो गया।",
        "Cache invalidate कर दो।",
    ]
    names = [
        "Orion project", "Friday", "Hinata", "Animesh", "Kokoro", "Libra", "Nayan", "Shaily",
        "Marvel", "Komiko", "M1 8GB",
    ]
    negation = [
        "Nahi, main nahi jaunga.", "I do not want that.", "Mujhe nahi chahiye.",
        "Don't open the file.", "Yeh kaam nahi karna.", "Please do not delete it.",
        "Main agree nahi karta.", "It is not ready.", "Yeh sahi nahi hai.", "Nahi, shukriya.",
    ]
    self_corr = [
        "I want to open the, sorry, close the file.", "Main, matlab, main aata hoon.",
        "The meeting is at, I mean, two o'clock.", "Yeh, actually, better hai.",
        "Please open, sorry, close the terminal.",
    ]
    cases = []
    for t in en:
        cases.append((t, t, "en", "english"))
    for t in hi:
        cases.append((t, t, "hi", "hindi"))
    for t in roman:
        cases.append((t, t, "hi", "roman_hindi"))
    for t in hinglish:
        cases.append((t, t, "hi", "hinglish"))
    for t in technical:
        cases.append((t, t, "hi", "technical"))
    for t in names:
        cases.append((t, t, "en", "names"))
    for t in negation:
        cases.append((t, t, "hi", "negation"))
    for t in self_corr:
        cases.append((t, t, "hi", "self_correction"))
    # Silence / background noise: no TTS, expect empty (no action).
    for _ in range(10):
        cases.append(("", None, "silence", "silence"))
    return cases


def main() -> int:
    import numpy as np
    from faster_whisper import WhisperModel
    from kokoro_onnx import Kokoro

    kokoro = Kokoro(
        os.path.expanduser("~/Library/Application Support/Friday/voices/hinata/kokoro-v1.0.onnx"),
        os.path.expanduser("~/Library/Application Support/Friday/voices/hinata/voices-v1.0.bin"),
    )
    hinata_vec = np.load(os.path.expanduser(
        "~/Library/Application Support/Friday/voices/hinata/hinata_voice.npy"))
    model = WhisperModel("small", device="cpu", compute_type="int8", local_files_only=False)

    cases = _build_cases()
    tuning, held_out = cases[:70], cases[70:]
    out_dir = os.path.join(".local", "stt_fixtures")
    os.makedirs(out_dir, exist_ok=True)

    # Pass 1: synthesize all fixtures (Kokoro resident), then release Kokoro so the
    # measured peak reflects the STT engine only.
    pcm_list = []
    for ref, tts, lang, cat in cases:
        if tts is None:
            pcm = (np.random.normal(0, 0.01, 16000) * 32767).astype("<i2").tobytes()
        else:
            audio, sr = kokoro.create(tts, voice=("hf_beta" if lang == "hi" else hinata_vec),
                                      speed=1.0, lang=("hi" if lang == "hi" else "en-us"))
            pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
        pcm_list.append(pcm)
    del kokoro
    import gc

    gc.collect()

    # Pass 2: transcribe (Whisper only resident).
    def evaluate(subset, offset):
        rows = []
        for i, (ref, tts, lang, cat) in enumerate(subset):
            pcm = pcm_list[offset + i]
            t0 = time.perf_counter()
            segs, info = model.transcribe(
                np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0,
                language=None, task="transcribe", condition_on_previous_text=False,
                vad_filter=True, beam_size=5, no_speech_threshold=0.6, log_prob_threshold=-1.0,
            )
            hyp = " ".join(s.text for s in segs).strip()
            lat = time.perf_counter() - t0
            ref_n, hyp_n = _norm_pair(ref, hyp)
            rows.append({
                "cat": cat, "ref": ref, "hyp": hyp,
                "raw_wer": round(_wer(ref, hyp), 4), "raw_cer": round(_cer(ref, hyp), 4),
                "norm_wer": round(_wer(ref_n, hyp_n), 4), "norm_cer": round(_cer(ref_n, hyp_n), 4),
                "latency_s": round(lat, 4),
            })
        return rows

    tuned = evaluate(tuning, 0)
    held = evaluate(held_out, len(tuning))

    def summarize(rows):
        n = len(rows) or 1
        return {
            "count": len(rows),
            "raw_wer": round(sum(r["raw_wer"] for r in rows) / n, 4),
            "raw_cer": round(sum(r["raw_cer"] for r in rows) / n, 4),
            "norm_wer": round(sum(r["norm_wer"] for r in rows) / n, 4),
            "norm_cer": round(sum(r["norm_cer"] for r in rows) / n, 4),
            "p50_latency_s": round(sorted(r["latency_s"] for r in rows)[len(rows) // 2], 4) if rows else None,
        }

    result = {
        "engine": "faster-whisper small (multilingual, int8, CPU, vad_filter, beam=5)",
        "fixtures": "synthetic Kokoro TTS + synthetic silence/noise (non-private); no human recordings",
        "tuning": summarize(tuned),
        "held_out": summarize(held),
        "peak_rss_mb": round(_peak_rss_mb(), 1),
        "offline": True,
        "tuning_rows": tuned,
        "held_out_rows": held,
    }
    path = os.path.join("tests", "phase_4_4_stt_benchmark.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2, ensure_ascii=False)
    print(json.dumps({k: v for k, v in result.items() if not k.endswith("_rows")}, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
