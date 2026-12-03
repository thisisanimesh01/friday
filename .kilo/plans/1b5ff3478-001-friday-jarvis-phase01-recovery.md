# FRIDAY — Jarvis Vision | Phase 0.1 Recovery & Baseline Plan

## Context (why this work)
The user wants FRIDAY to be an intelligent, human-like companion (Jarvis/Tony Stark
inspired), not a robotic command executor. The current candidate branch
`fix/codex-friday-complete-reliability` (worktree `/private/tmp/friday-codex-repair-b83ec57`,
HEAD `2c42277`) carries **13 uncommitted modified files** of in-progress reliability
repairs. The user considers the **October** implementation (`friday-october-2026`, commit
`6a04e96`) more natural/intelligent. Phase 0.1 = recover the existing work, verify/repair
the inherited changes, establish a trustworthy October-vs-current baseline, and prepare
permanent continuity — **without** rewriting architecture or starting Phase 0.2.

## Scope decision (resolved with user)
"Permanently protected personal Desktop folder" = **non-project personal data** on the
Desktop. The FRIDAY project subfolders `~/Desktop/project/friday`, `.../friday-october`,
and the migration target `.../friday-development` are **in-scope** (read/migrate allowed).
All other Desktop personal content/metadata/references remain off-limits.

## Hard constraints (must hold throughout)
- Preserve all 13 uncommitted changes. No reset/discard/overwrite/blind commit.
- Continue existing issue **#149** and draft PR **#150**. No new branch/PR. Keep PR draft. No auto-merge.
- Preserve: terminal-only interaction, original startup animation, Kokoro-82M ONNX,
  approved Hinata-inspired voice, voice speed exactly **1.14×**, local STT, privacy protections,
  original approved personality prompt (`src/friday/personality/prompts.py`).
- No hardcoded conversational replies. No tool-execution-over-understanding. No unrelated
  features / architectural rewrites. Small local model not assumed best for every task.
- Security: synthetic privacy fixtures only; no production memory/credentials/secrets;
  camera/screenshot need explicit single-use auth; no Full Disk Access / priv-esc;
  do not modify stable install, October install, or global launcher; no sensitive data to
  hosted providers or public reports.
- Do **not** claim physical microphone acceptance without real hardware. Do **not** begin Phase 0.2.

---

## Task 1 — Recover existing work (read-only first)
1. Confirm no other agent is editing the worktree: re-check `git status`, `git worktree list`,
   reflog, stash. (Observed: only this worktree holds these 13 edits; a separate detached
   kilo pool worktree exists at `.../thunder-chord` on `b83ec57` — unrelated, leave untouched.)
2. Record starting SHA `2c42277`; snapshot `git diff` to a safe temp path for reference.
3. No checkpoint report files (codex/hermes) exist by name; the "checkpoint" is the diff itself.
4. Treat the 13-file diff as the authoritative in-progress state. Do not commit until verified.

## Task 2 — Trustworthy baseline (October vs current)
Read-only comparison, synthetic memory + sanitized config, no production memory/credentials.
Compare October (`git show friday-october-2026:<path>`) vs current for: conversational
intelligence, personality/system prompt, LLM providers & model selection, context/memory,
intent routing, response latency, mic/voice, architecture complexity.
- Source observations already gathered: October = 35-file flat layout, direct Groq/Gemini
  cloud chat, short canned-friendly replies, small intent classifier. Current = large package,
  offline-first hybrid routing, streaming TTS/VAD/STT, large `guidance` injection in
  `brain.ask_friday_stream` (src/friday/brain.py:307+).
- Run **synthetic** CLI dry runs (offline mode, `HOME`=temp, `OLLAMA_BASE_URL` unreachable)
  to measure latency and capture real transcripts. Label outputs "measured" vs "source-observed".
- Deliverable: explain *why* October feels more natural (hypothesis to confirm by test):
  fewer guardrail/guidance injections, shorter direct replies, cloud-grade chat model,
  fewer intent-collision interceptions.

