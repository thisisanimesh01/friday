# FRIDAY Troubleshooting Guide

Concise, code-grounded troubleshooting for the FRIDAY terminal product
(Phase 10 M1 polish scope). All checks are offline-safe: the commands below
either run the CLI in offline/dry-run mode or are the scripted dry-run
helpers that use simulated adapters.

## 1. Installation

- Install inside a virtual environment:

  ```bash
  python3 -m venv .venv
  source .venv/bin/activate
  pip install -e ".[audio]"
  ```

- Or use the installer, which also installs the `audio` extra and creates
  `.env` from `.env.example` when `.env` is missing:

  ```bash
  bash scripts/install.sh
  ```

- If `pip install -e ".[audio]"` fails, check Python >= 3.10 and that the
  `audio` extra resolves (`sounddevice>=0.4.6`). Core STT engines
  (`faster-whisper`, `sherpa-onnx`) are declared in `pyproject.toml` and are
  installed by `pip install -e .` (they are also listed in
  `requirements.txt` for CI).
- Verify the installation without starting the session:

  ```bash
  friday --version
  friday --help
  ```

## 2. First run and startup

Startup (TTY) prints the typing animation, then:

```
Starting Friday...
Friday is ready.
[Connectivity: online]        (or: offline / degraded / unknown)
Good day! What would you like to work on today?
```

- `friday` is interactive by default and defaults to automatic hybrid
  mode. Use `--mode offline` for deterministic offline operation.
- A truthful `[Connectivity: ...]` line is printed after the ready
  message; it always reflects the startup connectivity assessment.
- To suppress the startup greeting, set `FRIDAY_STARTUP_GREETING=false`
  or pass `--quiet`.

## 3. CLI help accuracy

`friday --help` lists all supported flags (there are no subcommands; the
only positional is the optional `m` shortcut for microphone mode).
Help texts describe actual behavior:

- `--mode`: `offline | online | hybrid | private | auto`; interactive
  sessions default to automatic hybrid (`auto`).
- `--speak` / `--stream-speech`: enable production Hannah (Groq Orpheus)
  speech output for the session.
- `--benchmark-tts`: legacy; unavailable in production. Use
  `--hannah-check dry-run` for mocked verification.
- `--test-tts`: tests the configured text-to-speech engine with a sample
  phrase.
- `--check-connectivity`: checks internet connectivity when explicitly
  authorized in online mode.
- `--owner-voice`: `store_true` flag for optional local owner-only speaker
  verification.

## 4. Offline operation

- Run offline deterministically:

  ```bash
  friday --mode offline --provider ollama --no-memory
  ```

- With unavailable connectivity, the session switches to local
  text-only mode and prints an honest
  `[Connectivity state: offline (...). Switching to local text-only mode.]`
  message. Local Ollama models remain available; cloud providers do not.

## 5. Voice and speech

- Microphone permission problems print
  `[Microphone permission denied. Type to continue.]`; type a request to
  continue in text mode.
- STT/TTY errors print stage-specific messages (for example
  `STT service error (...)`, `Speech recognized with low confidence.`,
  `Audio device hiccup; retrying microphone...`). These are recovery
  notices; the turn continues or falls back to typing.
- Hannah (production speech) requires explicit consent flags:
  `--hannah`, `--confirm-cloud-tts`, `--confirm-free-tier`, and for
  follow-up/final requests `--approve-hannah-follow-up` /
  `--approve-hannah-final`. Without them, speech stays in text.
- Validate Hannah without live inference:

  ```bash
  friday --hannah-check dry-run
  ```

- Audio pipeline states are surfaced on the terminal (e.g. `[Listening]`,
  `[Transcribing]`, `[Thinking]`, `[Speaking]`, `[Recovering]`) from the
  authoritative audio lifecycle transitions.

## 6. Memory

- `--list-memory`, `--list-preferences`, `--search-memory`,
  `--delete-memory`, `--clear-memory`, `--export-memory`, `--import-memory`
  manage stored memory. Use `--no-memory` to disable persistence for a
  session.

## 7. Connectivity transitions

- Connection loss announces
  `[Connection lost: switching to offline local text mode.]`.
- Restoration announces
  `[Connectivity restored: switching to online intelligence and voice mode.]`.
- Connectivity state changes announce `[Connectivity state: online/offline/
  degraded/recovering (...)]`.

## 8. Dry runs

- Interactive 10-turn dry run (uses simulated input, real app loop):

  ```bash
  python3 scripts/interactive_dry_run_10_turns.py
  ```

- Manual 30-turn dry run:

  ```bash
  python3 scripts/manual_dry_run_30_turns.py
  ```

Both enable fail-closed isolation before importing `friday` (see
`scripts/safe_entrypoint.py`) and must be run from the repository root.

## 9. Issues fixed in Phase 10 M1

- The interactive dry-run previously asserted a stale startup string
  (`friday is online!`) that the app no longer prints. It now verifies the
  actual startup output: `Starting Friday...`, `Friday is ready.`, and the
  truthful `[Connectivity: ...]` indicator.
- Help texts were corrected for `--mode`, `--speak`, `--benchmark-tts`,
  `--test-tts`, `--check-connectivity`, and `--owner-voice`.
- `pyproject.toml` and `requirements.txt` dependency manifests were
  synchronized (`faster-whisper`, `sherpa-onnx`).
- `scripts/install.sh` now installs the `audio` extra and creates `.env`
  from `.env.example` on first run.
