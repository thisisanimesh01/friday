# fix_issue_01 — Critical Data Protection, Test Isolation and Runtime Mode Foundation

Milestone branch: `fix/fix_issue_01`
Baseline revision: `1951226` (main, PR #379 merged)
Canonical repository: `~/Desktop/project/friday` (github.com/thisisanimesh01/friday)

## Scope (implemented only)

1. Critical database protection (audit findings F116, F123).
2. Safe test and dry-run isolation.
3. Fail-closed privacy classification (audit finding F132).
4. Connectivity-first startup.
5. Safe online/offline runtime mode management.
6. Necessary regression tests and documentation.

No later recovery phases are implemented. No exhaustive historical audit was repeated. Phase 11 personal acceptance remains PENDING; Phase 12 remains BLOCKED.

## Root causes verified

**F116/F123 — Database destruction via test/dry-run paths.**
* `tests/conftest.py` enabled isolation (`FRIDAY_TEST_MODE=1`) but never overrode
  `FRIDAY_DB`, so importing `friday.memory.memory_manager` ran import-time
  `init_db()` / `reload_memory_store()` against the owner's real
  `memory.db` (the default path resolved by `src/friday/memory/local.py`).
* Destructive operations (`clear_all_memory`, `delete_memory_by_id`,
  `delete_memory_by_text`, `prune_memories_older_than`, `delete_all_memory_records`)
  had no guard refusing to run against non-disposable storage.
* An inherited `FRIDAY_DB` pointing at the production database, a symlink escape,
  or a protected location was accepted.

**F132 — Privacy classification not fail-closed for cloud processing.**
* Cloud providers were gated only by runtime mode and consent, with no
  fail-closed privacy verdict; an exception/uncertain/invalid classification did
  not deterministically deny cloud transmission.

## Architecture changes

### `tests/conftest.py` — verified disposable state root
Before any friday module that can initialize persistent storage is imported,
conftest now creates a session-scoped `tempfile.mkdtemp()` state root and exports
`FRIDAY_TEST_STATE_ROOT`, `FRIDAY_TEST_MODE=1` and `FRIDAY_DB=<root>/memory.db`.
Child processes inherit these via the environment. Import-time database
initialization therefore targets a disposable database, never the owner's real
`memory.db`. `PYTHON_DOTENV_DISABLED=1` is preserved.

### `src/friday/memory/local.py` — critical database protection
* `StorageIsolationError` (fail-closed).
* `validate_db_path(path)` — in test mode refuses the production database
  (both `src/friday/memory.db` and the repository-root `memory.db`), symlink
  escapes, protected/personal locations, and non-owned/non-writable storage;
  verifies the file is creatable. Outside test mode it is a no-op so production
  storage is unchanged.
* `resolve_db_path(raw)` resolves and validates `FRIDAY_DB`; in test mode the
  default is a disposable temp file, never the production database.
* `DB` is now the resolved, validated path.
* `require_disposable_storage()` is called by every destructive memory operation
  so they fail closed outside verified disposable storage.

### `src/friday/privacy.py` — fail-closed privacy classification (F132)
* `classify_cloud_privacy(prompt, history, memory, audio)` returns
  `PrivacyVerdict.ELIGIBLE / DENIED / UNCERTAIN`. It never raises: any exception
  or invalid result becomes `UNCERTAIN` (treated as DENIED).
* `cloud_processing_permitted(...)` returns True only for `ELIGIBLE`.
* On `UNCERTAIN`/`DENIED`: cloud processing is denied; the original prompt,
  conversation history, retrieved memory and audio are never sent; the request
  is not retried through another provider; the caller uses a local response or
  reports the limitation.

### `src/friday/core/llm_providers.py` — privacy gate on the gateway
`MultiProviderLLMClient.generate` now applies the fail-closed privacy check
before any cloud provider is attempted: on a denied/uncertain verdict, cloud
providers are filtered out (no retry through another provider) and a
`privacy_denied` response is returned unless a local adapter is available.

### `src/friday/runtime_mode.py` — authoritative runtime mode manager
* `ConnectivityStatus` five-way enum:
  `AVAILABLE`, `UNAVAILABLE`, `PROVIDERS_UNAVAILABLE`, `UNCERTAIN`,
  `STRICT_OFFLINE`.
* `assess_connectivity()` / `startup_connectivity_assessment()` — bounded TCP
  probes to multiple IP endpoints (no DNS reliance, no single provider, no
  credentials or personal content); strict-offline never probes.
* `is_strict_offline()` — `FRIDAY_STRICT_OFFLINE` mode never initiates probes.
* Mode-transition listeners and `_notify_mode_transition_listeners`; `set_mode`
  notifies listeners on change.
* Executed-action idempotency registry (`record_executed_action` /
  `was_action_executed` with TTL) — never replay an executed action.
* `check_internet_available` / `external_network_available` respect strict-offline.

## Modified files

* `tests/conftest.py` — disposable state root before any import.
* `src/friday/memory/local.py` — DB protection (F116/F123).
* `src/friday/privacy.py` (new) — fail-closed privacy classification (F132).
* `src/friday/core/llm_providers.py` — privacy gate on the gateway.
* `src/friday/runtime_mode.py` — connectivity-first mode manager.
* `tests/test_fix_issue_01.py` (new) — 33 regression tests.
* `docs/FIX_ISSUE_01.md` (new) — this document.

## Database isolation evidence

* Importing `friday.memory.local` / `friday.memory.memory_manager` under test
  mode resolves `DB` to a temp disposable path; `memory.db` mtime/size are
  byte-identical before and after import (never opened, migrated or cleared).
* Inherited `FRIDAY_DB` values targeting production (`src/friday/memory.db`,
  repo-root `memory.db`), `~/Desktop/me and she/...`, `~/Photos Library/...`,
  `/etc/passwd` and symlink escapes to production are all rejected with
  `StorageIsolationError`.
* A synthetic sentinel file outside the disposable DB is unchanged after memory
  operations; the production DB is unchanged.
* A child process inheriting `FRIDAY_TEST_MODE`/`FRIDAY_DB` resolves a
  disposable database (subprocess isolation).
* `clear_all_memory`/`delete_memory_by_id`/`delete_memory_by_text`/
  `prune_memories_older_than`/`delete_all_memory_records` refuse to run against
  the production database (`StorageIsolationError`) and work on disposable
  storage.

## Connectivity and mode-switching evidence

* `startup_connectivity_assessment()` returns `AVAILABLE` when bounded IP probes
  succeed, `UNAVAILABLE` offline (no probe), `STRICT_OFFLINE` in strict-offline
  (no probe), `UNCERTAIN`/``UNAVAILABLE`` on probe timeout, and
  `PROVIDERS_UNAVAILABLE` when internet is up but the provider is unreachable.
* Connectivity alone does not authorize cloud: privacy must be `ELIGIBLE`.
* Internet loss during a response yields `UNAVAILABLE` (text-only); restoration
  via `refresh_connectivity()` reassesses providers back to `AVAILABLE`.
* Explicit mute is preserved across mode transitions (never auto-unmuted).
* `record_executed_action` is idempotent (second call returns `False`).
* Connectivity assessment activates no microphone/speaker/hardware (simulated
  state unchanged).
* Local inference failure is graceful (returns the limitation, no crash).

## Privacy failure tests (F132)

* Public prompt → `ELIGIBLE`; restricted prompt (api_key, me and she, id_rsa) →
  `DENIED`; classifier exception → `UNCERTAIN` → `cloud_processing_permitted()`
  is `False`; invalid verdict → not permitted.
* Marker-based zero-outbound test: a synthetic outbound adapter that raises on
  any call observes zero calls when privacy is denied; `MultiProviderLLMClient`
  returns `privacy_denied` and invokes no provider (no retry through another).

## Regression and coverage results

* Full suite: `4627 passed, 40 skipped, 0 failed` (no regressions).
* New `tests/test_fix_issue_01.py`: `33 passed`.
* Lint: `ruff check tests/ src/` — all checks passed.
* Compile: `python -m compileall -q .` — clean.

## Remaining defects and limitations

* Production runtime wiring of `startup_connectivity_assessment()` into
  `src/friday/app.py` startup (before microphone/STT/TTS/model loading) is not
  re-sequenced in this milestone; the authoritative API exists and is unit-tested
  but app.py preserves its existing startup sequence.
* The privacy gate is wired into `MultiProviderLLMClient` (the future gateway);
  `brain.py`'s direct cloud path (`_ask_cloud_stream` via
  `cloud_fallback_allowed()`) is not yet gated by the privacy verdict.
