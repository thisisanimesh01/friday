"""Regression checks for the real PNG redaction and publication boundary."""

import struct
import zlib

import png
import pytest

from friday.macos.media_capture import create_synthetic_test_png
from friday.macos.redaction import SensitiveDataRedactor
from friday.security import privacy_guard

BOX = {"x": 0.25, "y": 0, "width": 0.5, "height": 0.5}


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    monkeypatch.setattr(privacy_guard, "WORKSPACE_ROOT", root)
    (root / "screenshots").mkdir()
    source = root / "input.png"
    create_synthetic_test_png(source, 8, 6, (255, 255, 255))
    payload = b"tEXtComment\0synthetic sensitive metadata"
    chunk = struct.pack(">I", len(payload) - 4) + payload + struct.pack(">I", zlib.crc32(payload))
    image = source.read_bytes()
    source.write_bytes(image[:33] + chunk + image[33:])
    return root


def test_redaction_publishes_only_verified_opaque_pixels(workspace):
    source = workspace / "input.png"
    original = source.read_bytes()
    redact = SensitiveDataRedactor().redact_image_boxes
    output = redact(source, [BOX])

    width, height, rows, info = png.Reader(filename=str(output)).read()
    assert (width, height) == (8, 6)
    assert info["planes"] == 3
    assert b"synthetic sensitive metadata" not in output.read_bytes()
    for y, row in enumerate(rows):
        for x in range(width):
            expected = (0, 0, 0) if y >= 3 and 2 <= x < 6 else (255, 255, 255)
            assert tuple(row[3 * x:3 * x + 3]) == expected
    assert source.read_bytes() == original
    published = output.read_bytes()
    with pytest.raises(FileExistsError):
        redact(source, [BOX])
    assert output.read_bytes() == published
    assert list(output.parent.iterdir()) == [output]


@pytest.mark.parametrize("invalid", [float("nan"), float("inf"), True, "0.25", -1, 0.75])
def test_redaction_rejects_invalid_coordinates(workspace, invalid):
    with pytest.raises(ValueError):
        SensitiveDataRedactor().redact_image_boxes("input.png", [{**BOX, "x": invalid}])
    assert not list((workspace / "screenshots").iterdir())


@pytest.mark.parametrize("kind", ["symlink", "hardlink"])
def test_redaction_rejects_linked_sources(workspace, kind):
    source = workspace / "input.png"
    alias = workspace / "alias.png"
    if kind == "symlink":
        alias.symlink_to(source)
    else:
        alias.hardlink_to(source)
    with pytest.raises(PermissionError):
        SensitiveDataRedactor().redact_image_boxes(alias, [BOX])
    assert not list((workspace / "screenshots").iterdir())


def test_redaction_rejects_output_path_traversal(workspace):
    with pytest.raises(ValueError):
        SensitiveDataRedactor().redact_image_boxes("input.png", [BOX], "../output.png")
    assert not (workspace / "output.png").exists()


def test_registry_requires_confirmation_for_export(workspace):
    import json

    from friday.macos.registry import create_default_registry

    registry = create_default_registry()
    args = {"image_path": "input.png", "bounding_boxes_json": json.dumps([BOX])}
    result = registry.execute("redact_image", **args)
    assert result.requires_confirmation
    assert not result.success
    assert not list((workspace / "screenshots").iterdir())

    result = registry.execute("redact_image", confirmed=True, **args)
    assert result.success, result.error
    assert (workspace / "screenshots" / "input_redacted.png").is_file()


def test_registry_refuses_confirmed_export_in_private_session(workspace, monkeypatch):
    import json

    from friday.macos.registry import create_default_registry
    from friday.memory import memory_manager

    monkeypatch.setattr(memory_manager, "is_private_session", lambda: True)
    result = create_default_registry().execute(
        "redact_image", confirmed=True, image_path="input.png", bounding_boxes_json=json.dumps([BOX]),
    )
    assert not result.success
    assert "private sessions" in result.error
    assert not list((workspace / "screenshots").iterdir())


@pytest.mark.parametrize("fault", ["corrupt_output", "replace_source", "replace_directory"])
def test_publication_fails_closed_after_exclusive_rename(workspace, monkeypatch, fault):
    import os

    from friday.sandbox import workspace_io

    rename = workspace_io._rename_exclusive

    def change_after_publish(source_dir, temporary, destination_dir, destination):
        rename(source_dir, temporary, destination_dir, destination)
        if fault == "corrupt_output":
            fd = os.open(destination, os.O_WRONLY, dir_fd=destination_dir)
            with os.fdopen(fd, "wb") as stream:
                stream.write(b"not an image")
        elif fault == "replace_source":
            replacement = workspace / "replacement.png"
            replacement.write_bytes((workspace / "input.png").read_bytes())
            replacement.replace(workspace / "input.png")
        else:
            (workspace / "screenshots").rename(workspace / "displaced")
            (workspace / "screenshots").mkdir()

    monkeypatch.setattr(workspace_io, "_rename_exclusive", change_after_publish)
    with pytest.raises(OSError):
        SensitiveDataRedactor().redact_image_boxes("input.png", [BOX])
    assert not list((workspace / "screenshots").iterdir())
    if fault == "replace_directory":
        assert not list((workspace / "displaced").iterdir())


