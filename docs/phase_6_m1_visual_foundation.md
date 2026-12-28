# Phase 6 M1 — Privacy-Safe Screen Capture and Visual Observation

Status: implemented (source changes present on branch `vision/privacy-safe-screen-observation`), unit-verified with the existing mocked suites, and documentation-prepared. Physical macOS acceptance is a manual, user-supervised step (see "Deferred physical acceptance"). No physical display geometry or screen capture was measured during automated verification.

## Scope

Add read-only visual observation over the connected displays and the frontmost
window, plus privacy-safe capture for window, fullscreen and display targets:

- Display discovery and inspection: `discover_displays`, `get_display_info`,
  `get_display_safe_bounds`.
- Active window geometry: `get_active_window_geometry` (delegates to the
  frontmost-window query).
- Combined read-only observation: `get_screen_observation`.
- Capture modes: `capture_screen` with mode `window` (reviewed active
  Calculator window), `fullscreen` (whole screen) and `display` (one display
  index).
- Session-bound single-use capture authorization with 30 s expiry and
  one-time consumption; `cancel_capture` revokes.
- Pre-capture protected-content scan, post-publish readback verification,
  PNG metadata stripping and validation, PNG dimension checks for
  `display` and `fullscreen` modes, temp-file leak fix, and camera filename
  validation.

## Visual architecture

### Intent routing (`src/friday/macos/router.py`)

`classify_visual_observation` and `_VISUAL_OBSERVATION_PATTERNS` classify only
explicit observation requests; negated, hypothetical and ambiguous
phrasings never match. Trailing `?`, `!`, or `.` is allowed by the patterns.

Routing table:

| Phrase pattern | Action | kwargs |
|---|---|---|
| `Which displays are connected?` | `discover_displays` | — |
| `Show my screen information.` (also `What is my screen information?`, `Tell me about my screen information.`) | `get_screen_observation` | — |
| `Show the active window dimensions.` (also `What are the active window dimensions?`) | `get_active_window_geometry` | — |
| `Capture my active window.` | `capture_screen` | `mode=window` |
| `Capture my second display.` | `capture_screen` | `mode=display`, `display_index=2` |
| `Capture my screen.` | `capture_screen` | `mode=fullscreen` |
| `Take a screenshot.` | `capture_screen` | `mode=window` |
| `Cancel the screenshot.` / `Cancel the capture.` | `cancel_capture` | — |

Examples that do not match: `Do not capture my screen.`,
`Take a screenshot of the second display.`, `Is my screen information
available?`, `What if I asked you to take a screenshot?`.

`route_macos_intent` dispatches visual observation intents through the
default registry as `visual_observation:<action>`.

### Action registry (`src/friday/macos/registry.py`)

New and updated actions:

| Action | Risk | Required permission | Args |
|---|---|---|---|
| `discover_displays` | READ_ONLY | none | none |
| `get_display_info` | READ_ONLY | none | `display_index:int` (default 1) |
| `get_display_safe_bounds` | READ_ONLY | none | `display_index:int` (default 1) |
| `get_active_window_geometry` | READ_ONLY | none | none |
| `get_screen_observation` | READ_ONLY | none | none |
| `check_screen_recording_permission` | READ_ONLY | none | none |
| `capture_screen` | MEDIUM | `screen_capture` | `mode` (required; constrained to `window`, `fullscreen`, `display`), `display_index`, `region`, `target_window`, `output_filename`, `auth_token`, `simulated` |
| `cancel_capture` | LOW | none | none |

`capture_screen` constrains `mode` to `{window, fullscreen, display}`; `region`
is still accepted for argument validation but returns `unsupported` for an
actual capture. The new read-only actions are added to
`LOCAL_CONTEXT_ACTIONS`; capture actions remain in `LOCAL_CAPTURE_ACTIONS`.
The `capture_screen` confirmation prompt is mode-aware ("the current
Calculator window" for `window`, "the screen" for `fullscreen`, "display N"
for `display`). The `cancel_capture` handler now calls
`revoke_capture_authorization` and returns `{"status": "cancelled", "message": "Capture authorization revoked."}`.

### `src/friday/macos/media_capture.py`

