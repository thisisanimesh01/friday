"""FRIDAY H.4 repair — focused STT benchmark (base vs small) on independent fixtures.

90 matched fixtures (30 EN / 30 HI / 30 Hinglish; 10 held-out each) generated with
the **independent Apple `say` engine** (not Kokoro), transcribed with faster-whisper
base and small (INT8). **One model is loaded per process** (``--model``) so only one
STT model is ever resident; the caller runs base and small in separate processes and
combines the two JSON files with ``--combine``.

Reported per language (EN / HI / Hinglish):
  * raw WER / raw CER          — punctuation/case folded only (true recognition error)
  * script WER / script CER    — after bounded script + number normalization on BOTH
                                 the reference and the hypothesis (separates genuine
                                 recognition errors from Devanagari/romanized script
                                 differences; the transform is applied identically to
                                 both sides, it never hides a wrong word)
  * semantic accuracy          — content-token recall after the same normalization
                                 (meaning conveyed, function words ignored)
  * language-detection accuracy, proper-name accuracy, numeric accuracy
  * rejected / failed utterances (counted, not dropped)
  * STT latency and process RSS

No physical microphone/speakers. No hosted/paid API. No large model download.

Usage:
  PYTHONPATH=src .venv/bin/python tests/h4_stt_benchmark.py --model base \
      --out tests/h4_stt_base.json
  PYTHONPATH=src .venv/bin/python tests/h4_stt_benchmark.py --model small \
      --out tests/h4_stt_small.json
  PYTHONPATH=src .venv/bin/python tests/h4_stt_benchmark.py \
      --combine tests/h4_stt_base.json tests/h4_stt_small.json \
      --out tests/h4_stt_bench.json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import resource
import subprocess
import sys
import tempfile
import time
import wave

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.dirname(__file__))

from friday.audio.multilingual import romanized_to_devanagari  # noqa: E402

_FIX = os.path.join(tempfile.mkdtemp(prefix="h4-stt-fix-"))

# (id, text, held_out)
EN = [
    ("e01", "Hello, I am Friday.", 0), ("e02", "What is two plus two?", 0),
    ("e03", "Please open the calculator.", 0), ("e04", "What is the weather today?", 0),
    ("e05", "Set a timer for five minutes.", 0), ("e06", "Play some music.", 0),
    ("e07", "What time is it now?", 0), ("e08", "Turn on dark mode.", 0),
    ("e09", "Search the web for python tutorials.", 0), ("e10", "Remember my favourite colour is blue.", 0),
    ("e11", "What is my favourite colour?", 0), ("e12", "Reduce the brightness to fifty percent.", 0),
    ("e13", "Mute the volume.", 0), ("e14", "Create a new note about groceries.", 0),
    ("e15", "Launch the terminal application.", 0), ("e16", "How many days are in a week?", 0),
    ("e17", "Tell me a fun fact about space.", 0), ("e18", "Switch to the browser window.", 0),
    ("e19", "Minimize the current window.", 0), ("e20", "Enable the weather plugin.", 0),
    ("e21", "What is fifteen percent of two hundred?", 1), ("e22", "Good morning Friday, how are you?", 1),
    ("e23", "Please reduce the screen brightness.", 1), ("e24", "Find out the current temperature outside.", 1),
    ("e25", "Remind me to call the office at six.", 1), ("e26", "What is 5 kilometers in meters?", 1),
    ("e27", "Open the settings app.", 1), ("e28", "What is 3 hours in minutes?", 1),
    ("e29", "Play the song Tujhe Bhula Diya.", 1), ("e30", "What is 12 into 12?", 1),
]
HI = [
    ("h01", "नमस्ते, मैं फ्राइडे हूँ।", 0), ("h02", "आप कैसे हैं?", 0),
    ("h03", "कृपया कैलकुलेटर खोलो।", 0), ("h04", "आज मौसम कैसा है?", 0),
    ("h05", "मेरा पसंदीदा रंग काला है।", 0), ("h06", "मेरा पसंदीदा रंग क्या है?", 0),
    ("h07", "पाँच मिनट का टाइमर लगाओ।", 0), ("h08", "थोड़ा संगीत बजाओ।", 0),
    ("h09", "अभी क्या समय हुआ है?", 0), ("h10", "डार्क मोड चालू करो।", 0),
    ("h11", "वेब पर खोज करो।", 0), ("h12", "ब्राइटनेस पचास प्रतिशत करो।", 0),
    ("h13", "आवाज़ बंद करो।", 0), ("h14", "एक नया नोट बनाओ।", 0),
    ("h15", "टर्मिनल खोलो।", 0), ("h16", "एक हफ्ते में कितने दिन होते हैं?", 0),
    ("h17", "ब्राउज़र विंडो पर जाओ।", 0), ("h18", "विंडो छोटी करो।", 0),
    ("h19", "मौसम प्लगइन चालू करो।", 0), ("h20", "कृपया स्क्रीन की चमक कम करो।", 0),
    ("h21", "मुझे ऑफिस के लिए छह बजे याद दिलाओ।", 1), ("h22", "बाहर का तापमान बताओ।", 1),
    ("h23", "अपने पसंदीदा गाने के बारे में बताओ।", 1), ("h24", "कृपया वॉल्यूम थोड़ा बढ़ाओ।", 1),
    ("h25", "आज का दिन अच्छा रहे।", 1), ("h26", "मेरा नाम क्या है?", 1),
    ("h27", "कल सुबह जल्दी उठना है।", 1), ("h28", "यह काम आज ही पूरा करना है।", 1),
    ("h29", "दरवाज़ा बंद करो।", 1), ("h30", "आज का दिन शुभ हो।", 1),
]
HG = [
    ("g01", "Friday, aaj mausam kaisa hai?", 0), ("g02", "Mera pasandida rang kaala hai.", 0),
    ("g03", "Mera pasandida rang kya hai?", 0), ("g04", "Thoda music bajao.", 0),
    ("g05", "Abhi kya time hua hai?", 0), ("g06", "Dark mode chalu karo.", 0),
    ("g07", "Brightness fifty percent kar do.", 0), ("g08", "Volume band kar do.", 0),
    ("g09", "Ek naya note banao.", 0), ("g10", "Terminal kholo.", 0),
    ("g11", "Ek hafte mein kitne din hote hain?", 0), ("g12", "Browser window par jao.", 0),
    ("g13", "Window chhoti kar do.", 0), ("g14", "Weather plugin chalu karo.", 0),
    ("g15", "Screen ki brightness kam karo.", 0), ("g16", "Paanch minute ka timer lagao.", 0),
    ("g17", "Web par search karo.", 0), ("g18", "Mujhe office ke liye chhe baje yaad dilao.", 0),
    ("g19", "Bahar ka temperature batao.", 0), ("g20", "Apne pasandida gaane ke baare mein batao.", 0),
    ("g21", "Thoda volume badhao.", 1), ("g22", "Aaj din accha rahe.", 1),
    ("g23", "Mera naam kya hai?", 1), ("g24", "Kaal subah jaldi uthana hai.", 1),
    ("g25", "Chalo, kuch aur karte hain.", 1), ("g26", "Mera project Orion hai.", 1),
    ("g27", "Main VS Code use karta hoon.", 1), ("g28", "Paanch kilometer mein kitne meter hote hain?", 1),
    ("g29", "Barah into barah kya hota hai?", 1), ("g30", "Teen ghante mein kitne minute hote hain?", 1),
]

_PUNCT = re.compile(r"[^\w\s\u0900-\u0963\u0966-\u097F]", re.UNICODE)
_WS = re.compile(r"\s+")
# Function words ignored for *semantic* content recall only (both languages).
_STOP = frozenset({
    "the", "a", "an", "is", "are", "to", "of", "and", "in", "on", "for", "my",
    "me", "i", "you", "it", "at", "ki", "ka", "ke", "hai", "hain", "mein", "se",
    "ko", "aur", "ho", "kya", "tha", "thi", "hota", "hoti", "main", "hum", "aap",
    "है", "हैं", "का", "की", "के", "में", "से", "को", "और", "यह", "वह", "हूँ",
    "हों", "मैं", "आप", "हम", "क्या", "था", "थी",
})
# Number words -> digits, applied to BOTH sides so "five" vs "5" is not an error.
_NUM = {
    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
    "six": "6", "seven": "7", "eight": "8", "nine": "9", "ten": "10",
    "eleven": "11", "twelve": "12", "thirteen": "13", "fourteen": "14",
    "fifteen": "15", "sixteen": "16", "seventeen": "17", "eighteen": "18",
    "nineteen": "19", "twenty": "20", "thirty": "30", "forty": "40",
    "fifty": "50", "sixty": "60", "seventy": "70", "eighty": "80",
    "ninety": "90", "hundred": "100", "thousand": "1000",
    "ek": "1", "do": "2", "teen": "3", "chaar": "4", "paanch": "5", "panch": "5",
    "chhe": "6", "che": "6", "saat": "7", "aath": "8", "nau": "9", "das": "10",
    "barah": "12", "बारह": "12", "पाँच": "5", "पांच": "5", "छह": "6", "दस": "10",
}
_DEV = re.compile(r"[\u0900-\u097F]")
# Proper-name / technical tokens tracked separately (not translated).
_PROPER = ("friday", "orion", "python", "terminal", "browser", "calculator",
           "tujhe", "bhula", "diya", "vs", "code", "wifi", "bluetooth")


def _raw_words(t: str) -> list[str]:
    return _WS.sub(" ", _PUNCT.sub(" ", (t or "").lower())).strip().split()


def _canon_words(t: str) -> list[str]:
    """Script + number normalized tokens (applied identically to ref and hyp)."""
    out: list[str] = []
    for w in _raw_words(t):
        mapped, _ = romanized_to_devanagari(w)
        for ww in _raw_words(mapped):
            out.append(_NUM.get(ww, ww))
    return out


def _raw_chars(t: str) -> str:
    return _PUNCT.sub("", (t or "").lower()).replace(" ", "")


def _canon_chars(t: str) -> str:
    return "".join(_canon_words(t))


def _lev(a, b) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        for j, y in enumerate(b, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y))
        prev = cur
    return prev[-1]


def _rate(ref, hyp, seq) -> float:
    rw, hw = seq(ref), seq(hyp)
    if not rw and not hw:
        return 0.0
    if not rw:
        return 1.0
    if seq is _raw_words or seq is _canon_words:
        return _lev(rw, hw) / len(rw)
    return _lev(rw, hw) / len(rw)


def raw_wer(r, h):
    return _rate(r, h, _raw_words)


def raw_cer(r, h):
    return _rate(r, h, _raw_chars)


def script_wer(r, h):
    return _rate(r, h, _canon_words)


def script_cer(r, h):
    return _rate(r, h, _canon_chars)


def semantic(r, h) -> float:
    ref = [w for w in _canon_words(r) if w not in _STOP]
    if not ref:
        return 1.0
    hs = {w for w in _canon_words(h) if w not in _STOP}
    return sum(1 for w in ref if w in hs) / len(ref)


def proper_accuracy(r, h) -> float:
    ref = [w for w in _raw_words(r) if w.strip(".,!?") in _PROPER]
    if not ref:
        return 1.0
    hs = set(_raw_words(h))
    return sum(1 for w in ref if w in hs) / len(ref)


def numeric_accuracy(r, h) -> float:
    ref = [w for w in _canon_words(r) if w.isdigit()]
    if not ref:
        return 1.0
    hs = set(_canon_words(h))
    return sum(1 for w in ref if w in hs) / len(ref)


def say_wav(text, voice, path):
    aiff = path + ".aiff"
    cmd = ["say", "-o", aiff]
    if voice:
        cmd += ["-v", voice]
    cmd.append(text)
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=30)
        subprocess.run(["afconvert", "-f", "WAVE", "-d", "LEI16@16000", "-c", "1", aiff, path],
                       check=True, capture_output=True, timeout=30)
        return os.path.isfile(path)
    except Exception:
        return False
    finally:
        if os.path.exists(aiff):
            try:
                os.unlink(aiff)
            except OSError:
                pass


def read_pcm(path):
    with wave.open(path, "rb") as w:
        return w.readframes(w.getnframes()), w.getframerate()


def gen_all():
    for rows, voice in ((EN, None), (HI, "Lekha"), (HG, "Aman")):
        for sid, text, _ in rows:
            p = os.path.join(_FIX, f"{sid}.wav")
            if not os.path.isfile(p):
                say_wav(text, voice, p)


def load_model(name):
    from faster_whisper import WhisperModel
    return WhisperModel(name, device="cpu", compute_type="int8", local_files_only=True)


def run_model(model, hint_mode):
    out = {}
    for g, rows, lang in (("en", EN, "en"), ("hi", HI, "hi"), ("hg", HG, "hinglish")):
        recs = []
        for sid, text, ho in rows:
            p = os.path.join(_FIX, f"{sid}.wav")
            if not os.path.isfile(p):
                recs.append({"id": sid, "text": text, "hyp": "", "err": "fixture_missing",
                             "held": ho})
                continue
            pcm, sr = read_pcm(p)
            import numpy as np
            audio = np.frombuffer(pcm[: len(pcm) // 2 * 2], dtype="<i2").astype(np.float32) / 32768.0
            hint = {"en": "en", "hi": "hi", "hg": None}[g] if hint_mode == "explicit" else None
            t0 = time.perf_counter()
            segs, info = model.transcribe(audio, task="transcribe", language=hint,
                                          condition_on_previous_text=False,
                                          no_speech_threshold=0.6, log_prob_threshold=-1.0)
            segl = list(segs)
            hyp = " ".join(s.text for s in segl).strip()
            ms = (time.perf_counter() - t0) * 1000
            conf = 0.0
            if segl:
                import math
                lp = [getattr(s, "avg_logprob", 0.0) for s in segl]
                conf = math.exp(sum(lp) / len(lp)) if lp else 0.0
            recs.append({
                "id": sid, "text": text, "hyp": hyp, "det": info.language,
                "conf": round(conf, 3), "ms": round(ms, 1), "held": ho,
                "raw_wer": round(raw_wer(text, hyp), 3),
                "raw_cer": round(raw_cer(text, hyp), 3),
                "script_wer": round(script_wer(text, hyp), 3),
                "script_cer": round(script_cer(text, hyp), 3),
                "sem": round(semantic(text, hyp), 3),
                "proper": round(proper_accuracy(text, hyp), 3),
                "numeric": round(numeric_accuracy(text, hyp), 3),
                "lang_ok": (info.language == lang) if g != "hg" else (info.language in ("en", "hi")),
                "rejected": bool(not hyp),
            })
        out[g] = recs
    return out


def summarize(recs):
    n = len(recs) or 1
    rej = sum(1 for r in recs if r.get("err") or r.get("rejected") or not r.get("hyp"))
    return {
        "n": len(recs),
        "raw_wer": round(sum(r.get("raw_wer", 1.0) for r in recs) / n, 3),
        "raw_cer": round(sum(r.get("raw_cer", 1.0) for r in recs) / n, 3),
        "script_wer": round(sum(r.get("script_wer", 1.0) for r in recs) / n, 3),
        "script_cer": round(sum(r.get("script_cer", 1.0) for r in recs) / n, 3),
        "sem": round(sum(r.get("sem", 0.0) for r in recs) / n, 3),
        "proper": round(sum(r.get("proper", 1.0) for r in recs) / n, 3),
        "numeric": round(sum(r.get("numeric", 1.0) for r in recs) / n, 3),
        "lang_ok": sum(1 for r in recs if r.get("lang_ok")),
        "rejected": rej,
        "ms_avg": round(sum(r["ms"] for r in recs) / n, 1),
    }


def run_one(name, hint_mode, out):
    gen_all()
    rss0 = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024 / 1024
    model = load_model(name)
    rss_model = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024 / 1024
    res = run_model(model, hint_mode)
    result = {
        "model": name, "hint_mode": hint_mode,
        "fixtures": len(EN) + len(HI) + len(HG),
        "held_out": sum(1 for rows in (EN, HI, HG) for _, _, ho in rows if ho),
        "rss0_mb": round(rss0, 1), "rss_mb": round(rss_model, 1),
    }
    for g in ("en", "hi", "hg"):
        result[g] = summarize(res[g])
        result[g]["_rows"] = res[g]
    with open(out, "w") as f:
        json.dump(result, f, indent=2, default=str)
    print(json.dumps({"model": name,
                      "en": {k: v for k, v in result["en"].items() if k != "_rows"},
                      "hi": {k: v for k, v in result["hi"].items() if k != "_rows"},
                      "hg": {k: v for k, v in result["hg"].items() if k != "_rows"}},
                     indent=2, default=str))
    print("evidence:", out)


def combine(paths, out):
    combined = {"fixtures": 0, "held_out": 0}
    for p in paths:
        with open(p) as f:
            d = json.load(f)
        combined[d["model"]] = {g: {k: v for k, v in d[g].items() if k != "_rows"}
                                for g in ("en", "hi", "hg")}
        combined["fixtures"] = d["fixtures"]
        combined["held_out"] = d["held_out"]
    with open(out, "w") as f:
        json.dump(combined, f, indent=2, default=str)
    print(json.dumps(combined, indent=2, default=str))
    print("evidence:", out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", choices=["base", "small"])
    ap.add_argument("--hint", default="explicit", choices=["explicit", "auto"])
    ap.add_argument("--out", default="tests/h4_stt_bench.json")
    ap.add_argument("--combine", nargs="+")
    args = ap.parse_args()
    if args.combine:
        combine(args.combine, args.out)
        return 0
    if not args.model:
        ap.error("--model or --combine is required")
    run_one(args.model, args.hint, args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
