# FRIDAY 7.2 Local OCR and Text Extraction

FRIDAY uses the existing Apple Vision helper first when it advertises every
requested language and can process the image. An installed Tesseract binary
can serve as a local fallback if its language packs cover the request. Language
inspection reports the installed engines' advertised support. Recognition
quality must be measured separately.

Select one RGB or RGBA PNG in the FRIDAY workspace. The current boundary is an
8-bit, non-interlaced PNG up to 1 MiB, with at most 8 million pixels and 8,192
pixels along either axis. FRIDAY rejects protected paths, links, aliases,
changed inputs and invalid pixel streams. It takes a bounded snapshot for
local processing. OCR creates no new screenshot. The request `Read the
Calculator screenshot` selects the most recent Calculator capture verified in
the running FRIDAY process. The capture reference expires when the process
ends. Unclear requests such as `Screenshot ka text padho` ask for the exact
filename.

The result reports text, top-left pixel boxes, available confidence, configured
languages and status. Apple Vision returns line boxes. Tesseract returns word
boxes and groups lines from its layout data. FRIDAY distinguishes empty images,
low confidence, unavailable languages or engines, invalid input, privacy
rejection and processing failure. OCR text is displayed as untrusted content
and does not trigger actions. It stays out of providers, conversational memory
and persistent logs. Explicit non-private CLI exports are local, exclusive
files. The accepted screenshot, audio and redaction boundaries stay in force.

## Measured engine results

`--benchmark-ocr --ocr-engine tesseract` was run with network access denied
against generated held-out fixtures. The installed engine recognized the
English, numeric, multiline, low-contrast and blurred references with **0%
CER and WER**, and read every digit in the numeric fixture. Small text measured
**5.88% CER and 33.33% WER**. All **28 returned boxes** passed geometry
validation. Empty input returned no text, malformed input was rejected, and
Hindi and mixed Hindi-English reported unsupported language. Median
end-to-end latency was **118.6 ms**, with a **103.5–232.8 ms** range over the
seven processed cases. Metrics normalize Unicode and whitespace. The
multiline fixture also exercises line grouping.

Apple Vision advertised English and Hindi on the host, but its recognition
request timed out in the strict network-denied sandbox. There is no measured
Apple Vision or Devanagari accuracy for this candidate. Mocked English and
Hindi selection tests cover the interface and do not establish recognition
accuracy.

## Supervised acceptance

Run from the FRIDAY repository on macOS using the existing project virtual
environment and installed Tesseract. This sequence denies network access,
uses a disposable home and creates only synthetic fixtures. Expect three
English lines including `947201.38`, either recognized Hindi or an
unsupported-language message, an invalid-input refusal, and a clarification
followed by a local typed OCR result. The typed request uses automatic engine
selection and can wait through the Apple Vision timeout before falling back.
The final checks verify that the test left no OCR audit or export.

```sh
set -eu
trial=$(mktemp -d)
trial=$(cd "$trial" && pwd -P)
trap 'rm -rf -- "$trial"' EXIT
run_local() {
  /usr/bin/sandbox-exec -p '(version 1)(allow default)(deny network*)' \
    env -i HOME="$trial" TMPDIR="$trial" PATH="$PATH" PYTHONPATH=src \
    PYTHON_DOTENV_DISABLED=1 PYTHONDONTWRITEBYTECODE=1 FRIDAY_MEMORY_ENABLED=false \
    FRIDAY_STARTUP_GREETING=false .venv/bin/python "$@"
}
run_local - <<'PY'
from friday.macos.ocr import create_synthetic_ground_truth_image
from friday.security import privacy_guard

folder = privacy_guard.WORKSPACE_ROOT / "images"
folder.mkdir(parents=True)
create_synthetic_ground_truth_image(
    "Sample harbor\n947201.38\nOpen at nine", "english.png",
    directory=folder, width=700, height=220, font_size=30,
)
create_synthetic_ground_truth_image(
    "कमल ने नई किताब पढ़ी।", "hindi.png", directory=folder,
    font_name="Arial Unicode MS", font_size=35,
)
(folder / "invalid.png").write_bytes(b"not a PNG")
PY
run_local main.py --private --ocr-status
run_local main.py --ocr-image images/english.png --ocr-engine tesseract --ocr-languages en-US
run_local main.py --ocr-image images/hindi.png --ocr-engine tesseract --ocr-languages hi-IN || test "$?" -eq 1
if run_local main.py --ocr-image images/invalid.png --ocr-engine tesseract; then
  printf '%s\n' 'Invalid input was unexpectedly accepted.' >&2
  exit 1
fi
printf 'Read this screenshot.\nRead text from images/english.png\nexit\n' |
  run_local main.py --private --quiet
test ! -e "$trial/Library/Application Support/Friday/logs/macos_actions.jsonl"
test -z "$(ls -A "$trial/Desktop/friday workspace/exports" 2>/dev/null || true)"
```
