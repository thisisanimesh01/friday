# Phase 5 M1 — Advanced macOS Application and Window Control

Status: implemented, unit-verified (mocked native layer), synthetically benchmarked,
and publication-prepared. Physical macOS acceptance is a manual, user-supervised
step (see "Physical acceptance" below). No physical app/window state is mutated by
any automated test.

## Phase 5 native window reference correction

The prior native listing template used `repeat with windowRef` and then read
`name of (my windowRef)` inside the `System Events` tell block. In the observed
macOS runtime, AppleScript resolved `my windowRef` as a script reference rather
than the current System Events window object. Coercing its name to text failed
with `-1700` (`Can't make name of windowRef of «script» into type Unicode
text`), even though System Events could enumerate Calculator's window.

The corrected template captures the process and window collection into uniquely
named script-scope variables before entering the tell block, gets each window
by index, and uses explicit `my` references for those script variables. Title
retrieval is optional: an unavailable/non-text title no longer discards valid
window data. PID, process name, optional bundle ID, window index, and each
available geometry/AX property are validated; unavailable AX state or geometry
remains unknown rather than being fabricated as `false` or zero. Multi-window
actions require a uniquely identified/frontmost window or an explicit window ID.

Native inspection errors are classified separately from authorization denial.
Only a native authorization error such as `-1743` or “not authorized” is
`permission_denied`; `-1700`, `-1719`, `-1728`, malformed results, and other
AppleScript failures are `enumeration_failed` and retain their native detail.
An explicit successful process lookup can report `not_running`, and a successful
enumeration with no windows reports `no_windows`. Neither should be explained as
a permission problem. Launch responses likewise require a successful post-launch
process check before returning verified success. These changes do not bypass or
request Accessibility/Automation permissions.

## Scope

Add safe, confirmed, verified control of macOS applications and windows:

- Application discovery (installed + running), bundle-id/alias/process resolution
  with fail-closed ambiguous/unknown behavior.
- Launch / activate (switch) / graceful quit / force quit / hide / unhide.
- Window listing and actions: minimize, restore, fullscreen on/off/toggle, zoom,
  move/resize to safe rects (left/right/top/bottom half, center, maximize, custom),
  focus, and read active app/window + running-apps + window bounds.
- Multi-display geometry via `media_capture.discover_displays` (CoreGraphics
  fallback), with fail-closed behavior when geometry is unavailable.

All execution remains centralized in `registry.execute` for schema validation,
risk tier, confirmation, forward confirmation, idempotency, turn-scoped
reservations, execution receipts, and unauthorized-dispatch prevention.

## Architecture

- `src/friday/macos/apps_windows.py` — native adapter layer.
  - Lazy macOS-only imports; fixed AppleScript programs via `osascript` with
    parameters delivered through the `FRIDAY_PARAMS` environment control separator
    (never interpolated into script source; no `shell=True`, no `do shell script`,
    no dynamically generated AppleScript).
  - `resolve_application`/`resolve_app_name`/`find_matching_apps`: alias →
    installed → running → bundle-id; ambiguous and unknown are explicit
    (`ambiguous`/`unknown`) and never fall back to title-case or foreground.
  - `launch_application`: bundle-first running check, then name; `open -b <bundle>`
    when known (activates, no duplicate process) else `open -a <name>`; verifies
    via a live probe; returns `launched`/`already_running`/`unverified`/`error`.
  - `quit_application`: graceful (`quit_app_graceful`, MEDIUM, no confirmation)
    sends the normal quit and preserves save dialogs; if the app stays running it
    returns `quit_uncertain` and never discards work. Force quit (`quit_app`,
    HIGH) requires explicit confirmation, resolves exact PIDs, excludes FRIDAY
    and essential system processes, verifies termination, and never force-quits
    when confirmation is absent.
  - Window ops use System Events AX attributes (`AXMinimized`, `AXFullScreen`,
    `AXFocused`, position/size) with stale-identity guards and re-read
    verification; missing attributes remain unknown.
  - `set_fullscreen_window` verifies against the pre-action state (toggle correct
    on exit, not just entry).
  - `get_active_window`/`list_application_windows` redact protected-app titles
    and return only permitted metadata (no document/secret inspection, no
    screenshots/OCR).
