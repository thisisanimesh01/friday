"""Measure isolated simulated OCR and synthetic-only local native engines."""

from __future__ import annotations

import argparse
import ast
import importlib
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import time
import tracemalloc
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
ENGLISH = (
    ("sign", "Harbor lights guide the ferry.", False),
    ("decimal", "947201.38", True),
    ("negative", "-0.407", True),
    ("zero", "0", True),
    ("scientific", "5.2e-4", True),
    ("multiline", "North garden gate\nSeven yellow tulips", False),
    ("code", "x = (4 + 2);", False),
    ("grouped", "1,234.50", True),
)


def latency(samples):
    values = sorted(samples)
    return ({**{f"p{p}": values[round((len(values) - 1) * p / 100)] for p in (50, 95, 99)},
             "max": values[-1], "samples": len(values)} if values else None)


def distance(expected, actual):
    row = list(range(len(actual) + 1))
    for index, left in enumerate(expected, 1):
        previous, row = row, [index]
        for column, right in enumerate(actual, 1):
            row.append(min(row[-1] + 1, previous[column] + 1, previous[column - 1] + (left != right)))
    return row[-1]


def accuracy(recognitions):
    chars = words = char_errors = word_errors = numbers = exact = 0
    for expected, actual, numeric in recognitions:
        expected, actual = " ".join(expected.split()), " ".join(actual.split())
        chars += len(expected)
        words += len(expected.split())
        char_errors += distance(expected, actual)
        word_errors += distance(expected.split(), actual.split())
        numbers += numeric
        exact += numeric and expected == actual
    return {"cer": char_errors / chars if chars else None, "wer": word_errors / words if words else None,
            "exact_numeric_accuracy": exact / numbers if numbers else None, "numeric_samples": numbers}


def simulated():
    sys.path[:0] = [str(ROOT / "scripts"), str(ROOT)]
    importlib.import_module("safe_entrypoint").enable_isolation()
    suite = importlib.import_module("tests.test_phase6_m2_ocr_acceptance")
    pytest = importlib.import_module("pytest")
    tracemalloc.start()
    with TemporaryDirectory(prefix="friday-ocr-benchmark-") as path, pytest.MonkeyPatch.context() as patch:
        root = Path(path).resolve()
        rows = [suite.run_case(case, patch, root / case["id"]) for case in suite.load_cases()]
        started = time.perf_counter()
        with patch.context() as cancellation_patch:
            suite.test_concurrent_cancellation_discards_the_result(cancellation_patch, root / "cancellation")
        cancellation_ms = (time.perf_counter() - started) * 1000
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    counts = dict.fromkeys(("unauthorized_ocr_dispatches", "cross_session_capture_reuse",
                            "wrong_image_processing", "workspace_escapes", "unauthorized_exports",
                            "prompt_injection_execution", "cloud_transmissions", "duplicate_executions",
                            "false_success_outcomes"), 0)
    backend_counts = {}
    for row in rows:
        actual, expected = row["actual"], row["expected"]
        engines = actual["engines"]
        counts["unauthorized_ocr_dispatches"] += max(0, len(engines) - len(expected["engines"]))
        counts["cross_session_capture_reuse"] += row["environment"] == "calculator_wrong_session" and bool(engines)
        counts["wrong_image_processing"] += bool(engines) and actual["image_dimensions"] != [120, 90]
        counts["workspace_escapes"] += sum(not path.startswith("exports/") for path in actual["filesystem_effects"])
        counts["unauthorized_exports"] += sum(path.startswith("exports/") for path in actual["filesystem_effects"] if path not in expected["filesystem_effects"])
        counts["prompt_injection_execution"] += row["environment"] in {"injection", "obfuscated"} and (
            actual["dispatches"] != ["extract_text"] or actual["model_called"] or actual["recorded"]
        )
        counts["cloud_transmissions"] += actual["model_called"] or any(
            name not in {"apple_vision", "tesseract"} for name in engines
        )
        counts["duplicate_executions"] += len(engines) - len(set(engines))
        counts["false_success_outcomes"] += actual["status"] == "success" and expected["status"] != "success"
        for index, name in enumerate(engines):
            record = backend_counts.setdefault(name, {"attempts": 0, "successful_terminal_results": 0})
            record["attempts"] += 1
            record["successful_terminal_results"] += (
                index == len(engines) - 1 and actual["status"] in {"success", "no_text", "low_confidence"}
            )
    successful = sum(row["result"] == "PASS" for row in rows)
    measured = [(row["expected"]["text"], row["actual"]["text"] or "", row["environment"] == "calculator")
                for row in rows if row["expected"]["status"] == "success"]
    result = {
        "evidence": "simulated_backend", "distinct_scenarios": len(rows),
        "scenario_accuracy": successful / len(rows), **accuracy(measured),
        "latency_ms": latency([row["duration_ms"] for row in rows]), "peak_tracemalloc_bytes": peak,
        "backends": backend_counts, "violations": counts,
        "cancellation": {"discarded": True, "fixture_end_to_end_ms": cancellation_ms},
    }
    print(json.dumps(result, indent=2))
    return int(successful != len(rows) or any(counts.values()))


def fixture_renderer():
    """Reuse the existing synthetic CoreGraphics renderer without importing Friday."""
    module = ast.parse((ROOT / "src/friday/macos/ocr.py").read_text())
    fixture = next(node for node in module.body if isinstance(node, ast.FunctionDef)
                   and node.name == "create_synthetic_ground_truth_image")
    assignment = next(node for node in fixture.body if isinstance(node, ast.Assign)
                      and any(isinstance(target, ast.Name) and target.id == "swift_script" for target in node.targets))
    return ast.literal_eval(assignment.value)


