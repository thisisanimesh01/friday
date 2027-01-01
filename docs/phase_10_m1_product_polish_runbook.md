# Phase 10 M1 — Product Polish and Installation Experience Runbook

## Purpose

Concise acceptance runbook for Phase 10 M1: terminal product polish
(startup animation, truthful connectivity indicator, listening/transcribing/
thinking/speaking audio states, readable output, graceful interruption and
shutdown), the unattended interactive dry-run fix, installation/dependency
setup, first-run onboarding, accurate help, troubleshooting documentation,
and the physical text and voice acceptance.

## Prerequisites

- macOS with Python 3.10+ and the repository virtual environment.
- Run from the isolated worktree root.

## Automated acceptance (no physical mutation)

```bash
python -m pytest -q
python -m compileall -q .
ruff check tests/
bash -n scripts/install.sh
python3 scripts/interactive_dry_run_10_turns.py
python3 scripts/manual_dry_run_30_turns.py
```

Also run the required focused suites from AGENTS.md:

```bash
pytest tests/test_repair_cli_acceptance.py tests/test_candidate_voice_entry.py
pytest tests/test_isolation_enforcement.py tests/test_isolation_regression.py
pytest tests/test_phase_2_4_1_conversation.py
```

Expected results:

- Full pytest suite passes.
- Compileall passes.
- Ruff reports no new findings for changed files.
- The interactive dry run verifies `Starting Friday...`, `Friday is
  ready.`, the truthful `[Connectivity: ...]` startup indicator, the 10
  scripted turns, and no leaked technical diagnostics.
- The manual 30-turn dry run executes all 30 scenarios with clean output.
- Isolation, repair CLI acceptance, candidate voice entry, and conversational
  adherence suites pass.

## Text acceptance (operator, offline session)

With the session active, verify:

- Startup: `Starting Friday...` typing animation, then
  `Friday is ready.` and a truthful `[Connectivity: ...]` line.
- Clear states: audio pipeline state markers (`[Listening]`,
  `[Transcribing]`, `[Thinking]`, `[Speaking]`, `[Recovering]`) appear
  only for real lifecycle transitions; text turns show no audio state
  markers.
- Responses are readable and sanitized: `friday:` prefix, no raw ANSI/OSC
  escape injection in displayed text.
- Commands: `--mode offline --provider ollama --no-memory` answers
  deterministically (for example `2 to the power of 10?` → `1024`).
- Interruption: interrupt a turn with Ctrl-C; the session exits cleanly
  (`Shutting down Friday. Goodbye!`) without tracebacks.
- Help: `friday --help` matches the corrected help texts (see
  `docs/TROUBLESHOOTING.md` §3).

## Voice acceptance (supervised physical, explicit authorization required)

Physical microphone, speaker, and macOS system-control checks require
separate explicit user authorization and supervised execution; they are
excluded from the automated suite.

- Hannah speech: `friday --speak` plus the Hannah consent flags
  (`--hannah`, `--confirm-cloud-tts`, `--confirm-free-tier`) produces
  spoken responses; without consent the response stays in text.
- Mic listening: `start listening` activates listening; `stop listening`
  pauses it.
- Interruption during speech: press Enter while speaking to interrupt.
- Shutdown: Ctrl-C stops playback and returns to the prompt; no orphaned
  audio processes remain.

## Limitations

- Physical Mac control (volume, mute, windows, apps) is not tested here
  without explicit authorization.
- Voice accuracy on real hardware is not claimed by automated runs.
- Paid inference, credential access, and `.env` modification are not
  performed.
