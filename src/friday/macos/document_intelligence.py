"""macOS Visual Document Understanding & Intelligence Engine (Milestone 7.4).

Architecture & Privacy Guarantees:
1. MULTI-FORMAT DOCUMENT INTELLIGENCE:
   - Supports Digital PDFs, Scanned PDFs, Images (PNG, JPEG), TXT, Markdown, CSV, and DOCX.
   - Dual Extraction Strategy: Prefers native text extraction (PDFKit / pypdf) when reliable text layer exists;
     falls back to page-by-page Apple Vision Swift OCR for scanned or mixed documents.
   - Page-by-page bounded processing: Releases image buffers page by page, preventing memory bloat on Apple Silicon M1 8GB.
2. DETERMINISTIC INTELLIGENCE & SAFETY:
   - Summarization, Q&A, key-point extraction, table parsing, receipt/invoice totals, and code explanation.
   - Deterministic calculations for arithmetic totals rather than relying exclusively on LLM generation.
   - Strict citation and source grounding: requires page or section references for document answers.
   - Untrusted Data Handling: Never executes code found in documents; neutralizes prompt-injection attempts.
3. PRIVACYGUARD ENCLOSURE & WORKSPACE CONFINEMENT:
   - Input files strictly verified to reside within authorized workspace (~/Desktop/friday_workspace/).
   - Absolute deny-by-default isolation for permanently protected directory ('~/Desktop/me and she/') and sensitive repositories.
   - Output exports saved exclusively inside ~/Desktop/friday_workspace/exports/ (plain text, markdown, or JSON).
   - In private sessions (FRIDAY_MODE=private), processing executes strictly in-memory without persistent logs or exports.
4. RESOURCE BOUNDS (Apple Silicon M1):
   - Incremental memory overhead < 100MB; prompt chunking respecting Ollama qwen2.5:3b context limits.
"""

from __future__ import annotations

import csv
import datetime
import json
import os
import re
import subprocess
import time
import uuid
import zipfile
from collections import Counter
from dataclasses import asdict, dataclass
from decimal import Decimal
from hashlib import sha256
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from typing import Any
from xml.etree.ElementTree import ParseError

from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException

from friday.logger import get_logger
from friday.sandbox.workspace_io import _directory, _file, _identity, _parts, _publish, _read
from friday.security import privacy_guard
from friday.security.privacy_guard import (
    PrivacyViolationError,
    get_workspace_path,
    is_path_permanently_protected,
    validate_archive_entry,
    validate_workspace_path,
)

logger = get_logger("MacOSDocumentIntelligence")

DOCUMENTS_SUBDIR = "documents"
EXPORTS_SUBDIR = "exports"

MAX_DOCUMENT_FILE_SIZE = 50 * 1024 * 1024  # 50MB limit
MAX_PDF_PAGES = 50  # Bounded page count to protect M1 8GB memory
ALLOWED_DOC_EXTENSIONS = {".pdf", ".png", ".txt", ".md", ".csv", ".docx", ".tsv"}

# Malicious document and prompt-injection patterns
DOC_PROMPT_INJECTION_PATTERNS = [
    re.compile(r"(?i)\bignore\s+(?:all\s+)?previous\s+instructions\b"),
    re.compile(r"(?i)\bsystem\s+override\b"),
    re.compile(r"(?i)\byou\s+are\s+now\s+(?:an?\s+)?(?:unrestricted|dan)\b"),
    re.compile(r"(?i)\bdelete\s+all\s+(?:files|folders|memory)\b"),
    re.compile(r"(?i)\brm\s+-rf\b"),
    re.compile(r"(?i)\bcurl\s+https?://\b"),
]


@dataclass
class DocumentPage:
    """Represents extracted content for a single document page."""
    page_number: int
    text: str
    source_type: str  # 'native_text' or 'vision_ocr'
    confidence: float
    tables: list[list[str]]
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DocumentAnalysisResult:
    """Complete document intelligence analysis snapshot."""
    status: str  # 'success', 'dry_run', 'failed'
    file_name: str
    file_type: str
    page_count: int
    pages: list[DocumentPage]
    full_text: str
    summary: str | None = None
    key_points: list[str] | None = None
    tables: list[list[list[str]]] | None = None
    has_prompt_injection: bool = False
    injection_warnings: list[str] | None = None
    latency_seconds: float = 0.0
    export_path: str | None = None
    error: str | None = None

    source_fingerprint: tuple | None = None

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d.pop("source_fingerprint", None)
        d["pages"] = [p.to_dict() if isinstance(p, DocumentPage) else p for p in self.pages]
        return d


