# Phase 6 final runtime hardening

Scope: actual in-flight cancellation for document analysis, OCR, redaction and
artifact publication; native OCR reliability measurement; AppleScript
template syntax correction; regression and acceptance integrity; release
documentation.

Baseline: `00af838c96003fc09fbf1b9ec290c01a6b1631a9` (merged main after
PR #457 / issue #456 closure). The completed Phase 6 M3 implementation is
preserved; this phase only hardens runtime cancellation, AppleScript
verification, and release documentation.

## Confirmed defects and production fixes

### Defect: broken AppleScript template extraction (scripts/verify_applescript_syntax.py)

The previous extraction used a regex over the raw source of
`src/friday/macos/apps_windows.py`. The regex mangled template bodies, which
made valid templates look like syntax errors.

Production fix: `scripts/verify_applescript_syntax.py` now extracts
templates with the `ast` module (every string literal passed to
`_script(...)`) and syntax-checks each template with a compile-only
`osascript -e` invocation. A deliberate `error` statement is inserted after
the preamble so execution halts before any template body runs; no AppleScript
body is ever executed by the verification.

### Defect: invalid AppleScript language syntax in `src/friday/browser_manager.py`

Several f-string templates use constructs that fail AppleScript parsing
regardless of application dictionaries, for example:
`set curURL to URL of active tab`,
`set URL of active tab to "..."`,
`tell window {wi} to set active tab index to {ti}`,
`tell front window to tell active tab to execute javascript "..."`,
and
`tell front window to tell active tab to set URL to "..."`.

These remain unresolved: the correct browser-dictionary forms require the
Safari/Chrome application dictionaries, which are not installed in the
verification environment.

### Defect: invalid AppleScript in `src/friday/commands.py` (Spotify)

`tell application "Spotify" ... if it is running and player state is playing then` fails AppleScript parsing before dictionary resolution. The correct Spotify-dictionary expression could not be validated without the Spotify application.

### Defect: `process_document` had no cancellation parameter

The PNG (Apple Vision OCR) path of `process_document` did not forward a
session cancellation event, and `OCRCancelledError` was swallowed into a
`failed` result instead of a cancelled result.

Production fix: `process_document` accepts `cancellation: Event | None = None`.
When set, the analysis returns status `"cancelled"` with no pages, no text,
and no export. The PNG branch forwards `cancellation` to
`extract_text_from_image`, maps `OCRCancelledError` to a cancelled result,
and re-checks cancellation after the OCR call.

### Defect: `redact_image_boxes` had no publication gate for cancellation

A redaction could publish its PNG even if the owning session was cancelled.

Production fix: `redact_image_boxes` accepts `cancellation: Event | None = None`
and raises `PermissionError("The redaction was cancelled before publication.")`
when cancellation is already set or becomes set before publication. The redacted
PNG is never published in that case.

## Cancellation evidence

New focused regression file: `tests/test_phase6_final_runtime_hardening.py`.
It adds deterministic in-flight cancellation tests:

- `test_process_document_cancelled_before_start` — a pre-set cancellation
  event makes `process_document` return status `"cancelled"` with no pages
  and no export.
- `test_process_document_cancelled_while_png_ocr_in_flight` — the PNG OCR
  extraction is held in flight on an event; the owning cancellation event is
  then set; the in-flight `OCRCancelledError` surfaces and the analysis
  result is cancelled (status `"cancelled"`, zero pages, no export).
- `test_redact_image_boxes_cancelled_before_publication` — a pre-set
  cancellation event makes `redact_image_boxes` raise before any publication.
- `test_extract_text_from_image_cancelled_before_start` — a pre-set
  cancellation event raises `OCRCancelledError` before any extraction or
  export.
- `test_cancelled_status_is_never_a_success_receipt` — a deliberately
  incorrect cancellation outcome (status `"cancelled"`) is classified as
  `OperationState.REFUSED` by the verification layer, never as a success.

Cancellation remains bound to the owning session; the existing session-bound
OCR cancellation, redaction review invalidation, temporary-directory cleanup
and duplicate-execution guards are unchanged and still enforced.

## Native OCR measurements

Measured with the local synthetic fixture generator and the native engines
available in this environment. Network access was disabled during the run.
No mock results were substituted for native measurements.

Engine availability:

- Tesseract 5.5.2 with `eng` (and `osd`, `snum`) installed.
- Apple Vision (the `friday_vision_ocr` helper source compiles with
  `/usr/bin/swiftc -O`). The helper binary builds and
  `--list-languages` completes, but recognition requests time out: all 8
  fixture attempts timed out at 15 s (timeout frequency 8/8). Apple Vision
  recognition is therefore unavailable in this environment.

Tesseract measurements (8 synthetic fixtures: sign, decimal, negative,
zero, scientific, multiline, code, grouped):

- recognition completion rate: 8/8
- character error rate: 0.00917 (1 character error over 109 characters)
- word error rate: 0.09524 (2 word errors over 21 words)
- exact numeric recognition: 4/5 (0.8)
- latency p50: 202.66 ms; p95: 531.98 ms; p99: 531.98 ms; max: 531.98 ms
- peak engine RSS: 39,780,352 bytes (~37.9 MiB)
- timeout frequency: 0/8

Apple Vision: 0/8 recognized, 8/8 timeouts.

## AppleScript compilation results

`python3 scripts/verify_applescript_syntax.py` reports:

- 13 embedded templates found in `src/friday/macos/apps_windows.py`
  (all parse OK; syntax-only compile check, no body executed).
- The previously reported syntax errors for these templates were artifacts
  of the broken extraction, not template defects.

Unresolved AppleScript syntax (cannot be validated without the target
application dictionaries):
`src/friday/browser_manager.py` (tab/window targeting f-string templates),
`src/friday/commands.py` (Spotify `player state is playing`), and
Spotify `next track` / `previous track` templates in
`src/friday/plugins/spotify_plugin.py`.

## Regression and static gates

Full network-isolated regression (`bash .github/ci/offline-test.sh python3 -m pytest -ra --tb=no -q`):

- collected: 5617 (baseline 5612; +5 new focused tests)
- passed: 5597
- skipped: 20 (10 NK cases: no native read-only observation in the isolated
  run; 7 OP cases: operator-supervised physical evidence required; 2 cases
  requiring a live local Ollama server; 1 case requiring `faster_whisper`)
- failed: 0
- errors: 0
- All 180 Phase 6 M3 acceptance contracts and all 54 negative controls are
  present; per-case evidence is preserved.

Focused regression sets (CI matrix legs):

- Privacy and Isolation: 210 passed, 0 failed, 0 skipped.
- Voice Intelligence and Memory: 178 passed, 0 failed, 0 skipped.

Static gates:

- `ruff check tests .github/ci`: all checks passed.
- `python .github/ci/ruff_delta.py`: 0 current, 0 baseline, 0 new.
- `python -m compileall -q main.py src tests .github/ci`: pass; CLI parser
  import check passes.
- Bandit (`.github/ci/static_security.py`): 0 gate-level findings.
- pip-audit --strict on the runtime manifest, CI test manifest, and the
  audio extra manifest: no known vulnerabilities.
- Publication scan: 0 issues.
- Swift parse check: `src/friday/macos/bin/friday_desktop_context.swift`,
  `friday_pdf_extract.swift`, `friday_vision_ocr.swift` all parse clean.
- AppleScript syntax verification: 13/13 embedded templates in
  `src/friday/macos/apps_windows.py` compile (syntax-only check).
- CLI launcher regression: 7 passed, 0 failed.

Phase 5 and Phase 6 benchmark runs:

- Phase 6 M1 visual benchmark: 132/132 scenarios correct, 0 violations.
- Phase 6 M2 OCR benchmark (simulated): 212 scenarios, accuracy 1.0,
  CER 0.0, WER 0.0, exact numeric accuracy 1.0, 0 violations.
- Phase 6 M3 visual benchmark: all accuracy fractions 1.0, redaction pixel
  coverage fraction 1.0, 0 observed security violations.
- Phase 5 adaptive routing benchmark: 160/160 scenarios correct, 0
  unauthorized dispatch attempts.
- Connectivity state benchmark: completed with the recorded expected
  behaviors.

## GitHub and merge record

- Tracking issue: #458 (closed by PR #459).
- Pull request: #459 (merged).
- Merge commit (PR #459): `023fee46a718c824a9cea0baa3494263c9155ef9`.
- Follow-up documentation PR: #460 (merged).
- Follow-up documentation PR: #461 (merged).
- Final origin/main head: `ddce0f2b2f2aed3c60bb8d34746f78ae89023fc1`.
- The PR #459 merge parents are the verified baseline `00af838c96003fc09fbf1b9ec290c01a6b1631a9` and branch head `c2f04692b38b58c3fa4a3bbd4118c8658ea23da4`.
- Post-merge CI: all 10 hosted checks passed on both merge commits.

## Unsupported functionality and limitations

- The synchronous interactive CLI cannot accept another command while a
  command is being processed; this is a documented limitation, not
  implemented cooperative cancellation.
- Apple Vision recognition is unavailable (timeouts) in the verification
  environment.
- Semantic image understanding, fullscreen capture, display capture and
  concurrent interactive cancellation are not implemented or verified.
- No physical macOS mutations (application launch, window moves, AppleScript
  execution) were performed.
