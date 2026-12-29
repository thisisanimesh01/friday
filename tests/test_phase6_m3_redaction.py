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