* No physical voice quality, real-world latency, or production readiness is
  claimed; all verification is simulated.
* GitHub issue/PR creation and CI-merge are pending (see publication below).

## GitHub publication

* Branch: `fix/fix_issue_01` (created from main `1951226`, not pushed to main).
* Linked issue and PR: to be created against `thisisanimesh01/friday`.
* Commits: atomic, no force push, no credentials, no unrelated changes.
* Merge: permitted only when all mandatory CI checks pass on the latest integrated
  revision, no conflicts or blockers, and all privacy/regression requirements are
  satisfied. Not auto-merged here pending CI verification.

## Recommended supervised dry-run commands

Run from `~/Desktop/project/friday` (never against the real `memory.db`):

```bash
# Lint
.ruff check tests/ src/

# Compile
python -m compileall -q .

# Full regression suite (isolated, disposable storage, simulated macOS)
pytest tests/

# Focused fix_issue_01 regression
pytest tests/test_fix_issue_01.py

# Isolation defence-in-depth
pytest tests/test_isolation_enforcement.py tests/test_isolation_regression.py
```

All tests run under `tests/conftest.py` isolation (`FRIDAY_TEST_MODE=1`, disposable
`FRIDAY_DB`, simulated macOS) and never touch the owner's real memory database or
physical macOS hardware.