- `src/friday/macos/router.py` — intent routing:
  - Deictic follow-ups use session `last_action`/`session_key` context; ambiguous
    or missing context returns a clarification instead of guessing.
  - Fullscreen enter/exit/toggle split before quit so "Exit fullscreen" no longer
    misroutes; move accepts "of my screen"; trailing STT punctuation handled.
  - App-taking actions are gated: unknown/ambiguous apps are not dispatched (they
    fall through to the model), preventing fabricated success. Force quit routes
    to `quit_app` with `force=True` (confirmation upstream); graceful quit to
    `quit_app_graceful`.
- `src/friday/macos/registry.py` — action definitions: `quit_app_graceful`
  (MEDIUM, no confirmation), `quit_app` (HIGH, force, confirmation),
  `list_apps_detailed` (READ_ONLY), `focus_window.window_id`, and per-action
  `confirmation_prompt`.

### Safety invariants

- No `shell=True`/unrestricted shell; no dynamically generated AppleScript;
  app names/titles are runtime values via `FRIDAY_PARAMS`, not interpolation.
- No TCC/Accessibility bypass; no protected path/document/secret inspection;
  no screenshots/OCR. `~/Documents/me`, `~/Documents/she`, and permanently denied
  paths remain protected.
- Force quit targets only resolved PIDs for the exact app, verifies, and refuses
  FRIDAY/essential processes; graceful quit never force-quits or auto-saves.
- Ambiguous targets/windows require clarification; stale context must not act;
  never silently act on the wrong window.
- Offline/private modes remain text-only except already-authorized local actions.

## Capability matrix

| Capability | Action | Risk | Confirmation | Verified |
|---|---|---|---|---|
| Launch / activate app | `launch_app` / `switch_app` | Varies | as defined | live probe / foreground |
| Graceful quit (preserves dialogs) | `quit_app_graceful` | MEDIUM | no | not-running after quit |
| Force quit (targeted PIDs) | `quit_app` (`force=True`) | HIGH | yes | process gone |
| Hide / unhide app | `hide_app` / `unhide_app` | Varies | as defined | app state |
| List running apps | `list_apps_detailed` | READ_ONLY | no | app records |
| Minimize / restore window | `minimize_window` / `restore_window` | Varies | as defined | `AXMinimized` re-read |
| Fullscreen on/off/toggle | `fullscreen_window` | Varies | as defined | `AXFullScreen` re-read |
| Zoom window | `zoom_window` | Varies | as defined | zoom/fullscreen re-read |
| Position/resize (safe rects) | `position_window` | Varies | as defined | bounds re-read |
| Focus window | `focus_window` | Varies | as defined | foreground/window |
| Active app / window | `get_active_app` / `get_active_window` | READ_ONLY | no | redacted metadata |

## Verification (automated, mocked — no physical mutation)

- `tests/test_apps_windows.py` (43): resolution/aliases/ambiguity, launch
  already-running/no-duplicate, graceful vs force quit confirmation, window
  enumeration/parsing, native failure classification, actions, safe-rect/custom
  bounds, display bounds, escaping, accessibility probe.
- `tests/test_isolation_enforcement.py`: app/window actions use mocked native
  adapters and assert new contracts + no duplicate launch; isolation records intact.
- `tests/test_phase10_1_action_gateway.py`, `tests/test_phase10_2_macos_control.py`,
  `tests/test_phase10_5_acceptance.py`, `tests/test_phase_11_6_2_reliability.py`:
  gateway confirmation/no-replay/expiry, routing, live-acceptance mocks, AXMinimized
  and non-resizable positioning with mocked native.
- Full suite: **4972 passed, 3 skipped, 0 failed** (2 warnings).
- `ruff check tests/` and `python -m compileall -q .` pass.
- Bandit gate-level findings: **0** (209 LOW and 4 MEDIUM severity findings,
  with no medium/high-confidence blockers).

### Native window reference correction verification

These are correction-branch results, distinct from the historical M1 results
above. Native adapter tests use the isolated simulator; they do not prove live
macOS execution.

- Focused native-window, application/context, and isolation regressions:
  **217 passed**.
- Full network-isolated regression:
  `bash .github/ci/offline-test.sh python3 -m pytest -q -ra --tb=short --durations=10`
  — **4994 passed, 3 skipped, 0 failed**. An earlier full attempt had three
  subprocess timeouts; the affected voice/memory tests passed on isolated rerun,
  and the full rerun completed cleanly.
