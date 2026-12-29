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
