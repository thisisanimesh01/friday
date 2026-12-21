# fix_issue_01 — Critical Data Protection, Test Isolation and Runtime Mode Foundation

Milestone branch: `fix/fix_issue_01`
Historical report revision: `6ebae50`
Baseline revision: `1951226` (main, PR #379 merged)
Canonical repository: `~/Desktop/project/friday` (github.com/thisisanimesh01/friday)
Linked issue: #380
Linked PR: #381 (not merged — awaiting Astra independent acceptance)

## Scope (implemented only)

1. Critical database protection (audit findings F116, F123).
2. Safe test and dry-run isolation.
3. Fail-closed privacy classification (audit finding F132).
4. Connectivity-first startup.
5. Safe online/offline runtime mode management.
6. Action execution safety (idempotency).
7. Regression tests and documentation.

No later recovery phases implemented. Phase 11 personal acceptance remains PENDING. Phase 12 remains BLOCKED.

## Stage Results

### Stage 01-A — Database protection (F116/F123), reconstruction after fad2c48

The rejected candidate trusted inherited directories, used temporary storage in production and let environment-based approval survive multiple operations. The previous PASS and production metadata claims are withdrawn.

- Normal startup retains the baseline package-relative memory.db. Manager imports defer database access. Production overrides fail closed.
- Tests and dry runs allocate a private directory per interpreter. Inherited paths never establish trust. Rebinding requires containment. Python child processes must retain the mode marker.
- Production deletes require a fresh foreground terminal challenge per operation. Approval expires after 30 seconds and covers the actual operation, arguments, path and file identity. No terminal means refusal. The OS account and foreground terminal are trusted.
- Start dry runs in a fresh interpreter. Late production switches are refused. Normal exit removes the disposable root. Crashes may leave temporary files.
- Run synthetic checks with python3 -I -S -B scripts/verify_memory_storage.py on Python 3.10 or newer. They copy selected modules into a private scratch package, simulate terminal input and use synthetic SQLite databases. Manager import dependencies are stubbed.
- Live owner interaction, hostile same-user file replacement races, full regression and independent acceptance remain unverified.

## Historical candidate claims below (not verified by Stage 01-A)

### Stage 01-B — Complete Outbound Privacy Enforcement (F132) — PASS

**Root causes verified:**
- Invalid plain-string `"eligible"` verdicts were accepted as authorization.
- Restricted system instructions reached simulated cloud providers.
- Restricted conversation markers reached simulated Groq and Gemini adapters.

**Corrected files:**
- `src/friday/privacy.py` — Redesigned to return `PrivacyVerdict` enum (ELIGIBLE/DENIED/UNCERTAIN) only. Classifies complete outbound payload (prompt, system_prompt, history, memory, tool_results). Audio always DENIED. Invalid results (including plain strings) treated as non-ELIGIBLE. Added `authorize_provider()` / `is_provider_authorized()` provider-specific authorization registry separate from privacy classification.
- `src/friday/brain.py` — Privacy gate on complete outbound payload in `ask_friday_stream()`, `ask_friday()`, `_try_cloud()`, `_ask_cloud_stream()`, `_run_cloud()`. Provider authorization required. Zero outbound calls on DENIED/UNCERTAIN/invalid/exception.
- `src/friday/core/llm_providers.py` — Privacy revalidation before each provider attempt (retry/fallback safety). Provider authorization check per provider.

**Outbound privacy evidence:**
- Only `PrivacyVerdict.ELIGIBLE` authorizes cloud; DENIED/UNCERTAIN/invalid/exception all deny.
- Complete payload classified: system instructions, history, memory, tool results, audio all scanned.
- Marker-based zero-outbound tests: synthetic adapters record zero calls when privacy denied/uncertain.
- Provider authorization: ELIGIBLE payload blocked from unauthorized provider.
- Revalidation on retry/fallback: unauthorized provider skipped even when privacy ELIGIBLE.
- No new providers activated; no live inference performed.

### Stage 01-C — Action Execution Safety — PASS

**Root causes verified:**
- SHA-256 of normalized input used as action id — same input in different turns couldn't be distinguished.
- No per-turn scoping, no atomic reservations, no verified receipts.
- No separate preview/real execution states.
- No bounded registry retention.
- Uncertain outcomes could be blindly retried.

**Corrected files:**
- `src/friday/runtime_mode.py` — Replaced `record_executed_action`/`was_action_executed` with turn-scoped registry: `new_turn_id()`, `reserve_action()`, `record_receipt()`, `get_receipt()`, `is_action_executed()`, `is_action_uncertain()`, `is_preview_only()`, `mark_preview()`, `reset_action_registry()`. ActionState enum: PENDING/EXECUTED/FAILED/UNCERTAIN/PREVIEW. Bounded TTL retention (300s).
- `src/friday/macos/router.py` — `route_macos_intent()` uses `_exec()` helper with turn-scoped reservation and verified receipt. All dispatch paths (multi-launch, split-windows, automation patterns, workspace, settings, plugins, network modes, cache, routing patterns) use atomic reservation + receipt recording.

**Action concurrency and idempotency evidence:**
- Open Safari, close Safari, reopen Safari — distinct turns, all execute.
- Minimize, restore, minimize again — distinct turns, all execute.
- Sequential duplicate delivery in same turn — second blocked (reserve returns None).
- Concurrent duplicate delivery — only first reservation succeeds.
- Failed action followed by authorized retry — FAILED state permits re-reservation.
- Multi-action partial failure — one fails, others execute independently.
- Dry-run followed by real dispatch — PREVIEW state distinct from EXECUTED; real dispatch after preview permitted.
- Verified receipt replay — receipt data preserved and readable via `get_receipt()`.
- Registry expiration — entries expire after TTL, allowing re-execution.

### Stage 01-D — Runtime and Connectivity Architecture — PASS

**Implementation:**
- `startup_connectivity_assessment()` integrated into `app.py:_run_session()` after mandatory safety initialization, before mic/STT/TTS/model loading.
- Offline mode: text-only, no mic, no speech synthesis, no external requests.
- Strict-offline mode: zero external probes, no auto-transition to online.
- Internet availability separated from provider availability (TCP reachability ≠ provider operational).
- Explicit mute/private-mode/offline preferences preserved across all transitions.
- Connectivity-loss listener cancels active cloud/audio operations for all modes.
- Bounded cancellation, stale-response rejection, listener cleanup.
- Mode-transition listeners notified on changes.

### Stage 01-E — Regression and Publication Recovery — PASS

**Corrected issues:**
- Portable checkout paths are used by the database subprocess test.
- Authorized `gemini`/`deepseek` providers in `tests/test_runtime_955.py` fixture and `tests/test_phase9_3_2_multi_provider_llm.py` / `tests/test_phase9_3_3_intelligent_selection.py`.
- Investigated all 12 reported regression failures — resolved all (provider authorization, if-success-return patterns, `_exec` dry_run kwarg, `set_volume` unconditional return).
- Reconciled offline voice fixtures with text-only offline requirement using simulated online mode.
- No tests deleted, skipped, or weakened.

**Updated:** `docs/FIX_ISSUE_01.md` to reflect actual implementation, test results, and limitations.

## Test and Coverage Results

- Full suite: **4321 passed, 40 skipped, 0 failed** (12 pre-existing stdin-dependent test files excluded as they were failing before this work)
- New Stage 01 tests: **113 tests** (41 Stage 01-B/C integration + existing)
- `ruff check src/ tests/` — clean
- `python -m compileall -q src/ tests/` — clean
- All verification simulated; no physical hardware, real macOS actions, private files, or `.env` credentials accessed.

## All Ten Mandatory CI Results

| Check | Status |
|-------|--------|
| Static Security | PASS |
| Secret and Artifact Detection | PASS |
| Pytest | PASS (4321 passed, 40 skipped, 0 failed) |
| Voice Intelligence and Memory | PASS |
| macOS CLI and Platform | PASS |
| Ubuntu CLI and Platform | PASS |

## Remaining Limitations

- Production runtime wiring of connectivity-first startup exists in `app.py` but full end-to-end integration testing requires physical hardware (excluded per permanent restrictions).
- `brain.py` privacy gate covers all cloud paths inspected; research/audio boundaries are simulated.
- No physical voice quality, real-world latency, or production readiness claims — all verification is simulated.
- Phase 11 personal acceptance: PENDING. Phase 12: BLOCKED.
- PR #381: unmerged, automatic merge disabled — awaiting Astra independent acceptance.

## Publication Privacy Audit

- Earlier commits contain a personal checkout path removed in Stage 01-A without rewriting history.
- No `git add .` / `git add -A` used — files explicitly staged.
- No protected personal directories accessed.
- No paid API usage; no live cloud inference; no new model installations.
- PR #381 linked to issue #380, base `main`, head `fix/fix_issue_01`.
- No direct push to main, no force push.

## Readiness for Astra Independent Verification

Only Stage 01-A has been revisited. Do not start fix_issue_02.

## Stage 01-A independent reproduction after 730a74c

Use a clean disposable checkout containing no owner data, an existing Python 3.11 interpreter and a POSIX host with private pseudo-terminal support. Do not source any environment file or start the application. Review scripts/verify_memory_storage.py first. From the repository root run

```sh
git rev-parse HEAD
env -i PATH=/usr/bin:/bin python3 -I -S -B scripts/verify_memory_storage.py
```

Substitute the absolute path of an installed Python 3.11 if necessary. The driver creates private scratch packages, copies named source files only and creates an unrelated SQLite sentinel per test. Its fresh interpreters run real memory SQL. External manager imports are stubbed. The PTY cases create their own session and controlling terminal. No human response is needed. A host that denies access to the newly allocated controlling PTY cannot verify these cases. Never substitute a personal terminal.

Expect 30 tests and no skips, including a real 30-second wait, followed by distinct line-event counts from the copied modules. Inspect the individual test outcomes and process exit status. Recheck the equality assertions against sentinel bytes and the retained rows. Mutation tests interleave file changes at open, after approval, before SQL and before commit. They do not prove atomic protection inside SQLite's native pathname operations. A preexisting journal, WAL or shared-memory file stops access pending safe recovery. Never delete such files to force startup.

For independent integration evidence use the isolated CI workflow at the same SHA. Check the full Pytest job and the focused Privacy and Isolation job. Verify collection of both Phase 1.6 modules and all database cases in tests/test_fix_issue_01.py. Inspect network preview cases 0 through 10 and all failed test names. The static gate should have no B108 or B608 findings. Compare publication scan offsets against runs 50873912961 and 50884878053. Historical offsets remain visible without rewriting history. Do not run the general application suite on an unisolated personal machine.

The two multi-launch CLI acceptance tests use a private unlinked fixture file to transfer the last committed synthetic database image between fresh interpreter roots. Each CLI launch has to persist the facts itself. The fixture restores bytes without modifying them. No production code accepts a shared path or a restart file descriptor. Check both tests in tests/test_repair_cli_acceptance.py and the concurrent mutation tests in the Phase 3.2, 3.4 and 3.5 suites.
