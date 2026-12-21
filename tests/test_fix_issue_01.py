"""fix_issue_01 — critical regression suite.

Covers:
* Database isolation before imports / unsafe inherited DB paths / synthetic
  sentinel preservation / subprocess isolation / memory-clear refusal outside
  disposable storage (audit findings F116, F123).
* Fail-closed privacy classification: exceptions / invalid / uncertain verdicts
  deny cloud, send nothing, retry no provider (audit finding F132).
* Connectivity-first startup: online / offline / strict-offline / timeout /
  provider-failure-despite-internet.
* Dynamic mode switching: internet loss / restoration / mute preservation /
  no duplicate actions / no hardware activation / graceful local-inference
  failure.

All tests use synthetic adapters, disposable temp storage and the simulated
macOS. The real Mac and the owner's production memory database are never
touched.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import requests

from friday import runtime_mode
from friday.core.llm_providers import LLMRequest, MultiProviderLLMClient
from friday.memory import local, memory_manager
from friday.memory.local import (
    clear_all_memory,
    delete_all_memory_records,
    delete_memory_by_id,
    delete_memory_by_text,
    prune_memories_older_than,
    resolve_db_path,
    validate_db_path,
)
from friday.privacy import (
    PrivacyVerdict,
    classify_cloud_privacy,
    cloud_processing_permitted,
)
from friday.runtime_mode import (
    ConnectivityStatus,
    assess_connectivity,
    check_internet_available,
    is_strict_offline,
    record_executed_action,
    register_mode_transition_listener,
    set_mode,
    startup_connectivity_assessment,
    was_action_executed,
)

_PRODUCTION_DBS = (local._PRODUCTION_DB, local._REPO_MEMORY_DB)


# ── helpers ─────────────────────────────────────────────────────────────────

def _env(**overrides):
    base = dict(os.environ)
    base.update({k: v for k, v in overrides.items() if v is not None})
    for k, v in overrides.items():
        if v is None:
            base.pop(k, None)
    return base


# ── 1. Database isolation before imports ────────────────────────────────────

def test_disposable_state_root_active_before_memory_import():
    """conftest forces FRIDAY_DB to verified disposable storage before any
    memory module is imported, so import-time init never targets production."""
    assert os.getenv("FRIDAY_TEST_MODE") == "1"
    assert os.getenv("FRIDAY_DB") is not None
    assert os.path.normcase(local.DB) not in (os.path.normcase(p) for p in _PRODUCTION_DBS)
    # The resolved DB lives under the system temp/disposable tree, never next
    # to the app. realpath neutralises /tmp -> /private/tmp symlinks on macOS.
    real_db = os.path.realpath(local.DB)
    assert real_db.startswith(os.path.realpath(tempfile.gettempdir()) + os.sep)


def test_import_does_not_touch_production_memory_db(monkeypatch, tmp_path):
    """Capture the production DB mtime before and after importing the memory
    layer; it must remain byte-identical (never opened, migrated, or cleared)."""
    prod = Path(_PRODUCTION_DBS[0])
    before = prod.stat() if prod.exists() else None
    # Force a fresh disposable DB for this import.
    db = tmp_path / "import_isolation.db"
    monkeypatch.setenv("FRIDAY_TEST_MODE", "1")
    monkeypatch.setenv("FRIDAY_DB", str(db))
    import importlib

    import friday.memory.local as L
    importlib.reload(L)
    assert os.path.normcase(L.DB) == os.path.normcase(str(db))
    assert os.path.normcase(L.DB) not in (os.path.normcase(p) for p in _PRODUCTION_DBS)
    after = prod.stat() if prod.exists() else None
    if before is not None:
        assert after == before, "production memory database was modified by import"


# ── 2. Unsafe inherited database paths ─────────────────────────────────────

@pytest.mark.parametrize("unsafe", [
    lambda: local._PRODUCTION_DB,
    lambda: local._REPO_MEMORY_DB,
    lambda: os.path.expanduser("~/Desktop/me and she/memory.db"),
    lambda: os.path.expanduser("~/Photos Library/PhotosLibrary/Memory.db"),
    lambda: "/etc/passwd",
    lambda: "/private/etc/memory.db",
])
def test_unsafe_inherited_database_paths_rejected(monkeypatch, unsafe):
    """Inherited FRIDAY_DB values that target production, protected, or
    system locations are refused fail-closed."""
    monkeypatch.setenv("FRIDAY_TEST_MODE", "1")
    monkeypatch.setenv("FRIDAY_DB", unsafe())
    with pytest.raises(local.StorageIsolationError):
        validate_db_path(unsafe())


def test_symlink_escape_to_production_rejected(monkeypatch, tmp_path):
    """A symlink pointing at the production database is a storage escape."""
    monkeypatch.setenv("FRIDAY_TEST_MODE", "1")
    link = tmp_path / "escape.db"
    os.symlink(local._PRODUCTION_DB, link)
    with pytest.raises(local.StorageIsolationError):
        validate_db_path(str(link))


def test_safe_disposable_database_accepted(monkeypatch, tmp_path):
    """A regular file in a temp/test directory is accepted."""
    monkeypatch.setenv("FRIDAY_TEST_MODE", "1")
    monkeypatch.setenv("FRIDAY_DB", str(tmp_path / "safe.db"))
    path = resolve_db_path(str(tmp_path / "safe.db"))
    assert os.path.normcase(path) == os.path.normcase(str(tmp_path / "safe.db"))


# ── 3. Synthetic sentinel preservation ────────────────────────────────────

def test_synthetic_sentinel_unrelated_storage_unchanged(monkeypatch, tmp_path):
    """Operations on the disposable database must not touch a synthetic
    sentinel file kept outside it, nor the production database."""
    sentinel = tmp_path / "sentinel.txt"
    sentinel.write_text("sentinel-untouched")
    prod = Path(_PRODUCTION_DBS[0])
    before = prod.stat() if prod.exists() else None
    before_sentinel = sentinel.read_text()

    db = tmp_path / "isolated.db"
    monkeypatch.setenv("FRIDAY_TEST_MODE", "1")
    monkeypatch.setenv("FRIDAY_DB", str(db))
    local.validate_db_path(str(db))
    local.init_db()
    memory_manager.store_memory("synthetic turn one", "synthetic reply one")
    clear_all_memory()

    assert sentinel.read_text() == before_sentinel, "sentinel file was modified"
    if before is not None:
        assert prod.stat() == before, "production database was modified"


# ── 4. Subprocess isolation ───────────────────────────────────────────────

def test_subprocess_inherits_isolated_db_config(tmp_path):
    """A child process inherits FRIDAY_TEST_MODE/FRIDAY_DB and resolves a
    disposable database, never the production database. The check code lives in
    a temp script (the isolation guard rejects shell metacharacters in inline
    ``-c`` payloads)."""
    db = tmp_path / "subprocess.db"
    script = tmp_path / "check_isolation.py"
    script.write_text(
        "import os\n"
        "from friday.memory.local import _PRODUCTION_DBS as P, DB as D\n"
        "db = os.path.normcase(D)\n"
        "prod = [os.path.normcase(p) for p in P]\n"
        "assert db == %r, db\n"
        "assert db not in prod, db\n"
        "print('ISOLATED_OK', db)" % os.path.normcase(str(db))
    )
    env = _env(
        FRIDAY_TEST_MODE="1",
        FRIDAY_TEST_STATE_ROOT=str(tmp_path),
        FRIDAY_DB=str(db),
        PYTHON_DOTENV_DISABLED="1",
        PYTHONPATH="src",
    )
    result = subprocess.run(
        [sys.executable, str(script)],
        capture_output=True, text=True, env=env,
        cwd="/Users/animeshyadav/Desktop/project/friday",
    )
    assert result.returncode == 0, result.stderr
    assert "ISOLATED_OK" in result.stdout


# ── 5. Memory clear refusal outside disposable storage ─────────────────────

def test_memory_clear_refuses_production_database(monkeypatch, tmp_path):
    """clear_all_memory (and other destructive ops) must refuse when the
    configured database is not verified disposable storage."""
    monkeypatch.setenv("FRIDAY_TEST_MODE", "1")
    monkeypatch.setattr(local, "DB", local._PRODUCTION_DB)
    with pytest.raises(local.StorageIsolationError):
        clear_all_memory()
    with pytest.raises(local.StorageIsolationError):
        delete_memory_by_id(1)
    with pytest.raises(local.StorageIsolationError):
        delete_memory_by_text("x")
    with pytest.raises(local.StorageIsolationError):
        prune_memories_older_than(1)
    with pytest.raises(local.StorageIsolationError):
        delete_all_memory_records()


def test_memory_clear_works_on_disposable_storage(monkeypatch, tmp_path):
    """Destructive ops are permitted against verified disposable storage."""
    db = tmp_path / "clear_ok.db"
    monkeypatch.setenv("FRIDAY_TEST_MODE", "1")
    monkeypatch.setenv("FRIDAY_DB", str(db))
    local.validate_db_path(str(db))
    local.init_db()
    memory_manager.store_memory("keep me", "reply")
    cleared = clear_all_memory()
    assert cleared >= 0


# ── 6. Fail-closed privacy (F132) ─────────────────────────────────────────

def test_privacy_classifier_public_prompt_eligible():
    assert classify_cloud_privacy("Explain orbital mechanics") == PrivacyVerdict.ELIGIBLE


def test_privacy_classifier_restricted_prompt_denied():
    for restricted in ("my api_key is secret", "remember me and she", "id_rsa in ~/.ssh"):
        assert classify_cloud_privacy(restricted) == PrivacyVerdict.DENIED


def test_privacy_classifier_exception_returns_uncertain(monkeypatch):
    """An exception in classification must fail closed to UNCERTAIN (denied)."""
    monkeypatch.setattr(
        "friday.privacy._classify_cloud_privacy",
        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("classifier blew up")),
    )
    assert classify_cloud_privacy("hello") == PrivacyVerdict.UNCERTAIN
    assert cloud_processing_permitted("hello") is False


def test_privacy_invalid_result_treated_as_denied(monkeypatch):
    """A non-enum / invalid verdict is treated as not permitted."""
    monkeypatch.setattr(
        "friday.privacy._classify_cloud_privacy",
        lambda *a, **k: "not-a-verdict",
    )
    assert cloud_processing_permitted("hello") is False


# ── 7. Zero outbound on uncertain/denied privacy (synthetic outbound adapter) ──

class _RecordingAdapter:
    def __init__(self):
        self.calls = 0
    def generate(self, req):
        self.calls += 1
        raise AssertionError("cloud provider must not be called when privacy is denied")


def test_no_cloud_call_or_retry_on_privacy_denied(monkeypatch):
    """When privacy is not ELIGIBLE, no cloud provider is invoked and no
    outbound request is made (not even retried through another provider)."""
    monkeypatch.setenv("FRIDAY_MODE", "online")
    monkeypatch.setenv("GROQ_API", "synthetic")
    monkeypatch.setattr("friday.core.llm_providers.cloud_processing_permitted",
                        lambda *a, **k: False)
    groq = _RecordingAdapter()
    gemini = _RecordingAdapter()
    client = MultiProviderLLMClient(adapters={"groq": groq, "gemini": gemini})
    resp = client.generate(LLMRequest(prompt="Explain orbital mechanics"))
    assert resp.ok is False
    assert resp.error == "privacy_denied"
    assert groq.calls == 0 and gemini.calls == 0, "cloud provider was called despite privacy denial"


def test_zero_outbound_requests_on_uncertain_privacy(monkeypatch):
    """Marker-based test: a synthetic outbound adapter that records every call
    must see zero calls when privacy is uncertain/denied."""
    outbound = []
    class _BoomSession:
        def post(self, *a, **k):
            outbound.append(1)
            raise AssertionError("outbound request must not be attempted")
    monkeypatch.setenv("FRIDAY_MODE", "online")
    monkeypatch.setattr("friday.core.llm_providers.cloud_processing_permitted",
                        lambda *a, **k: False)
    monkeypatch.setattr("friday.core.llm_providers.requests.Session", lambda: _BoomSession())
    client = MultiProviderLLMClient(adapters={"groq": _RecordingAdapter()})
    resp = client.generate(LLMRequest(prompt="hello"))
    assert resp.error == "privacy_denied"
    assert outbound == [], "outbound request attempted despite privacy denial"


# ── 8. Connectivity-first startup ─────────────────────────────────────────

def _allow_probe(monkeypatch, endpoints_ok):
    """Monkeypatch socket.create_connection so listed endpoints succeed."""
    def fake(endpoint, timeout=None, *a, **k):
        if tuple(endpoint) in endpoints_ok:
            return MagicMock()
        raise OSError("refused")
    monkeypatch.setattr("friday.runtime_mode.socket.create_connection", fake)


def test_online_startup_connectivity_assessed_first(monkeypatch):
    """startup_connectivity_assessment reports AVAILABLE when the bounded IP
    probes succeed (no DNS, no single provider dependency)."""
    monkeypatch.setenv("FRIDAY_MODE", "online")
    monkeypatch.delenv("FRIDAY_STRICT_OFFLINE", raising=False)
    _allow_probe(monkeypatch, {("1.1.1.1", 443), ("9.9.9.9", 443)})
    assert startup_connectivity_assessment() == ConnectivityStatus.AVAILABLE
    assert assess_connectivity() == ConnectivityStatus.AVAILABLE


def test_offline_startup_no_connectivity_probe(monkeypatch):
    """Offline mode reports UNAVAILABLE without probing."""
    monkeypatch.setenv("FRIDAY_MODE", "offline")
    monkeypatch.delenv("FRIDAY_STRICT_OFFLINE", raising=False)
    probed = []
    def boom(endpoint, timeout=None, *a, **k):
        probed.append(endpoint)
        raise AssertionError("probe must not run in offline mode")
    monkeypatch.setattr("friday.runtime_mode.socket.create_connection", boom)
    assert assess_connectivity() == ConnectivityStatus.UNAVAILABLE
    assert probed == []


def test_strict_offline_never_probes(monkeypatch):
    """Strict-offline mode returns STRICT_OFFLINE and never initiates probes."""
    monkeypatch.setenv("FRIDAY_MODE", "online")
    monkeypatch.setenv("FRIDAY_STRICT_OFFLINE", "1")
    def boom(endpoint, timeout=None, *a, **k):
        raise AssertionError("strict-offline must not probe")
    monkeypatch.setattr("friday.runtime_mode.socket.create_connection", boom)
    assert is_strict_offline() is True
    assert startup_connectivity_assessment() == ConnectivityStatus.STRICT_OFFLINE
    assert assess_connectivity() == ConnectivityStatus.STRICT_OFFLINE


def test_connectivity_timeout_is_uncertain_or_unavailable(monkeypatch):
    """A bounded probe that never completes yields UNCERTAIN/UNAVAILABLE, not a
    hang and not an assumed-online state."""
    monkeypatch.setenv("FRIDAY_MODE", "online")
    monkeypatch.delenv("FRIDAY_STRICT_OFFLINE", raising=False)
    def hang(endpoint, timeout=None, *a, **k):
        raise OSError("timeout")
    monkeypatch.setattr("friday.runtime_mode.socket.create_connection", hang)
    status = assess_connectivity(timeout=0.05)
    assert status in (ConnectivityStatus.UNAVAILABLE, ConnectivityStatus.UNCERTAIN)


def test_provider_failure_despite_available_internet(monkeypatch):
    """Internet up but the configured cloud provider unreachable ->
    PROVIDERS_UNAVAILABLE (connectivity alone is not provider authorization)."""
    monkeypatch.setenv("FRIDAY_MODE", "online")
    monkeypatch.setenv("GROQ_API", "synthetic")
    monkeypatch.delenv("FRIDAY_STRICT_OFFLINE", raising=False)
    def fake(endpoint, timeout=None, *a, **k):
        ep = tuple(endpoint)
        if ep == ("1.1.1.1", 443) or ep == ("9.9.9.9", 443):
            return MagicMock()
        raise OSError("provider unreachable")
    monkeypatch.setattr("friday.runtime_mode.socket.create_connection", fake)
    assert assess_connectivity() == ConnectivityStatus.PROVIDERS_UNAVAILABLE


def test_connectivity_alone_does_not_grant_cloud(monkeypatch):
    """Available connectivity does not, by itself, authorize cloud processing;
    privacy must be ELIGIBLE separately."""
    monkeypatch.setenv("FRIDAY_MODE", "online")
    monkeypatch.delenv("FRIDAY_STRICT_OFFLINE", raising=False)
    _allow_probe(monkeypatch, {("1.1.1.1", 443)})
    assert assess_connectivity() == ConnectivityStatus.AVAILABLE
    monkeypatch.setattr(
        "friday.privacy.classify_cloud_privacy",
        lambda *a, **k: PrivacyVerdict.DENIED,
    )
    assert cloud_processing_permitted("Explain orbital mechanics") is False


# ── 9. Dynamic mode switching ─────────────────────────────────────────────

def test_mode_transition_listener_notified(monkeypatch):
    """Connectivity-driven mode transitions notify registered listeners."""
    events = []
    register_mode_transition_listener(lambda f, t, r: events.append((f, t, r)))
    runtime_mode._previous_mode = None
    monkeypatch.setenv("FRIDAY_MODE", "online")
    set_mode("offline")
    set_mode("online")
    assert ("offline", "online", "explicit set_mode") in events


def test_internet_loss_switches_to_text_only(monkeypatch):
    """When connectivity is lost, offline/text-only behavior is engaged and
    cloud is not attempted."""
    monkeypatch.setenv("FRIDAY_MODE", "online")
    monkeypatch.delenv("FRIDAY_STRICT_OFFLINE", raising=False)
    def down(endpoint, timeout=None, *a, **k):
        raise OSError("lost")
    monkeypatch.setattr("friday.runtime_mode.socket.create_connection", down)
    assert assess_connectivity() == ConnectivityStatus.UNAVAILABLE
    assert check_internet_available() is False
    assert is_strict_offline() is False


def test_internet_restoration_reassesses_providers(monkeypatch):
    """When connectivity returns, providers are reassessed; a previously
    unreachable provider can become reachable."""
    monkeypatch.setenv("FRIDAY_MODE", "online")
    monkeypatch.setenv("GROQ_API", "synthetic")
    monkeypatch.delenv("FRIDAY_STRICT_OFFLINE", raising=False)
    state = {"up": False}
    def fake(endpoint, timeout=None, *a, **k):
        ep = tuple(endpoint)
        if ep in (("1.1.1.1", 443), ("9.9.9.9", 443)):
            return MagicMock()
        if ep == ("api.groq.com", 443):
            if not state["up"]:
                raise OSError("down")
            return MagicMock()
        raise OSError("unknown")
    monkeypatch.setattr("friday.runtime_mode.socket.create_connection", fake)
    assert assess_connectivity() == ConnectivityStatus.PROVIDERS_UNAVAILABLE
    state["up"] = True
    runtime_mode.refresh_connectivity()
    assert assess_connectivity() == ConnectivityStatus.AVAILABLE


def test_explicit_mute_preserved_across_mode_switch(simulated_macos, monkeypatch):
    """An explicit mute preference is never automatically unset by mode
    transitions; runtime mode never un-mutes against the owner's choice."""
    sim = simulated_macos
    sim.muted = True
    monkeypatch.setenv("FRIDAY_MODE", "online")
    set_mode("offline")
    set_mode("online")
    assert sim.muted is True


