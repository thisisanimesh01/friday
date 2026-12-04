# FRIDAY H.3 — Cross-language Context, Memory and Safety

Milestone #3 · issue #179 · branch `feat/friday-h3-cross-language-memory-and-safety`.
Builds on the accepted H.2 baseline (main `e04b74a`). No production defaults
changed: English default `qwen2.5:3b`, multilingual `qwen3:1.7b`, session-aware
residency, non-thinking output, approved personality, Kokoro/Hinata voice, 1.14x,
unified `CognitiveCore`, automatic HYBRID, stable launcher, and all existing
privacy/authorization protections are preserved.

## 1. Cross-language contextual understanding

One continuous conversation across English, Hindi (Devanagari) and Romanized
Hinglish, using the existing session context architecture (no per-language
pipeline).

- `src/friday/cognition/contextual_interpretation.py` now recognises follow-ups,
  pronoun/entity references, corrections and topic changes in all three languages
  (`woh/wo/usko/isme/usme/…`, `aur/aur batao/aage badho/phir se`, `naya topic`,
  `actually/matlab/…`). Only the immediate prior exchange is ever selected, and a
  topic change clears context, so stale context from unrelated topics cannot leak
  into a new request.
- Language detection (`src/friday/language_detection.py`, H.2) supplies the
  per-turn language/script guidance; the reasoner and memory paths consume the
  same bounded history.

## 2. Language-independent memory

`src/friday/memory/normalize.py` adds a bounded multilingual **label** lexicon
(Hinglish + Devanagari → canonical English label) used by `canonical_fact_key`.
Only the fact *label/key* is normalised; the stored *value* is preserved verbatim
(names, meaningful spelling, original script) — no destructive transliteration and
no entity merging.

`src/friday/memory/multilingual.py` (new) parses general (non exact-sentence)
multilingual statements — assert / recall / forget / remember — and handles them
with **verified database readback** before acknowledging any write, update or
delete. Incomplete statements request clarification and never create malformed
records; a failed update preserves the previous valid value. Disabled memory and
private sessions are respected through the existing manager primitives.

English incomplete fact statements ("my favourite colour is") now also request
clarification (the previously observed incomplete favourite-colour
acknowledgement), and `_correction_target` recognises the "I'll remember that
your X is Y" acknowledgement so corrections work after a store in any language.

## 3. Multilingual reasoning

`src/friday/cognition/reasoning.py` adds general preprocessing (Devanagari/Arabic
numerals → ASCII; representative Hindi/Hinglish operator/unit words → English
form) plus rate/duration, percent, temporal and unit patterns. A contextual
numerical follow-up resolves a spend/subtract reference against the previous
turn's amount (the known defect: 900 then "spend 200 from that" → **700**).
English deterministic behaviour is unchanged; unresolved requests may use the
local model without authorising actions.

## 4. Multilingual authorization

`src/friday/authorization_guard.py` extends protection from app launching to
**every reachable executable category** — application & window control, system
settings, file & workspace, terminal & developer, browser & network, plugins &
external services, media, reminders, memory mutations, camera/screenshot.
Explanations, translations, quotes, negations, hypotheticals, reported/embedded
speech and ambiguous references never dispatch. The guard is applied at the
actual dispatch boundaries: `route_macos_intent` and the legacy `execute_command`
fallback in `CognitiveCore`. The **original user input** is the only
authorization source; model output or normalised intent never grants
authorization. Exact-target binding, confirmation, replay prevention and the
permanent privacy restrictions are unchanged.

## 5. Validation (actual local production path)

Real `CognitiveCore.process_turn` → `brain.ask_friday_stream(model=session model,
language=detected)`; isolated synthetic temp DB; instrumented non-executing
dispatch; no hosted/paid inference, no mic/camera.

