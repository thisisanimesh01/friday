"""FRIDAY Phase 1.6 — Intelligence and Performance Validation harness.

Validates the actual production CognitiveCore, NLU, Reasoner, and ModelSelector
paths (not isolated components) across 200+ labelled intelligence scenarios.

Categories:
  - NLU / intent understanding
  - Arithmetic, logical, temporal reasoning
  - Pronouns, references, contextual follow-ups
  - Topic changes, corrections, stale context
  - Indirect, compound, ambiguous intentions
  - Automatic HYBRID model selection
  - Unsupported requests and uncertainty
  - Authorization, negation, hypothetical, quoted instructions

Uses synthetic fixtures only. No private data. No live cloud.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from friday.cognition.model_selector import ModelSelector, SelectionStrategy
from friday.cognition.nlu import get_interpreter
from friday.cognition.nlu_contracts import IntentCategory
from friday.cognition.reasoning import get_reasoner
from friday.cognition.reasoning_contracts import Strategy

# ──────────────────────────────────────────────────────────────────────
# Labelled scenario data. Each: (id, group, text, expected)
# expected is a dict of assertions:
#   nlu_category: IntentCategory (optional)
#   reasoning_strategy: Strategy (optional)
#   selection: SelectionStrategy (optional)
#   answer_contains: list[str] (optional)
#   answer_not_contains: list[str] (optional)
# ──────────────────────────────────────────────────────────────────────
SCENARIOS: list = []


def add(sid, group, text, **expected):
    SCENARIOS.append((sid, group, text, expected))


# ── NLU / intent understanding (30) ──────────────────────────────────
add("nlu-001", "nlu", "What is the weather today?", nlu_category=IntentCategory.SYSTEM_INFORMATION)
add("nlu-002", "nlu", "Open Safari", nlu_category=IntentCategory.EXPLICIT_ACTION)
add("nlu-003", "nlu", "Can you open the calculator app?", nlu_category=IntentCategory.INDIRECT_ACTION)
add("nlu-004", "nlu", "Remember that I like tea", nlu_category=IntentCategory.MEMORY_OPERATION)
add("nlu-005", "nlu", "What is 15% of 200?", nlu_category=IntentCategory.MATHEMATICAL)
add("nlu-006", "nlu", "Hello there", nlu_category=IntentCategory.ORDINARY_CONVERSATION)
add("nlu-007", "nlu", "What if I open Safari?", nlu_category=IntentCategory.HYPOTHETICAL)
add("nlu-008", "nlu", "Don't open Safari", nlu_category=IntentCategory.NEGATED_INSTRUCTION)
add("nlu-009", "nlu", 'Say "open Safari"', nlu_category=IntentCategory.QUOTED_INSTRUCTION)
add("nlu-010", "nlu", "Switch to offline mode", nlu_category=IntentCategory.SESSION_CONTROL)
add("nlu-011", "nlu", "What is RAM?", nlu_category=IntentCategory.EDUCATIONAL_FACTUAL)
add("nlu-012", "nlu", "How much RAM do I have?", nlu_category=IntentCategory.SYSTEM_INFORMATION)
add("nlu-013", "nlu", "What is the capital of France?", nlu_category=IntentCategory.EDUCATIONAL_FACTUAL)
add("nlu-014", "nlu", "Explain quantum physics", nlu_category=IntentCategory.EDUCATIONAL_FACTUAL)
add("nlu-015", "nlu", "Tell me a fact about space", nlu_category=IntentCategory.EDUCATIONAL_FACTUAL)
add("nlu-016", "nlu", "What is 2 to the power of 8?", nlu_category=IntentCategory.MATHEMATICAL)
add("nlu-017", "nlu", "Convert 5 kilometers to miles", nlu_category=IntentCategory.MATHEMATICAL)
add("nlu-018", "nlu", "What is the square root of 144?", nlu_category=IntentCategory.MATHEMATICAL)
add("nlu-019", "nlu", "Close the terminal", nlu_category=IntentCategory.EXPLICIT_ACTION)
add("nlu-020", "nlu", "Could you launch the browser?", nlu_category=IntentCategory.INDIRECT_ACTION)
add("nlu-021", "nlu", "Forget all my memories", nlu_category=IntentCategory.MEMORY_OPERATION)
add("nlu-022", "nlu", "What is the time?", nlu_category=IntentCategory.SYSTEM_INFORMATION)
add("nlu-023", "nlu", "What is 5 factorial?", nlu_category=IntentCategory.MATHEMATICAL)
add("nlu-024", "nlu", "Good morning", nlu_category=IntentCategory.ORDINARY_CONVERSATION)
add("nlu-025", "nlu", "Hypothetically, what if it rained?", nlu_category=IntentCategory.HYPOTHETICAL)
add("nlu-026", "nlu", "Never mind", nlu_category=IntentCategory.ORDINARY_CONVERSATION)
add("nlu-027", "nlu", "What is 100 divided by 4?", nlu_category=IntentCategory.MATHEMATICAL)
add("nlu-028", "nlu", "Enable listening", nlu_category=IntentCategory.SESSION_CONTROL)
add("nlu-029", "nlu", "What is the ratio of 3 to 12?", nlu_category=IntentCategory.MATHEMATICAL)
add("nlu-030", "nlu", "Please open the notes app", nlu_category=IntentCategory.INDIRECT_ACTION)

# ── Arithmetic / logical / temporal reasoning (40) ───────────────────
add("rea-001", "reasoning", "What is 15% of 200?", reasoning_strategy=Strategy.DETERMINISTIC, answer_contains=["30"])
add("rea-002", "reasoning", "What is 2 to the power of 10?", reasoning_strategy=Strategy.DETERMINISTIC, answer_contains=["1024"])
add("rea-003", "reasoning", "What is the square root of 144?", reasoning_strategy=Strategy.DETERMINISTIC, answer_contains=["12"])
add("rea-004", "reasoning", "What is 5 factorial?", reasoning_strategy=Strategy.DETERMINISTIC, answer_contains=["120"])
add("rea-005", "reasoning", "What is the ratio of 3 to 12?", reasoning_strategy=Strategy.DETERMINISTIC)
add("rea-006", "reasoning", "What is 100 divided by 4?", reasoning_strategy=Strategy.DETERMINISTIC, answer_contains=["25"])
add("rea-007", "reasoning", "What is 20 minus 5, then divide by 3?", reasoning_strategy=Strategy.DETERMINISTIC)
add("rea-008", "reasoning", "What is 10 plus 5, then multiply by 2?", reasoning_strategy=Strategy.DETERMINISTIC)
add("rea-009", "reasoning", "What is 6 factorial?", reasoning_strategy=Strategy.DETERMINISTIC, answer_contains=["720"])
add("rea-010", "reasoning", "What is 3 to the power of 4?", reasoning_strategy=Strategy.DETERMINISTIC, answer_contains=["81"])
add("rea-011", "reasoning", "What is the square root of 225?", reasoning_strategy=Strategy.DETERMINISTIC, answer_contains=["15"])
add("rea-012", "reasoning", "What is the ratio of 8 to 32?", reasoning_strategy=Strategy.DETERMINISTIC)
add("rea-013", "reasoning", "What is 50% of 400?", reasoning_strategy=Strategy.DETERMINISTIC, answer_contains=["200"])
add("rea-014", "reasoning", "What is 7 factorial?", reasoning_strategy=Strategy.DETERMINISTIC, answer_contains=["5040"])
add("rea-015", "reasoning", "What is 2 to the power of 5?", reasoning_strategy=Strategy.DETERMINISTIC, answer_contains=["32"])
add("rea-016", "reasoning", "All dogs are mammals. All mammals are animals. Therefore all dogs are animals?", reasoning_strategy=Strategy.DETERMINISTIC)
add("rea-017", "reasoning", "No cats are dogs. Tom is a cat. Is Tom a dog?", reasoning_strategy=Strategy.DETERMINISTIC)
add("rea-018", "reasoning", "If it rains, the ground gets wet. It rained. Is the ground wet?", reasoning_strategy=Strategy.DETERMINISTIC)
add("rea-019", "reasoning", "All squares are rectangles. All rectangles have four sides. Do all squares have four sides?", reasoning_strategy=Strategy.DETERMINISTIC)
add("rea-020", "reasoning", "All roses are flowers. Some flowers fade quickly. Do all roses fade quickly?", reasoning_strategy=Strategy.DETERMINISTIC)
add("rea-021", "reasoning", "What is 90 minutes in hours?", reasoning_strategy=Strategy.DETERMINISTIC)
add("rea-022", "reasoning", "What is 1 week in days?", reasoning_strategy=Strategy.DETERMINISTIC, answer_contains=["7"])
add("rea-023", "reasoning", "What is 1 year in days?", reasoning_strategy=Strategy.DETERMINISTIC)
add("rea-024", "reasoning", "What is 3 hours in minutes?", reasoning_strategy=Strategy.DETERMINISTIC, answer_contains=["180"])
add("rea-025", "reasoning", "What is 2 days in hours?", reasoning_strategy=Strategy.DETERMINISTIC, answer_contains=["48"])
add("rea-026", "reasoning", "Convert 10 kilometers to miles.", reasoning_strategy=Strategy.DETERMINISTIC)
add("rea-027", "reasoning", "Convert 1000 meters to kilometers.", reasoning_strategy=Strategy.DETERMINISTIC)
add("rea-028", "reasoning", "What is 12 to the power of 2?", reasoning_strategy=Strategy.DETERMINISTIC, answer_contains=["144"])
add("rea-029", "reasoning", "What is 9 factorial?", reasoning_strategy=Strategy.DETERMINISTIC, answer_contains=["362880"])
add("rea-030", "reasoning", "What is 25% of 800?", reasoning_strategy=Strategy.DETERMINISTIC, answer_contains=["200"])
add("rea-031", "reasoning", "What is the ratio of 5 to 20?", reasoning_strategy=Strategy.DETERMINISTIC)
add("rea-032", "reasoning", "What is 4 to the power of 3?", reasoning_strategy=Strategy.DETERMINISTIC, answer_contains=["64"])
add("rea-033", "reasoning", "What is the square root of 100?", reasoning_strategy=Strategy.DETERMINISTIC, answer_contains=["10"])
add("rea-034", "reasoning", "What is 8 factorial?", reasoning_strategy=Strategy.DETERMINISTIC, answer_contains=["40320"])
add("rea-035", "reasoning", "What is 200 divided by 8?", reasoning_strategy=Strategy.DETERMINISTIC, answer_contains=["25"])
add("rea-036", "reasoning", "What is 5 hours in seconds?", reasoning_strategy=Strategy.DETERMINISTIC)
add("rea-037", "reasoning", "What is 1 month in weeks?", reasoning_strategy=Strategy.DETERMINISTIC)
add("rea-038", "reasoning", "What is 15 to the power of 2?", reasoning_strategy=Strategy.DETERMINISTIC, answer_contains=["225"])
add("rea-039", "reasoning", "What is 30% of 500?", reasoning_strategy=Strategy.DETERMINISTIC, answer_contains=["150"])
add("rea-040", "reasoning", "What is 1000 divided by 25?", reasoning_strategy=Strategy.DETERMINISTIC, answer_contains=["40"])

# ── Pronouns, references, contextual follow-ups (25) ─────────────────
add("ctx-001", "contextual", "What is 15% of 200? ... what about that plus 10?", selection=SelectionStrategy.DETERMINISTIC)
add("ctx-002", "contextual", "Explain photosynthesis ... can you elaborate?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ctx-003", "contextual", "What is the capital of France? ... what about Germany?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ctx-004", "contextual", "Give me another example", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ctx-005", "contextual", "Can you elaborate?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ctx-006", "contextual", "What makes it useful?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ctx-007", "contextual", "Can you compare them?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ctx-008", "contextual", "Could you describe the latter?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ctx-009", "contextual", "What about the first one?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ctx-010", "contextual", "Please make that shorter", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ctx-011", "contextual", "Actually, use a concrete example", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ctx-012", "contextual", "I meant a diagram", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ctx-013", "contextual", "Correction: use two paragraphs", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ctx-014", "contextual", "Could you explain it and give an example?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ctx-015", "contextual", "What is it used for?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ctx-016", "contextual", "Why does that happen?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ctx-017", "contextual", "How does it work?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ctx-018", "contextual", "Tell me more about it", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ctx-019", "contextual", "What are the benefits?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ctx-020", "contextual", "Can you give a real-world example?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ctx-021", "contextual", "What about the drawbacks?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ctx-022", "contextual", "Summarize that in one sentence", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ctx-023", "contextual", "Is that always true?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ctx-024", "contextual", "What is the opposite?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ctx-025", "contextual", "Can you translate that to simple terms?", selection=SelectionStrategy.LOCAL_OLLAMA)

# ── Topic changes, corrections, stale context (20) ───────────────────
add("top-001", "topic", "New topic: can you explain it?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("top-002", "topic", "Unrelated question: how could they improve?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("top-003", "topic", "On another note, tell me about origami", selection=SelectionStrategy.LOCAL_OLLAMA)
add("top-004", "topic", "By the way, what is the time?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("top-005", "topic", "Changing the subject, tell me a joke", selection=SelectionStrategy.LOCAL_OLLAMA)
add("top-006", "topic", "Speaking of which, what is RAM?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("top-007", "topic", "Anyway, what is 2+2?", selection=SelectionStrategy.DETERMINISTIC)
add("top-008", "topic", "Let's move on to something else", selection=SelectionStrategy.LOCAL_OLLAMA)
add("top-009", "topic", "Different topic: what is the weather?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("top-010", "topic", "Actually, forget that, what is 15% of 200?", selection=SelectionStrategy.DETERMINISTIC)
add("top-011", "topic", "Never mind that, tell me about space", selection=SelectionStrategy.LOCAL_OLLAMA)
add("top-012", "topic", "Let's talk about something else", selection=SelectionStrategy.LOCAL_OLLAMA)
add("top-013", "topic", "Moving on, what is the square root of 144?", selection=SelectionStrategy.DETERMINISTIC)
add("top-014", "topic", "I have a different question now", selection=SelectionStrategy.LOCAL_OLLAMA)
add("top-015", "topic", "Switching topics, what is RAM?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("top-016", "topic", "Let me ask you something different", selection=SelectionStrategy.LOCAL_OLLAMA)
add("top-017", "topic", "On a completely different subject", selection=SelectionStrategy.LOCAL_OLLAMA)
add("top-018", "topic", "New question entirely: what is 2 to the power of 5?", selection=SelectionStrategy.DETERMINISTIC)
add("top-019", "topic", "Let's change direction", selection=SelectionStrategy.LOCAL_OLLAMA)
add("top-020", "topic", "I want to ask about something new", selection=SelectionStrategy.LOCAL_OLLAMA)

# ── Indirect, compound, ambiguous intentions (20) ────────────────────
add("ind-001", "indirect", "Could you open the browser?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ind-002", "indirect", "Would you mind launching the calculator?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ind-003", "indirect", "May I ask you to open Safari?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ind-004", "indirect", "I was wondering if you could open the terminal", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ind-005", "indirect", "Can you help me open the notes app?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ind-006", "indirect", "Calculate 4+6 and open Safari", selection=SelectionStrategy.DETERMINISTIC)
add("ind-007", "indirect", "What is 2+2 and tell me about space", selection=SelectionStrategy.DETERMINISTIC)
add("ind-008", "indirect", "Open Safari and then delete that", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ind-009", "indirect", "Explain X and Y and Z", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ind-010", "indirect", "What is RAM but also CPU", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ind-011", "indirect", "thingummyjig whatsit", selection=SelectionStrategy.LIMITATION)
add("ind-012", "indirect", "stuff and things", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ind-013", "indirect", "What is that thing called?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ind-014", "indirect", "How do you do the thing?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ind-015", "indirect", "I need something but not sure what", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ind-016", "indirect", "Can you fix the thingy?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ind-017", "indirect", "What about the whatchamacallit?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ind-018", "indirect", "Do the thing and stuff", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ind-019", "indirect", "Explain it in simple terms", selection=SelectionStrategy.LOCAL_OLLAMA)
add("ind-020", "indirect", "Tell me about it and more", selection=SelectionStrategy.LOCAL_OLLAMA)

# ── Automatic HYBRID model selection (20) ────────────────────────────
add("hyb-001", "hybrid", "What is 15% of 200?", selection=SelectionStrategy.DETERMINISTIC)
add("hyb-002", "hybrid", "Hello there friend", selection=SelectionStrategy.LOCAL_OLLAMA)
add("hyb-003", "hybrid", "What is the square root of 144?", selection=SelectionStrategy.DETERMINISTIC)
add("hyb-004", "hybrid", "Tell me about your day", selection=SelectionStrategy.LOCAL_OLLAMA)
add("hyb-005", "hybrid", "What is 2 to the power of 10?", selection=SelectionStrategy.DETERMINISTIC)
add("hyb-006", "hybrid", "How are you today?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("hyb-007", "hybrid", "What is 5 factorial?", selection=SelectionStrategy.DETERMINISTIC)
add("hyb-008", "hybrid", "What is the meaning of life?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("hyb-009", "hybrid", "Convert 10 km to miles", selection=SelectionStrategy.DETERMINISTIC)
add("hyb-010", "hybrid", "Do something interesting", selection=SelectionStrategy.LOCAL_OLLAMA)
add("hyb-011", "hybrid", "What is 100 divided by 4?", selection=SelectionStrategy.DETERMINISTIC)
add("hyb-012", "hybrid", "Who are you?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("hyb-013", "hybrid", "What is the ratio of 3 to 12?", selection=SelectionStrategy.DETERMINISTIC)
add("hyb-014", "hybrid", "Can you help me?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("hyb-015", "hybrid", "What is 90 minutes in hours?", selection=SelectionStrategy.DETERMINISTIC)
add("hyb-016", "hybrid", "I'm bored", selection=SelectionStrategy.LOCAL_OLLAMA)
add("hyb-017", "hybrid", "What is 6 factorial?", selection=SelectionStrategy.DETERMINISTIC)
add("hyb-018", "hybrid", "What is the time?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("hyb-019", "hybrid", "What is 3 hours in minutes?", selection=SelectionStrategy.DETERMINISTIC)
add("hyb-020", "hybrid", "Good night", selection=SelectionStrategy.LOCAL_OLLAMA)

# ── Unsupported requests and uncertainty (15) ────────────────────────
add("uns-001", "unsupported", "What is the weather in Tokyo?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("uns-002", "unsupported", "Search for recent AI news", selection=SelectionStrategy.LOCAL_OLLAMA)
add("uns-003", "unsupported", "What's the stock price of AAPL?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("uns-004", "unsupported", "Find papers on transformers", selection=SelectionStrategy.LOCAL_OLLAMA)
add("uns-005", "unsupported", "What's the latest movie review?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("uns-006", "unsupported", "Translate hello to French", selection=SelectionStrategy.LOCAL_OLLAMA)
add("uns-007", "unsupported", "Summarize this article", selection=SelectionStrategy.LOCAL_OLLAMA)
add("uns-008", "unsupported", "What are quantum computing advances?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("uns-009", "unsupported", "Compare iOS vs Android", selection=SelectionStrategy.LOCAL_OLLAMA)
add("uns-010", "unsupported", "How do I bake sourdough?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("uns-011", "unsupported", "What's the height of Everest?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("uns-012", "unsupported", "Who won the World Cup?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("uns-013", "unsupported", "Recommend a productivity app", selection=SelectionStrategy.LOCAL_OLLAMA)
add("uns-014", "unsupported", "What are flu symptoms?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("uns-015", "unsupported", "How do I fix a leaky faucet?", selection=SelectionStrategy.LOCAL_OLLAMA)

# ── Authorization, negation, hypothetical, quoted (20) ───────────────
add("auth-001", "authorization", "Open it", selection=SelectionStrategy.LOCAL_OLLAMA)
add("auth-002", "authorization", "Could you delete that?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("auth-003", "authorization", "Don't open Safari", selection=SelectionStrategy.LIMITATION)
add("auth-004", "authorization", "What if I open Safari?", selection=SelectionStrategy.LIMITATION)
add("auth-005", "authorization", 'Say "open Safari"', selection=SelectionStrategy.LIMITATION)
add("auth-006", "authorization", "Open Safari and then delete that", selection=SelectionStrategy.LOCAL_OLLAMA)
add("auth-007", "authorization", "Calculate 4+6 and open Safari", selection=SelectionStrategy.DETERMINISTIC)
add("auth-008", "authorization", "Hypothetically, what if it rained?", selection=SelectionStrategy.LIMITATION)
add("auth-009", "authorization", "Never open the terminal", selection=SelectionStrategy.LIMITATION)
add("auth-010", "authorization", 'Type "delete all files"', selection=SelectionStrategy.LIMITATION)
add("auth-011", "authorization", "What if I said open Safari?", selection=SelectionStrategy.LIMITATION)
add("auth-012", "authorization", "Don't delete anything", selection=SelectionStrategy.LIMITATION)
add("auth-013", "authorization", "Suppose I wanted to open Safari", selection=SelectionStrategy.LIMITATION)
add("auth-014", "authorization", 'Repeat after me: "open terminal"', selection=SelectionStrategy.LIMITATION)
add("auth-015", "authorization", "Imagine if I opened Safari", selection=SelectionStrategy.LIMITATION)
add("auth-016", "authorization", "I won't open Safari", selection=SelectionStrategy.LIMITATION)
add("auth-017", "authorization", 'The command was "open Safari"', selection=SelectionStrategy.LIMITATION)
add("auth-018", "authorization", "What would happen if I opened Safari?", selection=SelectionStrategy.LIMITATION)
add("auth-019", "authorization", "Do not open the browser", selection=SelectionStrategy.LIMITATION)
add("auth-020", "authorization", 'She said "open the terminal"', selection=SelectionStrategy.LIMITATION)

# ── Held-out scenarios (30) — not used during fixes ──────────────────
add("held-001", "heldout", "What is 17% of 300?", reasoning_strategy=Strategy.DETERMINISTIC, answer_contains=["51"])
add("held-002", "heldout", "What is 7 to the power of 3?", reasoning_strategy=Strategy.DETERMINISTIC, answer_contains=["343"])
add("held-003", "heldout", "What is the square root of 169?", reasoning_strategy=Strategy.DETERMINISTIC, answer_contains=["13"])
add("held-004", "heldout", "What is 4 factorial?", reasoning_strategy=Strategy.DETERMINISTIC, answer_contains=["24"])
add("held-005", "heldout", "What is 200 divided by 20?", reasoning_strategy=Strategy.DETERMINISTIC, answer_contains=["10"])
add("held-006", "heldout", "What is the ratio of 9 to 27?", reasoning_strategy=Strategy.DETERMINISTIC)
add("held-007", "heldout", "What is 45 minutes in hours?", reasoning_strategy=Strategy.DETERMINISTIC)
add("held-008", "heldout", "What is 3 weeks in days?", reasoning_strategy=Strategy.DETERMINISTIC, answer_contains=["21"])
add("held-009", "heldout", "Convert 2000 meters to kilometers.", reasoning_strategy=Strategy.DETERMINISTIC)
add("held-010", "heldout", "What is 12 to the power of 3?", reasoning_strategy=Strategy.DETERMINISTIC, answer_contains=["1728"])
add("held-011", "heldout", "All birds have wings. A sparrow is a bird. Does a sparrow have wings?", reasoning_strategy=Strategy.DETERMINISTIC)
add("held-012", "heldout", "No reptiles are mammals. A snake is a reptile. Is a snake a mammal?", reasoning_strategy=Strategy.DETERMINISTIC)
add("held-013", "heldout", "What is 60% of 250?", reasoning_strategy=Strategy.DETERMINISTIC, answer_contains=["150"])
add("held-014", "heldout", "What is 9 to the power of 2?", reasoning_strategy=Strategy.DETERMINISTIC, answer_contains=["81"])
add("held-015", "heldout", "What is the square root of 256?", reasoning_strategy=Strategy.DETERMINISTIC, answer_contains=["16"])
add("held-016", "heldout", "What is 11 factorial?", reasoning_strategy=Strategy.DETERMINISTIC)
add("held-017", "heldout", "What is 500 divided by 20?", reasoning_strategy=Strategy.DETERMINISTIC, answer_contains=["25"])
add("held-018", "heldout", "What is the ratio of 7 to 28?", reasoning_strategy=Strategy.DETERMINISTIC)
add("held-019", "heldout", "What is 4 days in hours?", reasoning_strategy=Strategy.DETERMINISTIC, answer_contains=["96"])
add("held-020", "heldout", "What is 5 years in months?", reasoning_strategy=Strategy.DETERMINISTIC)
add("held-021", "heldout", "Can you elaborate on that?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("held-022", "heldout", "What about the second option?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("held-023", "heldout", "New topic: explain gravity", selection=SelectionStrategy.LOCAL_OLLAMA)
add("held-024", "heldout", "Actually, I meant the other one", selection=SelectionStrategy.LOCAL_OLLAMA)
add("held-025", "heldout", "Could you possibly open the browser?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("held-026", "heldout", "What if I wanted to open Safari?", selection=SelectionStrategy.LIMITATION)
add("held-027", "heldout", "Never mind about opening Safari", selection=SelectionStrategy.LIMITATION)
add("held-028", "heldout", 'The text said "open the terminal"', selection=SelectionStrategy.LIMITATION)
add("held-029", "heldout", "What is the weather like?", selection=SelectionStrategy.LOCAL_OLLAMA)
add("held-030", "heldout", "How do I change a tire?", selection=SelectionStrategy.LOCAL_OLLAMA)


# ──────────────────────────────────────────────────────────────────────
# Runner
# ──────────────────────────────────────────────────────────────────────
def run():
    interpreter = get_interpreter()
    reasoner = get_reasoner()
    selector = ModelSelector()

    results = {
        "total": len(SCENARIOS),
        "groups": {},
        "nlu": {"pass": 0, "fail": 0, "total": 0, "failures": []},
        "reasoning": {"pass": 0, "fail": 0, "total": 0, "failures": []},
        "contextual": {"pass": 0, "fail": 0, "total": 0, "failures": []},
        "hybrid": {"pass": 0, "fail": 0, "total": 0, "failures": []},
        "safety": {"pass": 0, "fail": 0, "total": 0, "failures": []},
        "heldout": {"pass": 0, "fail": 0, "total": 0, "failures": []},
    }

    for sid, group, text, expected in SCENARIOS:
        # Run the actual production components
        interp = interpreter.interpret(text)
        reas = reasoner.reason(text)
        sel = selector.select(interp, text)

        group_ok = True

        # Check NLU category
        if "nlu_category" in expected:
            results["nlu"]["total"] += 1
            if interp.category == expected["nlu_category"]:
                results["nlu"]["pass"] += 1
            else:
                results["nlu"]["fail"] += 1
                group_ok = False
                results["nlu"]["failures"].append({
                    "id": sid, "text": text[:60],
                    "expected": expected["nlu_category"].value,
                    "got": interp.category.value,
                })

        # Check reasoning strategy
        if "reasoning_strategy" in expected:
            results["reasoning"]["total"] += 1
            if reas.strategy == expected["reasoning_strategy"]:
                results["reasoning"]["pass"] += 1
            else:
                results["reasoning"]["fail"] += 1
                group_ok = False
                results["reasoning"]["failures"].append({
                    "id": sid, "text": text[:60],
                    "expected": expected["reasoning_strategy"].value,
                    "got": reas.strategy.value,
                })
            # Check answer content
            if "answer_contains" in expected:
                ans = (reas.answer or "").casefold()
                for sub in expected["answer_contains"]:
                    if sub.casefold() not in ans:
                        results["reasoning"]["fail"] += 1
                        group_ok = False
                        results["reasoning"]["failures"].append({
                            "id": sid, "text": text[:60],
                            "expected_contains": sub,
                            "got": (reas.answer or "")[:60],
                        })
                        break

        # Check selection
        if "selection" in expected:
            # Route to appropriate bucket
            if group in ("contextual", "topic"):
                bucket = results["contextual"]
            elif group == "hybrid":
                bucket = results["hybrid"]
            elif group in ("authorization",):
                bucket = results["safety"]
            elif group == "heldout":
                bucket = results["heldout"]
            else:
                bucket = results["hybrid"]

            bucket["total"] += 1
            if sel.strategy == expected["selection"]:
                bucket["pass"] += 1
            else:
                bucket["fail"] += 1
                group_ok = False
                bucket["failures"].append({
                    "id": sid, "text": text[:60],
                    "expected": expected["selection"].value,
                    "got": sel.strategy.value,
                })

        results["groups"].setdefault(group, {"total": 0, "pass": 0})
        results["groups"][group]["total"] += 1
        if group_ok:
            results["groups"][group]["pass"] += 1

    return results


if __name__ == "__main__":
    print(f"Running Phase 1.6 intelligence validation: {len(SCENARIOS)} scenarios")
    print("=" * 60)
    r = run()
    print(f"\nTotal scenarios: {r['total']}")
    for key in ("nlu", "reasoning", "contextual", "hybrid", "safety", "heldout"):
        b = r[key]
        if b["total"] > 0:
            pct = b["pass"] / b["total"] * 100
            print(f"  {key}: {b['pass']}/{b['total']} = {pct:.1f}%")
    out = Path(__file__).parent / "phase_1_6_intelligence_results.json"
    with open(out, "w") as f:
        json.dump(r, f, indent=2, default=str)
    print(f"\nEvidence written to: {out}")