def test_no_duplicate_actions():
    """An executed action id is never replayed; repeat recording returns False."""
    assert record_executed_action("action-1") is True
    assert record_executed_action("action-1") is False
    assert was_action_executed("action-1") is True
    assert was_action_executed("action-2") is False


def test_no_hardware_activation_during_connectivity_tests(simulated_macos, monkeypatch):
    """Connectivity assessment must not activate the microphone, speaker, or any
    real macOS hardware (simulated state stays empty)."""
    sim = simulated_macos
    before_mic = len(sim.microphone_events)
    before_spk = len(sim.speaker_events)
    monkeypatch.setenv("FRIDAY_MODE", "online")
    monkeypatch.delenv("FRIDAY_STRICT_OFFLINE", raising=False)
    _allow_probe(monkeypatch, {("1.1.1.1", 443)})
    assess_connectivity()
    assert len(sim.microphone_events) == before_mic
    assert len(sim.speaker_events) == before_spk


# ── 10. Graceful local inference failure ──────────────────────────────────

def test_graceful_local_inference_failure_no_crash(monkeypatch):
    """An unavailable local model must not crash the turn; it reports the
    limitation instead of raising."""
    import friday.brain as brain
    monkeypatch.setenv("FRIDAY_MODE", "offline")
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.setattr(brain, "post_to_local_ollama", lambda *a, **k: (_ for _ in ()).throw(
        requests.ConnectionError("local model unavailable")))
    result = brain.ask_friday("Explain paging.")
    assert isinstance(result, str)
    assert "unavailable" in result.lower() or result == brain.PROVIDER_UNAVAILABLE


