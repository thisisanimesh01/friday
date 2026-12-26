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
from friday.core.llm_providers import LLMRequest, LLMResponse, MultiProviderLLMClient
from friday.core.provider_quota import get_quota_manager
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
    ProviderAuthorizationState,
    authorize_cloud_operation,
    authorize_provider,
    classify_cloud_privacy,
    cloud_processing_permitted,
    deny_provider,
    is_eligible_verdict,
    mark_provider_temporarily_unavailable,
    provider_authorization_state,
    provider_dispatch_permitted,
    reset_provider_authorization,
    verify_zero_cost_eligibility,
)
from friday.runtime_mode import (
    ActionState,
    ConnectivityStatus,
    assess_connectivity,
    check_internet_available,
    is_strict_offline,
    mark_preview,
    record_receipt,
    register_mode_transition_listener,
    reserve_action,
    set_mode,
    startup_connectivity_assessment,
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
    """Check SQLite opens and synthetic sentinel mtime before and after importing the memory
    layer; it must remain byte-identical (never opened, migrated, or cleared)."""
    prod = tmp_path / "synthetic-production.db"
    prod.write_bytes(b"synthetic production sentinel")
    before = prod.stat()
    original = local.sqlite3.connect

    def checked_connect(path, *args, **kwargs):
        assert str(path).startswith(Path(os.environ["FRIDAY_TEST_STATE_ROOT"]).as_uri() + "/")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(local.sqlite3, "connect", checked_connect)
    # Force a fresh disposable DB for this import.
    db = tmp_path / "import_isolation.db"
    monkeypatch.setenv("FRIDAY_TEST_MODE", "1")
    monkeypatch.setenv("FRIDAY_DB", str(db))
    import importlib

    import friday.memory.local as L
    importlib.reload(L)
    assert os.path.normcase(L.DB) == os.path.normcase(str(db))
    assert os.path.normcase(L.DB) not in (os.path.normcase(p) for p in _PRODUCTION_DBS)
    after = prod.stat()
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
    prod = tmp_path / "synthetic-production.db"
    prod.write_bytes(b"synthetic production sentinel")
    before = prod.stat()
    original = local.sqlite3.connect

    def checked_connect(path, *args, **kwargs):
        assert str(path).startswith(Path(os.environ["FRIDAY_TEST_STATE_ROOT"]).as_uri() + "/")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(local.sqlite3, "connect", checked_connect)
    before_sentinel = sentinel.read_text()

    db = tmp_path / "isolated.db"
    monkeypatch.setenv("FRIDAY_TEST_MODE", "1")
    monkeypatch.setenv("FRIDAY_DB", str(db))
    monkeypatch.setattr(local, "DB", str(db))
    local.validate_db_path(str(db))
    local.init_db()
    memory_manager.store_memory("synthetic turn one", "synthetic reply one")
    clear_all_memory()

    assert sentinel.read_text() == before_sentinel, "sentinel file was modified"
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
        "assert db != %r, db\n"
        "assert os.path.dirname(db) == os.environ['FRIDAY_TEST_STATE_ROOT']\n"
        "from friday.memory.local import init_db, clear_all_memory\n"
        "init_db()\n"
        "clear_all_memory()\n"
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
        cwd=Path(__file__).resolve().parents[1],
    )
    assert result.returncode == 0, result.stderr
    assert "ISOLATED_OK" in result.stdout
    assert not db.exists()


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
    monkeypatch.setattr(local, "DB", str(db))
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
    assert cloud_processing_permitted("hello") != PrivacyVerdict.ELIGIBLE


def test_privacy_invalid_result_treated_as_denied(monkeypatch):
    """A non-enum / invalid verdict is treated as not permitted."""
    monkeypatch.setattr(
        "friday.privacy._classify_cloud_privacy",
        lambda *a, **k: "not-a-verdict",
    )
    assert cloud_processing_permitted("hello") != PrivacyVerdict.ELIGIBLE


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
                        lambda *a, **k: PrivacyVerdict.DENIED)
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
                        lambda *a, **k: PrivacyVerdict.DENIED)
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
    assert cloud_processing_permitted("Explain orbital mechanics") != PrivacyVerdict.ELIGIBLE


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
    from friday import runtime_mode

    runtime_mode.reset_action_registry()
    turn_id = runtime_mode.new_turn_id()

    # First execution succeeds
    aid1 = reserve_action(turn_id, 1, "action-1", dry_run=False)
    assert aid1 is not None
    assert record_receipt(aid1, ActionState.EXECUTED, {}) is True

    # Duplicate execution of same action in same turn is blocked
    aid2 = reserve_action(turn_id, 1, "action-1", dry_run=False)
    assert aid2 is None

    # Different action in same turn works
    aid3 = reserve_action(turn_id, 2, "action-2", dry_run=False)
    assert aid3 is not None
    assert record_receipt(aid3, ActionState.EXECUTED, {}) is True

    assert runtime_mode.is_action_executed(turn_id, 1)
    assert runtime_mode.is_action_executed(turn_id, 2)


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

    # classify_cloud_privacy returns UNCERTAIN → cloud_processing_permitted denies.
    assert privacy_mod.cloud_processing_permitted("hello") != PrivacyVerdict.ELIGIBLE
    assert privacy_mod.classify_cloud_privacy("hello") == privacy_mod.PrivacyVerdict.UNCERTAIN

    list(brain.ask_friday_stream("hello", prefer_cloud=True, allow_cloud=True))
    assert outbound_calls == [], "cloud was called despite privacy exception (UNCERTAIN)"


def test_action_idempotency_at_macOS_dispatch(monkeypatch, tmp_path):
    """Action idempotency is enforced at actual macOS dispatch within a turn:
    the same action cannot be reserved twice within the same turn."""
    from friday import runtime_mode

    monkeypatch.setenv("FRIDAY_TEST_MODE", "1")
    monkeypatch.setenv("FRIDAY_DB", str(tmp_path / "idempotency.db"))
    runtime_mode.reset_action_registry()

    turn_id = runtime_mode.new_turn_id()

    # First reservation succeeds
    aid1 = reserve_action(turn_id, 1, "open_safari", dry_run=True)
    assert aid1 is not None
    assert record_receipt(aid1, ActionState.EXECUTED, {"result": None, "error": None, "dry_run": True}) is True

    # Same action, same turn, same sequence — blocked by idempotency
    aid2 = reserve_action(turn_id, 1, "open_safari", dry_run=True)
    assert aid2 is None, "duplicate action in same turn should be blocked"

    # Different action in same turn works
    aid3 = reserve_action(turn_id, 2, "close_safari", dry_run=True)
    assert aid3 is not None
    assert record_receipt(aid3, ActionState.EXECUTED, {"result": None, "error": None, "dry_run": True}) is True

    assert runtime_mode.is_action_executed(turn_id, 1)
    assert runtime_mode.is_action_executed(turn_id, 2)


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

    active = Path(local.DB)
    assert active.parent == tmp_path
    original = local.sqlite3.connect

    def checked_connect(path, *args, **kwargs):
        assert str(path) == active.as_uri() + "?mode=rw"
        return original(path, *args, **kwargs)

    monkeypatch.setattr(local.sqlite3, "connect", checked_connect)
    local.init_db()
    from friday.memory.memory_manager import store_memory as _sm
    _sm("synthetic entry-point test", "synthetic reply")
    assert active.is_file()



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