- **Display discovery and inspection.** `discover_displays()` runs
  `/usr/sbin/system_profiler SPDisplaysDataType` (timeout 4 s) and parses
  display names, resolutions and `Main Display: Yes`; a default
  single-display record is used when the probe fails. `get_display_info(display_index=1)`
  returns index/name/width/height/resolution/is_main/safe_bounds for one
  display index and `None` when the index is unknown. `get_display_safe_bounds(display_index=1)`
  returns only the safe bounds. Safe bounds exclude the macOS menu bar and
  side margins: `MENU_BAR_HEIGHT = 25`, `SAFE_MARGIN = 10`, so
  `safe_bounds = {x: SAFE_MARGIN, y: MENU_BAR_HEIGHT, width: max(0, width - 2 * SAFE_MARGIN), height: max(0, height - MENU_BAR_HEIGHT)}`.
- **Active window geometry.** `get_frontmost_window_bounds()` queries the
  frontmost application and its first window through an AppleScript/System
  Events program; it returns `None` on `NO_WINDOW`, on non-integer or
  non-finite geometry, or on non-positive width/height. `get_active_window_geometry()`
  delegates to it. `get_screen_recording_permission_status()` reports the
  passive Screen Recording preflight.
- **Protected-content pre-scan.** `is_protected_content_visible_on_screen()`
  enumerates visible application window titles via System Events and fails
  closed (returns `True`) when the scan errors or is incomplete, or when any
  title contains `me and she`, `me_and_she`, `photos library`,
  `login.keychain`, or `messages`.
- **Capture preparation.** `prepare_screen_capture(...)` revokes any
  previous authorization, validates mode/arguments/output filename,
  checks the Screen Recording permission, reviews the target (window mode:
  `_inspect_capture_window` identity review; fullscreen/display: protected
  content pre-scan), then issues a single-use authorization and returns
  `{"status": "confirmation_required", "auth_token": nonce}`.
- **Capture execution.** `capture_screen(...)` requires a matching
  `auth_token` (constant-time compare), validates the token via
  `is_valid`, requires the requested filename to equal the granted output
  filename, consumes the token, re-checks the reviewed window for `window`
  mode, checks the display index for `display` mode, then captures into a
  private temp scratch directory via `/usr/sbin/screencapture`, validates
  and strips the PNG, checks the captured PNG dimensions against the
  approved target (display: must equal the display size; fullscreen: must
  equal the largest display size), publishes the PNG into the workspace
  `screenshots` folder, and reads the published bytes back for
  verification. On readback mismatch the published file is removed.
- **PNG handling.** `validate_and_strip_png` validates the PNG signature,
  chunk CRCs, critical chunk order (IHDR, IDAT, IEND), dimension limits
  (`0 < width, height <= 8192`, `width * height <= 8_000_000`), bit depth 8,
  color type 2 or 6, no interlace, and the decompressed pixel stream; it
  retains only critical chunks (IHDR, IDAT, PLTE, IEND) and strips
  tEXt/zTXt/iTXt/pHYs. `create_synthetic_test_png` builds a minimal PNG
  without external imaging libraries.
- **Camera filename validation.** `capture_camera_photo` now rejects
  unsafe filenames (regex `[A-Za-z0-9][A-Za-z0-9_.-]{0,79}\.(png|jpg|jpeg)`);
  camera capture itself remains unavailable.

### Capture data flow

1. User request (or explicit natural-language phrase) →
   `classify_visual_observation` → action.
2. `prepare_screen_capture` → `confirmation_required` + `auth_token`.
3. User confirms → `capture_screen(auth_token=...)` → token check →
   capture → publish → readback.

## Authorization lifecycle

`SingleUseCaptureAuthorization` carries: `nonce` (32-byte hex), `mode`,
`target`, `geometry`, `issued_at`, `timeout_s=30.0`, `consumed`,
`display_index=1`, `window_identity`, `output_filename`, and `session`.

`is_valid(mode, target, geometry, display_index, session, window_identity)`
rejects the token when it is consumed, expired
(`time.time() - issued_at > timeout_s`), or when mode, target, geometry,
display_index, session, or window identity do not match. `consume()`
marks the token consumed so it can be used once.

