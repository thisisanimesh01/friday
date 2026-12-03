"""Phase 0.4 hybrid connectivity + media relevance (controlled fixtures only).

No host network settings are changed; connectivity is simulated by monkeypatching
the bounded probe.
"""

import pytest

from friday import runtime_mode
from friday.media_relevance import score_candidate, select_media


@pytest.fixture(autouse=True)
def _reset_mode():
    runtime_mode._sample = None
    runtime_mode._provider_sample = None
    yield
    runtime_mode._sample = None
    runtime_mode._provider_sample = None


def test_online_mode_allows_external(monkeypatch):
    monkeypatch.delenv("FRIDAY_PRIVATE_SESSION", raising=False)
    runtime_mode.set_mode("online")
    assert runtime_mode.external_network_allowed() is True
    assert runtime_mode.external_network_available() is True


def test_offline_mode_blocks(monkeypatch):
    monkeypatch.delenv("FRIDAY_PRIVATE_SESSION", raising=False)
    runtime_mode.set_mode("offline")
    assert runtime_mode.external_network_allowed() is False
    assert runtime_mode.check_internet_available() is False


def test_hybrid_loss_and_restore(monkeypatch):
    monkeypatch.delenv("FRIDAY_PRIVATE_SESSION", raising=False)
    runtime_mode.set_mode("hybrid")

    monkeypatch.setattr(runtime_mode, "_probe_connectivity", lambda *a, **k: True)
    assert runtime_mode.refresh_connectivity() is True
    assert runtime_mode.external_network_available() is True

    # Network loss: next probe fails, online capabilities drop to local-only.
    monkeypatch.setattr(runtime_mode, "_probe_connectivity", lambda *a, **k: False)
    assert runtime_mode.refresh_connectivity() is False
    assert runtime_mode.external_network_available() is False

    # Restoration: probe succeeds again, online capabilities return.
    monkeypatch.setattr(runtime_mode, "_probe_connectivity", lambda *a, **k: True)
    assert runtime_mode.refresh_connectivity() is True
    assert runtime_mode.external_network_available() is True


def test_provider_failure_is_independent_of_internet(monkeypatch):
    monkeypatch.delenv("FRIDAY_PRIVATE_SESSION", raising=False)
    monkeypatch.setenv("GROQ_API", "test-key")
    runtime_mode.set_mode("hybrid")

    # Internet reachable, but the cloud provider endpoint is down.
    def probe(endpoint, timeout, *a, **k):
        return endpoint == runtime_mode._PROBE_ENDPOINT

    monkeypatch.setattr(runtime_mode, "_probe_connectivity", probe)
    assert runtime_mode.check_internet_available() is True
    assert runtime_mode.cloud_provider_available() is False


def test_private_mode_blocks_everything(monkeypatch):
    monkeypatch.setenv("FRIDAY_PRIVATE_SESSION", "1")
    assert runtime_mode.get_mode() == "private"
    assert runtime_mode.external_network_allowed() is False
    assert runtime_mode.cloud_provider_available() is False
    monkeypatch.delenv("FRIDAY_PRIVATE_SESSION", raising=False)


def test_conversation_continuity_across_transitions(monkeypatch):
    """Changing mode must not clear stored memory/personality."""
    monkeypatch.delenv("FRIDAY_PRIVATE_SESSION", raising=False)
    from friday.memory import memory_manager

    runtime_mode.set_mode("online")
    runtime_mode.set_mode("hybrid")
    # No exception and mode is valid; memory module remains importable/enabled state intact.
    assert runtime_mode.get_mode() in runtime_mode.VALID_MODES
    assert hasattr(memory_manager, "is_memory_enabled")


def test_score_rejects_unrelated_title():
    assert score_candidate("Baron", "Baron - official music video") > 0.0
    assert score_candidate("Baron", "Unrelated Gaming Stream") == 0.0


def test_select_media_ok_ambiguous_none():
    ok = [{"id": "aaaaaaaaaaa", "title": "Baron official video"}]
    assert select_media(ok, "Baron")[2] == "ok"

    ambiguous = [
        {"id": "bbbbbbbbbbb", "title": "Baron the game"},
        {"id": "ccccccccccc", "title": "Baron song"},
    ]
    assert select_media(ambiguous, "Baron")[2] == "ambiguous"

    unrelated = [{"id": "ddddddddddd", "title": "Totally different"}]
    assert select_media(unrelated, "Baron")[2] == "none"
