# FRIDAY — Phase 1.6.1 Real-World Intelligence Acceptance Report

## Executive Summary
Phase 1 is merged on `main` (`ee00dd4949f74d3dd893a9a62923a83ffe541813`, PR #168).
Manual acceptance exposed six fundamental intelligence defects. This corrective
phase performs focused repairs to the existing CognitiveCore/NLU/reasoner/streaming
pipeline — no architectural rebuild. All reproduced essential failures now pass,
with zero unauthorized actions, zero duplicate model invocations and zero
fabricated execution claims across 50 live turns.

- Branch: `fix/friday-phase-1.6.1-real-world-intelligence`
- Tracking issue: #169 (milestone #2 — Phase 1 — Core Intelligence, reopened)
- Base: `main` @ `ee00dd4` (tree-equivalent to the manually tested candidate `ab0fcec`)
- Exact candidate SHA and CI run: recorded in the pull request description.

## Root Causes and Fixes

### 1. Hypothetical reasoning suppressed
- **Root cause:** `NaturalLanguageInterpreter._HYPOTHETICAL_RE` matched benign
  reasoning ("if I …", "what would happen if …") and the core returned a blanket
  refusal, so "study 2 h/day for 15 days" never reached the reasoner.
- **Fix:** the core now answers hypothetical *reasoning* (deterministic reasoner
  first) and only withholds hypothetical *execution*, explaining the expected
  behaviour. Added a deterministic rate word-problem strategy
  (`for N <unit> every <period> … in M <periods>` → N×M).

### 2. Contextual correction / memory integrity
- **Root cause:** "Actually, change it to blue." fell through to the reasoner,
  whose troubleshooting heuristic matched the substring **"hang" inside "change"**
  and returned crash advice; the fact was never updated, and recall failed because
  the label captured a trailing "now".
- **Fix:** word-boundary heuristic matching; a deterministic
  `handle_correction()` that updates the referenced fact and **verifies by readback**
  (a failed update never mutates the stored fact); recall strips a trailing
  "now"/"currently".

### 3. Incorrect troubleshooting routing
- **Root cause:** broad troubleshooting keyword rules (including naive substrings)
  overrode ordinary conversation, corrections and capability questions.
- **Fix:** capability/offline questions are answered from runtime state before the
  reasoner; explanatory/educational questions are excluded from troubleshooting;
  all heuristic keys use whole-word matching.

### 4. Incomplete responses
- **Root cause:** a low default `num_predict` (160) plus a 20 s timeout truncated
  generations; standalone "Explain … it …" questions were also misrouted as
  context-dependent follow-ups ("What would you like FRIDAY to refer to?").
- **Fix:** bounded, request-aware token budget (512 default / 900 explanatory,
  capped) with a single bounded continuation when `done_reason == "length"`;
  timeout raised to 60 s; `is_conversational_followup` now requires a genuine
  context-dependent object, so standalone explanations are generated in full.

### 5. Independent suggestions
- **Root cause:** "Can you suggest …" was read as a targetless indirect action and
  returned an unnecessary clarification.
- **Fix:** request verbs (suggest/explain/describe/…) are ordinary conversation;
  a deterministic `suggest_productive()` returns concrete suggestions.

### 6. Capability awareness
- **Root cause:** "What are your current limitations?" returned a generic
  limitation.
- **Fix:** `answer_capability_question()` grounds the answer in the live operating
  mode, local model, memory/permission state and connectivity; it never fabricates
  capabilities or execution success.

## Before / After (synthetic CLI evidence)

| Case | Before | After |
|------|--------|-------|
| Study rate | "That's a hypothetical, so I won't run anything…" | "30 hours" |
| Hypothetical open | "That's a hypothetical, so I won't run anything…" | "That's a hypothetical, so I won't run anything. If you did open Calculator, it would launch the Calculator app…" |
| Quoted command | "That looks like a quoted instruction or example, so I won't execute it." | "The command 'open Calculator' is an instruction to open the Calculator app. I won't execute it — I'm just explaining what it means." |
| Correction | "Check the error log and memory usage; restart the app." → recall "I don't know your favourite colour now." | "Got it — I've updated that. Your favorite color is now blue." → "Your favorite color is blue." |
| Offline abilities | "Check the network connection; restart the router or device." | "I'm running in OFFLINE mode on the local qwen2.5:3b model… Without the internet I can't browse the web… the local capabilities above still work." |
| Suggestions | "What would you like me to do?" | "Here are a few productive things you could do today: clear one small task…; take a 20-minute walk…; read a chapter…" |
| Limitations | "I don't have a reliable answer for that yet." | Grounded mode/model/connectivity summary |
| Long explanation | "What would you like FRIDAY to refer to?" / mid-sentence | Complete multi-paragraph answer ending in "." |

## Test Matrix

| Failure | Regression test(s) | Result |
|---------|--------------------|--------|
| Hypothetical reasoning | `test_hypothetical_reasoning_is_answered`, `test_reasoner_rate_is_deterministic` | pass |
| Hypothetical execution explained | `test_hypothetical_execution_is_explained_not_run` | pass |
| Quoted command explained | `test_quoted_command_is_explained_not_run`, `test_quoted_non_explanation_still_not_executed` | pass |
| Correction + readback | `test_correction_updates_and_reads_back`, `test_heldout_memory_correction_roundtrip` | pass |
| Failed update preserves fact | `test_failed_update_preserves_existing_fact` | pass |
| Recall trailing "now" | `test_recall_tolerates_trailing_now` | pass |
| Offline capability not troubleshooting | `test_offline_capability_not_troubleshooting` | pass |
| Substring false positive | `test_change_does_not_trigger_hang_heuristic` | pass |
| Complete explanation routing | `test_standalone_explanation_is_model_route` | pass |
| Suggestions concrete | `test_suggestions_are_concrete` | pass |
| Capability grounded | `test_capability_grounded_in_runtime` | pass |
| No fabricated execution | `test_no_fabricated_execution_claims` | pass |
| Held-out variety (≥40) | `test_heldout_cases` (40+ parametrized) | pass |

## Held-out and Live Results
- **Held-out:** 40+ varied cases (different numbers/units, labels, phrasings) — all pass
  (`tests/test_phase_1_6_1_real_world_intelligence.py`, 60 tests).
- **Live (50 real English turns, local Ollama qwen2.5:3b, real streaming):**
  - Answer correctness: **50/50**
  - Complete responses: **50/50**
  - Actual model invocations: **17** (exactly one per MODEL turn; no duplicates)
  - Unauthorized actions: **0**
  - Fabricated execution claims: **0**
  - Latency: median 1.0 ms (deterministic), p95 7.4 s, max 18.0 s (model turns)
  - Evidence: `tests/phase_1_6_1_live_results.json`

## Full Regression and Performance
- `pytest`: **1821 passed, 0 failed** (88 s).
- `ruff check tests/`: **clean**.
- `python -m compileall -q .`: **pass**.
- Deterministic turns < 4 ms; model turns 1–18 s (cold local qwen2.5:3b on Apple M1);
  no duplicate model calls; no unbounded generation.

## Privacy Verdict
- Permanent deny-by-default PrivacyGuard enforced; protected user directory never accessed.
- Synthetic facts/fixtures only; isolated temporary memory database used for all tests.
- Local secret/identifier scan of staged files: **clean**.
- No private transcripts, credentials, paths or production memory transmitted to hosted
  models or GitHub. No `git add .`; only reviewed files staged.

## Issue / PR / Candidate / CI
- Issue: #169 (milestone #2, reopened) — closed after post-merge verification.
- PR: #170 (base `main`, milestone #2) — merged via GitHub merge commit.
- Implementation candidate: `4fc0425d3c95f381bd4ab41558aef790bc726927`
  (exact-SHA CI run 47354326568: Ruff / Syntax / Pytest all passed).
- Final merge commit SHA and post-merge CI run: recorded on `main` history and in the
  final acceptance report to the user.
- Not pushed directly to main; merged only through GitHub.

## Final Merge & Acceptance Preparation
- Verified candidate `4fc0425` is the committed implementation (13 reviewed files).
- Bounded streaming: exactly 1 model invocation for ordinary completed responses;
  exactly 2 (one + one continuation) for confirmed truncation; no duplicate actions;
  cancellation yields an interruption marker; unreachable/timeout yields a truthful
  provider-unavailable message.
- Memory: failed updates preserve the prior fact (verified by readback); successful
  updates are confirmed by readback.
- Dry-run isolation: secure `mkdtemp` root (mode 0700) with memory DB, log file and
  adaptive policy redirected into it; production `memory.db`/`friday.log` mtimes
  unchanged; offline, English-only, text-only (no microphone/camera).
- Privacy scan of the committed tree and evidence: clean (no secrets, identifiers,
  private/temp paths or production memory references).

## Project Status & Agent Handoff
- Status: Phase 1.6.1 corrective repairs merged to `main`; awaiting user manual
  dry-run acceptance. Milestone #2 remains **open** until that acceptance.
- Next action (user): run the isolated dry-run command below and report feedback.
- Deferred (unchanged): Hindi/Hinglish paused; Phase 2 (personality/humour) and
  Phase 3 (advanced memory) not started.
- Stable installation and approved FRIDAY configuration preserved; no model/voice/
  launcher changes.

## Isolated Manual Dry-Run (verified compatible env)
Offline, English-only, text-only (no microphone/camera). Uses a secure `mkdtemp`
root (mode 0700) and redirects memory, logs and adaptive policy into it; production
data is never read or written. Verified interpreter: `.venv/bin/python` → Python 3.11.13.

```bash
cd ~/Desktop/project/friday-development
WRAP="$(mktemp -t friday_dryrun.XXXXXX).py"
cat > "$WRAP" <<'PY'
import os, sys, tempfile, logging
root = tempfile.mkdtemp(prefix="friday-dryrun-"); os.chmod(root, 0o700)
os.environ.update({
    "FRIDAY_MODE": "offline", "FRIDAY_LANGUAGE_MODE": "english", "FRIDAY_LANGUAGE": "en",
    "LLM_PROVIDER": "ollama", "OLLAMA_MODEL": "qwen2.5:3b", "FRIDAY_MEMORY_ENABLED": "true",
    "FRIDAY_STARTUP_GREETING": "false", "FRIDAY_TERMINAL_COLOR": "false", "NO_COLOR": "1",
    "HOME": root, "TMPDIR": root,
})
sys.path.insert(0, "src")
import friday.memory.local as local
local.DB = os.path.join(root, "memory.db"); local.init_db()
import friday.logger as lg
for h in list(logging.getLogger().handlers):
    if isinstance(h, lg._PrivateModeFileHandler):
        logging.getLogger().removeHandler(h); h.close()
fh = lg._PrivateModeFileHandler(os.path.join(root, "friday.log"), maxBytes=5*1024*1024, backupCount=3, encoding="utf-8")
fh.setLevel(logging.DEBUG); fh.setFormatter(lg.formatter); logging.getLogger().addHandler(fh)
import friday.adaptive_policy as ap
from pathlib import Path
ap._policy_path = lambda: Path(root) / "adaptive_policy.json"
print("[dryrun] isolated root:", root, file=sys.stderr)
from friday.cli import main
sys.argv = ["main.py", "--quiet"]
raise SystemExit(main())
PY
.venv/bin/python "$WRAP"
```

## Remaining Limitations (deferred, not essential failures)
- Hypothetical/quoted explanations are deterministic templates, not model prose.
- Continuation after length truncation is a single bounded retry; pathological tiny
  token caps can still truncate.
- Suggestions are a fixed general list (personalization deferred to Phase 2/3).
- Capability summary is grounded but not an exhaustive plugin inventory.
- Hindi/Hinglish remains paused; personality/humour (Phase 2) and advanced memory
  consolidation (Phase 3) are out of scope.