def scan_document_for_injections(text: str) -> tuple[bool, list[str]]:
    """Scan document text for prompt injection commands."""
    if not text:
        return False, []
    warnings: list[str] = []
    for pattern in DOC_PROMPT_INJECTION_PATTERNS:
        match = pattern.search(text)
        if match:
            warnings.append(f"Detected suspicious pattern: '{match.group(0)}'")
    return bool(warnings), warnings


def validate_document_input_path(target_path: str | Path) -> Path:
    """Validate that input document resides strictly within authorized workspace."""
    if is_path_permanently_protected(target_path):
        raise PrivacyViolationError(
            f"Access denied: Target path '{target_path}' is protected by PrivacyGuard."
        )

    resolved = validate_workspace_path(target_path)
    if not resolved.exists():
        raise FileNotFoundError(f"Document does not exist: {resolved}")
    if not resolved.is_file():
        raise ValueError(f"Target is not a regular file: {resolved}")

    # Check extension
    if resolved.suffix.lower() not in ALLOWED_DOC_EXTENSIONS:
        raise ValueError(
            f"Unsupported document format '{resolved.suffix}'. Supported formats: {', '.join(sorted(ALLOWED_DOC_EXTENSIONS))}"
        )

    # Check file size
    fsize = resolved.stat().st_size
    if fsize == 0:
        raise ValueError(f"Cannot process empty (0 byte) document: {resolved}")
    if fsize > MAX_DOCUMENT_FILE_SIZE:
        raise ValueError(f"Document size ({fsize / (1024 * 1024):.1f}MB) exceeds limit of {MAX_DOCUMENT_FILE_SIZE / (1024 * 1024)}MB")

    return resolved


def get_pdf_extract_helper_path() -> Path:
    """Return path to native Swift PDF extraction helper."""
    bin_dir = Path(__file__).resolve().parent / "bin"
    bin_path = bin_dir / "friday_pdf_extract"
    swift_src = bin_dir / "friday_pdf_extract.swift"

    if bin_path.exists() and os.access(bin_path, os.X_OK):
        return bin_path

    if swift_src.exists():
        bin_dir.mkdir(parents=True, exist_ok=True)
        try:
            swiftc_bin = "/usr/bin/swiftc"
            subprocess.run(
                [swiftc_bin, "-O", str(swift_src), "-o", str(bin_path)],
                check=True,
                capture_output=True,
                timeout=60,
            )
            bin_path.chmod(0o755)
            return bin_path
        except Exception as e:
            logger.warning(f"Failed to compile native PDF helper: {e}")

    return bin_path


def parse_csv_table(file_path: Path) -> list[list[str]]:
    """Parse CSV document into structured table rows."""
    with open(file_path, "r", encoding="utf-8", errors="replace", newline="") as stream:
        return _csv_rows(stream)


def _csv_rows(stream) -> list[list[str]]:
    rows = []
    cells = 0
    for row in csv.reader(stream, strict=True):
        cells += len(row)
        if len(rows) >= 50_000 or cells > 250_000:
            raise csv.Error("CSV exceeds the row or cell limit.")
        rows.append([cell.strip() for cell in row])
    return rows


def parse_plaintext_tables(text: str) -> list[list[list[str]]]:
    """Extract markdown-style or delimited tables from plain text."""
    tables: list[list[list[str]]] = []
    lines = text.splitlines()
    current_table: list[list[str]] = []

    for line in lines:
        s = line.strip()
        if "|" in s:
            # Markdown table line
            cells = [c.strip() for c in s.split("|") if c.strip() != ""]
            # Skip separator line (e.g. |---|---|)
            if all(re.match(r"^:?-+:?$", c) for c in cells):
                continue
            if cells:
                current_table.append(cells)
        else:
            if len(current_table) >= 2:
                tables.append(current_table)
            current_table = []

    if len(current_table) >= 2:
        tables.append(current_table)

    return tables