Capture session binding: `get_or_create_capture_session()` creates a
session id (`secrets.token_hex(8)`); `set_capture_session` and
`get_capture_session` manage it. Tokens are issued with
`session=...`, and a token presented under a different session is
invalid.

Revocation: `revoke_capture_authorization()` clears the active token;
`prepare_screen_capture` revokes any previous authorization first;
`cancel_capture` (registry action) calls `revoke_capture_authorization`.

At capture time, `capture_screen` requires the presented `auth_token` to
match the active grant nonce (constant-time compare), the token to be
valid for the requested mode/target/geometry/display index/session/window
identity, and the requested `output_filename` to equal the granted
filename; the token is then consumed.

## Supported and unavailable capabilities

| Capability | Action | Status |
|---|---|---|
| Discover displays | `discover_displays` | Supported (READ_ONLY) |
| Display info + safe bounds | `get_display_info`, `get_display_safe_bounds` | Supported (READ_ONLY) |
| Frontmost window geometry | `get_active_window_geometry` | Supported (READ_ONLY); fail-closed `None` when unavailable |
| Combined screen observation | `get_screen_observation` | Supported (READ_ONLY) |
| Screen Recording permission check | `check_screen_recording_permission` | Supported (READ_ONLY, passive) |
| Capture reviewed active window | `capture_screen` mode `window` | Supported (MEDIUM, `screen_capture` permission) |
| Capture full screen | `capture_screen` mode `fullscreen` | Supported (MEDIUM), protected-content pre-scan required |
| Capture one display | `capture_screen` mode `display` | Supported (MEDIUM), display dimension check |
| Region capture | — | Unavailable (mode `region` is validated then returns `unsupported`) |
| Named-window capture | `target_window` | Unavailable ("Named-window capture is unavailable. Use the active reviewed window.") |
| Camera photo capture | `capture_camera_photo` | Unavailable (camera hardware capture is unavailable; filename validation added) |
| OCR / advanced visual understanding | — | Unavailable (M2/M3; not introduced) |

## Threat model

- Unauthorized pixel access: captures require a single-use authorization
  bound to mode, target, geometry, display index, window identity,
  output filename and session; tokens expire after 30 s and are consumed
  once; `cancel_capture` revokes immediately; replayed or mismatched
  tokens are rejected.
- Protected content leakage: the pre-capture scan of visible window
  titles fails closed on protected folder references (`me and she`,
  `me_and_she`, `photos library`, `login.keychain`, `messages`) and on
  scan errors; `target_window` values that reference protected locations
  are rejected before any capture.
- Session confusion: capture tokens are bound to a session id; a token
  presented under a different session is invalid.
- PNG metadata leakage: metadata chunks are stripped; only critical
  chunks are retained; chunk CRCs, ordering and the decompressed pixel
  stream are validated; captures are limited to 1 MiB.
- Temp file leaks: the stripped-PNG temp file is removed if the atomic
  replace fails.
- Fail-closed native reads: display, window and permission probes return
  unavailable/None on native failure rather than fabricated data.
- Scope invariants: offline/private modes allow authorized local
  observation only; no cloud image transmission, external inference, or
  remote visual analysis; online mode has no automatic visual uploads;
  capture consent does not imply cloud consent; no paid vision model and
  no large model downloads; provider quotas and zero-cost enforcement
  unchanged; no OCR (M2) or advanced visual understanding (M3). Hannah-exclusive
  English speech is preserved.

## Benchmark methodology

This milestone adds no dedicated synthetic benchmark script. Verification
uses the repository's established methodology for macOS milestones:
automated tests mock the native layer (`osascript`, `system_profiler`,
`screencapture` are not executed; `FRIDAY_TEST_MODE` isolates the capture
path), strict automated suites with exact prompts and negative controls,
and synthetic scenario benchmarks for the router/action layer (scenario
counts, unauthorized dispatches, duplicate spawns, violations, latency
percentiles, peak memory). Synthetic measurements are not physical macOS
performance. Physical measurements require operator-supervised execution
on a Mac (deferred).

## Strict acceptance results

Focused suites (files that exercise the modified modules), all mocked:

