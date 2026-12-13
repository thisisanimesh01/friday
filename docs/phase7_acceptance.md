# Phase 7 supervised personal acceptance

## Phase 7.5.2 targeted retest

The user rated the Phase 7 experience **8.5/10**. Six measured conversation
turns averaged about 476 ms for STT processing and 1.02 seconds from finalized
STT to first synthesized audio. The user's synthetic Tesseract benchmark
measured 87.8 ms median with three successful Calculator-style reads,
100% numeric accuracy and zero character and word errors on English,
Hindi and mixed fixtures. Live screenshot-to-OCR remains open after a
capture privacy refusal.

From the project checkout, use the approved providers and voice.

```sh
FRIDAY_LANGUAGE_MODE=multilingual TESSDATA_PREFIX="$PWD/models/tessdata" \
  .venv/bin/python main.py --voice-input --speak --mode online --no-memory --diagnostics
```

1. Ask “types of machine learning बताओ”. Expect an explanation. Try
   “How do I open Calculator?” and verify that it gives information while
   leaving the desktop alone.
2. Focus Calculator with a synthetic value and say “टेक वन स्क्रीन शॉट”.
   Expect a single review. If eligible, confirm once with the current
   on-screen code and ask “Read text from the Calculator screenshot.”
   If the review is refused, record the fixed reason only. Do not report
   the capture-to-OCR workflow as verified unless it completes.
3. Ask “Which application am I using?” followed by “What about it?” Expect a
   direct request for a desktop detail. Try two unclear fragments followed
   by a clear request and check that the microphone returns to listening
   without repeating an identical clarification or triggering an action.

A metadata-only eligibility check can distinguish a restricted foreground app
from a sensitive active, visible, or target window. Launch it only during
supervised testing with Calculator focused. A privacy refusal is an expected
outcome when the relevant gate is active.

```sh
.venv/bin/python main.py --diagnose-screen-capture
```

## Phase 7.5.1 focused retest

Run from the FRIDAY checkout with the existing approved Groq and Simran
configuration. Keep Calculator and an empty TextEdit window available. Use
only a disposable Calculator value and start with Calculator focused.

```sh
FRIDAY_LANGUAGE_MODE=multilingual TESSDATA_PREFIX="$PWD/models/tessdata" \
  .venv/bin/python main.py --voice-input --speak --mode online --no-memory --diagnostics
```

Omit `TESSDATA_PREFIX` if the optional project-local pack is absent.

1. Ask “Which application am I using?”, “Show me current display information”,
   “Is it fullscreen?” and “Which display is it on?” Check that the terminal
   gives the relevant values and the spoken acknowledgments vary by question.
   Ask “What about it?” and expect a clarification. Switch to the blank window
   and confirm that a follow-up cannot reuse the Calculator identity.
2. Enter a synthetic value in Calculator. Request one screenshot, then say
   “yes” followed by the eight visible digits in English. Keep Calculator
   focused. If FRIDAY prompts for keyboard input, type `yes` and the full
   code and return focus during the four-second prompt. Expect one new file
   and no spoken code. Request a separate review and cancel it to verify
   that cancellation creates no file.
3. Ask “Read text from the Calculator screenshot.” Compare the local result
   with the known display. Record uncertainty as such if FRIDAY flags it.
4. Ask “Why is the sky blue?”, “बारिश कैसे बनती है?” and “Rainbow kaise
   banta hai?” Then say “Where is…” and pause. Expect three relevant answers,
   a clarification for the fragment, and no extra actions.
5. Repeat a harmless conversational prompt three times. Note the first turn
   separately from the warm turns. Record endpoint silence, STT processing,
   first text and first audio from diagnostics where present. For
   post-transcript latency, subtract the cumulative `STT completed` stage
   from first audio. Mark overlapping or unavailable measurements as such.
   Confirm that spoken output excludes desktop values, OCR text and codes
   and that only the intended PNG was created.

Standalone language and device-free pipeline measurements are available locally.

```sh
TESSDATA_PREFIX="$PWD/models/tessdata" .venv/bin/python main.py --ocr-status
TESSDATA_PREFIX="$PWD/models/tessdata" .venv/bin/python main.py --benchmark-ocr --ocr-engine tesseract
PYTHON_DOTENV_DISABLED=1 FRIDAY_MEMORY_ENABLED=false .venv/bin/python scripts/benchmark_phase751.py
```