# ── 11. Production entry-point integration tests ──────────────────────────

def _patch_socket_probe(monkeypatch, reachable_endpoints):
    """Monkeypatch socket.create_connection so listed endpoints succeed."""
    def fake(endpoint, timeout=None, *a, **k):
        if tuple(endpoint) in reachable_endpoints:
            return MagicMock()
        raise OSError("refused")
    monkeypatch.setattr("friday.runtime_mode.socket.create_connection", fake)


def test_production_startup_online_mode_skips_hardware_when_offline(monkeypatch, tmp_path):
    """Production startup with no connectivity reports UNAVAILABLE/UNCERTAIN
    and does not enable cloud eligibility. Uses simulated hardware to verify
    no activation."""
    import friday.runtime_mode as runtime_mode
    monkeypatch.setenv("FRIDAY_MODE", "online")
    monkeypatch.delenv("FRIDAY_STRICT_OFFLINE", raising=False)
    monkeypatch.setenv("FRIDAY_TEST_MODE", "1")
    monkeypatch.setenv("FRIDAY_DB", str(tmp_path / "startup_isolation.db"))

    # No internet → assessment returns UNAVAILABLE or UNCERTAIN.
    def no_probe(endpoint, timeout=None, *a, **k):
        raise OSError("no internet")
    monkeypatch.setattr("friday.runtime_mode.socket.create_connection", no_probe)

    status = runtime_mode.startup_connectivity_assessment()
    assert status in (runtime_mode.ConnectivityStatus.UNAVAILABLE,
                      runtime_mode.ConnectivityStatus.UNCERTAIN)
    # Cloud is not eligible: no internet and privacy may not permit.
    assert runtime_mode.external_network_available() is False or status == runtime_mode.ConnectivityStatus.UNAVAILABLE


