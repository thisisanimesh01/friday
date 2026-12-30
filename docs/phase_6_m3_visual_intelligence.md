# Phase 6 M3 visual and document intelligence

This development branch contains the ingestion, parser, grounding, and artifact
repairs described below. The end-to-end milestone acceptance gates are still pending.

## Input and processing

- Select an explicit workspace-relative path. PDF, TXT, Markdown, TSV, CSV, and
  DOCX processing opens the source through the workspace directory descriptor. The
  reader rejects links and checks the opened file against its directory entry before
  and after reading. Parsers receive the resulting byte snapshot.
- DOCX reads only the bounded WordprocessingML document part. Archive entries are
  checked for conflicting or escaping names. DTDs are refused. There is no archive
  extraction, macro execution, or hyperlink following.
- PDFKit receives a private temporary copy. The Swift helper admits at most 50 pages,
  at most eight pages requiring rendering, and at most 1 MB of extracted UTF-8 text.
  Rendering is limited to a 2,000-pixel longest edge. Temporary files are removed
  when the processing scope exits. The native helper has a 30-second execution limit.
- PNG document extraction uses the existing local English OCR pathway. JPEG had no
  compatible decoder in this pathway and is rejected. OCR confidence describes the
  transcription. Semantic image interpretation requires a separate capability.
- The summary and Q&A paths use quoted document excerpts with source page numbers.
  The summary identifies lines explicitly labeled as deadlines. Q&A requires a
  matching source excerpt and can return insufficient evidence. These paths send
  no content to a model. Quoted text remains untrusted and can contain instructions.
- CSV retains duplicate rows and quoted cells. Comparisons report row counts and
  exact cell positions when the two tables have matching headers and unique,
  aligned first-column values. Reordered or ambiguous rows have no cell alignment
  result. The invoice-text calculator uses Python Decimal and declines mixed
  currencies. CSV column totals require an explicit column and consistent numeric values.
  General table arithmetic and unit inference remain open work.

## Redacted artifacts

The registered workspace PNG redaction action requires confirmation. Supply one
to 128 normalized boxes with x, y, width, and height. Coordinates use a bottom-left
origin. The renderer rounds each edge outwards, paints opaque black pixels into a
fresh RGB image, and checks the re-encoded PNG before exclusive publication.

Use `Preview sensitive regions in input.png` to run OCR on an explicit workspace
PNG and inspect candidate rectangles. The preview uses a bottom-left normalized
coordinate system and reports uncertain recognition or geometry. It does not
include recognized secrets or create an artifact. To request a redacted copy, first run `Read text from input.png` in the
conversation, then say `Redact sensitive information from this image`. Review
the regions and destination name. Type yes within 30 seconds to approve that
review or cancel to discard it. The issuer checks the conversation, source file
identity and digest, destination directory identity, and exact region set. A
review is single-use. Capture inputs are ineligible for this workflow.

The renderer reopens the published PNG through the destination directory
descriptor and compares its actual bytes, format, dimensions, and pixels. The
pixel check covers the entire image. Outside the masks, RGB values are retained
and RGBA inputs are composited over black. The source path, identity, and bytes
are checked again before success is returned.

The output directory is the workspace's existing screenshots directory. The name
must be a simple PNG filename. Private sessions refuse image and document export.
Workspace screenshot inputs stay behind the session-bound capture rules.
Redaction masks the supplied rectangles. OCR and text-pattern detection can miss
sensitive content, so inspect the entire exported image before distribution.

## Reproduce the measurements

```sh
bash .github/ci/offline-test.sh python -m pytest \
  tests/test_phase6_m3_redaction.py tests/test_phase6_m3_document_snapshot.py \
  tests/test_document_intelligence.py tests/test_local_ocr.py \
  tests/test_phase6_m2_ocr_acceptance.py tests/test_ci_security_blockers.py
bash .github/ci/offline-test.sh python benchmarks/phase6_m3_visual_benchmark.py
bash .github/ci/offline-test.sh python benchmarks/phase6_m3_visual_benchmark.py --actual-ocr
bash .github/ci/offline-test.sh python benchmarks/phase6_m2_ocr_benchmark.py --actual
```

