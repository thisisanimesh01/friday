"""Phase 9 M1 — Focused Regression Tests.

Regression coverage for Phase 9 M1 behavior: CLI startup, routing
determinism, memory command parsing, TTS engine construction, runtime mode
setting, and the app.py imports that other friday modules rely on.
"""

import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), os.pardir, "src"))

from friday.audio.tts import TTSEngine
from friday.cli import main
from friday.core.router import UnifiedCapabilityRouter
from friday.runtime_mode import get_mode, set_mode


def test_startup_help_mode_fast():
    """Verify --help mode startup is fast."""
    t0 = time.perf_counter()
    try:
        main(['--help'])
    except SystemExit:
        pass
    elapsed = time.perf_counter() - t0
    # Startup should be under 500ms for --help
    assert elapsed < 0.5, f"Startup too slow: {elapsed:.3f}s"


def test_router_routing_is_deterministic():
    """Verify repeated routing of the same input yields the same intent."""
    router = UnifiedCapabilityRouter()

    first = router.route("what is the weather")
    second = router.route("what is the weather")

    assert first.intent == second.intent
    assert first.intent == "chat"


def test_memory_command_parsing():
    """Verify memory command parsing produces correct types."""
    from friday.memory.intelligence import parse_memory_command

    # Test remember command
    cmd_type, cmd_target = parse_memory_command("Remember that I like coffee")
    assert cmd_type == "remember", f"Expected 'remember', got '{cmd_type}'"
    assert "coffee" in cmd_target, f"Expected 'coffee' in target, got '{cmd_target}'"

    # Test forget command
    cmd_type, cmd_target = parse_memory_command("Forget the coffee preference")
    assert cmd_type == "forget_query", f"Expected 'forget_query', got '{cmd_type}'"
    assert "coffee" in cmd_target, f"Expected 'coffee' in target, got '{cmd_target}'"

    # Test empty/invalid command
    cmd_type, cmd_target = parse_memory_command("")
    assert cmd_type is None, f"Expected None, got '{cmd_type}'"
    assert cmd_target is None, f"Expected None, got '{cmd_target}'"


def test_tts_engine_creation():
    """Verify TTS engine can be created."""
    engine = TTSEngine(voice="hannah")
    assert engine is not None
    assert engine.voice == "hannah"


def test_tts_engine_voice_selection():
    """Verify TTS engine voice selection for text."""
    engine = TTSEngine(voice="hannah")
    voice = engine.select_voice_for_text("Hello world")
    assert voice == "hannah"


def test_tts_supports_stream_audio():
    """Verify TTS stream audio support flag."""
    engine = TTSEngine(voice="hannah")
    assert engine.supports_stream_audio() is False


def test_offline_mode_setter():
    """Verify offline mode detection/setting works and restores the previous mode."""
    saved_mode = os.environ.get("FRIDAY_MODE")
    try:
        set_mode("offline")
        assert get_mode() == "offline", f"Expected offline mode, got {get_mode()}"

        set_mode("online")
        assert get_mode() == "online", f"Expected online mode, got {get_mode()}"

        set_mode("auto")
        assert get_mode() == "hybrid", f"Expected hybrid mode, got {get_mode()}"
    finally:
        if saved_mode is None:
            os.environ.pop("FRIDAY_MODE", None)
        else:
            os.environ["FRIDAY_MODE"] = saved_mode


def test_cli_import_and_parser():
    """Verify CLI can be imported and parser works."""
    from friday.cli import build_parser

    parser = build_parser()
    assert parser is not None


def test_phase9_m1_app_imports_present():
    """Verify the app.py imports that other friday modules rely on."""
    import pathlib

    app_py = pathlib.Path(__file__).resolve().parent.parent / "src" / "friday" / "app.py"
    content = app_py.read_text()

    assert "from friday import runtime_mode" in content, "Missing runtime_mode import"
    assert "from friday.brain import PROVIDER_UNAVAILABLE, ask_friday_stream" in content, "Missing brain import"
    assert "from friday.core.router import get_capability_router" in content, "Missing router import"
    assert "from friday.logger import get_logger" in content, "Missing logger import"
    assert "import os" in content, "Missing os import"
    assert "import sys" in content, "Missing sys import"


if __name__ == "__main__":
    test_startup_help_mode_fast()
    test_router_routing_is_deterministic()
    test_memory_command_parsing()
    test_tts_engine_creation()
    test_tts_engine_voice_selection()
    test_tts_supports_stream_audio()
    test_offline_mode_setter()
    test_cli_import_and_parser()
    test_phase9_m1_app_imports_present()
    print("All Phase 9 M1 regression tests passed!")