def test_concurrent_redactions_publish_one_artifact(workspace):
    from concurrent.futures import ThreadPoolExecutor

    def redact():
        try:
            return SensitiveDataRedactor().redact_image_boxes("input.png", [BOX])
        except FileExistsError:
            return None

    with ThreadPoolExecutor(max_workers=2) as workers:
        outcomes = list(workers.map(lambda _: redact(), range(2)))
    assert sum(outcome is not None for outcome in outcomes) == 1
    assert sorted(path.name for path in (workspace / "screenshots").iterdir()) == ["input_redacted.png"]


@pytest.mark.parametrize(("elements", "expected", "uncertain"), [
    ([{"text": "person@example.test", "x": 20, "y": 10, "width": 50, "height": 20,
       "confidence": 0.99}], [{"x": 0.2, "y": 0.7, "width": 0.5, "height": 0.2}], False),
    ([{"text": "Password:", "x": 10, "y": 10, "width": 20, "height": 10, "confidence": 0.99},
      {"text": "fixture-value", "x": 10, "y": 25, "width": 30, "height": 10, "confidence": 0.45}],
     [{"x": 0.1, "y": 0.8, "width": 0.2, "height": 0.1},
      {"x": 0.1, "y": 0.65, "width": 0.3, "height": 0.1}], True),
    ([{"text": "person@example.test", "x": float("nan"), "y": 10, "width": 50, "height": 20}], [], True),
    ([{"text": "fixture heading", "x": 10, "y": 10, "width": 20, "height": 10, "confidence": 0.99}], [], False),
])
def test_sensitive_regions_propose_grounded_pixel_geometry(elements, expected, uncertain):
    from friday.macos.redaction import sensitive_ocr_regions

    boxes, observed_uncertainty = sensitive_ocr_regions(elements, 100, 100)
    assert observed_uncertainty is uncertain
    assert len(boxes) == len(expected)
    for actual, reference in zip(boxes, expected):
        assert actual == pytest.approx(reference)


def test_core_region_preview_uses_ocr_and_creates_no_artifact(workspace, monkeypatch):
    from friday.cognition.contracts import SessionContext
    from friday.cognition.core import CognitiveCore
    from friday.macos import ocr

    observed = []

    def synthetic_backend(pixels, languages, engine, mode):
        observed.append((pixels, languages, engine, mode))
        return ocr.OCRResult(
            status="success", engine="apple_vision", text="Password: fixture-value",
            elements=[ocr.TextElement("Password: fixture-value", 0.99, 2, 1, 4, 2)],
            languages=["en-US"], image_width=8, image_height=6, latency_seconds=0.1,
            has_prompt_injection=False, injection_warnings=[],
        )

    monkeypatch.setattr(ocr, "_extract_pixels", synthetic_backend)
    outcome = CognitiveCore().process_turn(
        "Preview sensitive regions in input.png", SessionContext(mode="offline", session_key="preview-fixture"),
    )
    assert observed == [((workspace / "input.png").read_bytes(), ["en-US"], "auto", "general")]
    assert "x=0.250, y=0.500, width=0.500, height=0.333" in outcome.response
    assert "fixture-value" not in outcome.response
    assert outcome.effects.local_only
    assert outcome.effects.set_pending is None
    assert not list((workspace / "screenshots").iterdir())


@pytest.mark.parametrize("change", ["none", "source", "directory", "expiry", "session", "cancel"])
def test_ocr_redaction_approval_is_single_use_and_bound(workspace, monkeypatch, change):
    from friday.cognition.contracts import SessionContext
    from friday.cognition.core import CognitiveCore
    from friday.macos import ocr

    def synthetic_backend(pixels, languages, engine, mode):
        return ocr.OCRResult(
            status="success", engine="apple_vision", text="Password: fixture-value",
            elements=[ocr.TextElement("Password: fixture-value", 0.99, 2, 1, 4, 2)],
            languages=["en-US"], image_width=8, image_height=6, latency_seconds=0.1,
            has_prompt_injection=False, injection_warnings=[],
        )

    monkeypatch.setattr(ocr, "_extract_pixels", synthetic_backend)
    now = [100.0]
    core = CognitiveCore(clock=lambda: now[0])
    session = SessionContext(mode="offline", session_key="image-owner")
    core.process_turn("Read text from input.png", session)
    preview = core.process_turn("Redact sensitive information from this image", session)
    assert "Proposed regions" in preview.response
    assert "fixture-value" not in preview.response
    assert not list((workspace / "screenshots").iterdir())
    session.pending_action = preview.effects.set_pending
    if change == "source":
        original = workspace / "input.png"
        replacement = workspace / "copy.png"
        replacement.write_bytes(original.read_bytes())
        replacement.replace(original)
    elif change == "directory":
        (workspace / "screenshots").rename(workspace / "moved")
        (workspace / "screenshots").mkdir()
    elif change == "expiry":
        now[0] += 31
    elif change == "session":
        session.session_key = "other-owner"
    elif change == "cancel":
        core.process_turn("cancel", session)

    result = core.process_turn("yes", session)
    assert ("Published and verified" in result.response) is (change == "none")
    artifacts = list((workspace / "screenshots").iterdir())
    assert len(artifacts) == (1 if change == "none" else 0)
    if artifacts:
        _, _, rows, _ = png.Reader(bytes=artifacts[0].read_bytes()).read()
        for y, row in enumerate(rows):
            for x in range(8):
                expected = (0, 0, 0) if 1 <= y < 3 and 2 <= x < 6 else (255, 255, 255)
                assert tuple(row[3 * x:3 * x + 3]) == expected
    retry = core.process_turn("yes", session)
    assert "Published and verified" not in retry.response