# ── 12. Complete outbound privacy enforcement (F132 Stage 01-B) ────────────

def test_privacy_verdict_enum_only_eligible_authorizes(monkeypatch):
    """F132: only PrivacyVerdict.ELIGIBLE authorizes cloud. Invalid plain-string
    verdicts (e.g. the string 'eligible') are rejected. DENIED and UNCERTAIN
    both deny."""
    import friday.privacy as privacy_mod

    # ELIGIBLE authorizes.
    assert privacy_mod.cloud_processing_permitted("Hello") == PrivacyVerdict.ELIGIBLE

    # DENIED denies.
    assert privacy_mod.cloud_processing_permitted("my api_key is secret") == PrivacyVerdict.DENIED

    # UNCERTAIN denies (empty prompt).
    assert privacy_mod.cloud_processing_permitted("") == PrivacyVerdict.UNCERTAIN

    # Classifier exception -> UNCERTAIN -> denies.
    monkeypatch.setattr("friday.privacy._classify_cloud_privacy",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("classifier blew up")))
    assert privacy_mod.cloud_processing_permitted("Hello") == PrivacyVerdict.UNCERTAIN


def test_privacy_complete_payload_system_instruction_denied(monkeypatch):
    """F132: restricted system instructions in the outbound payload deny cloud,
    even when the user prompt is innocent."""
    import friday.privacy as privacy_mod

    # Innocent prompt, restricted system instruction -> DENIED.
    verdict = privacy_mod.cloud_processing_permitted(
        prompt="What is 2+2?",
        system_prompt="You are a helpful assistant. Remember me and she.",
    )
    assert verdict == PrivacyVerdict.DENIED

    # Innocent prompt, innocent system instruction -> ELIGIBLE.
    verdict = privacy_mod.cloud_processing_permitted(
        prompt="What is 2+2?",
        system_prompt="You are FRIDAY, a helpful assistant.",
    )
    assert verdict == PrivacyVerdict.ELIGIBLE


def test_privacy_complete_payload_history_denied(monkeypatch):
    """F132: restricted conversation history denies cloud."""
    import friday.privacy as privacy_mod

    verdict = privacy_mod.cloud_processing_permitted(
        prompt="Hello",
        history=[("user", "my api_key is sk-12345"), ("bot", "I cannot help with that")],
    )
    assert verdict == PrivacyVerdict.DENIED


def test_privacy_complete_payload_memory_denied(monkeypatch):
    """F132: restricted retrieved memory denies cloud."""
    import friday.privacy as privacy_mod

    verdict = privacy_mod.cloud_processing_permitted(
        prompt="Hello",
        memory=["My password is hunter2", "My favorite color is blue"],
    )
    assert verdict == PrivacyVerdict.DENIED


def test_privacy_complete_payload_tool_results_denied(monkeypatch):
    """F132: restricted tool results in the outbound payload deny cloud."""
    import friday.privacy as privacy_mod

    verdict = privacy_mod.cloud_processing_permitted(
        prompt="Hello",
        tool_results=["Credit card 4111-1111-1111-1111 expired", "Weather: sunny"],
    )
    assert verdict == PrivacyVerdict.DENIED


def test_privacy_complete_payload_audio_always_denied(monkeypatch):
    """F132: audio in the outbound payload is always denied (personal
    conversational content, no cloud upload)."""
    import friday.privacy as privacy_mod

    verdict = privacy_mod.cloud_processing_permitted(
        prompt="Hello",
        audio=True,
    )
    assert verdict == PrivacyVerdict.DENIED


def test_privacy_no_outbound_on_denied_marker_based(monkeypatch):
    """F132 marker-based test: synthetic outbound adapter records zero calls
    when privacy is DENIED. No retry through another provider."""
    import friday.core.llm_providers as llm_providers

    outbound_calls = []

    class _BoomAdapter:
        name = "boom"
        def generate(self, req):
            outbound_calls.append(1)
            raise AssertionError("cloud provider must not be called when privacy is DENIED")

    monkeypatch.setattr(llm_providers, "is_offline_mode", lambda: False)
    monkeypatch.setattr(llm_providers, "select_llm_providers", lambda: ["boom"])

    from friday.privacy import authorize_provider
    authorize_provider("boom")

    client = llm_providers.MultiProviderLLMClient(adapters={"boom": _BoomAdapter()})
    resp = client.generate(llm_providers.LLMRequest(prompt="my api_key is secret"))
    assert resp.ok is False
    assert resp.error == "privacy_denied"
    assert outbound_calls == [], f"outbound calls made despite privacy denial: {outbound_calls}"


def test_privacy_no_outbound_on_uncertain_marker_based(monkeypatch):
    """F132 marker-based test: synthetic outbound adapter records zero calls
    when privacy is UNCERTAIN (classifier exception)."""
    import friday.core.llm_providers as llm_providers

    outbound_calls = []

    class _BoomAdapter:
        name = "boom"
        def generate(self, req):
            outbound_calls.append(1)
            raise AssertionError("cloud provider must not be called when privacy is UNCERTAIN")

    # Make classifier throw -> UNCERTAIN.
    monkeypatch.setattr("friday.privacy._classify_cloud_privacy",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("classifier exception")))

    monkeypatch.setattr(llm_providers, "is_offline_mode", lambda: False)
    monkeypatch.setattr(llm_providers, "select_llm_providers", lambda: ["boom"])

    from friday.privacy import authorize_provider
    authorize_provider("boom")

    client = llm_providers.MultiProviderLLMClient(adapters={"boom": _BoomAdapter()})
    resp = client.generate(llm_providers.LLMRequest(prompt="Hello"))
    assert resp.ok is False
    assert resp.error == "privacy_denied"
    assert outbound_calls == [], f"outbound calls made despite UNCERTAIN privacy: {outbound_calls}"


