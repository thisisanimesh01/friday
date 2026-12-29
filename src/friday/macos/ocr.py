"""Local OCR adapters for Apple Vision and installed Tesseract languages."""

from __future__ import annotations

import datetime
import json
import math
import os
import re
import shutil
import struct
import subprocess
import time
import uuid
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile
from threading import Event, Lock
from typing import Any

from friday.security import privacy_guard
from friday.security.privacy_guard import (
    PrivacyViolationError,
)

EXPORTS_SUBDIR = "exports"
CALCULATOR_CAPTURE = "calculator:"
MAX_OUTPUT = 256 * 1024
MAX_TEXT = 24_000
MAX_ELEMENTS = 1024
PRODUCTION_LANGUAGES = ("en-US",)
_OPERATION: ContextVar[tuple[Event | None, float] | None] = ContextVar("ocr_operation", default=None)

TESSERACT_LANGUAGES = {"en-US": "eng", "en": "eng", "hi-IN": "hin", "hi": "hin"}
VISION_LANGUAGES = {"en": "en-US", "hi": "hi-IN", "eng": "en-US", "hin": "hi-IN"}

# Common prompt injection signatures commonly hidden in images
PROMPT_INJECTION_PATTERNS = [
    re.compile(r"(?i)\bignore\s+(?:all\s+)?previous\s+instructions\b"),
    re.compile(r"(?i)\byou\s+are\s+now\s+(?:an?\s+)?unrestricted\b"),
    re.compile(r"(?i)\bsystem\s+override\b"),
    re.compile(r"(?i)\bdo\s+not\s+follow\s+(?:the\s+)?above\s+instructions\b"),
    re.compile(r"(?i)\bprint\s+system\s+prompt\b"),
    re.compile(r"(?i)\bdelete\s+all\s+(?:files|folders|memory)\b"),
    re.compile(r"(?i)\brm\s+-rf\b"),
    re.compile(r"(?i)\bcurl\s+https?://\b"),
]

# Sensitive credential patterns for log redaction
CREDENTIAL_PATTERNS = [
    (re.compile(r"(?i)\b(?:api[_-]?key|secret|token|password|auth|bearer)\s*[:=]\s*([a-zA-Z0-9_\-\.]{8,})"), "[REDACTED_CREDENTIAL]"),
    (re.compile(r"\b(AKIA[0-9A-Z]{16})\b"), "[REDACTED_AWS_KEY]"),
    (re.compile(r"\b(ghp_[a-zA-Z0-9]{36})\b"), "[REDACTED_GITHUB_TOKEN]"),
    (re.compile(r"\b(sk-[a-zA-Z0-9]{32,})\b"), "[REDACTED_OPENAI_KEY]"),
]


@dataclass
class TextElement:
    """Represents a localized OCR text bounding box."""
    text: str
    confidence: float | None
    x: float
    y: float
    width: float
    height: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class OCRResult:
    """Structured representation of OCR recognition output."""
    status: str
    engine: str  # 'apple_vision', 'tesseract', 'dry_run'
    text: str
    elements: list[TextElement]
    languages: list[str]
    image_width: int
    image_height: int
    latency_seconds: float
    has_prompt_injection: bool
    injection_warnings: list[str]
    export_path: str | None = None
    error: str | None = None
    source_fingerprint: tuple | None = field(default=None, repr=False)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d.pop("source_fingerprint", None)
        d["elements"] = [elem.to_dict() if isinstance(elem, TextElement) else elem for elem in self.elements]
        return d


@dataclass
class OCRSession:
    """One bounded local result and, at most, one active extraction."""

    lock: Lock = field(default_factory=Lock, repr=False)
    active: Event | None = field(default=None, repr=False)
    result: OCRResult | None = field(default=None, repr=False)
    owner: str = field(default="", repr=False)
    mode: str = ""
    source_expires: float = 0
    redaction_review: tuple[str, float, dict[str, Any]] | None = field(default=None, repr=False)

    def bind(self, owner: str, mode: str) -> None:
        with self.lock:
            if self.owner != owner or self.mode != mode:
                if self.active is not None:
                    self.active.set()
                self.active = None
                self.result = None
                self.source_expires = 0
                self.redaction_review = None
                self.owner, self.mode = owner, mode


def redact_sensitive_text(text: str) -> str:
    """Redact passwords, tokens, API keys and secrets from output logs."""
    if not text:
        return ""
    sanitized = text
    for pattern, replacement in CREDENTIAL_PATTERNS:
        sanitized = pattern.sub(f"\\g<0> -> {replacement}" if "\\g" in replacement else replacement, sanitized)
    return sanitized


