"""Phase 9 M2 — Behavioral tests for diagnostics opt-in flags.

Covers the previously untested opt-in contract in ``friday.diagnostics``:
``is_diagnostics_enabled`` / ``enable_diagnostics`` / ``disable_diagnostics``
and the strategy -> model/provider mapping helpers.
"""

from __future__ import annotations

from friday import diagnostics as dg


def test_diagnostics_opt_in_toggle_roundtrip():
    previous = dg.is_diagnostics_enabled()
    try:
        dg.enable_diagnostics()
        assert dg.is_diagnostics_enabled() is True
        dg.disable_diagnostics()
        assert dg.is_diagnostics_enabled() is False
    finally:
        if previous:
            dg.enable_diagnostics()
        else:
            dg.disable_diagnostics()


def test_model_for_strategy_deterministic_has_no_model():
    collector = dg.DiagnosticsCollector()
    assert collector._model_for_strategy("DETERMINISTIC", "offline") == "N/A (no model call)"


def test_provider_for_strategy_deterministic_has_no_provider():
    collector = dg.DiagnosticsCollector()
    assert collector._provider_for_strategy("DETERMINISTIC", "offline") == "deterministic (no model)"


def test_model_for_strategy_local_ollama_reads_env(monkeypatch):
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    collector = dg.DiagnosticsCollector()
    assert collector._model_for_strategy("LOCAL_OLLAMA", "offline") == "qwen2.5:3b"
    monkeypatch.setenv("OLLAMA_MODEL", "test-model")
    assert collector._model_for_strategy("LOCAL_OLLAMA", "offline") == "test-model"


def test_provider_for_strategy_local_ollama():
    collector = dg.DiagnosticsCollector()
    assert collector._provider_for_strategy("LOCAL_OLLAMA", "offline") == "ollama"