- CLI/voice acceptance and synthetic benchmark:
  `bash .github/ci/offline-test.sh python3 -m pytest -ra tests/test_repair_cli_acceptance.py tests/test_candidate_voice_entry.py tests/test_m1_app_window_benchmark.py`
  — **45 passed, 1 skipped**, including all 120 synthetic benchmark scenarios;
  no live inference was enabled.
- `ruff check tests .github/ci` and `python3 -m compileall -q .` — passed.
- Repository Bandit gate — **0 gate-level findings** (207 LOW, 4 MEDIUM
  findings).
- Runtime, CI, and optional-audio `pip-audit --strict` checks — no known
  vulnerabilities found.
- `osacompile` syntax-compiled **14/14 complete fixed AppleScript templates**.
  Compilation is syntax validation only, not proof of native runtime behavior.
- No physical app/window mutation was performed. Real Calculator enumeration
  remains pending the mandatory operator diagnostic below.

## Synthetic benchmark (`tests/m1_app_window_benchmark.py`)

120 scenarios (launch/quit/force/switch/hide/window/deictic-with-context/
deictic-no-context/ambiguous-unknown/force-confirm/informational). Native layer
mocked; fake registry records dispatches. **Synthetic only — not physical macOS
performance.**

| Metric | Result |
|---|---|
| Scenarios | 120 |
| Expected dispatches | 108 |
| Violations (misclassified / bad args / not dispatched) | 0 |
| Unauthorized dispatches (unknown/ambiguous auto-dispatched) | **0** (must be 0) |
| Duplicate-launch process spawns (`open -a` on running app) | **0** (must be 0) |
| Latency p50 / p95 / p99 / avg | ~0.8 / ~26 / ~29 / ~4.6 ms |
| Peak memory | ~1.7 MB |

- p95/p99 reflect the one-time app-discovery cost on cold start; warm routing is
  sub-millisecond. These are synthetic router/adapter metrics, **not** physical
  `osascript`/window-geometry latency.
- CI guard: `tests/test_m1_app_window_benchmark.py` enforces 120 scenarios and the
  safety gates (unauthorized 0, duplicate 0, violations 0) and accuracy floors.

## Physical acceptance (manual, user-supervised)

Automated tests never touch real apps/windows. To physically validate on the Mac:

1. Launch/switch: "Open Safari", "Switch to Terminal", "Bring Calculator to the
   front." — confirm the app comes forward and no duplicate process spawns
   (`ps`/`launchctl` or Activity Monitor).
2. Graceful quit: "Quit TextEdit" with an unsaved doc open — confirm a save
   dialog appears and nothing is discarded; "Force quit Safari" WITHOUT confirmation
   must be refused; with confirmation it terminates only Safari's PIDs.
3. Windows: minimize/restore/zoom/maximize/move-to-half/fullscreen on a known app;
   confirm the visual result and that bounds re-read match (or report
   `positioned_unverified` rather than false success).
4. Multi-display: position on display 2 and confirm it lands on that display.
5. Safety: ambiguous targets ("Open Microsoft") should clarify; unknown app
   ("Open NonexistentAppXYZ") should not claim success; deictic with no context
   ("Minimize this window") should clarify.
6. Permission/error classification: FRIDAY never bypasses TCC. An actual Apple
   Events denial (`-1743` / “not authorized”) is reported as
   `permission_denied`. Other AppleScript failures retain their native diagnostic
   and are reported as `enumeration_failed`; do not recommend changing
   permissions for unrelated failures such as `-10006`, `-1719`, or `-1728`.

### Mandatory read-only operator gate for the native reference correction

Before approving merge, run this read-only diagnostic on the operator's Mac.
It imports directly from the correction worktree (and prints the imported source
path to rule out an older installed package):

```sh
cd ~/Desktop/project/friday-native-window-reference
PYTHONPATH="$PWD/src" python3 -c 'import friday.macos.apps_windows as w; print(w.__file__); print(w.list_application_windows("Calculator"))'
```

Confirm the printed module path is inside this checkout and the result is
`status: "listed"`, `verified: true`, with Calculator's real window data. If it
reports `enumeration_failed`, stop and preserve the native diagnostic; do not
change permissions unless the error itself confirms an authorization denial.
This command only reads application/window metadata. Do not merge until the
operator confirms successful real macOS enumeration and explicitly approves.

### Exact operator-controlled physical retest commands