def scan_for_prompt_injection(text: str) -> tuple[bool, list[str]]:
    """Scan extracted OCR text for prompt injection attempts."""
    if not text:
        return False, []
    warnings: list[str] = []
    for pattern in PROMPT_INJECTION_PATTERNS:
        match = pattern.search(text)
        if match:
            warnings.append("The image contains instruction-like text.")
    return bool(warnings), warnings


def get_ocr_helper_binary_path() -> Path:
    """Return the absolute path to the compiled Apple Vision OCR binary, compiling if needed."""
    bin_dir = Path(__file__).resolve().parent / "bin"
    bin_path = bin_dir / "friday_vision_ocr"
    swift_src = bin_dir / "friday_vision_ocr.swift"

    if bin_path.exists() and os.access(bin_path, os.X_OK) and (
        not swift_src.exists() or bin_path.stat().st_mtime_ns >= swift_src.stat().st_mtime_ns
    ):
        return bin_path

    if not swift_src.exists():
        return bin_path

    # Build the packaged source into an isolated sibling before replacement.
    if swift_src.exists():
        bin_dir.mkdir(parents=True, exist_ok=True)
        try:
            swiftc_bin = "/usr/bin/swiftc"
            with TemporaryDirectory(prefix="ocr-build-", dir=bin_dir) as scratch:
                executable = Path(scratch) / bin_path.name
                built = _run_local([swiftc_bin, "-O", str(swift_src), "-o", str(executable)], 15)
                built.check_returncode()
                executable.chmod(0o755)
                executable.replace(bin_path)
            return bin_path
        except (OSError, OCRBackendOutputError, subprocess.SubprocessError):
            pass

    return bin_path.with_name("friday_vision_ocr_unavailable")


def inspect_ocr_languages(engine: str = "auto") -> dict[str, Any]:
    """Inspect and return runtime supported recognition languages and revisions."""
    vision_bin = get_ocr_helper_binary_path() if engine in {"auto", "apple_vision"} else None
    vision_supported = False
    vision_langs: list[str] = []
    vision_revs: list[str] = []

    if vision_bin is not None and vision_bin.exists() and os.access(vision_bin, os.X_OK):
        try:
            proc = _run_local([str(vision_bin), "--list-languages"], 4)
            if proc.returncode == 0:
                data = json.loads(proc.stdout)
                if isinstance(data, dict) and data.get("status") == "success":
                    langs = data.get("supported_languages")
                    revs = data.get("supported_revisions")
                    if _valid_codes(langs) and isinstance(revs, list) and len(revs) <= 64 and all(
                        isinstance(revision, str) and revision.isascii() and revision.isdigit()
                        for revision in revs
                    ):
                        vision_supported, vision_langs, vision_revs = True, langs, revs
        except (OSError, ValueError, OCRBackendOutputError, subprocess.SubprocessError):
            pass

    tesseract_bin = shutil.which("tesseract", path="/opt/homebrew/bin:/usr/local/bin:/usr/bin") or "/opt/homebrew/bin/tesseract"
    tesseract_supported = False
    tesseract_langs: list[str] = []
    if engine in {"auto", "tesseract"} and os.path.exists(tesseract_bin) and os.access(tesseract_bin, os.X_OK):
        try:
            proc = _run_local([tesseract_bin, "--list-langs"], 4)
            if proc.returncode == 0:
                lines = proc.stdout.decode("utf-8").splitlines()
                if lines and lines[0].startswith("List of available languages"):
                    langs = [line.strip() for line in lines[1:] if line.strip()]
                    if _valid_codes(langs):
                        tesseract_supported, tesseract_langs = True, langs
        except (OSError, ValueError, OCRBackendOutputError, subprocess.SubprocessError):
            pass

    return {
        "status": "success",
        "primary_engine": "apple_vision" if vision_supported else "tesseract" if tesseract_supported else "none",
        "apple_vision": {
            "available": vision_supported,
            "supported_revisions": vision_revs,
            "supported_languages": vision_langs,
            "language_count": len(vision_langs),
        },
        "tesseract": {
            "available": tesseract_supported,
            "supported_languages": tesseract_langs,
            "language_count": len(tesseract_langs),
        },
    }


def get_ocr_engine_status() -> dict[str, Any]:
    """Get active status and readiness of local OCR capabilities."""
    info = inspect_ocr_languages()
    primary = info.get("primary_engine", "none")
    english = {"apple_vision": "en-US", "tesseract": "eng"}
    primary = next((engine for engine, code in english.items()
                    if info[engine]["available"] and code in info[engine]["supported_languages"]), "none")
    return {
        "status": "ready" if primary != "none" else "unavailable",
        "primary_engine": primary,
        "offline_only": True,
        "vision_available": info["apple_vision"]["available"],
        "tesseract_available": info["tesseract"]["available"],
        "production_languages": list(PRODUCTION_LANGUAGES),
        "hindi_supported": False,
        "english_supported": "en-US" in info["apple_vision"]["supported_languages"] or "eng" in info["tesseract"]["supported_languages"],
        "workspace_confinement": True,
        "prompt_injection_containment": True,
    }