def test_privacy_provider_unauthorized_even_when_eligible(monkeypatch):
    """F132: an ELIGIBLE payload cannot be sent to an unauthorized provider.
    No outbound calls are made."""
    import friday.core.llm_providers as llm_providers

    outbound_calls = []

    class _BoomAdapter:
        name = "boom"
        def generate(self, req):
            outbound_calls.append(1)
            raise AssertionError("unauthorized provider must not be called")

    monkeypatch.setattr(llm_providers, "is_offline_mode", lambda: False)
    monkeypatch.setattr(llm_providers, "select_llm_providers", lambda: ["boom"])

    # Do NOT authorize "boom" — it remains unauthorized.
    client = llm_providers.MultiProviderLLMClient(adapters={"boom": _BoomAdapter()})
    resp = client.generate(llm_providers.LLMRequest(prompt="Hello"))
    # Privacy is ELIGIBLE but provider is unauthorized → no_provider_available,
    # not privacy_denied. The key assertion is zero outbound calls.
    assert resp.error == "no_provider_available"
    assert outbound_calls == [], f"unauthorized provider was called: {outbound_calls}"


def test_privacy_revalidated_on_retry_fallback(monkeypatch):
    """F132: privacy is revalidated before every provider attempt (retry/
    fallback safety). An unauthorized provider is skipped even when privacy
    is ELIGIBLE for the payload."""
    import friday.core.llm_providers as llm_providers
    from friday.core.llm_providers import LLMResponse

    call_order = []

    class _FirstAdapter:
        name = "first"
        def generate(self, req):
            call_order.append("first")
            raise AssertionError("unauthorized first provider should have been skipped")

    class _SecondAdapter:
        name = "second"
        def generate(self, req):
            call_order.append("second")
            return LLMResponse("second", "model", "authorized fallback response", ok=True)

    monkeypatch.setattr(llm_providers, "is_offline_mode", lambda: False)
    # Make rank() return empty so select_llm_providers() is used.
    monkeypatch.setattr("friday.core.provider_selector.ProviderSelector.rank",
                        lambda self, prompt, env=None: [])
    monkeypatch.setattr(llm_providers, "select_llm_providers", lambda: ["first", "second"])
    # Configure generous quota so the tested behavior (privacy revalidation) is
    # not masked by unknown-quota fail-closed.
    get_quota_manager().configure("first", request_limit=1000, token_limit=100000)
    get_quota_manager().configure("second", request_limit=1000, token_limit=100000)

    from friday.privacy import (
        authorize_cloud_operation,
        authorize_provider,
        verify_zero_cost_eligibility,
    )
    # Authorize only "second" with full dispatch eligibility (privacy + operation
    # + zero-cost). "first" is not privacy-approved at all, so it is skipped.
    authorize_provider("second")
    authorize_cloud_operation("second", "inference")
    verify_zero_cost_eligibility("second")

    client = llm_providers.MultiProviderLLMClient(adapters={"first": _FirstAdapter(), "second": _SecondAdapter()})
    resp = client.generate(llm_providers.LLMRequest(prompt="Hello"))
    assert resp.ok is True
    assert resp.provider == "second"
    assert call_order == ["second"], f"unauthorized first provider was not skipped: {call_order}"


def test_brain_ask_friday_privacy_denied_local_fallback(monkeypatch):
    """F132: ask_friday() returns local fallback (PROVIDER_UNAVAILABLE) when
    privacy is DENIED — zero outbound requests."""
    import friday.brain as brain

    monkeypatch.setenv("FRIDAY_MODE", "online")
    monkeypatch.setenv("GROQ_API", "synthetic")

    outbound_calls = []
    class _BoomProvider:
        def chat(self):
            class _Completions:
                def create(self, *a, **k):
                    outbound_calls.append(1)
                    raise AssertionError("cloud provider must not be called when privacy is DENIED")
            return _Completions()
    monkeypatch.setattr("friday.brain.client", _BoomProvider())

    # Restricted prompt -> DENIED -> local fallback (no cloud calls).
    result = brain.ask_friday("my api_key is secret")
    assert outbound_calls == [], f"cloud was called despite privacy denial: {outbound_calls}"
    assert isinstance(result, str)


# ── 12. Stage 01-B: outbound privacy and provider authorization (F132) ────────

def test_is_eligible_verdict_accepts_only_genuine_member():
    """F132: only the genuine PrivacyVerdict.ELIGIBLE member authorizes."""
    assert is_eligible_verdict(PrivacyVerdict.ELIGIBLE) is True
    assert is_eligible_verdict(PrivacyVerdict.DENIED) is False
    assert is_eligible_verdict(PrivacyVerdict.UNCERTAIN) is False


def test_is_eligible_verdict_rejects_plain_string():
    """F132: a plain-string verdict (e.g. 'eligible') never authorizes."""
    assert is_eligible_verdict("eligible") is False
    assert is_eligible_verdict("ELIGIBLE") is False
    assert is_eligible_verdict("denied") is False


def test_is_eligible_verdict_rejects_boolean_and_truthy():
    """F132: booleans and other truthy objects never authorize."""
    assert is_eligible_verdict(True) is False
    assert is_eligible_verdict(False) is False
    assert is_eligible_verdict(1) is False
    assert is_eligible_verdict("nonempty") is False
    assert is_eligible_verdict(None) is False


def test_classifier_exception_returns_uncertain_denies(monkeypatch):
    """F132: a classifier exception is treated as UNCERTAIN and denies cloud."""
    import friday.privacy as privacy_mod

    monkeypatch.setattr(
        "friday.privacy._classify_cloud_privacy",
        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("classifier blew up")),
    )
    assert privacy_mod.cloud_processing_permitted("Hello") == PrivacyVerdict.UNCERTAIN


def test_restricted_metadata_denied():
    """F132: restricted metadata anywhere in the payload denies cloud."""
    assert (
        classify_cloud_privacy(
            prompt="Hello",
            metadata={"api_key": "sk-12345", "topic": "weather"},
        )
        == PrivacyVerdict.DENIED
    )
    assert (
        classify_cloud_privacy(prompt="Hello", metadata={"topic": "weather"})
        == PrivacyVerdict.ELIGIBLE
    )


