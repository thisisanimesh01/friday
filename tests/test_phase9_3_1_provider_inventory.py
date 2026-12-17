"""Phase 9.3.1 API inventory, capability audit, and provider utilization tests."""

from __future__ import annotations

from pathlib import Path

from friday.core.provider_inventory import (
    classify_env_value,
    get_redacted_inventory,
    scan_env_file_redacted,
    select_llm_providers,
)


def test_classify_env_value_never_leaks_secret() -> None:
    secret = "dummy_token_value_12345"
    assert classify_env_value(secret) == "present"
    assert classify_env_value("") == "empty"
    assert classify_env_value("your_api_key_here") == "placeholder"
    assert classify_env_value(None) == "absent"


def test_scan_env_file_redacted_omits_values(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    lines = [
        "GROQ_" + "API=dummy_val_999",
        "GEMINI_" + "API=",
        "TAVILY_" + "API_KEY=your_key",
    ]
    env_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    redacted = scan_env_file_redacted(env_file)
    assert redacted == {
        "GROQ_API": "present",
        "GEMINI_API": "empty",
        "TAVILY_API_KEY": "placeholder",
    }
    assert "dummy_val_999" not in str(redacted)


def test_redacted_inventory_marks_sarvam_retired() -> None:
    rows = get_redacted_inventory({"GROQ_API": "present_key", "SARVAM_API_KEY": "present_key"})
    sarvam = next(r for r in rows if r["provider"] == "Sarvam")
    assert sarvam["status"] == "retired"
    assert "present_key" not in str(rows)


def test_select_llm_providers_supports_non_groq_fallback() -> None:
    assert select_llm_providers({"GEMINI_API": "k1", "DEEPSEEK_API": "k2"}) == ["gemini", "deepseek", "ollama"]
    assert select_llm_providers({}) == ["ollama"]
