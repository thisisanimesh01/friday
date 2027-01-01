"""Phase 9 M2 — Behavioral tests for confirmation gates and browser permissions.

Covers the previously untested production path in
``friday.security.permission_manager`` (confirmation requests, user
confirmation parsing and the site -> browser preference mapping).
"""

from __future__ import annotations

import pytest

from friday.security import permission_manager as pm


def test_require_confirmation_without_metadata():
    data = pm.require_confirmation("open terminal")
    assert data["status"] == "confirmation_required"
    assert "open terminal" in data["message"]
    assert "action_type" not in data
    assert "target" not in data


def test_require_confirmation_with_metadata():
    data = pm.require_confirmation("open terminal", "terminal", "term")
    assert data["action_type"] == "terminal"
    assert data["target"] == "term"


@pytest.mark.parametrize("answer", ["yes", "y", "YES", " yes "])
def test_confirm_action_accepts_yes_variants(answer):
    assert pm.confirm_action(answer) is True


@pytest.mark.parametrize("answer", ["no", "n", "nope", ""])
def test_confirm_action_rejects_other_answers(answer):
    assert pm.confirm_action(answer) is False


def test_get_browser_for_url_known_site():
    assert pm.get_browser_for_url("https://www.coursera.org/learn") == "chrome"


def test_get_browser_for_url_unknown_site_defaults_to_brave():
    assert pm.get_browser_for_url("https://example.com/page") == "brave"


def test_set_site_browser_updates_mapping():
    saved = dict(pm._site_browser_prefs)
    try:
        pm.set_site_browser("example.com", "firefox")
        assert pm.get_browser_for_url("https://example.com/page") == "firefox"
        mappings = pm.get_all_mappings()
        assert mappings["example.com"] == "firefox"
    finally:
        pm._site_browser_prefs.clear()
        pm._site_browser_prefs.update(saved)
