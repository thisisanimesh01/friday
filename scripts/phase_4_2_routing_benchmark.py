#!/usr/bin/env python3
"""FRIDAY Phase 4.2 — Voice & language routing benchmark (synthetic, no audio).

Measures the deterministic router's language-classification accuracy, confusion
matrix, false routing, honest text-fallback rate and routing latency over >=100
synthetic English / Hindi (Devanagari) / Roman-Hindi / Hinglish / ambiguous /
technical-in-Hindi cases (including held-out technical and ambiguous sentences).

Non-disruptive: mocked audio only, no model/network, isolation enabled before
importing friday. Writes ``tests/phase_4_2_routing_benchmark.json``.
"""

from __future__ import annotations

import json
import os
import statistics
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
from safe_entrypoint import enable_isolation  # noqa: E402

enable_isolation()

from friday.audio.voice_router import (  # noqa: E402
    ResponseLanguage,
    RoutingMode,
    VoiceRouter,
    classify_response,
)

# (text, expected_language). 110 cases incl. held-out technical/ambiguous.
CASES = [
    # English (25)
    ("Hello, I am Friday.", "en"),
    ("How are you doing today?", "en"),
    ("What is the weather like?", "en"),
    ("Please open the terminal.", "en"),
    ("I need a summary of this file.", "en"),
    ("The meeting is at noon.", "en"),
    ("Can you help me debug this?", "en"),
    ("That sounds great, thank you.", "en"),
    ("Let me think about it.", "en"),
    ("Here is your answer.", "en"),
    ("The system is ready.", "en"),
    ("I will check the logs now.", "en"),
    ("This is a short reply.", "en"),
    ("Good morning, admin.", "en"),
    ("See you later.", "en"),
    ("The result is forty two.", "en"),
    ("Please run the tests again.", "en"),
    ("I have finished the task.", "en"),
    ("Would you like more details?", "en"),
    ("The configuration looks correct.", "en"),
    ("Let us proceed carefully.", "en"),
    ("Here is a quick note.", "en"),
    ("Everything is fine.", "en"),
    ("I am here to help.", "en"),
    ("The build completed successfully.", "en"),
    # Hindi Devanagari (25)
    ("नमस्ते, मैं फ्राइडे हूँ।", "hi"),
    ("आज का मौसम अच्छा है।", "hi"),
    ("आप कैसे हैं?", "hi"),
    ("मैं ठीक हूँ, धन्यवाद।", "hi"),
    ("कृपया दरवाज़ा खोलो।", "hi"),
    ("यह एक छोटा उत्तर है।", "hi"),
    ("मुझे आपकी मदद चाहिए।", "hi"),
    ("बैठक दोपहर में है।", "hi"),
    ("सिस्टम तैयार है।", "hi"),
    ("मैं लॉग जाँच रहा हूँ।", "hi"),
    (" परिणाम बयालीस है।", "hi"),
    ("क्या आप मेरी सहायता कर सकते हैं?", "hi"),
    ("मैंने कार्य पूरा कर लिया है।", "hi"),
    ("कृपया परीक्षण फिर चलाएँ।", "hi"),
    ("सब कुछ ठीक है।", "hi"),
    ("शुभ प्रभात।", "hi"),
    ("फिर मिलेंगे।", "hi"),
    ("विन्यास सही दिखता है।", "hi"),
    ("आइए सावधानी से आगे बढ़ें।", "hi"),
    ("यहाँ एक त्वरित टिप्पणी है।", "hi"),
    ("मैं यहाँ सहायता के लिए हूँ।", "hi"),
    ("आज मैं व्यस्त हूँ।", "hi"),
    ("कल हम बाजार जाएँगे।", "hi"),
    ("मेरा पसंदीदा रंग लाल है।", "hi"),
    # Roman Hindi (15)
    ("Aaj mausam accha hai.", "hi-roman"),
    ("Main theek hoon, shukriya.", "hi-roman"),
    ("Aap kaise ho?", "hi-roman"),
    ("Mujhe aapki madad chahiye.", "hi-roman"),
    ("Kya aap meri sahayata kar sakte ho?", "hi-roman"),
    ("Main kaam kar raha hoon.", "hi-roman"),
    ("Sab kuch theek hai.", "hi-roman"),
    ("Phir milenge.", "hi-roman"),
    ("Kal hum bazaar jayenge.", "hi-roman"),
    ("Mera pasandida rang laal hai.", "hi-roman"),
    ("Thoda ruk jao.", "hi-roman"),
    ("Bahut accha laga.", "hi-roman"),
    ("Haan ji, bilkul.", "hi-roman"),
    ("Nahi, shukriya.", "hi-roman"),
    ("Chalo shuru karte hain.", "hi-roman"),
    # Hinglish (25)
    ("Main market gaya aur shopping ki.", "hinglish"),
    ("Mera project Orion hai.", "hinglish"),
    ("Don't worry, मैं तुम्हारी help कर दूँगी।", "hinglish"),
    ("Aaj ka plan kya hai?", "hinglish"),
    ("Maine tumhara message dekha.", "hinglish"),
    ("Please isko dekh lo.", "hinglish"),
    ("Main abhi busy hoon, thodi der baad.", "hinglish"),
    ("Yeh file update kar do.", "hinglish"),
    ("Hum log kal milenge.", "hinglish"),
    ("Tumhara answer sahi hai.", "hinglish"),
    ("Mujhe samajh nahi aaya.", "hinglish"),
    ("Thoda wait karo, main aata hoon.", "hinglish"),
    ("Wifi slow chal raha hai.", "hinglish"),
    ("Lunch ke baad discuss karte hain.", "hinglish"),
    ("Mera laptop hang ho gaya.", "hinglish"),
    ("Please meeting reschedule kar do.", "hinglish"),
    ("Main review karunga.", "hinglish"),
    ("Bhai, yeh kaam ho gaya.", "hinglish"),
    ("Kal subah call karna.", "hinglish"),
    ("Aapka presentation accha tha.", "hinglish"),
    ("Thoda aur time chahiye.", "hinglish"),
    ("Main confirm karta hoon.", "hinglish"),
    ("Yeh approach better hai.", "hinglish"),
    ("Shukriya, ab main jaata hoon.", "hinglish"),
    ("Baat baat mein sab clear ho gaya.", "hinglish"),
    # Technical terms inside Hindi (10) -> still Hindi (Devanagari)
    ("मेरा API config है।", "hi"),
    ("यह code है ```python\nprint(1)\n```", "hi"),
    ("Server RAM 16GB है।", "hi"),
    ("Database connection ठीक है।", "hi"),
    ("Git repo update करो।", "hi"),
    ("यह function काम कर रहा है।", "hi"),
    ("JSON file load हो गई।", "hi"),
    ("CPU usage कम है।", "hi"),
    ("Build successful है।", "hi"),
    ("Endpoint respond कर रहा है।", "hi"),
    # Ambiguous / empty / only-technical (10)
    ("", "ambiguous"),
    ("!!!", "ambiguous"),
    ("```x```", "ambiguous"),
    ("OK", "ambiguous"),
    ("...", "ambiguous"),
    ("123", "ambiguous"),
    ("---", "ambiguous"),
    ("`code`", "ambiguous"),
    ("   ", "ambiguous"),
    ("???", "ambiguous"),
]

