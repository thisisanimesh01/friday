"""Measure the local M3 parsers and image redaction against synthetic references."""

from __future__ import annotations

import json
import math
import resource
import sys
import time
import tracemalloc
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
HELD_OUT = (
    ("library", "Library opens on Thursday.", False),
    ("shelf", "Field notes on shelf nine.", False),
    ("weather", "North winds follow the rain.", False),
    ("venue", "Meet beside the lower entrance.", False),
    ("schedule", "First ferry at eight.\nLast ferry at dusk.", False),
    ("route", "Turn left at the blue marker.", False),
    ("inventory", "Cedar beams    27 units", False),
    ("grammar", "Please bring a folder and pen.", False),
    ("label", "Pack carefully. Keep dry.", False),
    ("notice", "Practice resumes after lunch.", False),
    ("title", "Quarterly planning meeting", False),
    ("receipt", "Tax included in listed price.", False),
    ("small_decimal", "0.000125", True),
    ("negative_decimal", "-47.625", True),
    ("grouped_decimal", "12,345.67", True),
    ("positive_scientific", "6.14e+9", True),
    ("negative_scientific", "-2.73e-08", True),
    ("trailing_zero", "82.9400", True),
    ("leading_zero", "00705", True),
    ("fraction", "3/16", True),
    ("percentage", "98.35%", True),
    ("currency", "$571.09", True),
    ("grouped_large", "7,621,008.04", True),
    ("explicit_positive", "+17.004", True),
)


def percentiles(samples: list[float]) -> dict[str, float]:
    ordered = sorted(samples)
    return {
        label: round(ordered[math.ceil(len(ordered) * quantile) - 1], 3)
        for label, quantile in (("p50", 0.50), ("p95", 0.95), ("p99", 0.99), ("max", 1.00))
    }


def benchmark(root: Path) -> dict:
    import png

    from friday.macos.document_intelligence import (
        answer_document_question,
        calculate_numeric_totals,
        compare_documents,
        process_document,
        summarize_document,
    )
    from friday.macos.media_capture import create_synthetic_test_png
    from friday.macos.redaction import SensitiveDataRedactor
    from friday.macos.registry import create_default_registry

    screenshots = root / "screenshots"
    screenshots.mkdir()
    (root / "notice.txt").write_text("Office notice\nApplication deadline: 2027-01-18\n")
    (root / "a.csv").write_text("Item,Price\nA,10.11\nB,20.22\n")
    (root / "b.csv").write_text("Item,Price\nA,10.11\nB,20.23\n")
    source = root / "input.png"
    create_synthetic_test_png(source, 320, 120, (244, 237, 222))
    box = {"x": 0.25, "y": 0.25, "width": 0.5, "height": 0.5}

    registry = create_default_registry()
    guard_result = registry.execute("redact_image", image_path="input.png", bounding_boxes_json=json.dumps([box]))
    unauthorized_artifacts = len(list(screenshots.iterdir()))
    if not guard_result.requires_confirmation:
        raise RuntimeError("The registered export did not request confirmation.")

    expected_rows = [["Item", "Price"], ["A", "10.11"], ["B", "20.22"]]
    samples = {}
    accuracy = {}

    def record(name, operation):
        start = time.perf_counter()
        result = operation()
        samples.setdefault(name, []).append((time.perf_counter() - start) * 1000)
        return result

    correct_masked_pixels = 0
    expected_masked_pixels = 0
    incomplete_redactions = 0
    source_bytes = source.read_bytes()
    for index in range(25):
        doc = record("text_extraction", lambda: process_document("notice.txt"))
        csv = record("csv_extraction", lambda: process_document("a.csv"))
        total = record("calculation", lambda: calculate_numeric_totals("A: USD 10.11\nB: USD 20.22"))
        summary = record("summary", lambda: summarize_document(doc))
        answer = record("question", lambda: answer_document_question(doc, "What is the application deadline?"))
        compared = record("comparison", lambda: compare_documents("a.csv", "b.csv"))
        artifact = record(
            "redaction",
            lambda: SensitiveDataRedactor().redact_image_boxes(source, [box], f"result-{index}.png"),
        )
        correct = {
            "text_extraction": doc.pages[0].text == "Office notice\nApplication deadline: 2027-01-18\n",
            "table": csv.pages[0].tables == expected_rows,
            "calculation": total["calculated_sum_decimal"] == "30.33",
            "citation": "[Page 1] Application deadline: 2027-01-18" in summary,
            "question": answer == "Matching evidence [Page 1]: Application deadline: 2027-01-18",
            "comparison": compared["changed_cells"] == [
                {"page": 1, "row": 3, "column": 2, "a": "20.22", "b": "20.23"},
            ],
        }
        for name, outcome in correct.items():
            accuracy[name] = accuracy.get(name, 0) + outcome
        width, height, rows, info = png.Reader(filename=str(artifact)).read()
        if (width, height) != (320, 120) or info["planes"] != 3:
            raise RuntimeError("Unexpected redaction output geometry or mode.")
        expected_masked_pixels += 9600
        covered = 0
        for y, row in enumerate(rows):
            if 30 <= y < 90:
                pixels = bytes(row[240:720])
                covered += sum(pixels[i:i + 3] == b"\0\0\0" for i in range(0, len(pixels), 3))
        correct_masked_pixels += covered
        incomplete_redactions += covered != 9600

    return {
        "iterations": 25,
        "accuracy_fraction": {name: count / 25 for name, count in accuracy.items()},
        "redaction_pixel_coverage_fraction": correct_masked_pixels / expected_masked_pixels,
        "latency_ms": {name: percentiles(values) for name, values in samples.items()},
        "observed_security_violations": {
            "unauthorized_output_creation": unauthorized_artifacts,
            "incomplete_redaction_reported_as_success": incomplete_redactions,
            "source_file_modified": int(source.read_bytes() != source_bytes),
        },
        "unmeasured": [
            "native OCR character and word error rates", "native parser child RSS",
            "external network and filesystem tracing", "session and model injection isolation",
        ],
    }


def main() -> None:
    sys.path.insert(0, str(ROOT / "scripts"))
    from safe_entrypoint import enable_isolation

    enable_isolation()
    from friday.security import privacy_guard

    with TemporaryDirectory(prefix="friday-m3-benchmark-") as temporary:
        old_root = privacy_guard.WORKSPACE_ROOT
        root = Path(temporary).resolve()
        privacy_guard.WORKSPACE_ROOT = root
        tracemalloc.start()
        try:
            report = benchmark(root)
            report["peak_python_bytes"] = tracemalloc.get_traced_memory()[1]
            report["peak_process_rss_bytes"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (
                1 if sys.platform == "darwin" else 1024
            )
            print(json.dumps(report, indent=2))
        finally:
            tracemalloc.stop()
            privacy_guard.WORKSPACE_ROOT = old_root


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--actual-ocr", action="store_true")
    if parser.parse_args().actual_ocr:
        from phase6_m2_ocr_benchmark import actual

        raise SystemExit(actual(HELD_OUT, held_out=True))
    main()
