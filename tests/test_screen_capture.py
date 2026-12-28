"""Unit tests for Screen Capture Foundation & Permission Hardening (Milestone 7.1)."""



import struct
import zlib

import pytest

from friday.macos.media_capture import (
    capture_screen,
    check_screen_recording_permission,
    create_synthetic_test_png,
    discover_displays,
    get_active_capture_authorization,
    issue_single_use_capture_authorization,
    revoke_capture_authorization,
    validate_and_strip_png,
)
from friday.macos.router import route_macos_intent


def test_screen_capture_dry_run_never_touches_disk(tmp_path):
    target = tmp_path / "test_preview.png"
    res = capture_screen(mode="window", output_filename=target.name, dry_run=True)
    assert res.get("status") == "dry_run"
    assert not target.exists()
    assert "no file written" in res.get("message", "").lower()


def test_permission_detection_structure():
    perm = check_screen_recording_permission()
    assert "granted" in perm
    assert "status" in perm
    assert isinstance(perm["granted"], bool)


def test_discover_displays_structure(monkeypatch):
    from friday.macos import desktop_context

    monkeypatch.setattr(desktop_context, "observe_desktop_context", lambda _: {
        "status": "success", "displays": [
            {"number": 1, "primary": True, "pixel_width": 2560, "pixel_height": 1600},
        ],
    })
    displays = discover_displays()
    assert len(displays) >= 1
    d0 = displays[0]
    assert d0["index"] == 1
    assert "resolution" in d0
    assert d0["width"] > 0
    assert d0["height"] > 0
    assert "is_main" in d0


def test_single_use_authorization_lifecycle():
    display = (150, 1, 0, 0, 1440, 900, 1)
    identity = ("com.apple.calculator", 100, 101, "Calculator", (1, 2, 200, 300), (display, (display,)))
    token = issue_single_use_capture_authorization(
        mode="window", timeout_s=10.0, session="test", window_identity=identity, geometry=identity[4],
    )
    assert token.nonce and token.mode == "window" and not token.consumed
    assert token.is_valid("window", session="test", window_identity=identity, geometry=identity[4])[0] is True
    assert token.is_valid("window", session="test")[0] is False
    assert token.is_valid("window", window_identity=identity)[0] is False
    mismatch, message = token.is_valid("fullscreen", session="test", window_identity=identity, geometry=identity[4])
    assert not mismatch and "mismatch" in message.lower()

    # Revoke
    revoke_capture_authorization()
    assert get_active_capture_authorization() is None


def test_png_validation_and_metadata_stripping(tmp_path):
    test_png = tmp_path / "test_synth.png"
    create_synthetic_test_png(test_png, width=50, height=50)
    assert test_png.exists()

    valid, msg = validate_and_strip_png(test_png)
    assert valid is True
    assert "stripped" in msg.lower()


def test_region_capture_coordinate_validation():
    # Negative dimensions
    res1 = capture_screen(mode="region", region=(0, 0, -10, 50))
    assert "error" in res1
    assert "Invalid region dimensions" in res1["error"]

    # Incomplete coordinates
    res2 = capture_screen(mode="region", region=(10, 20))  # type: ignore
    assert "error" in res2


def test_privacy_guard_blocks_protected_target():
    res = capture_screen(mode="window", target_window="me and she personal")
    assert "error" in res
    assert "protected privacy location" in res["error"]
    assert res.get("privacy_guard") == "FAIL_CLOSED"


def test_router_milestone_7_1_intents():
    queries = [
        ("Friday, take a screenshot", "capture_screen"),
        ("screenshot lo", "capture_screen"),
        ("capture the active window", "capture_screen"),
        ("active window capture karo", "capture_screen"),
        ("stop the capture", "cancel_capture"),
        ("screen recording permission", "check_screen_recording_permission"),
        ("discover displays", "discover_displays"),
    ]
    for text, expected_action in queries:
        matched, res = route_macos_intent(text, dry_run=True, confirmed=True)
        assert matched is True, f"Failed to match query: '{text}'"
        assert res.action_name == expected_action


@pytest.mark.parametrize("width,pixels", [(50, b"not compressed"), (50, zlib.compress(bytes(4))), (9000, b"x")])
def test_png_rejects_invalid_pixel_stream_or_dimensions(tmp_path, width, pixels):
    def chunk(kind, payload):
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload))

    path = tmp_path / "invalid.png"
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, 50, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", pixels)
        + chunk(b"IEND", b"")
    )
    assert not validate_and_strip_png(path)[0]
    assert list(tmp_path.iterdir()) == [path]