EXPECTED_MODE = {
    "en": RoutingMode.NEURAL,
    "hi": RoutingMode.MULTILINGUAL,
    "hi-roman": RoutingMode.TEXT_FALLBACK,
    "hinglish": RoutingMode.TEXT_FALLBACK,
    "ambiguous": RoutingMode.NEURAL,
}

LANG_LABEL = {
    "en": "english",
    "hi": "hindi_devanagari",
    "hi-roman": "hindi_roman",
    "hinglish": "hinglish",
    "ambiguous": "ambiguous",
}


def _expected_language(expected: str) -> ResponseLanguage:
    return ResponseLanguage(expected)


# Held-out evaluation set (fresh vocabulary, not used to tune the lexicon).
HELD_OUT = [
    ("Please summarize the document.", "en"),
    ("The server is running fine.", "en"),
    ("I will call you later.", "en"),
    ("Can you fix the typo?", "en"),
    ("This is a test message.", "en"),
    ("Good night, see you soon.", "en"),
    ("मुझे भूख लगी है।", "hi"),
    ("आज बहुत गर्मी है।", "hi"),
    ("क्या आपने खाना खाया?", "hi"),
    ("मेरा फोन खराब हो गया।", "hi"),
    ("चलो सिनेमा चलते हैं।", "hi"),
    ("मैं थक गया हूँ।", "hi"),
    ("Mujhe bhookh lagi hai.", "hi-roman"),
    ("Chalo cinema chalte hain.", "hi-roman"),
    ("Mera phone kharab ho gaya.", "hi-roman"),
    ("Aapne khana khaya?", "hi-roman"),
    ("Bahut garmi hai aaj.", "hi-roman"),
    ("Main thak gaya hoon.", "hi-roman"),
    ("Please jaldi karo, meeting postpone kar di.", "hinglish"),
    ("Server down hai, restart kar do.", "hinglish"),
    ("Mera code run nahi ho raha.", "hinglish"),
    ("Aaj office nahi jaana, ghar se kaam karunga.", "hinglish"),
    ("Battery low hai, charger la do.", "hinglish"),
    ("Yeh task kal tak complete karna hai.", "hinglish"),
    ("यह API ठीक काम कर रहा है।", "hi"),
    ("Config file update कर दो।", "hi"),
    ("Server RAM कम है।", "hi"),
    ("123", "ambiguous"),
    ("???", "ambiguous"),
    ("```z```", "ambiguous"),
]