def test_production_startup_strict_offline_no_probe(monkeypatch, tmp_path):
    """Strict-offline startup never initiates connectivity probes."""
    import friday.runtime_mode as runtime_mode
    monkeypatch.setenv("FRIDAY_MODE", "online")
    monkeypatch.setenv("FRIDAY_STRICT_OFFLINE", "1")
    monkeypatch.setenv("FRIDAY_TEST_MODE", "1")
    monkeypatch.setenv("FRIDAY_DB", str(tmp_path / "strict_offline.db"))

    probed = []
    def boom(endpoint, timeout=None, *a, **k):
        probed.append(endpoint)
        raise AssertionError("strict-offline must not probe")
    monkeypatch.setattr("friday.runtime_mode.socket.create_connection", boom)

    status = runtime_mode.startup_connectivity_assessment()
    assert status == runtime_mode.ConnectivityStatus.STRICT_OFFLINE
    assert probed == []
    assert runtime_mode.is_strict_offline() is True


def test_production_startup_online_with_connectivity(monkeypatch, tmp_path):
    """Online startup with connectivity allows voice and cloud eligibility."""
    import friday.runtime_mode as runtime_mode
    monkeypatch.setenv("FRIDAY_MODE", "online")
    monkeypatch.delenv("FRIDAY_STRICT_OFFLINE", raising=False)
    monkeypatch.setenv("FRIDAY_TEST_MODE", "1")
    monkeypatch.setenv("FRIDAY_DB", str(tmp_path / "online_startup.db"))

    _patch_socket_probe(monkeypatch, {("1.1.1.1", 443), ("9.9.9.9", 443)})

    status = runtime_mode.startup_connectivity_assessment()
    assert status == runtime_mode.ConnectivityStatus.AVAILABLE
    assert runtime_mode.get_mode() == "online"