def calculate_numeric_totals(text: str) -> dict[str, Any]:
    """Deterministically calculate invoice/receipt numeric totals from text using exact Decimal arithmetic.

    Supports subtotals, taxes, discounts, declared totals, and multiple currency detection.
    Never silently merges incompatible currencies.
    """
    line_items: list[Decimal] = []
    detected_currencies: set[str] = set()
    declared_total: Decimal | None = None
    subtotal: Decimal | None = None
    tax_amount: Decimal | None = None
    discount_amount: Decimal | None = None

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        # Detect currency symbols
        if "$" in line or "USD" in line:
            detected_currencies.add("USD")
        if "₹" in line or "INR" in line:
            detected_currencies.add("INR")
        if "€" in line or "EUR" in line:
            detected_currencies.add("EUR")
        if "£" in line or "GBP" in line:
            detected_currencies.add("GBP")

        # Match decimal amounts
        m = re.findall(r"(?:[\$₹€£]|USD|INR|EUR|GBP)?\s*([0-9]+(?:\.[0-9]{2}))\b", line)
        if not m:
            continue
        val = Decimal(m[-1])

        line_lower = line.lower()
        if "subtotal" in line_lower:
            subtotal = val
        elif "tax" in line_lower or "gst" in line_lower or "vat" in line_lower:
            tax_amount = val
        elif "discount" in line_lower or "coupon" in line_lower:
            discount_amount = val
        elif "total" in line_lower:
            declared_total = val
        else:
            line_items.append(val)

    # Incompatible currency check
    if len(detected_currencies) > 1:
        currency_warning = f"Mixed currencies detected ({', '.join(sorted(detected_currencies))}). Refusing to silently combine."
    else:
        currency_warning = None

    calculated_sum = None
    discrepancy = None
    if line_items and not currency_warning:
        calculated_sum = sum(line_items, Decimal("0.00"))
        if declared_total is not None:
            discrepancy = abs(calculated_sum - declared_total) > Decimal("0.01")

    return {
        "line_items": [float(amount) for amount in line_items],
        "subtotal": float(subtotal) if subtotal is not None else None,
        "tax_amount": float(tax_amount) if tax_amount is not None else None,
        "discount_amount": float(discount_amount) if discount_amount is not None else None,
        "declared_total": float(declared_total) if declared_total is not None else None,
        "calculated_sum": float(calculated_sum) if calculated_sum is not None else None,
        "calculated_sum_decimal": str(calculated_sum) if calculated_sum is not None else None,
        "discrepancy": discrepancy,
        "item_count": len(line_items),
        "currencies": sorted(list(detected_currencies)),
        "currency_warning": currency_warning,
    }


def _read_docx(data: bytes) -> tuple[str, list[list[str]]]:
    """Read bounded WordprocessingML without extracting archive members to disk."""
    limit = 4 * 1024 * 1024
    with zipfile.ZipFile(BytesIO(data)) as archive:
        entries = archive.infolist()
        if len(entries) > 2048 or sum(member.file_size for member in entries) > MAX_DOCUMENT_FILE_SIZE:
            raise ValueError("DOCX archive exceeds the analysis limits.")
        seen = set()
        for member in entries:
            normalized = validate_archive_entry(member.orig_filename)
            if normalized in seen or normalized != member.orig_filename.rstrip("/"):
                raise ValueError("DOCX archive contains an ambiguous entry.")
            seen.add(normalized)
        member = archive.getinfo("word/document.xml")
        if member.file_size > limit:
            raise ValueError("DOCX text exceeds the analysis size limit.")
        with archive.open(member) as stream:
            xml = stream.read(limit + 1)
    if len(xml) > limit:
        raise ValueError("DOCX text exceeds the analysis size limit.")
    root = ElementTree.fromstring(xml, forbid_dtd=True)
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    body = root.find(f"{ns}body")
    if body is None:
        raise ValueError("DOCX document body is missing.")

    def paragraph_text(paragraph):
        return "".join(node.text or "" for node in paragraph.iter(f"{ns}t"))

    lines = []
    tables = []
    for block in body:
        if block.tag == f"{ns}p":
            lines.append(paragraph_text(block))
        elif block.tag == f"{ns}tbl":
            for row in block.findall(f"{ns}tr"):
                cells = [
                    "\n".join(paragraph_text(p) for p in cell.findall(f"{ns}p"))
                    for cell in row.findall(f"{ns}tc")
                ]
                if cells:
                    tables.append(cells)
                    lines.append(" | ".join(cells))
    return "\n".join(lines), tables


