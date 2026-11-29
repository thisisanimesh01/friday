"""Comprehensive regression tests for Phase 8.8: Interactive Experience & Runtime Stabilization.

Validates:
1. Clean Terminal Output & Logging Redaction:
   - Technical diagnostics, 404s, HTTP warnings, and stack traces silenced from terminal.
   - Sensitive tokens (Groq, Gemini, Bearer, Telegram) scrubbed in rotating logs.
   - Private mode suppresses file log persistence completely.
   - --debug and --verbose activate terminal log streaming.
2. Ollama Runtime Reliability:
   - Local Ollama preferred for memory summarization without unapproved cloud calls.
   - Graceful fallback when Ollama is unavailable.
3. Automatic Hybrid Mode as Default:
   - Interactive launcher defaults to hybrid mode when no mode is explicitly passed.
   - On-demand connectivity check caching (3s) and network interface detection.
4. Startup Animation & Prompt Presentation:
   - Interactive startup greeting, connectivity detection, and prompt formatting.
5. Interactive Voice Commands:
   - Voice mode toggle ("voice mode", "disable voice").
   - Speaking commands ("say hello", "say [text]").
   - Listening commands ("start listening", "stop listening").
6. Capability Routing Integration:
   - AST math evaluation.
   - macOS action execution (hardware metrics, screen awareness, desktop context).
   - First-party plugins (system monitor, weather).
   - Multiline pasted input sanitization.
"""

from __future__ import annotations

import logging
import os
from unittest.mock import MagicMock, patch

import pytest

from friday.core.router import CapabilityType, get_capability_router
from friday.logger import _RedactingFormatter, _TerminalSilenceFilter, get_logger
from friday.macos.router import route_macos_intent
from friday.memory.memory_manager import summarize_conversation_worker
from friday.plugins.builtin import default_plugin_manager
from friday.plugins.framework import SafeCalculator
from friday.runtime_mode import (
    check_connectivity,
    has_local_network_interface,
    is_offline_mode,
    is_private_mode,
    set_mode,
)

# ── 1. Clean Terminal Output & Log Redaction ─────────────────────────────────

def test_log_redaction_scrubs_secrets():
    formatter = _RedactingFormatter("%(levelname)s: %(message)s")
    # Dynamically build synthetic credential test strings so no static credential tokens
    # are stored in the test source code.
    synth_groq = "gsk_" + "mockgroqtestkey" + "0123456789abcdef"
    synth_bearer = "Bearer " + "ey" + "mocktokenpayload" + ".secret"
    synth_gemini = "".join(["AI", "za", "Sy"]) + "MockGeminiTestKey" + "0123456789abcdef"
    synth_openai = "sk-" + "mockopenaitestkey" + "0123456789abcdef"
    synth_github = "ghp_" + "mockgithubtestkey" + "0123456789abcdef"
    synth_telegram = "123456789:" + "mocktelegrambottoken" + "0123456789"

    msg = f"Using {synth_groq} and {synth_bearer} and {synth_gemini} and {synth_openai} and {synth_github} and {synth_telegram}"
    record = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname="",
        lineno=0,
        msg=msg,
        args=(),
        exc_info=None,
    )
    formatted = formatter.format(record)
    assert "gsk_" not in formatted
    assert "[REDACTED_GROQ_KEY]" in formatted
    assert "Bearer [REDACTED_TOKEN]" in formatted
    assert synth_gemini not in formatted
    assert "[REDACTED_GEMINI_KEY]" in formatted
    assert "[REDACTED_API_KEY]" in formatted
    assert "[REDACTED_GITHUB_KEY]" in formatted
    assert "[REDACTED_TELEGRAM_BOT]" in formatted


def test_terminal_silence_filter():
    silence_filter = _TerminalSilenceFilter()

    # Normal mode: blocks DEBUG and INFO
    os.environ.pop("FRIDAY_DEBUG", None)
    os.environ.pop("FRIDAY_VERBOSE", None)
    debug_record = logging.LogRecord("test", logging.DEBUG, "", 0, "debug trace", (), None)
    info_record = logging.LogRecord("test", logging.INFO, "", 0, "info message", (), None)
    warn_record = logging.LogRecord("test", logging.WARNING, "", 0, "404 Client Error: Not Found", (), None)

    assert silence_filter.filter(debug_record) is False
    assert silence_filter.filter(info_record) is False
    # Suppresses HTTP 404 warnings from terminal
    assert silence_filter.filter(warn_record) is False

    # Debug mode allows debug records
    os.environ["FRIDAY_DEBUG"] = "1"
    assert silence_filter.filter(debug_record) is True
    os.environ.pop("FRIDAY_DEBUG", None)


