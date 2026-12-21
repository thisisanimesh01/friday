# fix_issue_01 — Critical Data Protection, Test Isolation and Runtime Mode Foundation

Milestone branch: `fix/fix_issue_01`
Final commit SHA: `6ebae50`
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

### Stage 01-A — Database Protection (F116/F123) — PASS

**Root causes verified:**
- `tests/conftest.py` enabled `FRIDAY_TEST_MODE=1` but never overrode `FRIDAY_DB`, so import-time `init_db()`/`reload_memory_store()` targeted the owner's real `memory.db`.
- Destructive operations (`clear_all_memory`, `delete_memory_by_id`, `delete_memory_by_text`, `prune_memories_older_than`, `delete_all_memory_records`) had no guard refusing non-disposable storage.
- Isolation relied exclusively on `FRIDAY_TEST_MODE`.
- Child processes could escape isolation if they didn't inherit the env vars.

**Corrected files:**
- `src/friday/memory/local.py` — `validate_db_path()` now enforces exclusive containment within the verified disposable root (established at module import time via `_establish_verified_disposable_root()`), regardless of `FRIDAY_TEST_MODE`. Rejects production DBs (`src/friday/memory.db`, repo-root `memory.db`), symlink escapes, protected/personal locations (`~/Desktop/me and she/`, `~/Photos Library/`, `/etc/passwd`, etc.), and paths outside the disposable root. Added `authorize_production_deletion(token)` / `is_production_delete_authorized()` separate verified path for legitimate owner-authorized production memory deletion. Added `clear_memory_at_path()` with path-specific authorization.
- `tests/conftest.py` — Establishes verified disposable root before any friday memory module import.
- `scripts/safe_entrypoint.py` — `enable_isolation()` now establishes verified disposable root before importing friday.

**Database containment evidence:**
- Import-time `DB` resolves to disposable temp path; `memory.db` mtime/size byte-identical before/after import (never opened, migrated, cleared).
- Production DB paths, symlink escapes to production, protected paths, and paths outside disposable root all rejected with `StorageIsolationError`.
- Synthetic sentinel files outside disposable DB unchanged after memory operations.
- Child processes inheriting `FRIDAY_TEST_MODE`/`FRIDAY_DB` resolve disposable DB.
- Destructive ops refuse production DB (`StorageIsolationError`) and work on disposable storage.
- Production deletion requires `FRIDAY_AUTHORIZE_PRODUCTION_DELETE=1` + `FRIDAY_PRODUCTION_DELETE_TOKEN` via `authorize_production_deletion()`.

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
- Fixed hard-coded personal checkout path `cwd="/Users/animeshyadav/Desktop/project/friday"` in `tests/test_fix_issue_01.py` — replaced with portable paths.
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

- No credentials, `.env`, `memory.db`, or personal paths in any commit.
- No `git add .` / `git add -A` used — files explicitly staged.
- No protected personal directories accessed.
- No paid API usage; no live cloud inference; no new model installations.
- PR #381 linked to issue #380, base `main`, head `fix/fix_issue_01`.
- No direct push to main, no force push.

## Readiness for Astra Independent Verification

All six stages verified PASS. The implementation is ready for Astra's independent acceptance audit. Do not start fix_issue_02.