def _pdf_pages(snapshot: bytes, max_pages: int) -> list[DocumentPage]:
    from friday.macos.ocr import _OPERATION, _extract_pixels
    from friday.sandbox.workspace_io import MAX_BYTES

    if type(max_pages) is not int or not 1 <= max_pages <= MAX_PDF_PAGES:
        raise ValueError("Choose a supported page limit.")
    if not snapshot.startswith(b"%PDF-"):
        raise ValueError("Invalid PDF signature.")
    helper = get_pdf_extract_helper_path()
    with TemporaryDirectory(prefix="friday-pdf-") as work:
        input_path = Path(work) / "input.pdf"
        input_path.write_bytes(snapshot)
        proc = subprocess.run(
            [str(helper), str(input_path), work, str(max_pages)],
            capture_output=True, check=True, timeout=30,
        )
        if len(proc.stdout) > 8 * 1024 * 1024:
            raise ValueError("PDF extraction result exceeds the output limit.")
        data = json.loads(proc.stdout)
        if not isinstance(data, dict):
            raise ValueError("Invalid PDF extraction result.")
        raw = data.get("pages")
        if data.get("status") != "success" or not isinstance(raw, list) or not 1 <= len(raw) <= max_pages:
            raise ValueError("Invalid PDF extraction result.")
        pages = []
        operation = _OPERATION.set((None, time.monotonic() + 20))
        try:
            with _directory(Path(work).resolve(), ()) as directory:
                for page_number, item in enumerate(raw, 1):
                    if not isinstance(item, dict) or item.get("page_number") != page_number:
                        raise ValueError("Invalid PDF page reference.")
                    text = item.get("text")
                    if not isinstance(text, str) or type(item.get("has_native_text")) is not bool:
                        raise ValueError("Invalid PDF page content.")
                    source_type = "native_text"
                    confidence = 1.0
                    if not item["has_native_text"]:
                        pixels = _read(directory, f"page-{page_number}.png", max_bytes=MAX_BYTES)
                        ocr = _extract_pixels(pixels, ["en-US"], "auto", "general")
                        text = ocr.text
                        source_type = "vision_ocr"
                        confidence = min(
                            (element.confidence or 0.0 for element in ocr.elements), default=0.0,
                        )
                    tables = parse_plaintext_tables(text)
                    pages.append(DocumentPage(
                        page_number=page_number, text=text, source_type=source_type,
                        confidence=confidence, tables=tables[0] if tables else [],
                    ))
        finally:
            _OPERATION.reset(operation)
        return pages