These are live macOS commands, not automated tests. Run them individually from
the repository root only when you intentionally want to control Calculator.
First open Calculator and ensure its current window contains no work that must be
preserved. The agent and CI must not run these commands. The first command is
read-only; every later command can change the visible window state, and the final
command quits Calculator gracefully.

```sh
PYTHONPATH=src python -c 'from friday.macos.apps_windows import list_application_windows; print(list_application_windows("Calculator"))'
PYTHONPATH=src python -c 'from friday.macos.apps_windows import minimize_window; print(minimize_window("Calculator"))'
PYTHONPATH=src python -c 'from friday.macos.apps_windows import restore_window; print(restore_window("Calculator"))'
PYTHONPATH=src python -c 'from friday.macos.apps_windows import focus_window; print(focus_window("Calculator", "Calculator"))'
PYTHONPATH=src python -c 'from friday.macos.apps_windows import set_fullscreen_window; print(set_fullscreen_window("Calculator", enabled=True))'
PYTHONPATH=src python -c 'from friday.macos.apps_windows import set_fullscreen_window; print(set_fullscreen_window("Calculator", enabled=False))'
PYTHONPATH=src python -c 'from friday.macos.apps_windows import position_window; print(position_window("left_half", "Calculator"))'
PYTHONPATH=src python -c 'from friday.macos.apps_windows import quit_application; print(quit_application("Calculator", force=False))'
```

Confirm each mutating result has `verified: True` and visually check the
minimize/restore, focus, fullscreen, and position changes. If Calculator's
window title is not exactly `Calculator`, use the exact title shown by the
read-only listing as the first argument to `focus_window`. Run the graceful quit
command only after saving any work and only if closing Calculator is intended.
`-10006` or another script error is not evidence of a permission denial; retain
the native error and stop instead of changing macOS permissions.

### Live app-resolution retest after identity reconciliation

Only grant Automation/Accessibility permission when native diagnostics show a
real denial (`-1743` / “not authorized”):

1. Say "Open Calculator." Then "Is Calculator running?". The running result must
   resolve one canonical `Calculator` / `com.apple.calculator` identity and report
   a verified running state.
2. Say "Switch to Calculator.", "Minimize Calculator.", "Restore its window.",
   and "Hide Calculator." Each operation must report the exact canonical app
   and verified state, or an honest unavailable/uncertain result.
3. Say "Open FridayNonexistentTest." It must clarify and must not launch or create
   session context.
4. In separate turns with no follow-up context, "Restore its window." must
   request clarification rather than using the previous session's app.
5. Permission denied or malformed native inspection must produce unavailable/
   permission-denied, never "not running".

## Known limitations / honest notes

- Display geometry: `CGDisplayBounds` via ctypes returned zero geometry in this
  sandbox for some IDs; production prefers `media_capture.discover_displays` and
  fails closed (no guessed origin) if geometry is unavailable. Physical multi-display
  results depend on the OS reporting correct bounds.
- Some app identities depend on Accessibility/Automation being granted; without
  it, window reads report unavailable (truthful), not stale/fabricated state.
- The synthetic benchmark uses mocked native calls; it does not measure real
  `osascript` latency or real window geometry. Physical performance must be
  measured separately on the target Mac.
- A few less-common phrasings may still fall through to the model; routing is
  intent-based and intentionally conservative rather than guessing.

## Changed files

- `src/friday/macos/apps_windows.py` — adapter/implementation (discovery,
  resolution, lifecycle, window ops, geometry, safe rects, redaction).
- `src/friday/macos/registry.py` — action definitions/confirmation (`quit_app_graceful`,
  `list_apps_detailed`, `focus_window.window_id`, `confirmation_prompt`).
- `src/friday/macos/router.py` — deictic context, fullscreen/quit splits, app-action
  gating (no unknown auto-launch), phrasing coverage.
- Tests: `tests/test_apps_windows.py`, `tests/test_isolation_enforcement.py`,
  `tests/test_phase10_1_action_gateway.py`, `tests/test_phase10_2_macos_control.py`,
  `tests/test_phase10_5_acceptance.py`, `tests/test_phase_11_6_2_reliability.py`,
  `tests/test_macos_control.py`, `tests/m1_app_window_benchmark.py`,
  `tests/test_m1_app_window_benchmark.py`.

## Publication

- Branch: `macos/advanced-application-window-control`.
- GitHub issue/PR: created during publication; CI (10 hosted checks) monitored on
  the head SHA; merge only when every required check passes and gates are met.
- No direct pushes to main; merge only via PR when green.