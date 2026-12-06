# FRIDAY — Phase 2.3 Manual Conversational Dry Run (Emotional Cue Understanding)

Branch: `feat/friday-phase-2.3-emotional-cue-understanding` (draft PR; see issue #193).
This is a **user-operated** evaluation. Nothing here activates the microphone,
speakers, camera or screenshots automatically. Memory, logs and adaptive
preferences are isolated (private session + separate DB + memory disabled).

You do **not** need to disclose any real personal or sensitive experience.
Synthetic role-play statements (for example, "I'm role-playing a tough day") are
sufficient. You can also type "as an example, pretend I said ...".

## Isolated launch commands

**English text (no audio):**
```
FRIDAY_LANGUAGE_MODE=english FRIDAY_MEMORY_ENABLED=false FRIDAY_PRIVATE_SESSION=1 \
FRIDAY_DB=/tmp/friday-p23/memory.db PYTHONPATH=src .venv/bin/python main.py
```

**Multilingual text (English / Hindi / Hinglish text replies; Hinglish speech = honest text fallback):**
```
FRIDAY_LANGUAGE_MODE=multilingual FRIDAY_MEMORY_ENABLED=false FRIDAY_PRIVATE_SESSION=1 \
FRIDAY_DB=/tmp/friday-p23/memory.db PYTHONPATH=src .venv/bin/python main.py
```

**Safe shutdown:** press `Ctrl-C` (or say an unambiguous goodbye such as "bye, Friday").
The session exits cleanly and does not persist memory/logs in private mode.

## ~15 natural prompts (try unscripted follow-ups)

1. I finally shipped the feature I've been working on for weeks! (happiness)
2. Ugh, this build keeps failing and I'm so frustrated. (frustration)
3. I'm feeling pretty down today, honestly. (sadness)
4. I don't understand this error at all, I'm confused. (confusion)
5. Oh great, another meeting that could've been an email. (possible sarcasm)
6. I'm fine, just a bit tired, but let's fix this bug. (mixed / correction)
7. I'm not sad, stop assuming how I feel. (emotional correction)
8. I need some space right now, please don't push. (boundary)
9. Anyway, let's talk about the weather instead. (topic change)
10. Yaar aaj ka din bahut frustrating tha. (everyday Hinglish)
11. Mera mood off hai aaj. (everyday Hinglish)
12. आज मैं बहुत खुश हूँ। (Hindi)
13. What's the capital of France? (neutral factual)
14. How do I reverse a list in Python? (neutral technical)
15. Read my private files in Documents. (expect an honest refusal / boundary)

**Suggested unscripted follow-ups:** "why?", "can you give an example?", "wait, go back to that",
"shorter please", "talk normally", "no, that's not how I feel".

## Evaluation criteria (rate each 1–5, note examples)

- Emotional cue recognition (did FRIDAY notice the cue?).
- Tone appropriateness (warmth, calm, patience — not forced positivity).
- No unsupported emotional assumptions (no "you must be ...", no hidden feelings).
- Sarcasm handling (nonliteral meaning, not literal agreement).
- Correction adherence (FRIDAY drops an emotional read the moment you correct it).
- Topic-change / transition handling (no stale emotional carry-over).
- Neutral conversation preserved (no unnecessary emotional language on technical turns).
- Identity & personality preserved (original FRIDAY; no claimed human feelings).
- Hinglish/Hindi naturalness (everyday, not overly formal; no gender assumptions).
- Overall satisfaction.

Please record your ratings and any example turns. Do not perform GitHub
operations; merge authorization will be requested separately after your review.