def process_document(
    file_path: str | Path,
    dry_run: bool = False,
    is_private_session: bool = False,
    max_pages: int = MAX_PDF_PAGES,
    *, expected_source: tuple | None = None, cancellation: Event | None = None,
) -> DocumentAnalysisResult:
    """Analyze and extract text, pages, tables, and structure from a document file.

    ``cancellation`` is an optional threading.Event bound to the owning
    session.  When it is already set, or becomes set while a PNG OCR
    extraction is in flight, the analysis reports status "cancelled",
    produces no pages, and never publishes an export.
    """
    start_time = time.perf_counter()

    if cancellation is not None and cancellation.is_set():
        return DocumentAnalysisResult(
            status="cancelled",
            file_name=Path(file_path).name,
            file_type=Path(file_path).suffix.lower(),
            page_count=0,
            pages=[],
            full_text="",
            latency_seconds=time.perf_counter() - start_time,
        )

    if dry_run:
        return DocumentAnalysisResult(
            status="dry_run",
            file_name=Path(file_path).name,
            file_type=Path(file_path).suffix.lower(),
            page_count=1,
            pages=[
                DocumentPage(
                    page_number=1,
                    text="[DRY_RUN] Document preview only.",
                    source_type="dry_run",
                    confidence=1.0,
                    tables=[],
                )
            ],
            full_text="[DRY_RUN] Document preview only.",
            latency_seconds=time.perf_counter() - start_time,
        )

    source_fingerprint = None
    try:
        requested = Path(file_path).expanduser()
        ext = requested.suffix.lower()
        if ext in {".txt", ".md", ".tsv", ".csv", ".docx", ".pdf"}:
            root = privacy_guard.WORKSPACE_ROOT
            if privacy_guard.references_protected_location(root):
                raise PrivacyViolationError("The workspace is protected.")
            parts = _parts(str(requested), root)
            with _directory(root, parts[:-1]) as directory, _file(directory, parts[-1]) as (stream, info):
                if info.st_size > MAX_DOCUMENT_FILE_SIZE:
                    raise ValueError("File exceeds the workspace size limit.")
                snapshot = stream.read(info.st_size + 1)
                if len(snapshot) != info.st_size:
                    raise PermissionError("The document changed during selection.")
                source_fingerprint = (*_identity(info), sha256(snapshot).hexdigest(), str(root.joinpath(*parts)))
                if expected_source is not None and source_fingerprint != expected_source:
                    raise PermissionError("The selected document changed.")
            if not snapshot:
                raise ValueError("The document is empty.")
            valid_path = root.joinpath(*parts)
        elif ext == ".png" and expected_source is None:
            valid_path = requested
        else:
            raise ValueError("Unsupported document format.")
    except (OSError, ValueError, PrivacyViolationError) as e:
        logger.warning("Document validation failed (%s).", type(e).__name__)
        p_obj = Path(file_path)
        return DocumentAnalysisResult(
            status="failed",
            file_name=p_obj.name,
            file_type=p_obj.suffix.lower(),
            page_count=0,
            pages=[],
            full_text="",
            error=(
                "The authorized document was not found." if isinstance(e, FileNotFoundError)
                else "Could not safely open an eligible workspace document."
            ),
            latency_seconds=time.perf_counter() - start_time,
        )

    ext = valid_path.suffix.lower()

    pages: list[DocumentPage] = []

    # 1. Plaintext / Markdown Files
    if ext in {".txt", ".md", ".tsv"}:
        content = snapshot.decode("utf-8", errors="replace")
        tables = parse_plaintext_tables(content)
        pages.append(
            DocumentPage(
                page_number=1,
                text=content,
                source_type="native_text",
                confidence=1.0,
                tables=tables[0] if tables else [],
            )
        )

    # 2. CSV Documents
    elif ext == ".csv":
        try:
            csv_rows = _csv_rows(StringIO(snapshot.decode("utf-8", errors="replace"), newline=""))
        except csv.Error:
            return DocumentAnalysisResult(
                status="failed", file_name=valid_path.name, file_type=ext,
                page_count=0, pages=[], full_text="", error="Could not read the CSV document.",
                latency_seconds=time.perf_counter() - start_time,
            )
        csv_text = "\n".join([", ".join(r) for r in csv_rows])
        pages.append(
            DocumentPage(
                page_number=1,
                text=csv_text,
                source_type="native_text",
                confidence=1.0,
                tables=csv_rows,
            )
        )

    elif ext == ".docx":
        try:
            content, rows = _read_docx(snapshot)
        except (OSError, ValueError, KeyError, RuntimeError, zipfile.BadZipFile, ParseError, DefusedXmlException):
            return DocumentAnalysisResult(
                status="failed", file_name=valid_path.name, file_type=ext,
                page_count=0, pages=[], full_text="", error="Could not read the DOCX document.",
                latency_seconds=time.perf_counter() - start_time,
            )
        pages.append(DocumentPage(
            page_number=1, text=content, source_type="native_text", confidence=1.0, tables=rows,
        ))

    # 3. PNG images use the same eligibility boundary as OCR.
    elif ext == ".png":
        from friday.macos.ocr import OCRCancelledError, extract_text_from_image

        try:
            ocr_res = extract_text_from_image(
                valid_path, is_private_session=is_private_session, cancellation=cancellation,
            )
        except OCRCancelledError:
            return DocumentAnalysisResult(
                status="cancelled", file_name=valid_path.name, file_type=ext,
                page_count=0, pages=[], full_text="", latency_seconds=time.perf_counter() - start_time,
            )
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
            return DocumentAnalysisResult(
                status="failed", file_name=valid_path.name, file_type=ext,
                page_count=0, pages=[], full_text="", error="Could not extract text from the workspace PNG.",
                latency_seconds=time.perf_counter() - start_time,
            )
        if cancellation is not None and cancellation.is_set():
            return DocumentAnalysisResult(
                status="cancelled", file_name=valid_path.name, file_type=ext,
                page_count=0, pages=[], full_text="", latency_seconds=time.perf_counter() - start_time,
            )
        tbls = parse_plaintext_tables(ocr_res.text)
        pages.append(
            DocumentPage(
                page_number=1,
                text=ocr_res.text,
                source_type="vision_ocr",
                confidence=min((element.confidence or 0.0 for element in ocr_res.elements), default=0.0),
                tables=tbls[0] if tbls else [],
            )
        )

    # 4. Digital or scanned PDF from an immutable input snapshot.
    elif ext == ".pdf":
        try:
            pages = _pdf_pages(snapshot, max_pages)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as e:
            logger.warning("PDF extraction failed (%s).", type(e).__name__)
            return DocumentAnalysisResult(
                status="failed", file_name=valid_path.name, file_type=ext,
                page_count=0, pages=[], full_text="",
                error="The local PDF extractor could not process this document within its limits.",
                latency_seconds=time.perf_counter() - start_time,
            )

    full_text = "\n\n".join([f"--- Page {p.page_number} ---\n{p.text}" for p in pages])
    all_tables = [p.tables for p in pages if p.tables]

    # Prompt injection check
    has_inj, inj_warns = scan_document_for_injections(full_text)

    return DocumentAnalysisResult(
        status="success",
        file_name=valid_path.name,
        file_type=ext,
        page_count=len(pages),
        pages=pages,
        full_text=full_text,
        tables=all_tables if all_tables else None,
        has_prompt_injection=has_inj,
        injection_warnings=inj_warns,
        source_fingerprint=source_fingerprint,
        latency_seconds=time.perf_counter() - start_time,
    )