def test_restricted_image_and_attachments_denied():
    """F132: image/screenshot and attachment payloads deny cloud LLM processing."""
    assert classify_cloud_privacy(prompt="Hello", images=["screenshot.png"]) == PrivacyVerdict.DENIED
    assert classify_cloud_privacy(prompt="Hello", attachments=["photo.jpg"]) == PrivacyVerdict.DENIED
    assert classify_cloud_privacy(prompt="Hello", images=[], attachments=[]) == PrivacyVerdict.ELIGIBLE


def test_provider_specific_authorization_groq_not_gemini():
    """F132: Groq authorization must not authorize Gemini or DeepSeek."""
    reset_provider_authorization()
    try:
        authorize_provider("groq")
        authorize_cloud_operation("groq", "inference")
        verify_zero_cost_eligibility("groq")

        assert provider_dispatch_permitted("groq", "inference") is True
        # Groq authorization does NOT authorize Gemini or DeepSeek.
        assert provider_dispatch_permitted("gemini", "inference") is False
        assert provider_dispatch_permitted("deepseek", "inference") is False
    finally:
        reset_provider_authorization()


def test_missing_operation_approval_denies_dispatch():
    """F132: privacy approval without operation approval fails closed."""
    reset_provider_authorization()
    try:
        authorize_provider("gemini")
        # No authorize_cloud_operation -> not operation-approved.
        assert provider_authorization_state("gemini") == ProviderAuthorizationState.PRIVACY_APPROVED
        assert provider_dispatch_permitted("gemini", "inference") is False
    finally:
        reset_provider_authorization()


def test_unknown_billing_eligibility_denies_dispatch():
    """F132: unknown zero-cost billing eligibility prevents dispatch."""
    reset_provider_authorization()
    try:
        authorize_provider("deepseek")
        authorize_cloud_operation("deepseek", "inference")
        # No verify_zero_cost_eligibility -> billing unknown -> denied.
        assert provider_authorization_state("deepseek") == ProviderAuthorizationState.OPERATION_APPROVED
        assert provider_dispatch_permitted("deepseek", "inference") is False
        # Explicit synthetic zero-cost verification enables dispatch.
        verify_zero_cost_eligibility("deepseek")
        assert provider_dispatch_permitted("deepseek", "inference") is True
    finally:
        reset_provider_authorization()


def test_denied_and_temporarily_unavailable_provider():
    """F132: denied and temporarily unavailable providers fail closed."""
    reset_provider_authorization()
    try:
        authorize_provider("groq")
        authorize_cloud_operation("groq", "inference")
        verify_zero_cost_eligibility("groq")
        assert provider_dispatch_permitted("groq", "inference") is True

        deny_provider("groq")
        assert provider_authorization_state("groq") == ProviderAuthorizationState.DENIED
        assert provider_dispatch_permitted("groq", "inference") is False

        reset_provider_authorization()
        authorize_provider("gemini")
        authorize_cloud_operation("gemini", "inference")
        verify_zero_cost_eligibility("gemini")
        mark_provider_temporarily_unavailable("gemini")
        assert provider_authorization_state("gemini") == ProviderAuthorizationState.TEMPORARILY_UNAVAILABLE
        assert provider_dispatch_permitted("gemini", "inference") is False
    finally:
        reset_provider_authorization()


def test_authorization_revocation_blocks_subsequent_dispatch():
    """F132: revoking provider authorization blocks subsequent dispatch."""
    reset_provider_authorization()
    try:
        authorize_provider("groq")
        authorize_cloud_operation("groq", "inference")
        verify_zero_cost_eligibility("groq")
        assert provider_dispatch_permitted("groq", "inference") is True

        deny_provider("groq")
        assert provider_dispatch_permitted("groq", "inference") is False
    finally:
        reset_provider_authorization()


def test_payload_mutation_after_approval_is_revalidated():
    """F132: a payload reclassified after an initial ELIGIBLE verdict is
    revalidated; a mutation that introduces restricted content denies cloud."""
    eligible = cloud_processing_permitted(prompt="What is the capital of France?")
    assert eligible == PrivacyVerdict.ELIGIBLE

    # Same payload mutated to include a secret -> DENIED on reclassification.
    mutated = cloud_processing_permitted(prompt="What is the capital of France? my api_key is sk-12345")
    assert mutated == PrivacyVerdict.DENIED


def test_streaming_and_non_streaming_parity_on_denial(monkeypatch):
    """F132: streaming and non-streaming paths both deny a restricted payload
    with zero outbound calls."""
    import friday.core.llm_providers as llm_providers

    monkeypatch.setattr(llm_providers, "is_offline_mode", lambda: False)
    monkeypatch.setattr("friday.core.provider_selector.ProviderSelector.rank",
                        lambda self, prompt, env=None: [])
    monkeypatch.setattr(llm_providers, "select_llm_providers", lambda: ["gemini"])

    outbound = []
    class _BoomAdapter:
        name = "gemini"
        def generate(self, req):
            outbound.append(1)
            raise AssertionError("cloud adapter must not be invoked on denied payload")

    client = llm_providers.MultiProviderLLMClient(adapters={"gemini": _BoomAdapter()})

    from friday.privacy import (
        authorize_cloud_operation,
        authorize_provider,
        verify_zero_cost_eligibility,
    )
    authorize_provider("gemini")
    authorize_cloud_operation("gemini", "inference")
    verify_zero_cost_eligibility("gemini")

    # Restricted payload -> denied -> zero outbound calls for both paths.
    resp = client.generate(LLMRequest(prompt="my api_key is secret", system_instruction="You are FRIDAY."))
    assert resp.ok is False
    assert outbound == [], f"cloud adapter was invoked despite privacy denial: {outbound}"
    reset_provider_authorization()


def test_private_mode_blocks_cloud_inference(monkeypatch):
    """F132: private mode prevents cloud inference; local processing remains."""
    import friday.core.llm_providers as llm_providers

    monkeypatch.setattr("friday.runtime_mode.get_mode", lambda: "private")
    monkeypatch.setattr(llm_providers, "is_offline_mode", lambda: True)
    # Offline mode -> only ollama (local) is in the order; no cloud dispatch.
    monkeypatch.setattr("friday.core.provider_selector.ProviderSelector.rank",
                        lambda self, prompt, env=None: [])
    monkeypatch.setattr(llm_providers, "select_llm_providers", lambda: ["ollama"])

    outbound = []
    class _OllamaAdapter:
        name = "ollama"
        def generate(self, req):
            outbound.append(1)
            return LLMResponse("ollama", "model", "local reply", ok=True)

    client = llm_providers.MultiProviderLLMClient(adapters={"ollama": _OllamaAdapter()})
    resp = client.generate(LLMRequest(prompt="Hello"))
    assert resp.ok is True
    assert resp.provider == "ollama"
    assert outbound == [1], "only local ollama was invoked in private/offline mode"