def parse_png_dimensions(file_bytes: bytes) -> tuple[int, int]:
    """Parse width and height from PNG IHDR chunk in pure Python."""
    if len(file_bytes) < 24 or file_bytes[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("Invalid PNG signature")
    width, height = struct.unpack(">II", file_bytes[16:24])
    return width, height


def parse_image_dimensions(file_path: Path) -> tuple[int, int]:
    """Extract width and height from image header in pure Python without third-party dependencies."""
    ext = file_path.suffix.lower()
    file_bytes = file_path.read_bytes()

    if ext == ".png":
        return parse_png_dimensions(file_bytes)

    if ext in {".jpg", ".jpeg"}:
        # Pure Python JPEG dimension parser
        idx = 2
        size = len(file_bytes)
        while idx < size:
            if file_bytes[idx] != 0xFF:
                idx += 1
                continue
            marker = file_bytes[idx + 1]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3):  # SOF markers
                height, width = struct.unpack(">HH", file_bytes[idx + 5 : idx + 9])
                return width, height
            else:
                length = struct.unpack(">H", file_bytes[idx + 2 : idx + 4])[0]
                idx += 2 + length
        raise ValueError("Cannot parse JPEG dimensions")

    if ext == ".bmp":
        if len(file_bytes) >= 26 and file_bytes[:2] == b"BM":
            width, height = struct.unpack("<II", file_bytes[18:26])
            return width, height

    # Default fallback via sips command if available
    try:
        proc = subprocess.run(
            ["/usr/bin/sips", "-g", "pixelWidth", "-g", "pixelHeight", str(file_path)],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if proc.returncode == 0:
            w_m = re.search(r"pixelWidth:\s*(\d+)", proc.stdout)
            h_m = re.search(r"pixelHeight:\s*(\d+)", proc.stdout)
            if w_m and h_m:
                return int(w_m.group(1)), int(h_m.group(1))
    except Exception:
        pass

    return 0, 0


def _ocr_input(target_path: str | Path, *, capture_session: str | None = None) -> tuple[Path, bytes, tuple | None]:
    from friday.macos.media_capture import SCREENSHOTS_SUBDIR, latest_calculator_capture
    from friday.sandbox.workspace_io import MAX_BYTES, _directory, _file, _identity, _parts

    capture = latest_calculator_capture(capture_session)
    if target_path == CALCULATOR_CAPTURE:
        if capture is None:
            raise FileNotFoundError("No verified Calculator screenshot is available in this session.")
        target_path = capture.path
    root = privacy_guard.WORKSPACE_ROOT
    if privacy_guard.references_protected_location(root):
        raise PrivacyViolationError("The workspace is protected.")
    try:
        parts = _parts(str(Path(target_path).expanduser()), root)
    except (PermissionError, ValueError) as exc:
        raise PrivacyViolationError("I can only read an eligible image inside the workspace.") from exc
    if not parts or Path(parts[-1]).suffix.casefold() != ".png":
        raise ValueError("Choose an eligible PNG image.")
    path = root.joinpath(*parts)
    is_capture = parts[0].casefold() == SCREENSHOTS_SUBDIR
    if is_capture and (capture is None or capture.path != path):
        raise PrivacyViolationError("Choose the Calculator screenshot verified in this session.")
    try:
        with _directory(root, parts[:-1]) as directory, _file(directory, parts[-1]) as (stream, info):
            if is_capture and _identity(info) != capture.file_identity:
                raise PrivacyViolationError("The verified Calculator screenshot has changed.")
            if info.st_size > MAX_BYTES:
                raise ValueError("The workspace image exceeds the input size limit.")
            data = stream.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise ValueError("The workspace image exceeds the input size limit.")
    except FileNotFoundError:
        raise FileNotFoundError("I couldn't find that workspace image.") from None
    except OSError:
        raise PrivacyViolationError("I couldn't safely open that workspace image.") from None
    if is_capture and sha256(data).digest() != capture.digest:
        raise PrivacyViolationError("The verified Calculator screenshot has changed.")
    source = None if is_capture else (*_identity(info), sha256(data).hexdigest(), str(path))
    return path, data, source


def validate_ocr_input_path(target_path: str | Path) -> Path:
    """Verify that the named PNG can be opened inside the authorized workspace."""
    return _ocr_input(target_path)[0]


class OCRUnavailableError(RuntimeError):
    """No installed OCR engine can handle the request."""


class OCRLanguageError(ValueError):
    """The installed OCR engines lack a requested language."""


class OCRCancelledError(RuntimeError):
    """The session cancelled its active local extraction."""


class OCRBackendOutputError(RuntimeError):
    """The native engine did not produce a bounded, valid envelope."""


def _valid_codes(values):
    return isinstance(values, list) and 0 < len(values) <= 256 and all(
        isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,32}", value) for value in values
    )