The Hindi pack is the Apache-2.0 `tessdata_fast` 4.1.0 version
at commit `65727574dfcd264acbb0c3e07860e4e9e9b22185`.
The expected SHA-256 is
`4c73ffc59d497c186b19d1e90f5d721d678ea6b2e277b719bee4e2af12271825`.
The ignored installation directory `models/tessdata/` contains
`hin.traineddata` and the existing compatible `eng.traineddata`.
[Upstream asset](https://github.com/tesseract-ocr/tessdata_fast/blob/65727574dfcd264acbb0c3e07860e4e9e9b22185/hin.traineddata) ·
[Apache-2.0 license](https://github.com/tesseract-ocr/tessdata_fast/blob/65727574dfcd264acbb0c3e07860e4e9e9b22185/LICENSE)

Detailed private speech needs separate listening approval. To audition the
installed Libra Nina local voice, use the existing supervised audition
utility. Select Libra Nina, toggle playback with `p`, and try “You're
currently using Calculator, Boss”, “No, the window isn't fullscreen” and
“It's on your primary display.” Use only these synthetic samples.

```sh
.venv/bin/python scripts/phase_4_3_audition_cli.py --play
```

## Phase 7.5.1 measured corrections

The original desktop response used one static generic acknowledgment. The
display-layout route explicitly closed the session's identity channel. The
correction uses static, intent-specific speech and keeps the identity channel
for related reads. An ambiguous question asks for a detail without observing
the desktop or invoking a model.

Confirmation had been using package presence as a model availability check
and the conversation language for digit decoding. The cloud voice path now
requires a locally loadable model that supplies measured recognition metadata.
It uses English for the pending code and switches to keyboard input if the
local path is unavailable. The existing capture grant still checks scope,
identity, expiry and single use. A replay during the original review lifetime
stays on the device. Actual local digit recognition and perceived voice
quality require the supervised retest.

On an Apple M1 with 8 GiB, the same synthetic voice fixtures produced these
median and p95 timings in milliseconds. The warmed benchmark processed 120
turns with simulated providers and devices. The local-action row includes
registry dispatch and synthetic observation.

| Stage | Baseline median / p95 | Candidate median / p95 |
| --- | ---: | ---: |
| Endpoint trailing silence, audio timeline | 1520 / 1520 | 1520 / 1520 |
| STT stub completion | 0.0029 / 0.0123 | 0.0024 / 0.0058 |
| Desktop intent classification | 0.0424 / 0.2563 | 0.0311 / 0.0885 |
| Local action with simulated adapter | 0.0379 / 0.1174 | 0.0345 / 0.0689 |
| LLM stub to first token | 0.0002 / 0.0005 | 0.0002 / 0.0005 |
| TTS stub to first PCM | 0.0002 / 0.0007 | 0.0002 / 0.0004 |
| Final transcript to first PCM | 0.2689 / 2.7383 | 0.2513 / 1.9723 |
| Metadata turn, post-STT to first PCM | 0.2359 / 1.0213 | 0.2267 / 0.5420 |
| Warm total compute per turn | 4.1916 / 18.7878 | 3.9664 / 7.4180 |

The first import and turn took 934.3 ms and 779.1 ms in this pair. Cold
times varied across runs. Peak RSS was 100.8 and 92.5 MiB. Mean process
CPU was 38.5% and 79.0% with a peak per-turn reading of about one logical
core in both runs. Short sampling windows and concurrent host activity
limit resource comparisons. PCM was never played. Actual provider latency,
audible response latency and live capture latency remain unmeasured.
The existing endpoint settings and authorized cloud streaming paths are used.

The matched, network-denied Tesseract runs used the same generated images
and installed language data. Median end-to-end OCR latency across 12 valid
fixtures was 127.7 ms before and 112.3 ms after. Calculator output improved
from two exact displays out of three to three out of three. The baseline
miss included keypad artifacts. The candidate uses sparse recognition and a
bounded display region, and labels uncertain output. The actual display
contents from the reported personal test are unknown. English, Devanagari
and mixed fixtures each had zero character and word errors on Tesseract.
The small English fixture still had 5.88% character and 33.33% word error.
The invalid PNG was rejected. Apple Vision advertised English and Hindi,
but its network-denied processing did not yield verified text on the test host.

## Original Phase 7.5 release evidence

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