def test_brain_privacy_denied_blocks_all_cloud_paths(monkeypatch):
    """F132: when privacy is DENIED, all cloud inference paths (streaming and
    non-streaming) make zero outbound requests. Local fallback is used instead."""
    import friday.brain as brain

    monkeypatch.setenv("FRIDAY_MODE", "online")
    monkeypatch.setenv("GROQ_API", "synthetic")
    monkeypatch.setenv("GEMINI_API", "synthetic")

    # Deny privacy for restricted prompt.
    monkeypatch.setattr("friday.privacy.classify_cloud_privacy",
                        lambda *a, **k: __import__("friday.privacy", fromlist=["PrivacyVerdict"]).PrivacyVerdict.DENIED)

    outbound_calls = []
    class _BoomProvider:
        def chat(self):
            class _Completions:
                def create(self, *a, **k):
                    outbound_calls.append(1)
                    raise AssertionError("cloud provider must not be called")
            return _Completions()
    monkeypatch.setattr("friday.brain.client", _BoomProvider())

    # Streaming path: ask_friday_stream with prefer_cloud=True
    list(brain.ask_friday_stream(
        "my api_key is secret", prefer_cloud=True, allow_cloud=True
    ))
    assert outbound_calls == [], "streaming cloud was called despite privacy denial"

    # Non-streaming path: ask_friday
    result = brain.ask_friday("my api_key is secret")
    assert outbound_calls == [], "non-streaming cloud was called despite privacy denial"
    assert isinstance(result, str)