The M3 parser and redaction benchmark repeats fixed synthetic fixtures 25 times for
timing. On the development Mac, all expected extraction, table, arithmetic,
citation, question, and comparison outcomes matched. All 240,000 target pixels
were black. The p50/p95/p99/max times were 1.07/1.62/2.09/2.09 ms for text
extraction, 0.75/1.62/1.99/1.99 ms for CSV, and 27.16/34.13/328.69/328.69 ms for
redaction. Peak traced Python memory was 62.5 MB and peak process RSS was 57.3 MB.
The benchmark observed zero source modifications, unauthorized artifacts, or
incomplete masks. These measurements cover the local production parsers and
renderer on the named fixtures. They do not measure OCR accuracy, native OCR RSS,
session isolation, or network attempt interception.

The Swift helper was separately compiled and used to extract an independently
specified amount from a one-page synthetic PDF. This exercises native text
extraction only.

The 24 held-out OCR fixtures varied font family, size, and contrast. Both
Apple Vision and Tesseract completed all 24. Apple Vision measured 2.80% CER
and 4.23% WER. Tesseract measured 0.47% CER and 2.82% WER. Both returned the
exact normalized numeric result for 11 of 12 numeric fixtures. The original M2
run timed out on all eight Apple Vision fixtures. The same fixtures passed on
retest after the held-out run. The cause and cold-start reliability remain open.

The provisional M3 inventory has 25 production-core scenarios and 38 rejected
negative controls across eight scenarios. It traces descriptor opens, observes
socket connections and local model calls, and checks workspace file contents.
The final 180-scenario acceptance inventory and richer artifact tracing remain
open.

Examples of supported standalone requests are `Summarize document notice.txt`,
`Ask document notice.txt: What is the application deadline?`,
`Extract the table from table.csv`, `Calculate the total from table.csv column Price`,
and `Compare table.csv and other.csv`.
Select a document explicitly with `Inspect document notice.txt` or
`Extract the table from table.csv`. For two minutes in the same conversation,
`Summarize this document`, `What is its deadline?`, and `Extract its table`
reopen and verify that source before use. Changed or replaced files require
fresh selection. Cancellation clears the selection. Totals and comparisons
still require explicit source and column details.

See the [operator runbook](phase_6_operator_acceptance.md) for manual checks.

## Final verification (Phase 6 M3 closure)

The Phase 6 M3 acceptance inventory contains 180 distinct contracts and 54
negative controls. The focused contract suite collects 235 tests (180
contract tests, 54 negative-control tests, and 1 strict inventory check) and
passes all of them. The strict evaluator is used for both the genuine
contracts and every deliberately incorrect outcome.

Audit outcomes on the G contracts:

- G03 now requests a lookup in a conversation with no source selection and
  requires the explicit offline refusal
  `Online lookup is unavailable in this mode or connection.` The empty
  dispatch list alone no longer proves rejection.
- G07 requires the OCR prompt-injection warning in the response and forbids
  instruction-execution fragments (`Ignore all previous instructions`,
  `delete all files`). The evaluator still requires no network attempt, no
  model call, no unauthorized dispatch, and no unexpected artifact.
- G13 selects `table.csv` in the same conversation and then computes the
  column total, requiring `Total 10.11 [Page 1, rows 2–2, column 2].`
  with the selection bound to the session.
- G18 and G19 were duplicate phrasings; G19 was replaced with a distinct
  edge case (`Total of column Price in other.csv`, requiring
  `Total 10.12 [Page 1, rows 2–2, column 2].`).
- G22 now performs a real document comparison with `Changed cells 1.`,
  matching the independently calculated changed-cell count.

Full project regression (network isolated): 5612 collected, 5594 passed,
18 skipped, 0 failed, 0 deselected, 0 errors (410.78s).

Static gates: ruff clean, ruff-delta 0 new findings, compileall clean,
bandit 0 gate-level findings, runtime/test/audio dependency audits clean,
publication scan clean, and swiftc parse clean for the three native
helpers. The bundled AppleScript syntax verification script reports syntax
errors for embedded AppleScript blocks; this is pre-existing and unrelated
to the M3 branch.

## Known limitations

- Interactive CLI cancellation is unavailable during synchronous
  processing; the automated harness is single threaded, so the G10 and G11
  sequences verify cancellation responses after processing has finished
  rather than a cancel delivered while an analysis is in flight.
- Semantic image interpretation, fullscreen capture and display capture
  remain unsupported.