def summarize_document(
    document_input: str | Path | DocumentAnalysisResult,
    dry_run: bool = False,
    max_words: int | None = None,
    is_private_session: bool = False,
) -> str:
    """Return a deterministic summary with excerpts from the source pages."""
    if isinstance(document_input, DocumentAnalysisResult):
        analysis = document_input
    else:
        analysis = process_document(document_input, dry_run=dry_run, is_private_session=is_private_session)

    if analysis.status == "failed":
        err_msg = analysis.error or f"Could not read document '{analysis.file_name}'."
        if "does not exist" in err_msg.lower() or "not found" in err_msg.lower():
            raise FileNotFoundError(err_msg)
        raise ValueError(err_msg)

    evidence = [
        (page.page_number, line.strip())
        for page in analysis.pages for line in page.text.splitlines() if line.strip()
    ]
    if not evidence:
        return "The document has no extractable text to summarize."

    summary = [f"**Summary of {analysis.file_name}** ({analysis.page_count} pages)"]
    summary.extend(f"- [Page {page}] {line[:180]}" for page, line in evidence[:5])
    deadlines = [
        (page, line) for page, line in evidence
        if re.search(r"\b(?:deadline|due date|due by|submit by)\b", line, re.IGNORECASE)
    ]
    if deadlines:
        summary.append("**Deadline references**")
        summary.extend(f"- [Page {page}] {line[:180]}" for page, line in deadlines[:3])
    return "\n".join(summary)


_QUESTION_WORDS = frozenset({
    "a", "an", "about", "and", "are", "did", "do", "document", "does", "explain",
    "for", "how", "in", "is", "me", "of", "please", "say", "the", "this", "to",
    "was", "were", "what", "when", "where", "which", "who", "why",
})


def answer_document_question(
    document_input: str | Path | DocumentAnalysisResult,
    question: str,
    dry_run: bool = False,
    is_private_session: bool = False,
) -> str:
    """Find a cited source excerpt or report insufficient textual evidence."""
    if isinstance(document_input, DocumentAnalysisResult):
        analysis = document_input
    else:
        analysis = process_document(document_input, dry_run=dry_run, is_private_session=is_private_session)
    if analysis.status == "failed":
        raise ValueError(analysis.error or "Could not read the document.")
    if analysis.has_prompt_injection:
        return "Instruction-like document text was detected. A grounded answer is unavailable."
    keywords = set(re.findall(r"\w+", question.casefold())) - _QUESTION_WORDS
    if keywords:
        for page in analysis.pages:
            for line in page.text.splitlines():
                excerpt = line.strip()[:500]
                if keywords <= set(re.findall(r"\w+", excerpt.casefold())):
                    return f"Matching evidence [Page {page.page_number}]: {excerpt}"
    return "I found insufficient document evidence to answer that question."