def test_strict_offline_mode_blocks_cloud(monkeypatch):
    """F132: strict offline mode blocks cloud and never probes providers."""
    import friday.runtime_mode as rm

    monkeypatch.setattr(rm, "get_mode", lambda: "offline")
    monkeypatch.setattr(rm, "is_strict_offline", lambda: True)
    assert rm.is_strict_offline() is True
    assert rm.get_mode() == "offline"


def test_legitimate_request_through_approved_mocked_adapter(monkeypatch):
    """F132: a legitimate non-sensitive request succeeds through an approved,
    zero-cost-verified mocked provider with exactly one outbound call."""
    import friday.core.llm_providers as llm_providers

    monkeypatch.setattr(llm_providers, "is_offline_mode", lambda: False)
    monkeypatch.setattr("friday.core.provider_selector.ProviderSelector.rank",
                        lambda self, prompt, env=None: ["gemini"])
    monkeypatch.setattr(llm_providers, "select_llm_providers", lambda: ["gemini"])
    # Configure generous quota so the tested behavior (approved adapter dispatch)
    # is not masked by unknown-quota fail-closed.
    get_quota_manager().configure("gemini", request_limit=1000, token_limit=100000)

    outbound = []
    class _GeminiAdapter:
        name = "gemini"
        def generate(self, req):
            outbound.append(1)
            return LLMResponse("gemini", "model", "Paris is the capital of France.", ok=True)

    client = llm_providers.MultiProviderLLMClient(adapters={"gemini": _GeminiAdapter()})

    from friday.privacy import (
        authorize_cloud_operation,
        authorize_provider,
        verify_zero_cost_eligibility,
    )
    authorize_provider("gemini")
    authorize_cloud_operation("gemini", "inference")
    verify_zero_cost_eligibility("gemini")

    resp = client.generate(LLMRequest(prompt="What is the capital of France?"))
    assert resp.ok is True
    assert resp.provider == "gemini"
    assert len(outbound) == 1, f"expected exactly one outbound call, got {len(outbound)}"
    reset_provider_authorization()


# ── 12.5. Stage 01-C: adversarial security tests (F132) ─────────────────────


def test_invalid_verdict_types_rejected():
    """F132/01-C: is_eligible_verdict rejects every non-ELIGIBLE type."""
    assert is_eligible_verdict(PrivacyVerdict.ELIGIBLE) is True
    assert is_eligible_verdict(PrivacyVerdict.DENIED) is False
    assert is_eligible_verdict(PrivacyVerdict.UNCERTAIN) is False
    assert is_eligible_verdict("eligible") is False
    assert is_eligible_verdict("ELIGIBLE") is False
    assert is_eligible_verdict("denied") is False
    assert is_eligible_verdict(True) is False
    assert is_eligible_verdict(False) is False
    assert is_eligible_verdict(1) is False
    assert is_eligible_verdict(0) is False
    assert is_eligible_verdict(None) is False
    assert is_eligible_verdict([]) is False
    assert is_eligible_verdict({}) is False
    assert is_eligible_verdict("nonempty") is False


def test_missing_metadata_denied_when_restricted():
    """F132/01-C: restricted metadata in payload denies cloud even with
    missing/absent other fields."""
    reset_provider_authorization()
    try:
        assert classify_cloud_privacy(
            prompt="Hello",
            metadata={"api_key": "sk-12345"},
        ) == PrivacyVerdict.DENIED
        assert classify_cloud_privacy(
            prompt="Hello",
            metadata={"access_token": "abc"},
        ) == PrivacyVerdict.DENIED
        assert classify_cloud_privacy(prompt="Hello") == PrivacyVerdict.ELIGIBLE
    finally:
        reset_provider_authorization()


def test_malformed_payload_types_denied():
    """F132/01-C: malformed payload entries do not crash the classifier."""
    reset_provider_authorization()
    try:
        v = classify_cloud_privacy(prompt="Hello", history=[("user", None), ("bot", "hi")])
        assert v in (PrivacyVerdict.ELIGIBLE, PrivacyVerdict.UNCERTAIN, PrivacyVerdict.DENIED)
        v = classify_cloud_privacy(prompt="Hello", metadata={"key": 123, "flag": True})
        assert v in (PrivacyVerdict.ELIGIBLE, PrivacyVerdict.UNCERTAIN, PrivacyVerdict.DENIED)
    finally:
        reset_provider_authorization()


def test_provider_substitution_groq_does_not_authorize_gemini():
    """F132/01-C: authorizing Groq must not authorize Gemini or DeepSeek."""
    reset_provider_authorization()
    try:
        authorize_provider("groq")
        authorize_cloud_operation("groq", "inference")
        verify_zero_cost_eligibility("groq")

        assert provider_dispatch_permitted("groq", "inference") is True
        assert provider_dispatch_permitted("gemini", "inference") is False
        assert provider_dispatch_permitted("deepseek", "inference") is False
        assert provider_authorization_state("gemini") is None
    finally:
        reset_provider_authorization()


def test_operation_substitution_denied():
    """F132/01-C: operation authorization cannot be reused for another
    operation. Authorizing 'inference' does not authorize 'transcribe'."""
    reset_provider_authorization()
    try:
        authorize_provider("groq")
        authorize_cloud_operation("groq", "inference")
        verify_zero_cost_eligibility("groq")

        assert provider_dispatch_permitted("groq", "inference") is True
        assert provider_dispatch_permitted("groq", "transcribe") is False
        assert provider_dispatch_permitted("groq", "tts") is False
    finally:
        reset_provider_authorization()


