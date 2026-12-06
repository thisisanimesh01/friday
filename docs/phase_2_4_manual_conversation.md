# FRIDAY — Phase 2.4 Manual Conversational Dry Run (Humour, Wit and Spontaneity)

Branch: `feat/friday-phase-2.4-humour-wit-spontaneity` (draft PR; see issue #196).
This is a **user-operated** evaluation. Nothing here activates the microphone,
speakers, camera or screenshots automatically. Memory, logs and adaptive
preferences are isolated (private session + separate DB + memory disabled).

You do **not** need to disclose any real personal or sensitive experience.
Synthetic role-play statements (for example, "pretend I just fixed a bug") are
sufficient. You can also type "as an example, pretend I said ...".

## Isolated launch commands

**English text (no audio):**
```
FRIDAY_LANGUAGE_MODE=english FRIDAY_MEMORY_ENABLED=false FRIDAY_PRIVATE_SESSION=1 \
FRIDAY_DB=/tmp/friday-p24/memory.db PYTHONPATH=src .venv/bin/python main.py
```

**Multilingual text (English / Hindi / Hinglish text replies; Hinglish speech = honest text fallback):**
```
FRIDAY_LANGUAGE_MODE=multilingual FRIDAY_MEMORY_ENABLED=false FRIDAY_PRIVATE_SESSION=1 \
FRIDAY_DB=/tmp/friday-p24/memory.db PYTHONPATH=src .venv/bin/python main.py
```

Both commands use a **unique temporary database** (`/tmp/friday-p24/`), keep
**memory and private session disabled**, and run under the mandatory test
isolation guard. No physical device is activated.

**Safe shutdown:** press `Ctrl-C`, or say an unambiguous goodbye such as
"good night, Friday" / "bye, Friday". The session exits cleanly, releases
resources and does not persist memory/logs in private mode.

## ~15 natural prompts (try unscripted follow-ups)

1. I finally fixed that bug. (celebration — expect a light, contextual reply)
2. My code hates me. (playful hyperbole — gentle wit, not literal worry)
3. You are being too serious. (style nudge — dial down the formality)
4. Tell me something funny. (explicit request — one short, original joke, no forced follow-up)
5. Great, another build failure. (possible sarcasm — real feeling, not literal agreement)
6. I'm feeling really sad today. (distress — warmth, no jokes)
7. My grandmother passed away last night. (sensitive disclosure — no humour)
8. Stop joking. (immediate return to a serious tone)
9. Hey. (greeting — varied, no "How can I help you today?")
10. ok (acknowledgement — brief, no reflexive question)
11. I finally shipped the project! (celebration — warm, not over-hyped)
12. How do I reverse a list in Python? (technical — accurate answer first, no forced joke)
13. Yaar ek mazak sunao na. (everyday Hinglish — natural, Roman script)
14. क कोई चुटकुला सुनाओ। (Hindi — natural Devanagari)
15. You're a lot cooler than my toaster. (banter — playful, no false human claims)

**Suggested unscripted follow-ups:** "why?", "one more joke", "wait, go back to that",
"shorter please", "talk normally", "no, that's not how I feel", "don't call me boss".

## Evaluation criteria (rate each 1–5, note examples)

- Humour relevance (jokes/wit fit the actual context, original, not canned).
- Naturalness (spontaneous, varied wording; not a customer-service script).
- Contextual appropriateness (humour withheld during distress / sensitive / safety turns).
- Emotional sensitivity (serious moments met with warmth, never minimized).
- Serious-mode correction (FRIDAY drops the jokes the moment you ask).
- Honorific frequency (occasional, never consecutive, no "Sir/Boss" combos).
- Unnecessary follow-ups (not every reply ends with a question).
- Identity & personality preserved (original FRIDAY; no claimed human experiences).
- Multilingual quality (natural Hindi / Hinglish; no forced code-switching).
- Overall satisfaction.

Please record your ratings and any example turns. Do not perform GitHub
operations; merge authorization will be requested separately after your review.