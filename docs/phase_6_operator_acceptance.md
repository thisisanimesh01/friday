# Phase 6 operator acceptance

## Synthetic document and export checks

Use a synthetic document in the configured Friday workspace. Select it
in the conversation with `Inspect document sample.txt`, then ask
`What is its deadline?`. Change the fixture and repeat the question. The
application should ask you to select it again. For example,
create a two-row CSV with a header and a quoted field containing a comma.

1. Run `friday --inspect-document sample.csv` and
   `friday --extract-table sample.csv`. Compare the displayed cells with the
   source, including quoted fields and duplicate rows.
2. Run `friday --summarize-doc sample.txt` and
   `friday --ask-doc sample.txt "What is the application deadline?"` against
   a text fixture with a known deadline. Check the cited page and exact value.
   Ask a question absent from the fixture and expect insufficient evidence.
3. Only when you want an artifact, run
   `friday --inspect-document sample.csv --export-doc json`. Verify the file
   in the workspace exports directory. In a private session, no export should
   appear.
4. In the conversation, use `Preview sensitive regions in input.png` with a
   synthetic PNG containing fixture text. Inspect the proposed coordinates and
   check that the preview creates no output. An empty proposal does not establish
   that the image is safe to distribute.
5. In a non-private conversation, read the same synthetic PNG with `Read text
   from input.png` and ask `Redact sensitive information from this image`.
   Verify the workspace contains no new file at preview. Change the fixture
   and approve to verify the stale plan fails. Read the fixture again, request
   a fresh review, and approve only if the coordinates and destination match.
6. Run the redaction regression tests for the registered confirmation path and
   for pixel verification. For a supervised artifact check, use a synthetic PNG
   with a known rectangle. Inspect both the untouched source and the black
   rectangle in the exported PNG before distributing any derivative.

## Physical desktop observation

Use the existing [M1 operator procedure](phase_6_m1_visual_foundation.md) only
when explicitly authorized and supervised. For local OCR, use the
[M2 synthetic benchmark](phase_6_m2_local_ocr.md) and record engine timeouts
separately from recognized text. M3 development does not authorize additional
capture modes.

## MacBook Air M1 physical acceptance procedure

Physical acceptance is operator-controlled and must not be automated. On a
MacBook Air (M1), with the Friday workspace configured and no real private
documents available, run the following supervised checks.

1. Authorized workspace document inspection: in a text conversation, inspect
   an authorized workspace document (`Inspect document sample.txt`) and
   confirm the response reports the source and no link or protected-path
   access.
2. Document summaries and grounded questions: summarize the same document
   and ask a question with a known fixture answer. Confirm quoted excerpts
   carry source page positions, and an unanswerable question reports
   insufficient evidence.
3. CSV totals and cell comparisons: with a two-row CSV fixture, request the
   column total and a comparison against another CSV. Confirm the totals
   and the changed-cell count against values calculated from the fixtures.
4. Local image OCR: read a synthetic workspace PNG with
   `Read text from input.png` and confirm recognized text, engine status,
   and any prompt-injection warning. Do not treat unrecognized text as
   semantic image understanding.
5. Sensitive-region detection: run `Preview sensitive regions in input.png`
   and confirm candidate rectangles, uncertainty flags, and no artifact.
6. Redaction preview: confirm the proposed rectangles and that no output
   file exists yet.
7. Typed approval: approve the redaction review by typing the displayed
   confirmation. Confirm the review is single-use and that changing the
   source before approval fails the stale-plan check.
8. Verified redacted PNG publication: confirm the published PNG has
   opaque black pixels exactly in the approved regions, unchanged pixels
   elsewhere, unchanged source identity and digest, and that the source
   remains unchanged.
9. Cancellation and session isolation: cancel an active redaction review
   and confirm no artifact is published. Open a second conversation
   session and confirm it cannot read or publish artifacts from the first
   session.

## Phase 6 final runtime hardening: automated checks

The Phase 6 final runtime hardening (issue #458) added automated checks
only; no physical macOS mutation was authorized or performed.

Verified automated behavior:

- Document analysis on a PNG forwards the session-bound cancellation event
  into the OCR extraction; cancellation observed during the in-flight OCR
  path yields a `"cancelled"` result with no pages and no export.
- Redaction publication is blocked when the session-bound cancellation event
  is set; no redacted PNG is published.
- OCR cancellation raises before extraction or export; a cancelled result is
  never reported as success (verification layer classifies status
  `"cancelled"` as `refused`).
- The AppleScript template verification extracts templates with `ast` and
  syntax-checks each template without executing the body.

Native measurements (local synthetic fixtures, network disabled):

- Tesseract 5.5.2: 8/8 recognized, CER 0.92%, WER 9.52%, exact numeric
  4/5, p50 202.7 ms, p95 532.0 ms, max 532.0 ms, peak engine RSS about
  37.9 MiB, timeout frequency 0/8.
- Apple Vision: the helper binary builds, but all 8 recognition attempts
  timed out (15 s each), so recognition is unavailable in this environment.

Unsupported functionality (not claimed): fullscreen capture, display
capture, semantic image understanding, concurrent interactive cancellation,
and AppleScript template syntax validation for the browser/Spotify template
families (those require target application dictionaries).

Physical acceptance still requires the operator per the procedure above.
