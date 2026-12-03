import json
from unittest.mock import Mock

import pytest

from friday import browser_manager, commands


@pytest.mark.parametrize(
    ("samples", "expected"),
    [
        ([("abcdefghijk", 1, False), ("abcdefghijk", 2, False)], True),
        ([("abcdefghijk", 1, False), ("abcdefghijk", 1, False)], False),
        ([("wrong", 1, False), ("wrong", 2, False)], False),
        ([("abcdefghijk", 1, True), ("abcdefghijk", 2, True)], False),
    ],
)
def test_youtube_needs_advancing_requested_video(monkeypatch, samples, expected):
    monkeypatch.setattr(browser_manager, "is_app_installed", lambda _: True)
    monkeypatch.setattr(browser_manager, "open_or_reuse_tab", lambda *_, **__: True)
    monkeypatch.setattr(browser_manager.time, "sleep", lambda _: None)
    state = iter(
        json.dumps(dict(video=video, position=position, paused=False, advertisement=ad))
        for video, position, ad in samples
    )
    monkeypatch.setattr(browser_manager, "execute_js_in_active_tab", lambda *_: next(state, ""))
    result, _ = browser_manager.play_youtube_watch("https://www.youtube.com/watch?v=abcdefghijk")
    assert result is expected


@pytest.mark.parametrize(("current", "positions", "expected"), [
    ("/track/abc", [1, 2], True),
    ("/track/abc", [1, 1], False),
    ("/track/wrong", [1, 2], False),
    ("/track/abc", [None, 2], False),
])
def test_spotify_needs_advancing_requested_track(monkeypatch, current, positions, expected):
    monkeypatch.setattr(browser_manager.time, "sleep", lambda _: None)
    state = iter(json.dumps(dict(track=current, position=position)) for position in positions)
    monkeypatch.setattr(browser_manager, "execute_js_in_active_tab", lambda *_: next(state))
    assert browser_manager._verify_spotify_playback("Brave Browser", "/track/abc") is expected


def test_unverified_youtube_launch_does_not_claim_playback(monkeypatch):
    monkeypatch.setenv("FRIDAY_MODE", "online")
    downloader = Mock()
    downloader.extract_info.return_value = {"entries": [
        {"id": "abcdefghijk", "title": "Bairan Acoustic"},
    ]}
    manager = Mock()
    manager.__enter__ = Mock(return_value=downloader)
    manager.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(commands.yt_dlp, "YoutubeDL", Mock(return_value=manager))
    monkeypatch.setattr(browser_manager, "play_youtube_watch", Mock(return_value=(False, "playback_unconfirmed")))
    response = commands.execute_command("play Bairan on YouTube", deterministic_only=True)
    assert "couldn't confirm playback" in response
    assert not response.startswith("Playing")
