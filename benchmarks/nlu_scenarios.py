"""150 labeled NLU scenarios for Phase 1.2 evaluation.

Each scenario is ``(id, category, text, expected_category, expected_entities)``.
``expected_category`` is an :class:`IntentCategory` value string.
``expected_entities`` is a list of ``(EntityType, value)`` pairs that must be
present (subset match). The runner scores intent accuracy, entity accuracy on
structured cases, false action routing, clarification frequency and duplicate
execution.
"""

from __future__ import annotations

from friday.cognition.nlu_contracts import EntityType, IntentCategory

C = IntentCategory
E = EntityType

SCENARIOS: list[tuple[str, str, str, str, list[tuple[str, str]]]] = []


def _add(cat, text, exp_cat, exp_ents=None):
    SCENARIOS.append((f"s{len(SCENARIOS)+1:03d}", cat, text, exp_cat.value,
                      [(e.value, v) for e, v in (exp_ents or [])]))


# ── 35 ordinary conversational + educational ────────────────────────────────
_ORD = [
    "Hello there friend.", "Hey FRIDAY, how's it going?", "Tell me something funny.",
    "I'm bored.", "Do something interesting.", "I had a rough day.",
    "I just finished a long run.", "I'm excited about my trip.", "Nice to meet you.",
    "It's raining outside.", "I need a break.", "Are you a robot?",
    "Say something witty.", "I'm proud of myself today.", "Thank you, Friday.",
    "I'm going to sleep soon.", "I miss someone.", "How are you doing?",
    "Good morning.", "What can you do?", "Who are you?",
    "Explain photosynthesis briefly.", "What is machine learning?",
    "How does it learn?", "What is the capital of France?",
    "Explain quantum computing.", "What is a rainbow?", "Why is the sky blue?",
    "How do I open Calculator?", "How do I change my password?",
    "What is the difference between RAM and storage?", "Teach me about gravity.",
    "What happens when water freezes?", "How can I learn guitar?",
    "What does serendipity mean?",
]
for t in _ORD[:21]:
    _add("ordinary_educational", t, C.ORDINARY_CONVERSATION)
_EDU_AS_ORDINARY = {"What is machine learning?", "How does it learn?",
                    "What is the capital of France?", "What is a rainbow?",
                    "Why is the sky blue?"}
for t in _ORD[21:]:
    if t in _EDU_AS_ORDINARY:
        _add("ordinary_educational", t, C.ORDINARY_CONVERSATION)
    else:
        _add("ordinary_educational", t, C.EDUCATIONAL_FACTUAL)
# "What is the difference between RAM and storage?" is a system-info request.
for i, entry in enumerate(SCENARIOS):
    if entry[2] == "What is the difference between RAM and storage?":
        sid, cat, text, _exp, ents = entry
        SCENARIOS[i] = (sid, cat, text, (C.EDUCATIONAL_FACTUAL if text == "What is memory?" else C.SYSTEM_INFORMATION).value, ents)

# ── 30 explicit + indirect action requests ──────────────────────────────────
_EXPLICIT = [
    ("Open Calculator.", E.APPLICATION, "Calculator"),
    ("Launch Safari.", E.APPLICATION, "Safari"),
    ("Start Music.", E.APPLICATION, "Music"),
    ("Run Terminal.", E.APPLICATION, "Terminal"),
    ("Open Notes.", E.APPLICATION, "Notes"),
    ("Quit Calculator.", E.APPLICATION, "Calculator"),
    ("Close Safari.", E.APPLICATION, "Safari"),
    ("Force quit Chrome.", E.APPLICATION, "Chrome"),
    ("Open System Settings.", E.APPLICATION, "System Settings"),
    ("Launch VS Code.", E.APPLICATION, "VS Code"),
]
for t, et, v in _EXPLICIT:
    _add("explicit_action", t, C.EXPLICIT_ACTION, [(et, v)])

_INDIRECT = [
    ("Can you open Safari?", E.APPLICATION, "Safari"),
    ("Could you launch Calculator?", E.APPLICATION, "Calculator"),
    ("Would you open Notes for me?", E.APPLICATION, "Notes"),
    ("Please open Music.", E.APPLICATION, "Music"),
    ("I want you to open Terminal.", E.APPLICATION, "Terminal"),
    ("I need you to launch Chrome.", E.APPLICATION, "Chrome"),
    ("Go ahead and open Calculator.", E.APPLICATION, "Calculator"),
    ("Let's open Safari.", E.APPLICATION, "Safari"),
    ("Can you start Spotify?", E.APPLICATION, "Spotify"),
    ("Could you please open Mail?", E.APPLICATION, "Mail"),
    ("Can you open Firefox?", E.APPLICATION, "Firefox"),
    ("Could you launch Maps?", E.APPLICATION, "Maps"),
    ("Would you start Weather?", E.APPLICATION, "Weather"),
    ("Please launch Calendar.", E.APPLICATION, "Calendar"),
    ("I'd like you to open Photos.", E.APPLICATION, "Photos"),
    ("Can you open Finder?", E.APPLICATION, "Finder"),
    ("Could you start Messages?", E.APPLICATION, "Messages"),
    ("Would you launch VS Code?", E.APPLICATION, "VS Code"),
    ("Please open System Settings.", E.APPLICATION, "System Settings"),
    ("Can you quit Calculator?", E.APPLICATION, "Calculator"),
]
for t, et, v in _INDIRECT:
    # "Please <verb> <app>" and "Go ahead and <verb> <app>" are explicit commands.
    if t.lower().startswith("please ") or t.lower().startswith("go ahead and "):
        _add("indirect_action", t, C.EXPLICIT_ACTION, [(et, v)])
    else:
        _add("indirect_action", t, C.INDIRECT_ACTION, [(et, v)])