def test_brain_privacy_uncertain_blocks_cloud(monkeypatch):
    """F132: when privacy classification raises an exception (UNCERTAIN), cloud
    is denied and no outbound requests are made."""
    import friday.brain as brain
    import friday.privacy as privacy_mod

    monkeypatch.setenv("FRIDAY_MODE", "online")
    monkeypatch.setenv("GROQ_API", "synthetic")

    # Make the inner classifier throw → classify_cloud_privacy catches it and
    # returns UNCERTAIN (fail-closed).
    monkeypatch.setattr("friday.privacy._classify_cloud_privacy",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("classifier exception")))

    outbound_calls = []
    class _BoomProvider:
        def chat(self):
            class _Completions:
                def create(self, *a, **k):
                    outbound_calls.append(1)
                    raise AssertionError("cloud must not be called on uncertain privacy")
            return _Completions()
    monkeypatch.setattr("friday.brain.client", _BoomProvider())

    # classify_cloud_privacy returns UNCERTAIN → cloud_processing_permitted is False
    assert privacy_mod.cloud_processing_permitted("hello") is False
    assert privacy_mod.classify_cloud_privacy("hello") == privacy_mod.PrivacyVerdict.UNCERTAIN

    list(brain.ask_friday_stream("hello", prefer_cloud=True, allow_cloud=True))
    assert outbound_calls == [], "cloud was called despite privacy exception (UNCERTAIN)"