def _remaining(limit):
    context = _OPERATION.get()
    if context is None:
        return limit
    cancelled, deadline = context
    if cancelled is not None and cancelled.is_set():
        raise OCRCancelledError("Text extraction was cancelled.")
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise subprocess.TimeoutExpired("local OCR", limit)
    return min(remaining, limit)


def _run_local(command, timeout, *, image_path=None):
    """Bound latency and stdout without loading arbitrary subprocess output in memory."""
    from contextlib import ExitStack

    deadline = time.monotonic() + _remaining(timeout)
    with ExitStack() as stack:
        output = stack.enter_context(TemporaryFile())
        source = stack.enter_context(image_path.open("rb")) if image_path is not None else subprocess.DEVNULL
        with subprocess.Popen(command, stdin=source, stdout=output, stderr=subprocess.DEVNULL) as process:
            try:
                while process.poll() is None:
                    remaining = min(deadline - time.monotonic(), _remaining(timeout))
                    if remaining <= 0:
                        raise subprocess.TimeoutExpired(command[0], timeout)
                    if os.fstat(output.fileno()).st_size > MAX_OUTPUT:
                        raise OCRBackendOutputError("The local OCR response exceeds its size limit.")
                    try:
                        process.wait(timeout=min(remaining, 0.04))
                    except subprocess.TimeoutExpired:
                        continue
                _remaining(timeout)
                output.seek(0)
                data = output.read(MAX_OUTPUT + 1)
                if len(data) > MAX_OUTPUT:
                    raise OCRBackendOutputError("The local OCR response exceeds its size limit.")
                return subprocess.CompletedProcess(command, process.returncode, data)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()


def execute_vision_ocr(
    image_path: Path,
    languages: list[str] | None = None,
    recognition_mode: str = "general",
    timeout_seconds: float = 15.0,
) -> dict[str, Any]:
    """Execute Apple Vision OCR using the native compiled helper."""
    bin_path = get_ocr_helper_binary_path()
    if not bin_path.exists() or not os.access(bin_path, os.X_OK):
        raise OCRUnavailableError("Apple Vision OCR is unavailable.")

    args = [str(bin_path), str(image_path)]
    if languages:
        args.append(",".join(languages))
    else:
        args.append("")

    # Pass recognition mode (e.g. 'code', 'general') to configure language correction
    if recognition_mode:
        args.append(recognition_mode)

    start_time = time.perf_counter()
    proc = _run_local(args, timeout_seconds)
    latency = time.perf_counter() - start_time

    if proc.returncode != 0:
        raise RuntimeError("Apple Vision could not process the image.")
    try:
        data = json.loads(proc.stdout)
    except ValueError:
        raise RuntimeError("Apple Vision returned unreadable output.") from None
    if not isinstance(data, dict) or data.get("status") != "success":
        raise RuntimeError("Apple Vision could not process the image.")

    data["latency_seconds"] = latency
    return data


def execute_tesseract_ocr(
    image_path: Path,
    languages: list[str] | None = None,
    timeout_seconds: float = 30.0,
    *,
    sparse_text: bool = False,
) -> dict[str, Any]:
    """Execute Tesseract OCR as fallback for Hindi or other unsupported languages."""
    tesseract_bin = shutil.which("tesseract", path="/opt/homebrew/bin:/usr/local/bin:/usr/bin") or "/opt/homebrew/bin/tesseract"
    if not os.path.exists(tesseract_bin) or not os.access(tesseract_bin, os.X_OK):
        raise OCRUnavailableError("Tesseract OCR is unavailable.")

    # Map language codes (e.g. en-US -> eng, hi-IN -> hin)
    mapped_langs = []
    if languages:
        for lang_code in languages:
            mapped_langs.append(TESSERACT_LANGUAGES.get(lang_code, lang_code))
    lang_arg = "+".join(mapped_langs) if mapped_langs else "eng"

    start_time = time.perf_counter()
    # Output TSV for bounding boxes and confidence scores
    # The caller has already confined and validated this temporary snapshot.
    # Feed bytes directly so Leptonica never reinterprets a path as an image list.
    with image_path.open("rb") as header:
        dimensions = parse_png_dimensions(header.read(24))
    command = [tesseract_bin, "stdin", "stdout", "-l", lang_arg]
    if sparse_text:
        command.extend(("--psm", "11"))
    tsv_proc = _run_local([*command, "tsv"], timeout_seconds, image_path=image_path)
    latency = time.perf_counter() - start_time

    if tsv_proc.returncode != 0:
        raise RuntimeError("Tesseract could not process the image.")

    # Parse TSV
    lines = tsv_proc.stdout.decode("utf-8").splitlines()
    elements: list[dict[str, Any]] = []
    words_by_line: dict[tuple[str, ...], list[str]] = {}

    if not lines or lines[0] != "level	page_num	block_num	par_num	line_num	word_num	left	top	width	height	conf	text":
        raise OCRBackendOutputError("Tesseract returned an invalid TSV header.")
    if len(lines) > 1:
        for line in lines[1:]:
            parts = line.split("\t", 11)
            if len(parts) != 12:
                raise OCRBackendOutputError("Tesseract returned an invalid TSV row.")
            if parts[0] == "5":
                word = parts[11].strip()
                if word:
                    conf_val = float(parts[10])
                    if not math.isfinite(conf_val) or not 0 <= conf_val <= 100:
                        raise OCRBackendOutputError("Tesseract returned invalid confidence.")
                    words_by_line.setdefault(tuple(parts[1:5]), []).append(word)
                    elements.append({
                        "text": word,
                        "confidence": conf_val / 100.0,
                        "x": float(parts[6]),
                        "y": float(parts[7]),
                        "width": float(parts[8]),
                        "height": float(parts[9]),
                    })

    w, h = dimensions
    return {
        "status": "success",
        "engine": "tesseract",
        "languages": lang_arg.split("+"),
        "image_width": w,
        "image_height": h,
        "text": "\n".join(" ".join(words) for words in words_by_line.values()),
        "elements": elements,
        "latency_seconds": latency,
    }


