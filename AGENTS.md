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