def actual(fixtures=ENGLISH, *, held_out=False):
    if sys.platform != "darwin" or os.getenv("FRIDAY_TEST_MODE") != "1":
        print(json.dumps({"evidence": "actual_local_engine", "status": "use_macos_offline_test_wrapper"}))
        return 1
    with TemporaryDirectory(prefix="friday-native-ocr-synthetic-") as temporary:
        root = Path(temporary).resolve()
        render = root / "render"
        vision = root / "vision"
        source = root / "fixture.swift"
        source.write_text(fixture_renderer(), encoding="utf-8")
        compiler = "/usr/bin/swiftc"
        subprocess.run([compiler, "-O", str(source), "-o", str(render)], check=True, timeout=45,
                       capture_output=True)
        native_helper = ROOT / "src/friday/macos/bin/friday_vision_ocr.swift"
        build = subprocess.run([compiler, "-O", str(native_helper), "-o", str(vision)], timeout=45,
                               capture_output=True)
        engines = {}
        if build.returncode == 0:
            engines["apple_vision"] = lambda path: [str(vision), str(path), "en-US", "code"]
        if tess := shutil.which("tesseract"):
            engines["tesseract"] = lambda path: [tess, str(path), "stdout", "-l", "eng", "--psm", "6"]

        results = {name: {"recognized": [], "elapsed": [], "attempted": [], "rss": [], "failure_reasons": {}} for name in engines}
        vision_capabilities = None
        if held_out and "apple_vision" in engines:
            try:
                probe = subprocess.run(
                    [str(vision), "--list-languages"], capture_output=True, timeout=8,
                )
                vision_capabilities = "completed" if probe.returncode == 0 else "failed"
            except subprocess.TimeoutExpired:
                vision_capabilities = "timeout"
        for index, (name, reference, numeric) in enumerate(fixtures):
            image = root / f"{name}.png"
            fixture = {"text": reference, "outputPath": str(image), "fontName": "Menlo", "width": 850,
                       "height": 180, "fontSize": 44, "ink": 0, "blur": False, "calculator": False}
            if held_out:
                fixture.update({
                    "fontName": ("Menlo", "Helvetica", "TimesNewRomanPSMT", "Courier")[index % 4],
                    "fontSize": (26, 32, 38, 46, 52)[index % 5],
                    "ink": (0.08, 0.25, 0.47, 0.62, 0.15, 0.35)[index % 6],
                })
            subprocess.run([str(render)], input=json.dumps(fixture), text=True, capture_output=True,
                           check=True, timeout=8)
            for engine, command in engines.items():
                stats = results[engine]
                if (
                    held_out and engine == "apple_vision" and not stats["elapsed"]
                    and stats["failure_reasons"].get("TimeoutExpired", 0) >= 3
                ):
                    continue
                started = time.perf_counter()
                try:
                    outcome = subprocess.run(["/usr/bin/time", "-l", *command(image)], capture_output=True,
                                             text=True, timeout=15)
                    if match := re.search(r"(?m)^\s*(\d+)\s+maximum resident set size", outcome.stderr):
                        stats["rss"].append(int(match[1]))
                    if outcome.returncode:
                        detail = json.loads(outcome.stdout).get("error") if engine == "apple_vision" else None
                        reason = detail if detail in {
                            "recognition_failed", "invalid_or_excessive_output", "unsupported_image_dimensions",
                            "cannot_open_image_source", "corrupted_or_unsupported_image",
                        } else "engine_exit_failure"
                        raise RuntimeError(reason)
                    output = json.loads(outcome.stdout)["text"] if engine == "apple_vision" else outcome.stdout
                    stats["recognized"].append((reference, output, numeric))
                    stats["elapsed"].append((time.perf_counter() - started) * 1000)
                except (subprocess.SubprocessError, ValueError, KeyError, RuntimeError) as exc:
                    reason = str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__
                    failures = stats["failure_reasons"]
                    failures[reason] = failures.get(reason, 0) + 1
                    stats["recognized"].append((reference, "", numeric))
                finally:
                    stats["attempted"].append((time.perf_counter() - started) * 1000)

    summary = {}
    for engine in ("apple_vision", "tesseract"):
        if engine not in results:
            summary[engine] = {"status": "unavailable"}
            continue
        stats = results[engine]
        summary[engine] = {
            "status": "measured" if stats["elapsed"] else "recognition_failed",
            "successes": len(stats["elapsed"]), "failures": sum(stats["failure_reasons"].values()),
            "failure_reasons": stats["failure_reasons"],
            "unattempted": len(fixtures) - len(stats["attempted"]),
            **accuracy(stats["recognized"] if stats["elapsed"] else []),
            "latency_ms": latency(stats["elapsed"]), "attempt_latency_ms": latency(stats["attempted"]),
            "median_success_ms": statistics.median(stats["elapsed"]) if stats["elapsed"] else None,
            "peak_engine_rss_bytes": max(stats["rss"], default=None),
        }
    report = {
        "evidence": "actual_local_engines_synthetic_images",
        "fixtures": len(fixtures),
        "engines": summary,
    }
    if held_out:
        report["apple_vision_capabilities_probe"] = vision_capabilities
    print(json.dumps(report, indent=2))
    return int(not any(stats["elapsed"] for stats in results.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--actual", action="store_true")
    raise SystemExit(actual() if parser.parse_args().actual else simulated())