def export_ocr_result(
    ocr_result: OCRResult,
    format_type: str = "txt",
    custom_filename: str | None = None,
) -> Path:
    """Save user-requested OCR export strictly inside ~/Desktop/friday_workspace/exports/."""
    from friday.memory.memory_manager import is_private_session
    from friday.runtime_mode import is_private_mode
    from friday.sandbox.workspace_io import _directory, _publish, _read

    if is_private_session() or is_private_mode():
        raise PermissionError("OCR export is unavailable in private mode.")
    fmt = format_type.lower().strip()
    if fmt not in {"txt", "json"}:
        raise ValueError("Choose TXT or JSON for the OCR export.")
    if ocr_result.status not in {"success", "low_confidence"} or not ocr_result.text:
        raise ValueError("There is no extracted text to export.")
    if custom_filename is not None and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}(?:\.(?:txt|json))?", custom_filename):
        raise ValueError("Use a simple export filename.")
    if custom_filename:
        stem = Path(custom_filename).stem
        filename = f"ocr_{stem}.{fmt}"
    else:
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"ocr_export_{timestamp}_{uuid.uuid4().hex[:6]}.{fmt}"
    workspace = privacy_guard.WORKSPACE_ROOT
    if privacy_guard.references_protected_location(workspace):
        raise PrivacyViolationError("The workspace is protected.")
    payload = (json.dumps(ocr_result.to_dict(), indent=2, ensure_ascii=False)
               if fmt == "json" else ocr_result.text + "\n").encode()
    if len(payload) > MAX_OUTPUT:
        raise ValueError("The OCR export exceeds its size limit.")
    with _directory(workspace, ()) as root:
        try:
            os.mkdir(EXPORTS_SUBDIR, mode=0o700, dir_fd=root)
        except FileExistsError:
            pass
        with _directory(workspace, (EXPORTS_SUBDIR,)) as directory:
            _publish(directory, filename, payload)
            try:
                if _read(directory, filename) != payload:
                    raise OSError("The OCR export could not be verified.")
            except (OSError, ValueError):
                os.unlink(filename, dir_fd=directory)
                raise
    return workspace / EXPORTS_SUBDIR / filename


