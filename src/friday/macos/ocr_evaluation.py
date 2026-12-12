"""Held-out OCR evaluation using generated fixtures in a temporary directory."""

import json
import re
import statistics
import unicodedata
from pathlib import Path
from tempfile import TemporaryDirectory

from friday.macos.ocr import (
    OCRLanguageError,
    OCRUnavailableError,
    _extract_pixels,
    create_synthetic_ground_truth_image,
)

CASES = (
    ("english", "Harbor lights guide the ferry.", ["en-US"], 35, 0.0, False),
    ("hindi", "कमल ने नई किताब पढ़ी।", ["hi-IN"], 35, 0.0, False),
    ("mixed", "Platform 4: अगली ट्रेन तैयार है।", ["en-US", "hi-IN"], 37, 0.0, False),
    ("numbers", "947201.38", ["en-US"], 54, 0.0, False),
    ("multiline", "North garden gate\nSeven yellow tulips\nOpen at nine", ["en-US"], 28, 0.0, False),
    ("small", "Cabin lights off.", ["en-US"], 13, 0.0, False),
    ("low_contrast", "Silver thread on white paper", ["en-US"], 26, 0.8, False),
    ("blur", "Blue kettle on the shelf", ["en-US"], 26, 0.0, True),
    ("calculator", "902147.58", ["en-US"], 39, 0.0, False),
    ("calculator_negative", "-0.407", ["en-US"], 31, 0.0, False),
    ("calculator_dim", "75106.32", ["en-US"], 24, 0.55, True),
    ("empty", "", ["en-US"], 32, 0.0, False),
)


def _distance(expected, actual):
    row = list(range(len(actual) + 1))
    for index, first in enumerate(expected, 1):
        previous, row = row, [index]
        for position, second in enumerate(actual, 1):
            row.append(min(row[-1] + 1, previous[position] + 1, previous[position - 1] + (first != second)))
    return row[-1]


def _normal(text):
    return " ".join(unicodedata.normalize("NFC", text).split())


def run_evaluation(preferred_engine: str = "auto") -> int:
    """Print aggregate engine evidence without exposing even synthetic OCR output."""
    latencies = []
    failed = False
    with TemporaryDirectory(prefix="friday-ocr-evaluation-") as temp:
        try:
            for name, expected, languages, size, ink, blur in CASES:
                calculator = name.startswith("calculator")
                image = create_synthetic_ground_truth_image(
                    expected, name + ".png", font_size=size, font_name="Arial Unicode MS",
                    width=360 if calculator else 950, height=420 if calculator else 220,
                    directory=Path(temp), ink=ink, blur=blur, calculator=calculator,
                )
                try:
                    result = _extract_pixels(
                        image.read_bytes(), languages, preferred_engine, "calculator" if calculator else "general",
                    )
                except OCRLanguageError:
                    print(json.dumps({"case": name, "status": "unsupported_language"}))
                    continue
                except (OCRUnavailableError, OSError, RuntimeError):
                    failed = True
                    print(json.dumps({"case": name, "status": "engine_unavailable"}))
                    continue
                actual = _normal(result.text)
                reference = _normal(expected)
                latencies.append(result.latency_seconds)
                ref_digits = re.findall(r"\d", reference)
                got_digits = re.findall(r"\d", actual)
                print(json.dumps({
                    "case": name, "engine": result.engine, "languages": result.languages, "status": result.status,
                    "cer": _distance(reference, actual) / len(reference) if reference else None,
                    "wer": _distance(reference.split(), actual.split()) / len(reference.split()) if reference else None,
                    "digit_accuracy": max(0, 1 - _distance(ref_digits, got_digits) / len(ref_digits)) if ref_digits else None,
                    "boxes_validated": len(result.elements), "milliseconds": round(result.latency_seconds * 1000, 1),
                }))
            try:
                _extract_pixels(b"not an image", ["en-US"], preferred_engine, "general")
            except ValueError:
                print(json.dumps({"case": "invalid", "status": "rejected"}))
            else:
                return 1
        except (OCRUnavailableError, OSError, RuntimeError):
            print("The real-engine OCR evaluation could not finish on this host.")
            return 1
    if latencies:
        print(f"Median end-to-end OCR latency: {statistics.median(latencies) * 1000:.1f} ms")
    return int(failed)