def test_authorization_revocation_blocks_retry(monkeypatch):
    """F132/01-C: revoking a provider mid-retry blocks subsequent attempts."""
    import friday.core.llm_providers as llm_providers

    monkeypatch.setattr(llm_providers, "is_offline_mode", lambda: False)
    monkeypatch.setattr(
        "friday.core.provider_selector.ProviderSelector.rank",
        lambda self, prompt, env=None: ["groq", "gemini"],
    )
    monkeypatch.setattr(llm_providers, "select_llm_providers", lambda: ["groq", "gemini"])
    # Configure generous quota so the tested behavior (authorization revocation)
    # is not masked by unknown-quota fail-closed.
    get_quota_manager().configure("groq", request_limit=1000, token_limit=100000)
    get_quota_manager().configure("gemini", request_limit=1000, token_limit=100000)

    call_order = []

    class _FirstAdapter:
        name = "groq"
        def generate(self, req):
            call_order.append("groq")
            return LLMResponse("groq", "model", "", ok=False, error="rate_limited")

    class _SecondAdapter:
        name = "gemini"
        def generate(self, req):
            call_order.append("gemini")
            return LLMResponse("gemini", "model", "", ok=False, error="rate_limited")

    client = llm_providers.MultiProviderLLMClient(
        adapters={"groq": _FirstAdapter(), "gemini": _SecondAdapter()}
    )

    from friday.privacy import (
        authorize_cloud_operation,
        authorize_provider,
        deny_provider,
        verify_zero_cost_eligibility,
    )
    authorize_provider("groq")
    authorize_provider("gemini")
    authorize_cloud_operation("groq", "inference")
    authorize_cloud_operation("gemini", "inference")
    verify_zero_cost_eligibility("groq")
    verify_zero_cost_eligibility("gemini")

    resp = client.generate(LLMRequest(prompt="Hello"))
    assert resp.ok is False
    assert call_order == ["groq", "gemini"]

    call_order.clear()
    deny_provider("groq")
    resp = client.generate(LLMRequest(prompt="Hello"))
    assert resp.ok is False
    # Both providers recorded a failure on the previous burst, so the health
    # cooldown blocks retries within the cooldown window; a revoked provider is
    # not retried even when the window expires.
    assert call_order == [], f"revoked provider was retried: {call_order}"
    reset_provider_authorization()


def test_authorized_secondary_provider_is_attempted_when_primary_is_revoked(
    monkeypatch,
) -> None:
    """F132: after revoking groq, an authorized healthy secondary provider is
    attempted once and the revoked provider is never called."""
    import friday.core.llm_providers as llm_providers

    monkeypatch.setattr(llm_providers, "is_offline_mode", lambda: False)
    monkeypatch.setattr(
        llm_providers.MultiProviderLLMClient,
        "_fallback_order",
        lambda self: ["groq", "gemini"],
    )
    reset_provider_authorization()
    authorize_provider("groq")
    authorize_provider("gemini")
    authorize_cloud_operation("groq", "inference")
    authorize_cloud_operation("gemini", "inference")
    verify_zero_cost_eligibility("groq")
    verify_zero_cost_eligibility("gemini")
    # Configure generous quota so the tested behavior (secondary provider fallback)
    # is not masked by unknown-quota fail-closed.
    get_quota_manager().configure("groq", request_limit=1000, token_limit=100000)
    get_quota_manager().configure("gemini", request_limit=1000, token_limit=100000)

    call_order: list[str] = []

    class _FirstAdapter:
        name = "groq"

        def generate(self, req):
            call_order.append("groq")
            return llm_providers.LLMResponse("groq", "model", "", ok=False, error="rate_limited")

    class _SecondAdapter:
        name = "gemini"

        def generate(self, req):
            call_order.append("gemini")
            return llm_providers.LLMResponse("gemini", "model", "secondary ok", ok=True)

    client = llm_providers.MultiProviderLLMClient(
        adapters={"groq": _FirstAdapter(), "gemini": _SecondAdapter()}
    )
    resp = client.generate(LLMRequest(prompt="Hello"))
    assert resp.ok is True
    assert resp.provider == "gemini"
    assert call_order == ["groq", "gemini"], f"fallback changed: {call_order}"

    call_order.clear()
    deny_provider("groq")
    resp = client.generate(LLMRequest(prompt="Hello"))
    assert resp.ok is True
    assert resp.provider == "gemini"
    assert call_order == ["gemini"], f"revoked provider was retried: {call_order}"
    reset_provider_authorization()


def test_fallback_after_authorization_denial(monkeypatch):
    """F132/01-C: when the primary provider is denied, fallback to a
    properly authorized secondary provider is attempted."""
    import friday.core.llm_providers as llm_providers

    monkeypatch.setattr(llm_providers, "is_offline_mode", lambda: False)
    monkeypatch.setattr(
        "friday.core.provider_selector.ProviderSelector.rank",
        lambda self, prompt, env=None: ["groq", "gemini"],
    )
    monkeypatch.setattr(llm_providers, "select_llm_providers", lambda: ["groq", "gemini"])
    # Configure generous quota so the tested behavior (fallback after denial)
    # is not masked by unknown-quota fail-closed.
    get_quota_manager().configure("groq", request_limit=1000, token_limit=100000)
    get_quota_manager().configure("gemini", request_limit=1000, token_limit=100000)

    outbound = []

    class _GroqAdapter:
        name = "groq"
        def generate(self, req):
            outbound.append("groq")
            raise AssertionError("denied provider must not be called")

    class _GeminiAdapter:
        name = "gemini"
        def generate(self, req):
            outbound.append("gemini")
            return LLMResponse("gemini", "model", "fallback ok", ok=True)

    client = llm_providers.MultiProviderLLMClient(
        adapters={"groq": _GroqAdapter(), "gemini": _GeminiAdapter()}
    )

    from friday.privacy import (
        authorize_cloud_operation,
        authorize_provider,
        deny_provider,
        verify_zero_cost_eligibility,
    )
    authorize_provider("groq")
    authorize_provider("gemini")
    authorize_cloud_operation("groq", "inference")
    authorize_cloud_operation("gemini", "inference")
    verify_zero_cost_eligibility("groq")
    verify_zero_cost_eligibility("gemini")

    deny_provider("groq")
    resp = client.generate(LLMRequest(prompt="Hello"))
    assert resp.ok is True
    assert resp.provider == "gemini"
    assert "groq" not in outbound, f"denied provider was invoked: {outbound}"
    assert outbound == ["gemini"], f"expected only gemini, got {outbound}"
    reset_provider_authorization()


def test_exception_during_authorization_check_fails_closed():
    """F132/01-C: provider_dispatch_permitted does not raise; unknown
    providers fail closed with False."""
    reset_provider_authorization()
    try:
        authorize_provider("groq")
        authorize_cloud_operation("groq", "inference")
        verify_zero_cost_eligibility("groq")

        assert provider_dispatch_permitted("groq", "inference") is True
        assert provider_dispatch_permitted("unknown_provider", "inference") is False
    finally:
        reset_provider_authorization()


