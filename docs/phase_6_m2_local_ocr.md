# Phase 6 M2 — Local OCR and on-screen text

Friday reads an explicitly selected workspace PNG or the verified Calculator
window capture from the current conversation. The existing Vision and
Tesseract adapters run on the local machine. Production language selection is
English. Raw installed language diagnostics and historical multilingual
adapter tests are separate from production dispatch. Install or provision native
tools separately if they are missing.

## Authorization and input

Calculator provenance records the capture session, authorized path, file
identity and content digest after verified M1 publication. OCR reopens the
path through workspace directory descriptors and compares the same file
identity and digest. Replacing the file with identical bytes still invalidates
it. An unverified screenshot and a screenshot from another conversation are
refused. Reading a capture never starts a screenshot. A fresh capture still
requires the Phase 6 M1 review and visible code.

Workspace input is bounded to 1 MiB and opened with no-follow and single-link
checks. OCR runs against a private immutable byte snapshot. The PNG validator
checks CRCs, encoding, dimensions and decoded length before native recognition.
Recognition validates engine identity, language, dimensions, finite boxes,
confidence and output size. Installed backends fall back only within the
operation deadline. Cancellation discards an active result and stops a local
subprocess at its next cancellation check. The single interactive input loop
cannot accept a second command while it is blocked in the first turn.

Calculator recognition requires a single high-confidence intact reading above
the keypad. It preserves the observed characters, rejects competing readings
and ambiguous comma grouping, and labels uncertain output. General text,
English code, numbers, and multiline OCR preserve the recognition result and
structured boxes. Code and number requests disable Vision language correction.

## Conversation, privacy and export

OCR results are local display data. Extracted instructions cannot become
registry actions, follow-up prompts, cloud requests or persistent conversation
memory. The per-session result supports bounded recall and explicit TXT or
JSON export. A new extraction or session reset clears stale context. Status
requests report English availability without exercising capture.

An export uses an exclusive filename inside workspace exports and verifies
publication by reading the bytes back. Private sessions refuse export. OCR
results and path arguments are kept out of general audit logging. Known
credential and sensitive-title patterns are redacted. Pattern matching cannot
identify every sensitive string. Review extracted text before exporting it.

## Reproducible verification

```sh
bash .github/ci/offline-test.sh python -m pytest -q \
  tests/test_local_ocr.py tests/test_ocr.py tests/test_phase6_m2_ocr_acceptance.py
bash .github/ci/offline-test.sh python benchmarks/phase6_m2_ocr_benchmark.py
bash .github/ci/offline-test.sh python benchmarks/phase6_m2_ocr_benchmark.py --actual
```

The case manifest defines independent expectations. The harness observes
production conversation, registry dispatch, adapter calls, results and
workspace changes. The same evaluator rejects injected wrong results. The
simulated benchmark reports application-path latency and Python traced memory.
The macOS actual-engine benchmark uses generated English images with fixed
ground truth, records engine wall latency and peak RSS, and excludes rendering
from engine latency. Neither benchmark reads real screen data.

## Measured results

The simulated production-path benchmark passed 212 scenario contracts and
reported zero violations in all nine monitored categories. The evaluator
separately rejected 31 deliberately incorrect outcomes. Simulated latency
was 3.43 ms at p50 and 5.17 ms at p95, with 2,086,674 peak traced Python bytes.

On eight generated English images, the installed Tesseract recognized all
eight, with 0.92% character error rate, 9.52% word error rate and 4/5 exact
numeric readings. Tesseract measured 217.5 ms at p50 and 395.4 ms at p95,
with 39,976,960 bytes peak engine RSS. Apple Vision timed out on all eight attempts under the
isolated test conditions. Vision support on this host outside the isolated
run remains unverified. The engine sample is small and excludes physical
on-screen images.

## Operator-controlled acceptance

Use a disposable, non-private fixture in the approved workspace and start
Friday in offline mode with dotenv loading disabled.

```sh
PYTHON_DOTENV_DISABLED=1 python main.py --mode offline
```

Ask “Check OCR status”, “Show supported production OCR languages”, and “Read
text from images/fixture.png”. Compare the on-screen output with the fixture.
Ask “What text did you find?” and verify it does not rerun recognition. If the
fixture is safe to disclose, explicitly request “Export the extracted text as
JSON” and verify one new workspace export. For Calculator OCR, use one cleared
Calculator capture approved through [the M1 runbook](phase_6_m1_visual_foundation.md#operator-controlled-acceptance),
then say “Read the Calculator display” in the same conversation. Physical
acceptance remains pending.
