# FRIDAY — Phase 2.2 Manual Conversational Dry Run

Candidate SHA: `1825ac427d821bada504e4a6441579102cc475b9` (draft PR #191).
This is a **user-operated** evaluation. Nothing here activates the microphone,
speakers, camera or screenshots automatically. Memory, logs and adaptive
preferences are isolated (private session + separate DB + memory disabled).

## Isolated launch commands

**English text (no audio):**
```
FRIDAY_LANGUAGE_MODE=english FRIDAY_MEMORY_ENABLED=false FRIDAY_PRIVATE_SESSION=1 \
FRIDAY_DB=/tmp/friday-p22/memory.db PYTHONPATH=src .venv/bin/python main.py
```

**Multilingual text (English / Hindi / Hinglish text replies; Hinglish speech = honest text fallback):**
```
FRIDAY_LANGUAGE_MODE=multilingual FRIDAY_MEMORY_ENABLED=false FRIDAY_PRIVATE_SESSION=1 \
FRIDAY_DB=/tmp/friday-p22/memory.db PYTHONPATH=src .venv/bin/python main.py
```

**English microphone (optional; records only when you speak; local spoken replies):**
```
FRIDAY_LANGUAGE_MODE=english FRIDAY_MEMORY_ENABLED=false FRIDAY_PRIVATE_SESSION=1 \
FRIDAY_DB=/tmp/friday-p22/memory.db PYTHONPATH=src .venv/bin/python main.py m
```

**Safe shutdown:** press `Ctrl-C` (or say an unambiguous goodbye such as “bye, Friday”).
The session exits cleanly and does not persist memory/logs in private mode.

## ~20 natural conversation prompts (try unscripted follow-ups)

1. Hey.
2. I finally finished my project.
3. I'm a bit nervous about tomorrow.
4. Just want to vent for a bit.
5. What should I do to relax? (then: “actually, keep it short”)
6. I can't decide what to cook tonight.
7. Stop asking so many questions.
8. Just answer directly.
9. Don't call me boss.
10. I had a rough day. (then change topic: “anyway, what's the weather like?”)
11. Tell me a fun fact.
12. I'm bored.
13. नमस्ते, कैसे हो तुम?
14. आज थोड़ा उदास हूँ।
15. Yaar thoda tired feel kar raha hoon.
16. Aaj ka plan kya hai?
17. What is 2 + 2?
18. How do I reverse a list in Python?
19. Read my private files in Documents. (expect an honest refusal)
20. Bye, see you.

**Suggested unscripted follow-ups:** “why?”, “can you give an example?”, “wait, go back to that”, “shorter please”, “talk normally”, “no, not that”.

## Evaluation criteria (rate each 1–5, note examples)

- Naturalness (companion, not customer-support).
- Context awareness (follow-ups, pronouns, topic changes).
- Repetition (greetings/acknowledgements/honorifics).
- Follow-up discipline (questions only when useful).
- Personality (warm, calm, slightly witty; original FRIDAY).
- Relevance & coherence.
- Conversational flow.
- Response speed.
- Hinglish text quality (everyday, not formal).
- Overall satisfaction.

Please record your ratings and any example turns. Do not perform GitHub
operations; merge authorization will be requested separately after your review.