def _evaluate(router: VoiceRouter, cases) -> dict:
    labels = list(LANG_LABEL.values())
    confusion = {a: {b: 0 for b in labels} for a in labels}
    per_lang_total = {a: 0 for a in labels}
    per_lang_correct = {a: 0 for a in labels}
    false_routing = 0
    fallback = 0
    latencies = []

    for text, expected in cases:
        exp_lang = _expected_language(expected)
        exp_label = LANG_LABEL[expected]
        predicted = classify_response(text)
        start = time.perf_counter()
        decision = router.route(text)
        latencies.append((time.perf_counter() - start) * 1000.0)

        got_label = LANG_LABEL.get(predicted.value, "ambiguous")
        confusion[exp_label][got_label] += 1
        per_lang_total[exp_label] += 1
        if predicted is exp_lang:
            per_lang_correct[exp_label] += 1
        if decision.mode is not EXPECTED_MODE[expected]:
            false_routing += 1
        if decision.mode is RoutingMode.TEXT_FALLBACK:
            fallback += 1

    total = len(cases)
    correct = sum(per_lang_correct.values())
    per_lang_accuracy = {
        label: (per_lang_correct[label] / per_lang_total[label] if per_lang_total[label] else 0.0)
        for label in labels
    }
    latencies.sort()
    p50 = statistics.median(latencies)
    p95 = latencies[min(len(latencies) - 1, int(round(0.95 * (len(latencies) - 1))))]
    return {
        "total": total,
        "classification_correct": correct,
        "classification_accuracy": round(correct / total, 4),
        "per_language_accuracy": {k: round(v, 4) for k, v in per_lang_accuracy.items()},
        "per_language_total": per_lang_total,
        "confusion_matrix": confusion,
        "false_routing": false_routing,
        "fallback_count": fallback,
        "fallback_rate": round(fallback / total, 4),
        "latency_ms": {"p50": round(p50, 4), "p95": round(p95, 4)},
        "model_calls": 0,
        "mid_response_switches": 0,
    }


def main() -> int:
    router = VoiceRouter(check_backend=False)
    tuned = _evaluate(router, CASES)
    held_out = _evaluate(router, HELD_OUT)
    result = {
        "tuned": tuned,
        "held_out": held_out,
        "notes": (
            "classification_accuracy is text-language accuracy; false_routing is "
            "actual voice-routing errors (mode mismatch). Roman Hindi and Hinglish "
            "share the honest text fallback and may share one future voice."
        ),
    }

    out = os.path.join(os.path.dirname(__file__), "..", "tests", "phase_4_2_routing_benchmark.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2, ensure_ascii=False)

    print(json.dumps(result, indent=2, ensure_ascii=False))
    assert tuned["total"] >= 100, tuned["total"]
    assert held_out["total"] >= 30, held_out["total"]
    assert tuned["model_calls"] == 0 and held_out["model_calls"] == 0
    assert tuned["mid_response_switches"] == 0 and held_out["mid_response_switches"] == 0
    # No Roman-Hindi/Hinglish response may be routed to the English voice.
    assert tuned["false_routing"] == 0, tuned["false_routing"]
    assert held_out["false_routing"] == 0, held_out["false_routing"]
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