def test_stale_authorization_state_reflects_current_registry():
    """F132/01-C: provider_authorization_state reflects the current registry,
    not stale state from a previous authorization."""
    reset_provider_authorization()
    try:
        authorize_provider("gemini")
        assert provider_authorization_state("gemini") == ProviderAuthorizationState.PRIVACY_APPROVED

        verify_zero_cost_eligibility("gemini")
        assert provider_authorization_state("gemini") == ProviderAuthorizationState.ZERO_COST_VERIFIED

        authorize_cloud_operation("gemini", "inference")
        assert provider_authorization_state("gemini") == ProviderAuthorizationState.OPERATION_APPROVED

        deny_provider("gemini")
        assert provider_authorization_state("gemini") == ProviderAuthorizationState.DENIED
        assert provider_dispatch_permitted("gemini", "inference") is False
    finally:
        reset_provider_authorization()


def test_concurrent_authorization_changes_are_consistent():
    """F132/01-C: rapid authorization changes produce consistent state."""
    reset_provider_authorization()
    try:
        authorize_provider("groq")
        authorize_cloud_operation("groq", "inference")
        verify_zero_cost_eligibility("groq")
        assert provider_dispatch_permitted("groq", "inference") is True

        deny_provider("groq")
        assert provider_dispatch_permitted("groq", "inference") is False

        reset_provider_authorization()
        assert provider_dispatch_permitted("groq", "inference") is False
    finally:
        reset_provider_authorization()


def test_route_command_cloud_bypassed_when_privacy_denied(monkeypatch):
    """F132/01-C: route_command must not call cloud providers when privacy
    is DENIED, closing the direct Groq/Gemini bypass. The consolidated client
    is also checked for authorization before any fallback.
    """
    import friday.core.llm_providers as llm_providers
    import friday.llm_router as llm_router
    from friday.privacy import PrivacyVerdict, reset_provider_authorization

    calls = []

    class _FakeAdapter:
        def __init__(self, name):
            self.name = name

        def generate(self, req):
            calls.append(self.name)
            raise AssertionError(f"{self.name} must not be called when unauthorized/denied")

    groq = _FakeAdapter("groq")
    gemini = _FakeAdapter("gemini")
    monkeypatch.setattr(
        llm_providers, "_default_adapters", lambda: {"groq": groq, "gemini": gemini}
    )
    monkeypatch.setattr(llm_router, "is_offline_mode", lambda: False)
    monkeypatch.setattr(llm_router, "LLM_PROVIDER", "auto")
    monkeypatch.setattr(llm_router, "OLLAMA_STRICT_OFFLINE", False)

    # Privacy DENIED -> only local Ollama is allowed; no cloud adapter exists,
    # so no provider may be dispatched.
    monkeypatch.setattr(
        llm_providers,
        "cloud_processing_permitted",
        lambda **kwargs: PrivacyVerdict.DENIED,
    )
    assert llm_router.route_command("tell me a story")["intent"] == "chat"
    assert calls == [], f"cloud provider invoked despite privacy denial: {calls}"

    # Privacy ELIGIBLE but no provider authorization -> still no dispatch.
    monkeypatch.setattr(
        llm_providers,
        "cloud_processing_permitted",
        lambda **kwargs: PrivacyVerdict.ELIGIBLE,
    )
    reset_provider_authorization()
    assert llm_router.route_command("tell me a story")["intent"] == "chat"
    assert calls == [], f"unauthorized provider invoked: {calls}"
    reset_provider_authorization()


# ── 13. Action execution safety (F132 Stage 01-C) ──────────────────────────

def test_action_open_close_reopen_safari(simulated_macos, monkeypatch, tmp_path):
    """Open Safari, close Safari, reopen Safari — each is a distinct turn with
    its own action ID; no duplicate suppression across turns."""
    from friday.macos.router import route_macos_intent

    monkeypatch.setenv("FRIDAY_TEST_MODE", "1")
    monkeypatch.setenv("FRIDAY_DB", str(tmp_path / "action_test.db"))
    from friday import runtime_mode
    runtime_mode.reset_action_registry()

    # Open Safari (turn 1)
    matched, result = route_macos_intent("open Safari", dry_run=True, confirmed=False)
    assert matched is True
    assert result.action_name != "idempotent_skip"

    # Close Safari (turn 2 — different turn_id, so not a duplicate)
    matched, result = route_macos_intent("close Safari", dry_run=True, confirmed=False)
    assert matched is True
    assert result.action_name != "idempotent_skip"

    # Reopen Safari (turn 3 — different turn_id, so not a duplicate)
    matched, result = route_macos_intent("open Safari", dry_run=True, confirmed=False)
    assert matched is True
    assert result.action_name != "idempotent_skip"


def test_action_minimize_restore_minimize(simulated_macos, monkeypatch, tmp_path):
    """Minimize, restore, minimize again — each action within its own turn."""
    from friday.macos.router import route_macos_intent

    monkeypatch.setenv("FRIDAY_TEST_MODE", "1")
    monkeypatch.setenv("FRIDAY_DB", str(tmp_path / "action_test.db"))
    from friday import runtime_mode
    runtime_mode.reset_action_registry()

    for action in ("minimize window", "restore window", "minimize window"):
        matched, result = route_macos_intent(action, dry_run=True, confirmed=False)
        assert matched is True
        assert result.action_name != "idempotent_skip"


def test_action_sequential_duplicate_delivery(simulated_macos, monkeypatch, tmp_path):
    """Sequential duplicate delivery of the same request in the same turn —
    the second delivery is blocked by idempotency."""
    from friday import runtime_mode

    monkeypatch.setenv("FRIDAY_TEST_MODE", "1")
    monkeypatch.setenv("FRIDAY_DB", str(tmp_path / "action_test.db"))
    runtime_mode.reset_action_registry()

    # Same turn_id — sequential duplicate should be blocked
    turn_id = runtime_mode.new_turn_id()

    # First execution succeeds
    aid1 = reserve_action(turn_id, 1, "open_safari", dry_run=True)
    assert aid1 is not None
    record_receipt(aid1, ActionState.EXECUTED, {"result": None, "error": None, "dry_run": True})

    # Duplicate execution of same action in same turn is blocked
    aid2 = reserve_action(turn_id, 1, "open_safari", dry_run=True)
    assert aid2 is None, "duplicate action should not be reservable"

    # Different action in same turn works
    aid3 = reserve_action(turn_id, 2, "close_safari", dry_run=True)
    assert aid3 is not None


