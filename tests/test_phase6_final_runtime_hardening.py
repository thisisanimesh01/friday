"""Focused regression tests for Phase 6 final runtime hardening.

Covers bounded cooperative cancellation for document analysis (PNG OCR
path), cancellation of redaction publication, OCR cancellation observed
before export, and deliberately incorrect cancellation outcomes.
"""

from __future__ import annotations

import threading
from types import SimpleNamespace

import pytest

from friday.cognition.verification import OperationState, operation_receipt
from friday.macos import media_capture
from friday.macos import ocr as ocr_module
from friday.macos.document_intelligence import process_document
from friday.macos.ocr import OCRCancelledError
from friday.macos.redaction import SensitiveDataRedactor
from friday.security import privacy_guard


def test_process_document_cancelled_before_start(tmp_path, monkeypatch):
    monkeypatch.setattr(privacy_guard, "WORKSPACE_ROOT", tmp_path)
    cancelled = threading.Event()
    cancelled.set()
    result = process_document("any.png", cancellation=cancelled)
    assert result.status == "cancelled"
    assert result.pages == []
    assert result.export_path is None


def test_process_document_cancelled_while_png_ocr_in_flight(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    (root / "images").mkdir(parents=True)
    media_capture.create_synthetic_test_png(root / "images" / "shot.png", width=120, height=90)
    monkeypatch.setattr(privacy_guard, "WORKSPACE_ROOT", root)
    entered = threading.Event()
    release = threading.Event()
    cancellation = threading.Event()

    def fake_extract(image_path, **kwargs):
        entered.set()
        assert release.wait(5)
        if kwargs.get("cancellation") is not None and kwargs["cancellation"].is_set():
            raise OCRCancelledError("Text extraction was cancelled.")
        raise AssertionError("Expected cancellation to be observed during in-flight extraction")

    monkeypatch.setattr("friday.macos.ocr.extract_text_from_image", fake_extract)
    outcome: dict = {}

    def run():
        outcome["result"] = process_document("images/shot.png", cancellation=cancellation)

    thread = threading.Thread(target=run)
    thread.start()
    try:
        assert entered.wait(5)
        cancellation.set()
    finally:
        release.set()
    thread.join(5)
    result = outcome["result"]
    assert result.status == "cancelled"
    assert result.pages == []
    assert result.export_path is None


def test_redact_image_boxes_cancelled_before_publication():
    redactor = SensitiveDataRedactor()
    cancelled = threading.Event()
    cancelled.set()
    box = [{"x": 0.5, "y": 0.5, "width": 0.1, "height": 0.1}]
    with pytest.raises(PermissionError):
        redactor.redact_image_boxes("input.png", box, cancellation=cancelled)


def test_extract_text_from_image_cancelled_before_start(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    (root / "images").mkdir(parents=True)
    media_capture.create_synthetic_test_png(root / "images" / "shot.png", width=120, height=90)
    monkeypatch.setattr(privacy_guard, "WORKSPACE_ROOT", root)
    cancelled = threading.Event()
    cancelled.set()
    with pytest.raises(OCRCancelledError):
        ocr_module.extract_text_from_image(root / "images" / "shot.png", cancellation=cancelled)


def test_cancelled_status_is_never_a_success_receipt():
    result = SimpleNamespace(
        data={"status": "cancelled", "action_name": "extract_text"},
        success=False,
        requires_confirmation=False,
        action_name="extract_text",
    )
    receipt = operation_receipt(result)
    assert receipt.operation is OperationState.REFUSED
