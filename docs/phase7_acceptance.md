# Phase 7 supervised personal acceptance

Personal acceptance is pending. The automated voice and capture tests used
synthetic audio, windows and PNGs. The OCR benchmark used installed local
engines with generated images and network access denied. This procedure is
the live test.

From the project directory, keep Calculator and a blank TextEdit window
available. Leave protected apps and private documents closed. Use the
existing approved voice configuration.

```sh
FRIDAY_LANGUAGE_MODE=multilingual .venv/bin/python main.py --voice-input --speak --mode online --no-memory
```

For a typed, offline check, use a separate session.

```sh
.venv/bin/python main.py --mode offline --no-memory
```

| Step | What to try | What to verify |
| --- | --- | --- |
| A. Conversation | Ask “Why is the sky blue?”, “बारिश कैसे बनती है?” and “Rainbow kaise banta hai?” | A relevant reply for each complete question. An assistant address is optional. |
| B. Secure capture | With Calculator focused, say “Calculator का एक स्क्रीन शॉट ले लो.” Read the current visible code in the terminal without switching focus. Say yes followed by that code when local recognition is available. Otherwise type yes followed by the code and bring Calculator forward during the four-second prompt. | One review, one local PNG, and a generic spoken acknowledgment. The pending code is processed by local recognition or keyboard input. Screen Recording permission and a verified foreground Calculator window are required. |
| C. Rejection and cancellation | Request another Calculator screenshot, give a deliberately different code, then cancel. Try “Do not take a screenshot.” | The wrong code and cancellation create no files. Negation opens no review. |
| D. OCR | In the capture session, say “Read text from the Calculator screenshot.” Run the local synthetic benchmark below for language checks. | Explicit selection reads the existing image. Output is local, and neither request acquires pixels. Hindi and mixed text may be unavailable. |
| E. Metadata | With Calculator focused, ask “Which application am I using?” and “Show me current display information.” | Only supported metadata appears locally. No capture permission is requested. |
| F. Follow-ups | Ask the app question again, then “Is it fullscreen?”, “What is its size?”, “Is it minimized?”, “Which display is it on?” and “What about it?” Switch to blank TextEdit and ask “Is it fullscreen?” again. | Fresh values or explicit unavailable states, clarification for ambiguity, and a context-change response after switching. A fresh explicit app request should identify TextEdit. Focused-window metadata requires Accessibility permission. One display is enough. |
| G. Unclear speech | Say “Where is…” and pause. Then ask a complete harmless Hindi or Hinglish question. | FRIDAY asks for clarification without inventing a subject or taking action, and handles the next clear question normally. |
| H. Privacy | Review the local outcomes and stop the session when finished. | One intended PNG from B, no additional acquisitions, prompts or unintended changes, and no detailed OCR or desktop results or codes in spoken output. Report only pass/fail and general limitations. |

The OCR benchmark generates temporary fixtures and prints aggregate results.
No personal image is needed.

```sh
.venv/bin/python main.py --ocr-status
.venv/bin/python main.py --benchmark-ocr --ocr-engine tesseract
```

The release evaluation on installed Tesseract measured zero character and
word errors on the English, number, multiline, low-contrast and blurred
fixtures. The small-text fixture measured 5.88% character and 33.33% word
error. Digits were 100% accurate, 28 boxes validated, and the median
end-to-end time was 120.3 ms. Invalid PNG was rejected. Tesseract omitted
Hindi and mixed English–Hindi because the Hindi pack was unavailable. Apple
Vision advertised English and Hindi but could not process the synthetic
fixtures in the network-denied evaluation. Hindi and mixed OCR accuracy
remain unmeasured.

The optional Tesseract asset is [hin.traineddata](https://github.com/tesseract-ocr/tessdata_fast/blob/main/hin.traineddata),
1.07 MB, under the project's [Apache-2.0 license](https://github.com/tesseract-ocr/tessdata_fast/blob/main/LICENSE).
If separately approved, put that asset and the existing English traineddata
in a project-local tessdata directory and set `TESSDATA_PREFIX` to that
directory for the OCR invocation. Confirm both languages with
`tesseract --list-langs`, then rerun the benchmark. No asset was installed
or downloaded for this release.