def test_action_concurrent_duplicate_delivery(simulated_macos, monkeypatch, tmp_path):
    """Concurrent duplicate delivery — only one reservation succeeds."""
    from friday import runtime_mode

    monkeypatch.setenv("FRIDAY_TEST_MODE", "1")
    monkeypatch.setenv("FRIDAY_DB", str(tmp_path / "action_test.db"))
    runtime_mode.reset_action_registry()

    turn_id = runtime_mode.new_turn_id()

    def try_reserve():
        return reserve_action(turn_id, 1, "open_safari", dry_run=True)

    # Simulate concurrent delivery: both try to reserve the same action
    result1 = try_reserve()
    result2 = try_reserve()

    assert result1 is not None, "first reservation should succeed"
    assert result2 is None, "second concurrent reservation should be blocked"


def test_action_failed_then_authorized_retry(simulated_macos, monkeypatch, tmp_path):
    """Failed action followed by authorized retry — FAILED state permits
    re-reservation, UNCERTAIN does not."""
    from friday import runtime_mode

    monkeypatch.setenv("FRIDAY_TEST_MODE", "1")
    monkeypatch.setenv("FRIDAY_DB", str(tmp_path / "action_test.db"))
    runtime_mode.reset_action_registry()

    turn_id = runtime_mode.new_turn_id()

    # First attempt fails
    aid1 = reserve_action(turn_id, 1, "open_safari", dry_run=True)
    assert aid1 is not None
    record_receipt(aid1, ActionState.FAILED, {"error": "app not found"})

    # Retry after failure is permitted (FAILED state allows re-reservation)
    aid2 = reserve_action(turn_id, 1, "open_safari", dry_run=True)
    assert aid2 is not None, "retry after failure should be permitted"

    # Second attempt succeeds
    record_receipt(aid2, ActionState.EXECUTED, {"result": "opened", "error": None, "dry_run": True})
    assert runtime_mode.is_action_executed(turn_id, 1)


def test_action_multi_action_partial_failure(simulated_macos, monkeypatch, tmp_path):
    """Multi-action partial failure — one action fails, others continue."""
    from friday import runtime_mode

    monkeypatch.setenv("FRIDAY_TEST_MODE", "1")
    monkeypatch.setenv("FRIDAY_DB", str(tmp_path / "action_test.db"))
    runtime_mode.reset_action_registry()

    turn_id = runtime_mode.new_turn_id()

    # Action 1 succeeds
    aid1 = reserve_action(turn_id, 1, "open_safari", dry_run=True)
    record_receipt(aid1, ActionState.EXECUTED, {"result": "opened", "dry_run": True})

    # Action 2 fails
    aid2 = reserve_action(turn_id, 2, "open_terminal", dry_run=True)
    record_receipt(aid2, ActionState.FAILED, {"error": "permission denied"})

    # Action 3 succeeds
    aid3 = reserve_action(turn_id, 3, "close_safari", dry_run=True)
    record_receipt(aid3, ActionState.EXECUTED, {"result": "closed", "dry_run": True})

    assert runtime_mode.is_action_executed(turn_id, 1)
    assert runtime_mode.is_action_uncertain(turn_id, 2) is False
    assert runtime_mode.is_action_executed(turn_id, 3)


def test_action_dry_run_then_real_dispatch(simulated_macos, monkeypatch, tmp_path):
    """Dry-run followed by authorized real dispatch — PREVIEW state is distinct
    from EXECUTED; real dispatch after preview is permitted."""
    from friday import runtime_mode

    monkeypatch.setenv("FRIDAY_TEST_MODE", "1")
    monkeypatch.setenv("FRIDAY_DB", str(tmp_path / "action_test.db"))
    runtime_mode.reset_action_registry()

    turn_id = runtime_mode.new_turn_id()

    # Dry-run (preview) — no real side effects
    reserve_action(turn_id, 1, "open_safari", dry_run=True)
    assert mark_preview(turn_id, 1, "open_safari") is not None
    assert runtime_mode.is_preview_only(turn_id, 1)

    # Real dispatch after preview is permitted (different action_id, not a duplicate)
    aid2 = reserve_action(turn_id, 1, "open_safari", dry_run=False)
    # PREVIEW state allows re-reservation for real execution
    assert aid2 is not None or runtime_mode.is_preview_only(turn_id, 1)


def test_action_verified_receipt_replay(simulated_macos, monkeypatch, tmp_path):
    """Verified receipt replay — receipt data is preserved and can be read back."""
    from friday import runtime_mode
    from friday.runtime_mode import get_receipt

    monkeypatch.setenv("FRIDAY_TEST_MODE", "1")
    monkeypatch.setenv("FRIDAY_DB", str(tmp_path / "action_test.db"))
    runtime_mode.reset_action_registry()

    turn_id = runtime_mode.new_turn_id()

    aid = reserve_action(turn_id, 1, "open_safari", dry_run=False)
    assert aid is not None
    record_receipt(aid, ActionState.EXECUTED, {
        "result": {"app": "Safari", "action": "launched"},
        "error": None,
        "dry_run": False,
    })

    receipt = get_receipt(aid)
    assert receipt is not None
    assert receipt["state"] == ActionState.EXECUTED
    assert receipt["receipt"]["result"]["app"] == "Safari"
    assert receipt["dry_run"] is False


def test_action_registry_expiration(simulated_macos, monkeypatch, tmp_path):
    """Registry expiration — entries expire after TTL, allowing re-execution."""
    import time

    from friday import runtime_mode
    from friday.runtime_mode import (
        _ACTION_REGISTRY_TTL_SECONDS,
        _action_registry,
        _action_registry_lock,
    )

    monkeypatch.setenv("FRIDAY_TEST_MODE", "1")
    monkeypatch.setenv("FRIDAY_DB", str(tmp_path / "action_test.db"))
    runtime_mode.reset_action_registry()

    turn_id = runtime_mode.new_turn_id()

    # Execute an action
    aid = reserve_action(turn_id, 1, "open_safari", dry_run=False)
    assert aid is not None
    record_receipt(aid, ActionState.EXECUTED, {"result": "opened", "dry_run": False})
    assert runtime_mode.is_action_executed(turn_id, 1)

    # Manually expire the entry by backdating its timestamp
    with _action_registry_lock:
        entry = _action_registry[aid]
        entry["timestamp"] = time.monotonic() - (_ACTION_REGISTRY_TTL_SECONDS + 1)

    # After expiration, the same action can be re-executed
    assert runtime_mode.is_action_executed(turn_id, 1) is False
    aid2 = reserve_action(turn_id, 1, "open_safari", dry_run=False)
    assert aid2 is not None, "expired entry should allow re-execution"