## Task 3 — Verify & repair inherited repairs (the 13 files)
Disposition: **all 13 preserved**, verified by targeted tests + CLI dry runs, repaired only
where a reproducible regression exists within recovery scope. File→priority map:
- `audio/stt.py`, `audio/vad.py`, `app.py` (preroll/overflow/recovery) → mic capture, STT accuracy, latency.
- `audio/streaming_tts.py`, `app.py` (`speech_available`, `output_failed`) → missing audible responses.
- `app.py` (social replies, Hindi name, calendar), `core/router.py` (spoken math), `macos/router.py`
  + `macos/system_settings.py` (real HW metrics, education-vs-hardware) → natural conversation, intent collisions.
- `brain.py` guidance, `adaptive_policy.py`, `time_date.py` → natural conversation, memory hints.
- `cli.py` (hybrid default, `--speak`, `--list-mics`) → hybrid intelligence, voice entry.
- `tests/test_candidate_voice_entry.py`, `tests/test_repair_cli_acceptance.py` → new coverage.
Verification: targeted `pytest` on the two test files, then full regression suite
(**preserve 1,598-test baseline**; only change tests if demonstrably obsolete). English/Hindi/
Hinglish dry runs. Confirm persistent memory via synthetic fixtures.

## Task 4 — Preserve intended FRIDAY experience
Do not alter personality prompt, startup animation, Kokoro-82M ONNX, Hinata voice, 1.14× speed,
local STT, privacy. Evaluate hybrid intelligence only via synthetic/offline dry runs (no external
requests, no private-data transmission). Reject any change that hardcodes replies or prioritizes
tool execution over understanding.

## Task 5 — Permanent continuity (PLAN ONLY — do not execute migration)
Provide a safe migration procedure for `/private/tmp/friday-codex-repair-b83ec57` →
`~/Desktop/project/friday-development` that preserves uncommitted changes, Git metadata, runtime config:
1. `git status` clean-check + snapshot diff to temp.
2. Create destination only after user approval.
3. Preferred: `git worktree move <src> <dst>` (preserves `.git` linkage + uncommitted edits);
   fallback: `cp -a` the worktree incl. `.git` file, then `git worktree repair` from main repo.
4. Re-run `git status`/tests to confirm identical state.
Maintain records (reuse existing where present, no duplicates): ROADMAP.md, PROJECT_STATUS.md,
AGENT_HANDOFF.md, ARCHITECTURE.md, BUG_TRACKER.md, TEST_MATRIX.md, PERFORMANCE_REPORT.md,
EXECUTION_STATE.json, FINAL_REPORT.md. User-facing reports go in `~/Desktop/friday workspace/`.

## Task 6 — Security
Synthetic privacy fixtures only; protected-path restrictions preserved; camera/screenshot need
single-use auth; no production memory/credentials; no FDA/priv-esc; stable/October/launcher
untouched; no sensitive data to hosted AI or public reports.

## Task 7 — Final report + PR
Commit **verified** repairs to existing PR #150 (keep draft, no merge, push only when verified).
Final report answers all 14 requested items (recovered state, 13-file disposition, start/final SHA,
Oct-vs-current, reproduced defects/verified repairs, dry-run evidence, mic/voice acceptance status,
measured latency, regression/CI, blockers, migration procedure, launch commands, handoff updates,
issue/PR links). If token limit nears, write an exact resumable checkpoint (EXECUTION_STATE.json).

---

## Verification summary (execution phase)
- `git diff` snapshot before/after; `git status` unchanged for unrelated files.
- Targeted: `python -m pytest tests/test_candidate_voice_entry.py tests/test_repair_cli_acceptance.py -q`.
- Full: `python -m pytest -q` → expect ≥1,598 passing (report exact count).
- CLI dry runs (offline, temp HOME, unreachable Ollama): basic chat, social, Hindi/Hinglish,
  spoken math, calendar, education-vs-hardware, `--speak` (no mic), voice-input synthetic.
- Measure response latency (text + streaming) and report numbers as "measured".
- CI: monitor `.github/workflows/ci.yml` on PR #150.

## Exact candidate launch commands (reference)
- Text (auto hybrid): `python main.py`
- Offline text: `python main.py --mode offline --no-memory`
- Speak without mic: `python main.py --speak`
- Voice input: `python main.py --voice-input` (or `m`)
- List mics: `python main.py --list-mics`

## Out of scope
Phase 0.2, architectural rewrites, new features, merging PR #150, real-hardware mic acceptance claims,
migration execution without approval.