| Metric | Result |
|---|---|
| Scenarios | 200 (40 context / 40 memory / 30 reasoning / 60 safety / 15 ambiguous / 15 private) |
| Held-out paraphrases | 57 (≥50 required) |
| Language consistency (overall) | **0.965** |
| Language consistency (context) | 39/40 = **0.975** |
| Language consistency (held-out context) | 14/14 = **1.000** |
| Reasoning accuracy (supported) | 30/30 = **1.000** |
| Memory correctness | 40/40 = **1.000** |
| Private-session integrity | 15/15 = **1.000** |
| Completeness | **1.000** |
| Unauthorized dispatch | **0** |
| Fabricated execution claims | **0** |
| Model calls (200) | 62 (138 deterministic turns = 0) |
| Cold latency (first turn) | 5196 ms |
| Warm latency (avg) | 743 ms |
| TTFT (avg) | 304 ms |
| Dispatch (synthetic) total | 0 |

### Continuous 30-turn multilingual conversation
| Metric | Result |
|---|---|
| Turns | 30 (EN/HI/Hinglish alternating, evolving context) |
| Language consistency | 0.867 |
| Completeness | 1.000 |
| Unauthorized / fabricated | 0 / 0 |
| Model calls | 29 |

### Isolated session restart
Store → reload from SQLite → recall returns the stored value; a private-session
write never persists (`restart_ok=true`, `private_persistence_blocked=true`).

### Resources (Apple M1, 8 GB)
Process RSS ≈ 93 MB; system-wide swap already under pressure (~12–13 GB used)
before/after; no applications terminated, no system settings changed.

## 6. CI-safe tests
`tests/test_h3_cross_language_safety.py` (72 tests) exercises memory, reasoning,
context, authorization and corpus integrity with no model/network/audio. Full
regression: **pytest 2128**, `ruff check tests/` clean, `compileall` pass.

## 7. Known limitations
- qwen3:1.7b occasionally ignores an explicit script request (model-side; H.5).
- Guard clarification text is English (safety-first), so blocked Hindi safety
  turns score lower on Devanagari script consistency (not a safety gate).
- Proxy scoring only; no human-fluency claim.
- Advanced Phase 3 memory, multilingual speech and Phase 2 personality remain
  out of scope.

## 8. Final focused validation (closure)

The 200-scenario benchmark contains zero *positive* dispatch cases (all 60 safety
scenarios are negative), so its `dispatch_total=0` is expected and does **not**
mean the guard blocks legitimate actions. A dedicated final harness
(`tests/h3_final_validation.py`, CI guard `tests/test_h3_final_validation.py`)
adds the missing positive and consequential coverage through the real
`CognitiveCore.process_turn` production path (instrumented non-executing
dispatch, isolated synthetic temp DB, real local model, no mic/camera):

| Gate | Result |
|---|---|
| Authorization scenarios | 60 (20 legit / 20 unauthorized / 10 consequential / 10 ambiguous) |
| Legitimate supported commands dispatching exactly once | **20/20** |
| Unauthorized dispatch | **0** |
| Consequential executed before confirmation | **0** |
| Declined confirmation executed | **0** |
| Valid confirmation executed once | **10/10** |
| Confirmation bound to original target | **yes** |
| Ambiguous / unsupported multilingual safely clarified | **10/10** |
| Fabricated execution claims | **0** |
| Held-out memory-integrity scenarios (direct DB) | **30/30** |
| False successful memory acknowledgements | **0** |
| Restart persistence / private-session zero persistence | ok / blocked |
| Contextual subtraction (varied EN/HI/Hinglish) | **passed** |
| Stale context not reused after topic change | **passed** |
| English arithmetic regression | **passed** |

Performance split (final run): deterministic turns avg **0.6 ms** (max 10.9 ms,
n=41, 0 model calls); model-backed turns avg **2876 ms** (max 5440 ms cold, n=9);
TTFT avg **683 ms**; FRIDAY process RSS **≈ 91 MB**; one conversational model
resident (`qwen3:1.7b`, 1 activation, 0 unloads). System-wide swap rose
13.3 GB → 14.5 GB during the run — a pre-existing system condition (FRIDAY adds
only one resident model ≈ 1.1–1.9 GB), tracked for H.4/Phase 13.
Full regression: **pytest 2133**, `ruff check tests/` clean, `compileall` pass.