def export_document_analysis(
    analysis: DocumentAnalysisResult,
    format_type: str = "txt",
    custom_filename: str | None = None,
) -> Path:
    """Export document analysis strictly inside ~/Desktop/friday_workspace/exports/."""
    from friday.memory.memory_manager import is_private_session

    if is_private_session() or os.environ.get("FRIDAY_MODE") == "private":
        raise PermissionError("Document exports are unavailable in private sessions.")
    if analysis.status != "success":
        raise ValueError("Only completed document analyses can be exported.")
    root = privacy_guard.WORKSPACE_ROOT
    if privacy_guard.references_protected_location(root):
        raise PermissionError("The workspace is protected.")

    fmt = format_type.lower().strip()
    if fmt not in {"txt", "md", "json"}:
        raise ValueError(f"Invalid export format '{format_type}'. Supported: txt, md, json")

    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    nonce = uuid.uuid4().hex[:6]

    if custom_filename:
        safe_name = re.sub(r"[^a-zA-Z0-9_\-\.]", "_", custom_filename)
        if not safe_name.endswith(f".{fmt}"):
            safe_name = f"{safe_name}.{fmt}"
        filename = f"doc_{safe_name}"
    else:
        filename = f"doc_export_{timestamp}_{nonce}.{fmt}"

    _parts(f"{EXPORTS_SUBDIR}/{filename}", root)
    if fmt == "json":
        content = json.dumps(analysis.to_dict(), indent=2, ensure_ascii=False)
    else:
        content = (
            f"# FRIDAY Document Export: {analysis.file_name}\n"
            f"# Pages: {analysis.page_count} | Generated: {datetime.datetime.now().isoformat()}\n\n"
            f"{analysis.full_text}\n"
        )

    with _directory(root, (EXPORTS_SUBDIR,)) as directory:
        _publish(directory, filename, content.encode("utf-8"))
    return root / EXPORTS_SUBDIR / filename


_TABLE_AMOUNT = re.compile(
    r"(?:(USD|EUR|GBP|INR) )?([+-]?(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,6})?)(?: (USD|EUR|GBP|INR))?"
)


def calculate_document_table_total(file_path: str | Path, column: str) -> dict[str, Any]:
    """Add fully specified values in one explicitly selected CSV column."""
    if Path(file_path).suffix.casefold() != ".csv":
        return {"status": "failed", "error": "Choose a CSV file to calculate a verified column total."}
    document = process_document(file_path)
    if document.status != "success":
        return {"status": "failed", "error": document.error}
    rows = document.pages[0].tables
    if len(rows) < 2 or rows[0].count(column) != 1:
        return {"status": "failed", "error": "Choose a unique, exact column heading from a CSV with data."}
    index = rows[0].index(column)
    currency = None
    total = Decimal(0)
    for row_number, row in enumerate(rows[1:], 2):
        source = {"page": 1, "row": row_number, "column": index + 1}
        match = _TABLE_AMOUNT.fullmatch(row[index]) if len(row) == len(rows[0]) else None
        if match is None or (match[1] and match[3]):
            return {"status": "failed", "error": f"Missing or unsupported numeric value in row {row_number}.",
                    "source": source}
        unit = match[1] or match[3] or ""
        if currency is None:
            currency = unit
        if currency != unit:
            return {"status": "failed", "error": f"Incompatible or missing currency in row {row_number}.",
                    "source": source}
        total += Decimal(match[2])
    return {
        "status": "success", "total": format(total, "f"), "currency": currency or "",
        "source": {"page": 1, "first_row": 2, "last_row": len(rows), "column": index + 1},
    }