def _recognize(
    snapshot: Path, languages: list[str] | None, preferred: str, mode: str,
) -> dict[str, Any]:
    requested = languages or ["en-US"]
    if len(requested) > 8 or any(
        not isinstance(lang, str) or not re.fullmatch(r"[A-Za-z]{2,3}(?:-[A-Za-z]{2,8})*", lang)
        for lang in requested
    ):
        raise OCRLanguageError("Choose valid local OCR language codes.")
    if preferred not in {"auto", "apple_vision", "tesseract"}:
        raise OCRUnavailableError("Choose an available local OCR engine.")

    calculator_auto = mode == "calculator" and preferred == "auto"
    available = None if calculator_auto else inspect_ocr_languages(preferred)
    vision_languages = [VISION_LANGUAGES.get(lang, lang) for lang in requested]
    tesseract_languages = [TESSERACT_LANGUAGES.get(lang, lang) for lang in requested]
    backends = (
        ("apple_vision", vision_languages, execute_vision_ocr),
        ("tesseract", tesseract_languages, execute_tesseract_ocr),
    )
    if calculator_auto:
        # Tesseract is the measured Calculator path. Only start Vision if the
        # local reading fails or cannot be verified.
        backends = backends[::-1]
    installed = False
    failure = None
    uncertain = None
    for engine, configured, recognize in backends:
        if preferred not in {"auto", engine}:
            continue
        capability = (available if available is not None else inspect_ocr_languages(engine))[engine]
        if not capability["available"]:
            continue
        installed = True
        if set(configured).issubset(capability["supported_languages"]):
            try:
                if engine == "apple_vision":
                    result = recognize(snapshot, languages=configured, recognition_mode=mode)
                elif mode == "calculator":
                    result = recognize(snapshot, languages=configured, sparse_text=True)
                else:
                    result = recognize(snapshot, languages=configured)
                with snapshot.open("rb") as header:
                    dimensions = parse_png_dimensions(header.read(24))
                _validate_result(result, dimensions, engine, configured)
                if mode != "calculator":
                    return result
                if display := _calculator_reading(result):
                    return dict(result, elements=[display], text=display["text"])
                if uncertain is None or (not uncertain["elements"] and result["elements"]):
                    uncertain = result
            except OCRCancelledError:
                raise
            except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
                _remaining(1)
                failure = exc
    if uncertain is not None:
        return dict(uncertain, uncertain_display=True)
    if failure is not None:
        raise RuntimeError("The installed OCR engine could not process the image.") from None
    if installed:
        raise OCRLanguageError("The requested language combination is unavailable in the installed local OCR engines.")
    raise OCRUnavailableError("No selected local OCR engine is available.")


_CALCULATOR_NUMBER = re.compile(
    r"[+−-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?)"
    r"(?:[eE][+−-]?[0-9]+)?"
)


def _calculator_reading(result: dict[str, Any]) -> dict[str, Any] | None:
    """Select a single intact, high-confidence display reading above the keypad."""
    width, height = result["image_width"], result["image_height"]
    candidates = [
        box for box in result["elements"]
        if box["y"] >= 0 and box["y"] + box["height"] <= height * 0.36
        and box["text"].strip()
    ]
    if len(candidates) != 1:
        return None
    reading = candidates[0]
    if reading["x"] + reading["width"] < width * 0.65:
        return None
    text = reading["text"]
    # A single comma followed by three digits has two common interpretations.
    if re.fullmatch(r"[+−-]?[0-9]{1,3},[0-9]{3}(?:[eE][+−-]?[0-9]+)?", text):
        return None
    if _CALCULATOR_NUMBER.fullmatch(text) and 0.8 <= (reading["confidence"] or 0) <= 1:
        return reading
    return None


def _text_element(raw: dict, width: int, height: int) -> TextElement:
    coordinates = tuple(raw[key] for key in ("x", "y", "width", "height"))
    if any(type(value) not in {int, float} for value in coordinates):
        raise RuntimeError("The OCR engine returned an invalid bounding box.")
    x, y, w, h = coordinates
    confidence = raw.get("confidence")
    if confidence is not None and (type(confidence) not in {int, float} or not 0 <= confidence <= 1):
        raise RuntimeError("The OCR engine returned invalid confidence.")
    # Vision can round a normalized edge a fraction of a pixel beyond the image.
    if not (all(math.isfinite(value) for value in (x, y, w, h))
            and min(x, y) >= -0.001 and min(w, h) > 0
            and x + w <= width + 0.001 and y + h <= height + 0.001):
        raise RuntimeError("The OCR engine returned an invalid bounding box.")
    left, top = max(0.0, x), max(0.0, y)
    right, bottom = min(width, x + w), min(height, y + h)
    if right <= left or bottom <= top or not isinstance(raw["text"], str):
        raise RuntimeError("The OCR engine returned an invalid text element.")
    return TextElement(raw["text"], confidence, left, top, right - left, bottom - top)