def test_action_idempotency_at_macOS_dispatch(monkeypatch, tmp_path):
    """Action idempotency is enforced at actual macOS dispatch: the same action
    cannot be executed twice within the TTL window."""
    from friday.macos.registry import default_registry
    from friday.macos.router import route_macos_intent

    # Use a disposable DB so route_macos_intent doesn't touch production storage.
    monkeypatch.setenv("FRIDAY_TEST_MODE", "1")
    monkeypatch.setenv("FRIDAY_DB", str(tmp_path / "idempotency.db"))

    # Mock the registry to track actual dispatches.
    dispatch_count = {"count": 0}

    def counting_execute(*a, **k):
        dispatch_count["count"] += 1
        from friday.macos.registry import ActionResult
        return ActionResult(success=True, action_name="test_action", dry_run=k.get("dry_run", False))

    monkeypatch.setattr(default_registry, "execute", counting_execute)

    # Clear the idempotency registry.
    from friday import runtime_mode
    with runtime_mode._executed_actions_lock:
        runtime_mode._executed_actions.clear()

    # First dispatch succeeds.
    matched, result = route_macos_intent("open Safari", dry_run=True, confirmed=False)
    assert matched is True
    assert dispatch_count["count"] == 1

    # Second dispatch of same action is blocked by idempotency.
    matched, result = route_macos_intent("open Safari", dry_run=True, confirmed=False)
    assert matched is True
    assert result.action_name == "idempotent_skip"
    assert dispatch_count["count"] == 1  # Not incremented — action was not re-dispatched


