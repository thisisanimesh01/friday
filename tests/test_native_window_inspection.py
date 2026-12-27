from __future__ import annotations

from types import SimpleNamespace

from friday.macos import media_capture


def test_frontmost_geometry_requires_real_native_bounds(monkeypatch):
    observed: dict[str, str] = {}

    def run(argv, **_kwargs):
        observed["script"] = argv[-1]
        return SimpleNamespace(
            returncode=0,
            stdout="Finder\x1f\x1f-10\x1f25\x1f640\x1f480\n",
        )

    monkeypatch.setattr(media_capture.subprocess, "run", run)

    bounds = media_capture.get_frontmost_window_bounds()

    assert bounds == {
        "app_name": "Finder",
        "window_title": "",
        "x": -10,
        "y": 25,
        "width": 640,
        "height": 480,
    }
    assert "get name of (my currentWindow)" in observed["script"]
    assert "repeat with w" not in observed["script"]


def test_frontmost_geometry_does_not_fabricate_missing_bounds(monkeypatch):
    monkeypatch.setattr(
        media_capture.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(
            returncode=0,
            stdout="Calculator\x1fCalculator\x1f\x1f\x1f\x1f\n",
        ),
    )

    assert media_capture.get_frontmost_window_bounds() is None


def test_incomplete_privacy_title_scan_fails_closed(monkeypatch):
    captured: list[str] = []

    def run(args, **_kwargs):
        captured.append(args[-1])
        return SimpleNamespace(returncode=0, stdout="SCAN_INCOMPLETE\x1f\n")

    monkeypatch.setattr(media_capture.subprocess, "run", run)

    assert media_capture.is_protected_content_visible_on_screen() is True
    assert "repeat with w" not in captured[0]
    assert "get name of (my currentWindow)" in captured[0]