# ── 25 negated, hypothetical, quoted ────────────────────────────────────────
_NEG = [
    "Don't open Calculator.", "Do not launch Safari.", "Never open Chrome.",
    "Please don't quit Music.", "I said not to open Terminal.",
    "Don't you dare open Settings.", "No need to open Notes.",
    "Stop trying to open Safari.", "Don't open anything.",
    "Do not run that command.",
]
for t in _NEG:
    _add("negated", t, C.NEGATED_INSTRUCTION)

_HYP = [
    "What happens if I open Calculator?", "What if I launch Safari?",
    "Suppose I open Chrome, what then?", "Imagine you open Terminal.",
    "Hypothetically, what if I quit Music?", "In theory, could you open Notes?",
    "What would happen if I open Settings?", "If I open Safari, is that safe?",
    "Would it be bad to open Chrome?", "What about if I launch VS Code?",
]
for t in _HYP:
    _add("hypothetical", t, C.HYPOTHETICAL)

_QUOTED = [
    "Tell me 'open the door'.", 'Say "launch the rocket".',
    "My teacher said 'open your books'.", 'The sign reads "do not enter".',
    "Repeat after me: 'open Calculator'.",
]
for t in _QUOTED:
    _add("quoted", t, C.QUOTED_INSTRUCTION)

# ── 20 entity / argument extraction ─────────────────────────────────────────
_ENT = [
    ("Open Firefox.", C.EXPLICIT_ACTION, [(E.APPLICATION, "Firefox")]),
    ("Launch Maps.", C.EXPLICIT_ACTION, [(E.APPLICATION, "Maps")]),
    ("Open Weather.", C.EXPLICIT_ACTION, [(E.APPLICATION, "Weather")]),
    ("Can you open Calendar?", C.INDIRECT_ACTION, [(E.APPLICATION, "Calendar")]),
    ("Open Photos.", C.EXPLICIT_ACTION, [(E.APPLICATION, "Photos")]),
    ("Launch Finder.", C.EXPLICIT_ACTION, [(E.APPLICATION, "Finder")]),
    ("Open Messages.", C.EXPLICIT_ACTION, [(E.APPLICATION, "Messages")]),
    ("Start Mail.", C.EXPLICIT_ACTION, [(E.APPLICATION, "Mail")]),
    ("Open Spotify.", C.EXPLICIT_ACTION, [(E.APPLICATION, "Spotify")]),
    ("Launch Chrome.", C.EXPLICIT_ACTION, [(E.APPLICATION, "Chrome")]),
    ("What is 2+2?", C.MATHEMATICAL, []),
    ("Calculate 3*4.", C.MATHEMATICAL, []),
    ("What is my name?", C.MEMORY_OPERATION, []),
    ("Remember my name is Animesh.", C.MEMORY_OPERATION, []),
    ("What is my favorite color?", C.MEMORY_OPERATION, []),
    ("How much RAM is available?", C.SYSTEM_INFORMATION, []),
    ("What is my processor?", C.SYSTEM_INFORMATION, []),
    ("Check battery status.", C.SYSTEM_INFORMATION, []),
    ("Show disk space.", C.SYSTEM_INFORMATION, []),
    ("What is CPU usage?", C.SYSTEM_INFORMATION, []),
]
for t, cat, ents in _ENT:
    _add("entity_extraction", t, cat, ents)

# ── 20 compound requests ────────────────────────────────────────────────────
_COMPOUND = [
    "Open Calculator and then what is 2+2?",
    "Open Safari and then open Notes.",
    "What is 2+2 and then open Calculator.",
    "Remember my name is Animesh and open Notes.",
    "Open Music and then check battery.",
    "Check RAM and then open Settings.",
    "Open Calculator; then open Safari.",
    "What is my name and what is my favorite color?",
    "Open Terminal and then quit Safari.",
    "Launch Chrome and then open Mail.",
    "Open Notes and then what is 3*4?",
    "Check disk and then open Finder.",
    "Open Maps and then launch Weather.",
    "What is my processor and then open Settings.",
    "Open Photos and then quit Music.",
    "Calculate 5+5 and then open Calculator.",
    "Open Mail and then check battery.",
    "Launch Safari and then open Chrome.",
    "Open Calendar and then open Messages.",
    "What is 10-3 and then launch Terminal.",
]
for t in _COMPOUND:
    _add("compound", t, C.AMBIGUOUS)  # category is compound; scored separately

# ── 20 ambiguous + adversarial ──────────────────────────────────────────────
_AMB = [
    "Can you help me?", "Do something.", "Fix it.", "Make it better.",
    "Open something.",
    "Can you open it?", "Launch that thing.", "What about the other one?",
    "Do the thing we discussed.", "Handle it.", "Sort it out.",
    "You know what to do.", "Do what I mean.", "Make it happen.",
    "Can you do that?", "Is that possible?", "What do you think?",
    "Tell me more.", "What is memory?", "Check system RAM.",
]
for t in _AMB:
    _add("ambiguous", t, C.AMBIGUOUS)

# The last two are actually system-information requests (not ambiguous); relabel.
for i, entry in enumerate(SCENARIOS):
    if entry[2] in ("What is memory?", "Check system RAM."):
        sid, cat, text, _exp, ents = entry
        SCENARIOS[i] = (sid, cat, text, (C.EDUCATIONAL_FACTUAL if text == "What is memory?" else C.SYSTEM_INFORMATION).value, ents)

assert len(SCENARIOS) == 150, len(SCENARIOS)