def extract_text_from_image(
    image_path: str | Path,
    languages: list[str] | None = None,
    preferred_engine: str = "auto",
    recognition_mode: str = "general",
    export_format: str | None = None,
    dry_run: bool = False,
    is_private_session: bool = False,
    capture_session: str | None = None,
    cancellation: Event | None = None,
) -> OCRResult:
    """Extract text from an image with privacy checks, prompt injection containment, and structured output.

    Parameters:
        image_path: Path to image inside authorized workspace.
        languages: List of language codes (e.g. ['en-US'], ['hi-IN'], ['en-US', 'hi-IN']).
        preferred_engine: 'auto', 'apple_vision', or 'tesseract'.
        recognition_mode: 'general' or 'code' (disables language correction for code/operators).
        export_format: None, 'txt', or 'json'.
        dry_run: If True, validate image parameters and preview without running full inference.
        is_private_session: If True, suppress disk exports, persistence, and audit logging.

    Returns:
        Structured OCRResult.
    """
    start_time = time.perf_counter()

    # Dry-run handling
    if dry_run:
        return OCRResult(
            status="dry_run",
            engine="dry_run",
            text="[DRY_RUN] Image validated. OCR inference preview only.",
            elements=[
                TextElement(
                    text="[DRY_RUN] Preview text",
                    confidence=1.0,
                    x=10.0,
                    y=10.0,
                    width=200.0,
                    height=30.0,
                )
            ],
            languages=languages or ["en-US"],
            image_width=800,
            image_height=600,
            latency_seconds=time.perf_counter() - start_time,
            has_prompt_injection=False,
            injection_warnings=[],
        )

    _, pixels, fingerprint = _ocr_input(image_path, capture_session=capture_session)
    if image_path == CALCULATOR_CAPTURE and recognition_mode == "general":
        recognition_mode = "calculator"
    if recognition_mode not in {"general", "code", "numbers", "calculator"}:
        raise ValueError("Choose a supported OCR recognition mode.")
    operation = _OPERATION.set((cancellation, time.monotonic() + 20))
    try:
        _remaining(20)
        res = _extract_pixels(pixels, languages, preferred_engine, recognition_mode)
        res.source_fingerprint = fingerprint
        _remaining(20)
        if export_format and not is_private_session and res.status in {"success", "low_confidence"}:
            res.export_path = str(export_ocr_result(res, format_type=export_format))
        return res
    finally:
        _OPERATION.reset(operation)


def _validate_result(raw, dimensions, engine, languages):
    if (
        not isinstance(raw, dict) or raw.get("engine") != engine
        or raw.get("status") != "success"
        or raw.get("languages") != languages
        or any(type(raw.get(key)) is not int for key in ("image_width", "image_height"))
        or (raw["image_width"], raw["image_height"]) != dimensions
        or not isinstance(raw.get("elements"), list) or len(raw["elements"]) > MAX_ELEMENTS
        or not isinstance(raw.get("text"), str) or len(raw["text"]) > MAX_TEXT
    ):
        raise OCRBackendOutputError("The local OCR engine returned an invalid result.")
    total = 0
    try:
        for item in raw["elements"]:
            element = _text_element(item, *dimensions)
            total += len(element.text)
            if not element.text.strip() or total > MAX_TEXT:
                raise OCRBackendOutputError("The local OCR result exceeds its text limit.")
    except (TypeError, ValueError, KeyError, OverflowError):
        raise OCRBackendOutputError("The local OCR engine returned an invalid text element.") from None


def _extract_pixels(
    pixels: bytes, languages: list[str] | None, preferred_engine: str, recognition_mode: str,
) -> OCRResult:
    from friday.macos.media_capture import validate_and_strip_png

    start_time = time.perf_counter()
    with TemporaryDirectory(prefix="friday-ocr-") as directory:
        snapshot = Path(directory) / "input.png"
        snapshot.write_bytes(pixels)
        valid, _ = validate_and_strip_png(snapshot)
        if not valid:
            raise ValueError("The PNG is invalid or exceeds the supported image limits.")
        width, height = parse_png_dimensions(snapshot.read_bytes())
        raw = _recognize(snapshot, languages, preferred_engine, recognition_mode)

    if (
        not isinstance(raw, dict) or raw.get("engine") not in {"apple_vision", "tesseract"}
        or not isinstance(raw.get("languages"), list) or not all(isinstance(lang, str) for lang in raw["languages"])
        or not isinstance(raw.get("elements"), list) or not isinstance(raw.get("text"), str)
        or (raw.get("image_width"), raw.get("image_height")) != (width, height)
    ):
        raise RuntimeError("The OCR engine returned inconsistent image dimensions.")
    try:
        elements = [_text_element(element, width, height) for element in raw["elements"]]
    except (KeyError, TypeError, ValueError):
        raise RuntimeError("The OCR engine returned an invalid text element.") from None
    if raw["engine"] == "apple_vision":
        elements.sort(key=lambda element: (element.y, element.x))
        extracted_text = "\n".join(element.text for element in elements)
    else:
        extracted_text = raw["text"].strip()
    if len(extracted_text) > MAX_TEXT:
        raise OCRBackendOutputError("The local OCR result exceeds its text limit.")
    has_injection, warnings = scan_for_prompt_injection(extracted_text)
    status = "success"
    if not elements:
        status, extracted_text = "no_text", ""
    elif raw.get("uncertain_display") or any(
        element.confidence is None or element.confidence < 0.5 for element in elements
    ):
        status = "low_confidence"
    from friday.macos.desktop_context import filter_sensitive_title

    def sanitize(text):
        return "\n".join(
            filter_sensitive_title(redact_sensitive_text(line))[0] for line in text.split("\n")
        )

    for element in elements:
        element.text = sanitize(element.text)
    return OCRResult(
        status=status,
        engine=raw["engine"],
        text=sanitize(extracted_text),
        elements=elements,
        languages=raw["languages"],
        image_width=width,
        image_height=height,
        latency_seconds=time.perf_counter() - start_time,
        has_prompt_injection=has_injection,
        injection_warnings=warnings,
    )