| Suite | Tests |
|---|---|
| `tests/test_screen_capture.py` | 11 |
| `tests/test_capture_execution_boundary.py` | 41 |
| `tests/test_phase752_corrections.py` | 18 |
| `tests/test_desktop_observation.py` | 50 |
| `tests/test_isolation_enforcement.py` | 71 |
| `tests/test_native_window_inspection.py` | 3 |
| `tests/test_vision_privacy_redaction.py` | 8 |
| `tests/test_local_ocr.py` | 34 |
| `tests/test_macos_control.py` | 28 |
| `tests/test_phase10_2_macos_control.py` | 21 |
| `tests/test_phase10_1_action_gateway.py` | 20 |

Total: **305 passed, 0 failed, 0 skipped**.

Full suite: **5305 collected, 5279 passed, 8 failed, 18 skipped**. The 8
failures are all in `tests/test_candidate_voice_entry.py` and are
environment-dependent: the new fail-closed protected-content pre-scan
returns fail-closed when `osascript` is unavailable (non-macOS host),
which blocks the voice-fixture capture flows. Those tests pass with the
pre-change source on the same host.

Code-level checks run during documentation:

- `discover_displays` / `get_display_info` / `get_display_safe_bounds` /
  `get_screen_observation` / `get_active_window_geometry` on the current
  host: display info returned index 1, 2560x1600, safe_bounds
  `{x: 10, y: 25, width: 2540, height: 1575}`; an unknown display index
  returned `None`; active window geometry returned `None` (no System
  Events on this host).
- `classify_visual_observation` mappings (table above); negated,
  hypothetical and ambiguous phrasings returned `None`.
- Token binding: mode/target/session/window identity/expiry/consumed
  checks behave as specified; a fullscreen token (target `"screen"`)
  is rejected when validated with target `None` (known limitation).
- Camera filename validation: `../evil.png` rejected; `photo_1.jpg`
  accepted by the filename check (capture still `unavailable`).
- `ruff check src/friday/macos/media_capture.py src/friday/macos/registry.py src/friday/macos/router.py` → all checks passed.

## macOS permission requirements

- Screen Recording (TCC) is required for actual screen capture
  (`/usr/sbin/screencapture`). Availability is checked passively via
  CoreGraphics `CGPreflightScreenCaptureAccess`
  (`check_screen_recording_permission`, `get_screen_recording_permission_status`);
  no access is requested automatically.
- System Events (Accessibility/Automation) is used for frontmost window
  geometry and visible-window title scans. Without it these queries
  fail closed (`None` / fail-closed protected scan).
- `system_profiler` is used for display discovery and needs no TCC
  permission.
- Permissions are never granted automatically.

## Deferred physical acceptance

Physical macOS validation remains operator-supervised and pending:
real multi-display discovery, real display info/safe bounds, real
frontmost window geometry, real capture of the reviewed window / fullscreen
/ display with dimension verification, published PNG readback, temp
scratch cleanup on the real filesystem, protected-content scan against
real protected window titles, and camera filename validation (capture
itself remains unavailable).

## Known limitations / honest notes

- `Show the screen information.` (with "the") does not match the
  routing pattern; only `Show my screen information.`-style phrasings
  do.
- The window identity binding check only rejects a mismatch when both
  the token and the request supply a window identity.
- The new read-only actions and capture modes are covered by the
  Phase 6 M1 strict acceptance suite
  (`tests/test_phase6_m1_visual_foundation.py`, 130 simulated
  scenarios), its negative-control suite
  (`tests/test_phase6_m1_acceptance_integrity.py`, 15 controls) and
  `benchmarks/phase6_m1_visual_benchmark.py`.
- `region` is validated but returns `unsupported` for an actual capture.

## Changed files

- `src/friday/macos/media_capture.py`
- `src/friday/macos/registry.py`
- `src/friday/macos/router.py`
- `tests/test_phase6_m1_visual_foundation.py`
- `tests/test_phase6_m1_acceptance_integrity.py`
- `benchmarks/phase6_m1_visual_benchmark.py`
- `docs/phase_6_m1_visual_foundation.md` (this document)

## Publication

- Branch: `vision/privacy-safe-screen-observation`.
- Documentation task; no commit made.