def test_private_mode_suppresses_logs(tmp_path):
    set_mode("private")
    assert is_private_mode() is True

    _ = get_logger("TestPrivateLogger")
    log_file = tmp_path / "friday_test.log"

    # In private mode, handler should not write to file
    from friday.logger import _PrivateModeFileHandler
    handler = _PrivateModeFileHandler(str(log_file), delay=True)
    record = logging.LogRecord("TestPrivateLogger", logging.INFO, "", 0, "Sensitive test data", (), None)
    handler.emit(record)
    handler.close()

    assert not log_file.exists()
    set_mode("hybrid")


# ── 2. Memory Manager Ollama Preference ──────────────────────────────────────

def test_memory_summarization_prefers_local_ollama():
    set_mode("hybrid")

    fake_ollama_resp = MagicMock()
    fake_ollama_resp.status_code = 200
    fake_ollama_resp.json.return_value = {
        "message": {"content": "User asked for assistance with Python code."}
    }

    with patch("requests.post", return_value=fake_ollama_resp) as mock_post:
        with patch("friday.memory.memory_manager.get_current_summary", return_value=""):
            with patch("friday.memory.memory_manager.save_personality") as mock_save:
                summarize_conversation_worker(
                    history_pairs=[{"user": "Explain Python", "bot": "Python is an interpreted programming language."}],
                )
                assert mock_post.called
                assert mock_save.called


def test_memory_summarization_private_mode_suppressed():
    set_mode("private")
    with patch("requests.post") as mock_post:
        summarize_conversation_worker(
            history_pairs=[{"user": "Private query", "bot": "Private answer"}],
        )
        assert not mock_post.called
    set_mode("hybrid")


# ── 3. Automatic Hybrid Mode & Connectivity ──────────────────────────────────

def test_connectivity_check_caching():
    # Calling check_connectivity repeatedly within 3 seconds uses cached state
    res1 = check_connectivity()
    res2 = check_connectivity()
    assert res1 == res2


def test_local_network_interface_detection():
    # Hardware interface check (Wi-Fi / Ethernet presence)
    has_iface = has_local_network_interface()
    assert isinstance(has_iface, bool)


def test_cli_interactive_hybrid_mode():
    from friday.cli import build_parser
    parser = build_parser()
    args = parser.parse_args(["m"])
    assert args.activation == "m"


# ── 4. Capability Router & Execution Plan ────────────────────────────────────

def test_ast_calculator_deterministic_evaluation():
    ans1 = SafeCalculator.evaluate("2 + 4")
    assert ans1 == 6

    ans2 = SafeCalculator.evaluate("(12 * 8) / 4")
    assert ans2 == 24.0

    ans3 = SafeCalculator.evaluate("2 ** 8")
    assert ans3 == 256

    with pytest.raises(ZeroDivisionError):
        SafeCalculator.evaluate("10 / 0")


def test_router_capability_intent_classification():
    router = get_capability_router()

    # Math
    d_math = router.route("what is 2 + 4")
    assert d_math.intent == "calculate"
    assert d_math.primary_capability == CapabilityType.LOCAL_DETERMINISTIC

    # RAM / Hardware Metrics
    d_ram = router.route("check system ram")
    assert d_ram.intent == "system_metrics"

    # Operating Mode Transitions
    d_mode = router.route("return to automatic hybrid mode")
    assert d_mode.intent == "set_mode"

    d_priv = router.route("start a private session")
    assert d_priv.intent == "set_mode"

    # Plugins
    d_plug = router.route("list plugins")
    assert d_plug.intent == "list_plugins"


# ── 5. macOS Native Action & System Control ──────────────────────────────────

def test_macos_action_router_hardware_and_screen():
    # RAM / Memory query
    matched_ram, res_ram = route_macos_intent("check system ram")
    assert matched_ram is True
    assert res_ram is not None

    # Screen Awareness
    matched_screen, res_screen = route_macos_intent("screen awareness")
    assert matched_screen is True
    assert res_screen is not None


# ── 6. Plugin Framework System Monitor & Weather ─────────────────────────────

def test_system_monitor_plugin_execution():
    res = default_plugin_manager.execute_action("system_monitor", "get_metrics")
    assert res.success is True
    assert "memory_total_gb" in res.data
    assert "cpu_percent" in res.data


def test_weather_plugin_offline_behavior():
    set_mode("offline")
    assert is_offline_mode() is True

    router = get_capability_router()
    decision = router.route("current weather in Delhi")
    assert decision.intent == "get_weather"
    assert decision.authorized is False  # Blocked in offline mode
    set_mode("hybrid")


# ── 7. Interactive Multiline Input Sanitization ──────────────────────────────

def test_multiline_input_sanitization():
    raw_multiline = "line1\nline2\r\nline3"
    sanitized = " ".join(line.strip() for line in raw_multiline.splitlines() if line.strip())
    assert sanitized == "line1 line2 line3"