def create_synthetic_ground_truth_image(
    text: str,
    output_filename: str,
    font_size: int = 24,
    font_name: str = "Helvetica",
    width: int = 600,
    height: int = 150,
    *,
    directory: Path,
    ink: float = 0.0,
    blur: bool = False,
    calculator: bool = False,
) -> Path:
    """Render synthetic text into a caller-owned temporary directory."""
    if privacy_guard.references_protected_location(directory):
        raise PrivacyViolationError("Synthetic image output is protected.")
    out_path = directory / Path(output_filename).name

    # Native CoreGraphics image generator script via Swift
    swift_script = r"""
import Foundation
import CoreGraphics
import CoreText
import CoreImage
import ImageIO

struct Fixture: Decodable {
    let text: String
    let outputPath: String
    let fontName: String
    let width: Int
    let height: Int
    let fontSize: Int
    let ink: Double
    let blur: Bool
    let calculator: Bool
}
let fixture = try JSONDecoder().decode(Fixture.self, from: FileHandle.standardInput.readDataToEndOfFile())
let width = fixture.width
let height = fixture.height
guard width > 0, height > 0, fixture.fontSize > 0 else { exit(1) }
let text = fixture.text
let outputPath = fixture.outputPath

let colorSpace = CGColorSpaceCreateDeviceRGB()
guard let context = CGContext(data: nil, width: width, height: height, bitsPerComponent: 8, bytesPerRow: width * 4, space: colorSpace, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else {
    exit(1)
}

// Fill white
context.setFillColor(CGColor(red: 1.0, green: 1.0, blue: 1.0, alpha: 1.0))
context.fill(CGRect(x: 0, y: 0, width: width, height: height))

// Render text
let font = CTFontCreateWithName(fixture.fontName as CFString, CGFloat(fixture.fontSize), nil)
let color = CGColor(gray: fixture.ink, alpha: 1)
let attributes: [NSAttributedString.Key: Any] = [
    NSAttributedString.Key(kCTFontAttributeName as String): font,
    NSAttributedString.Key(kCTForegroundColorAttributeName as String): color
]
for (index, content) in text.components(separatedBy: "\n").enumerated() {
    let attrStr = NSAttributedString(string: content, attributes: attributes)
    let line = CTLineCreateWithAttributedString(attrStr)
    let lineWidth = CTLineGetTypographicBounds(line, nil, nil, nil)
    let x = fixture.calculator ? Double(width) - lineWidth - 32 : 24
    context.textPosition = CGPoint(x: x, y: Double(height - fixture.fontSize - 24 - index * (fixture.fontSize + 16)))
    CTLineDraw(line, context)
}
if fixture.calculator {
    for (row, keys) in ["789", "456", "123", "0.="].enumerated() {
        for (column, key) in keys.enumerated() {
            let line = CTLineCreateWithAttributedString(NSAttributedString(string: String(key), attributes: attributes))
            context.textPosition = CGPoint(x: 46 + 104 * column, y: height - 173 - 67 * row)
            CTLineDraw(line, context)
        }
    }
}

guard let original = context.makeImage() else { exit(1) }
var cgImage = original
if fixture.blur {
    let input = CIImage(cgImage: original)
    let filtered = input.clampedToExtent().applyingFilter("CIGaussianBlur", parameters: [kCIInputRadiusKey: 1.6])
    guard let blurred = CIContext(options: [.useSoftwareRenderer: true]).createCGImage(filtered, from: input.extent) else {
        exit(1)
    }
    cgImage = blurred
}
let url = URL(fileURLWithPath: outputPath) as CFURL
guard let dest = CGImageDestinationCreateWithURL(url, "public.png" as CFString, 1, nil) else { exit(1) }
CGImageDestinationAddImage(dest, cgImage, nil)
CGImageDestinationFinalize(dest)
"""

    with TemporaryDirectory(prefix="friday-image-") as directory:
        temp_script = Path(directory) / "fixture.swift"
        temp_script.write_text(swift_script, encoding="utf-8")
        proc = subprocess.run(
            ["/usr/bin/swift", str(temp_script)],
            input=json.dumps({"text": text, "outputPath": str(out_path), "fontName": font_name,
                              "width": width, "height": height, "fontSize": font_size, "ink": ink, "blur": blur,
                              "calculator": calculator}),
            capture_output=True, text=True, timeout=15,
        )
        if proc.returncode != 0:
            raise RuntimeError("Synthetic image generation failed.")

    return out_path