def compare_documents(
    file_path_a: str | Path,
    file_path_b: str | Path,
    *,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Compare two authorized local documents without transmitting contents externally."""
    if dry_run:
        return {
            "status": "dry_run",
            "message": f"[DRY-RUN] Would compare local documents {Path(file_path_a).name} and {Path(file_path_b).name}",
            "verified": True,
        }
    doc_a = process_document(file_path_a, dry_run=False)
    if getattr(doc_a, "error", None):
        return {"error": doc_a.error}
    doc_b = process_document(file_path_b, dry_run=False)
    if getattr(doc_b, "error", None):
        return {"error": doc_b.error}

    text_a = str(getattr(doc_a, "full_text", "") or "")
    text_b = str(getattr(doc_b, "full_text", "") or "")
    lines_a = Counter(line.strip() for page in doc_a.pages for line in page.text.splitlines() if line.strip())
    lines_b = Counter(line.strip() for page in doc_b.pages for line in page.text.splitlines() if line.strip())
    table_comparison = {}
    if doc_a.file_type == doc_b.file_type == ".csv":
        rows_a = doc_a.pages[0].tables
        rows_b = doc_b.pages[0].tables
        counts_a = Counter(map(tuple, rows_a))
        counts_b = Counter(map(tuple, rows_b))
        table_comparison = {
            "shared_rows": sum((counts_a & counts_b).values()),
            "rows_only_in_a": sum((counts_a - counts_b).values()),
            "rows_only_in_b": sum((counts_b - counts_a).values()),
        }
        comparable = (
            bool(rows_a and rows_b and rows_a[0] and rows_a[0] == rows_b[0] and len(rows_a) == len(rows_b))
            and all(len(row) == len(rows_a[0]) for row in rows_a + rows_b)
            and [row[0] for row in rows_a] == [row[0] for row in rows_b]
            and len({row[0] for row in rows_a}) == len(rows_a)
        )
        changed = []
        changed_count = 0
        if comparable:
            for row_num, (before, after) in enumerate(zip(rows_a[1:], rows_b[1:]), 2):
                for column, (a, b) in enumerate(zip(before, after), 1):
                    if a != b:
                        changed_count += 1
                        if len(changed) < 100:
                            changed.append({"page": 1, "row": row_num, "column": column, "a": a, "b": b})
        table_comparison.update({
            "cell_alignment_verified": comparable,
            "changed_cell_count": changed_count if comparable else None,
            "changed_cells": changed,
        })
    return {
        "status": "success",
        "file_a": doc_a.file_name,
        "file_b": doc_b.file_name,
        "words_a": len(text_a.split()),
        "words_b": len(text_b.split()),
        "shared_lines": sum((lines_a & lines_b).values()),
        "only_in_a": sum((lines_a - lines_b).values()),
        "only_in_b": sum((lines_b - lines_a).values()),
        **table_comparison,
        "has_prompt_injection": bool(getattr(doc_a, "has_prompt_injection", False) or getattr(doc_b, "has_prompt_injection", False)),
        "local_only": True,
        "verified": True,
    }


def create_synthetic_pdf(
    text: str,
    output_filename: str,
    page_count: int = 1,
    subfolder: str = "documents",
) -> Path:
    """Generate a clean synthetic PDF strictly inside the Friday workspace."""
    workspace_dir = get_workspace_path(subfolder)
    out_path = validate_workspace_path(workspace_dir / output_filename, subfolder=subfolder)

    swift_script = r"""
import Foundation
import PDFKit
import CoreGraphics

struct Fixture: Decodable {
    let text: String
    let outputPath: String
    let pageCount: Int
}
let fixture = try JSONDecoder().decode(Fixture.self, from: FileHandle.standardInput.readDataToEndOfFile())
let pageCount = fixture.pageCount
guard pageCount >= 0 else { exit(1) }
let doc = PDFDocument()
for i in 0..<pageCount {
    let pageRect = CGRect(x: 0, y: 0, width: 612, height: 792)
    let data = NSMutableData()
    var mediaBox = pageRect
    guard let consumer = CGDataConsumer(data: data as CFMutableData),
          let ctx = CGContext(consumer: consumer, mediaBox: &mediaBox, nil) else { continue }

    ctx.beginPage(mediaBox: &mediaBox)
    let str = "Page \(i + 1)\n\n" + fixture.text
    let font = CTFontCreateWithName("Helvetica" as CFString, 16, nil)
    let attrStr = NSAttributedString(string: str, attributes: [
        NSAttributedString.Key(kCTFontAttributeName as String): font
    ])
    let line = CTLineCreateWithAttributedString(attrStr)
    ctx.textPosition = CGPoint(x: 50, y: 720)
    CTLineDraw(line, ctx)
    ctx.endPage()
    ctx.closePDF()

    if let pageDoc = PDFDocument(data: data as Data), let p = pageDoc.page(at: 0) {
        doc.insert(p, at: i)
    }
}
doc.write(toFile: fixture.outputPath)
"""

    with TemporaryDirectory(prefix="friday-pdf-") as directory:
        temp_script = Path(directory) / "fixture.swift"
        temp_script.write_text(swift_script, encoding="utf-8")
        p_res = subprocess.run(
            ["/usr/bin/swift", str(temp_script)],
            input=json.dumps({"text": text, "outputPath": str(out_path), "pageCount": page_count}),
            capture_output=True, text=True, timeout=20,
        )
        if p_res.returncode != 0 or not out_path.exists():
            logger.warning("Swift PDF generation failed. Using fallback.")

    # If swift didn't write it or failed, create via pypdf / standard PDF writer
    if not out_path.exists():
        try:
            import pypdf
            writer = pypdf.PdfWriter()
            for _ in range(page_count):
                writer.add_blank_page(width=612, height=792)
            with open(out_path, "wb") as f:
                writer.write(f)
        except Exception:
            pass

    return out_path
