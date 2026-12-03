# FRIDAY Development Instructions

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