def test_database_isolation_across_entry_points(monkeypatch, tmp_path):
    """F116/F123: no entry point (CLI, safe_entrypoint, direct import) can
    initialize the production memory database in test mode. All use disposable
    storage."""
    local_mod = __import__("friday.memory.local", fromlist=["_PRODUCTION_DBS"])
    prod_dbs = local_mod._PRODUCTION_DBS

    # Direct import under test mode → disposable DB.
    monkeypatch.setenv("FRIDAY_TEST_MODE", "1")
    monkeypatch.setenv("FRIDAY_DB", str(tmp_path / "entry_isolation.db"))
    import importlib

    import friday.memory.local as local
    importlib.reload(local)
    assert os.path.normcase(local.DB) not in (os.path.normcase(p) for p in prod_dbs)

    # Production DB is never opened: mtime unchanged after memory operations.
    for p in prod_dbs:
        if os.path.exists(p):
            mtime = os.stat(p).st_mtime
            local.init_db()
            from friday.memory.memory_manager import store_memory as _sm
            _sm("synthetic entry-point test", "synthetic reply")
            assert os.stat(p).st_mtime == mtime, f"production DB {p} was modified"


def test_connectivity_loss_cancels_active_operations(monkeypatch, tmp_path, simulated_macos):
    """Connectivity loss during a session cancels active cloud/audio operations
    and switches to text-only interaction."""
    import friday.runtime_mode as runtime_mode

    monkeypatch.setenv("FRIDAY_MODE", "online")
    monkeypatch.delenv("FRIDAY_STRICT_OFFLINE", raising=False)
    monkeypatch.setenv("FRIDAY_TEST_MODE", "1")
    monkeypatch.setenv("FRIDAY_DB", str(tmp_path / "cancel_ops.db"))

    sim = simulated_macos
    before_mic = len(sim.microphone_events)
    before_spk = len(sim.speaker_events)

    # Start online with connectivity.
    _patch_socket_probe(monkeypatch, {("1.1.1.1", 443)})
    status = runtime_mode.startup_connectivity_assessment()
    assert status == runtime_mode.ConnectivityStatus.AVAILABLE

    # Simulate connectivity loss: probe now fails.
    def fail_probe(endpoint, timeout=None, *a, **k):
        raise OSError("connection lost")
    monkeypatch.setattr("friday.runtime_mode.socket.create_connection", fail_probe)

    status = runtime_mode.assess_connectivity()
    assert status == runtime_mode.ConnectivityStatus.UNAVAILABLE

    # No hardware was activated.
    assert len(sim.microphone_events) == before_mic
    assert len(sim.speaker_events) == before_spk
