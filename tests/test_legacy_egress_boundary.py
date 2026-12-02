from unittest.mock import Mock

import pytest
import requests

from friday import browser_manager, commands, maps, news, weather
from friday.workspace.git_github import GitSecurityError, inspect_github_repo


@pytest.mark.parametrize("mode", ["offline", "private"])
def test_legacy_adapters_block_network_and_browser_in_restricted_modes(monkeypatch, mode):
    monkeypatch.setenv("FRIDAY_MODE", mode)
    get = Mock(side_effect=requests.ConnectionError())
    browser = Mock()
    command = Mock()
    monkeypatch.setattr(requests, "get", get)
    monkeypatch.setattr(commands.webbrowser, "open", browser)
    monkeypatch.setattr(browser_manager, "is_app_installed", Mock(return_value=True))
    monkeypatch.setattr(browser_manager.subprocess, "run", command)
    weather.get_weather("weather in Tokyo")
    news.get_news("latest")
    maps.get_location()
    maps.get_distance("Delhi to Mumbai")
    assert not commands.open_in_preferred_browser("https://example.com")
    assert not browser_manager.open_url("https://example.com", "brave")
    with pytest.raises(GitSecurityError):
        inspect_github_repo("owner/repo", network_authorized=True)
    get.assert_not_called()
    browser.assert_not_called()
    command.assert_not_called()


def test_browser_launch_does_not_report_success_on_subprocess_failure(monkeypatch):
    monkeypatch.setenv("FRIDAY_MODE", "hybrid")
    monkeypatch.setattr(browser_manager, "is_app_installed", Mock(return_value=True))
    monkeypatch.setattr(browser_manager, "_find_and_activate_tab_by_domain", Mock(return_value=(False, "")))
    monkeypatch.setattr(browser_manager.subprocess, "run", Mock(return_value=Mock(returncode=1)))
    assert not browser_manager.open_url("https://example.com", "brave")


def test_candidate_hybrid_media_confirmation_is_single_use(monkeypatch, capsys):
    from friday import app, runtime_mode

    monkeypatch.setenv("FRIDAY_MODE", "hybrid")
    monkeypatch.setattr(runtime_mode, "start_connectivity_monitor", lambda: None)
    monkeypatch.setattr(runtime_mode, "stop_connectivity_monitor", lambda: None)
    monkeypatch.setattr(runtime_mode, "external_network_available", Mock(return_value=True))
    play = Mock(return_value=True)
    monkeypatch.setattr(commands, "search_and_play_spotify", play)
    inputs = iter(("Play Bairan on Spotify", "no", "Play Bairan on Spotify", "yes", "exit"))
    monkeypatch.setattr("builtins.input", lambda _: next(inputs))
    app.run_friday()
    play.assert_called_once_with("Bairan")
    output = capsys.readouterr().out
    assert output.count("Confirm this external request") == 2
    assert output.count("Playing Bairan on Spotify.") == 1
