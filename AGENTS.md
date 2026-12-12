# FRIDAY Development Instructions

## Mandatory Non-Disruptive Development & Test Isolation (permanent)

All automated development, testing, CI, benchmarks and unattended dry runs must
be non-disruptive. Never modify the user's physical macOS environment. Use
simulated adapters and fail-closed isolation. Real physical system-control tests
require separate explicit user authorization and supervised execution.

- Never change the Mac's appearance, volume, mute state, brightness, Wi-Fi /
  Bluetooth, apps, windows, Terminal, notifications, camera, microphone,
  speakers, clipboard, power, or scheduled actions during development or testing.
- Do not temporarily change a setting and restore it afterward. Prevent the
  change entirely.
- Auto approval does not authorize physical system actions.
- The centralized guard in `src/friday/isolation.py` is enabled automatically
  by `tests/conftest.py` (`FRIDAY_TEST_MODE=1`) and inherited by child
  processes. Do not bypass it with direct agent shell commands.
- Unknown or unclassified system-changing operations fail closed.
- Physical integration tests are excluded from the default suite and require
  explicit, separate, supervised user authorization.

### Isolation is defence in depth (Phase 2.4.1)

The guard is not a denylist of executable names. It also:

- validates arguments, so allowing an executable by name never permits nested
  execution (`python -c` with `os.system`/`subprocess`/`ctypes`/`exec`/`eval`/
  `spawn`, or shell metacharacters, is rejected);
- fails closed for executables that can run nested commands by name (`env`,
  `awk`, `sed`, `find`, `sh`, `bash`, `zsh`);
- guards `os.exec*` / `os.spawn*` / `os.posix_spawn*` and
  `asyncio.create_subprocess_exec/_shell` (background workers, async tasks);
- blocks importing native macOS control modules (Quartz, AppKit, CoreAudio, ...).

Standalone scripts and benchmarks are **not** covered by `tests/conftest.py`.
They MUST call `scripts/safe_entrypoint.enable_isolation()` **before** importing
`friday` (see `scripts/phase_2_4_*`, `scripts/manual_dry_run_30_turns.py`,
`scripts/interactive_dry_run_10_turns.py`). Use `scripts/safe_entrypoint.py` as
the safe entrypoint; never run a benchmark/dry-run directly without it.

### Scope: FRIDAY process isolation vs. coding-agent tool permissions

`src/friday/isolation.py` isolates the **FRIDAY Python process and its
children**. It is **not** an OS sandbox and it **cannot** constrain an
independent coding agent (e.g. Kilo Code) that runs its own shell outside this
process. Python code cannot enforce restrictions on an independent coding agent.
If Kilo Code needs command approval, that is an external, user-side setting
(Kilo Code's own command-approval / auto-approval configuration); do not silently
modify Kilo Code's global settings. Do not claim complete OS sandboxing.

## Conversational Preference Enforcement (Phase 2.4.1, permanent)

Explicit user preferences must remain effective across subsequent turns and must
be enforced, not merely acknowledged:

- Honorific suppression is strict: when the user asks to stop using "Sir"/"Boss",
  no standalone honorific appears in the displayed output (streaming,
  non-streaming, stored history, authorized speech). "Reduce" is distinct from
  "suppress". A later explicit correction (e.g. "boss is fine") overrides.
- Preferences are bounded and session-local only; never persisted to disk or to
  the memory subsystem (so they are inert when memory is disabled / private mode).
- Negative feedback ("that was terrible", "you missed the point") is never read
  as praise; acknowledge and improve without over-apologising.
- A humour follow-up ("do better", "funnier", "too predictable") improves on the
  previous joke instead of restarting; avoid repeating a recent joke.
- Seriousness / vulnerability always overrides humour guidance.
- Preserve code blocks, quotations, technical terms and explicitly requested text
  when filtering honorifics; never claim to alter characters already displayed
  (filtering runs before display).

## Verification

- Lint: `ruff check tests/`
- Tests: `pytest`
- Compile: `python -m compileall -q .`
- Acceptance: `pytest tests/test_repair_cli_acceptance.py tests/test_candidate_voice_entry.py`
- Isolation: `pytest tests/test_isolation_enforcement.py tests/test_isolation_regression.py`
- Conversational adherence: `pytest tests/test_phase_2_4_1_conversation.py`

## Permanent Privacy & Publication Policy

Auto Approval authorizes routine development operations only, never unrestricted
access or publication. The full policy lives in `docs/privacy_and_security.md` (§9).

Key rules (permanent, no exceptions):

- Never publish private user information, identities, conversations, preferences,
  production memory, private paths, photos, videos, raw audio, transcripts, or sensitive
  diagnostics.
- Never publish credentials, API keys, passwords, tokens, auth details, or env files.
- Never access protected folders or production memory.
- Use synthetic identities, synthetic memory, and anonymized fixtures only.
- Keep private evidence and reports inside the authorized workspace.
- Inspect explicitly selected files before staging; never `git add .` / `git add -A`.
- Inspect staged diffs and outgoing commits before every commit and push.
- Inspect PR descriptions, issue comments, CI logs, and artifacts before publication.
- Run local secret/sensitive-data checks before publishing.
- Fail closed on any potential private information.

## Verification

- Lint: `ruff check tests/`
- Tests: `pytest`
- Compile: `python -m compileall -q .`
- Acceptance: `pytest tests/test_repair_cli_acceptance.py tests/test_candidate_voice_entry.py`

## Milestone publication

Publish each completed milestone through its own linked issue, dedicated branch,
and PR. Make atomic commits for substantive implementation, tests, security,
integration, and documentation when those changes stand on their own. Publish
each milestone as it completes. The target of 40 or more genuine GitHub
contributions on an active development day applies only where substantive work
supports it. Quality, privacy, and verification take priority. Avoid empty
commits, unnecessary fragmentation, duplicate issues, and placeholder PRs.
