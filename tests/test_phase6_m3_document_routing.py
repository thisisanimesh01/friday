"""Drive document requests through CognitiveCore, registry, and real parsers."""

import pytest

from friday.cognition.contracts import SessionContext
from friday.cognition.core import CognitiveCore
from friday.macos.registry import default_registry
from friday.security import privacy_guard


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    monkeypatch.setattr(privacy_guard, "WORKSPACE_ROOT", root)
    (root / "notice.txt").write_text("Office notice\nApplication deadline: 2027-01-18\n")
    (root / "table.csv").write_text("Item,Price\nA,10.11\n")
    (root / "other.csv").write_text("Item,Price\nA,10.12\n")
    return root


@pytest.mark.parametrize(("request_text", "action", "snippet"), [
    ("Summarize document notice.txt", "summarize_document", "2027-01-18"),
    ("Ask document notice.txt: What is the application deadline?", "ask_document", "2027-01-18"),
    ("Extract the table from table.csv", "extract_document_tables", "A | 10.11"),
    ("Compare table.csv and other.csv", "compare_documents", "Changed cells 1"),
])
def test_document_routes_execute_one_local_action(workspace, monkeypatch, request_text, action, snippet):
    calls = []
    original = default_registry.execute

    def record(name, **kwargs):
        calls.append((name, kwargs))
        return original(name, **kwargs)

    monkeypatch.setattr(default_registry, "execute", record)
    output = CognitiveCore().process_turn(request_text, SessionContext(mode="offline", session_key="m3"))
    assert output.effects.local_only
    assert snippet in output.response
    assert [name for name, _ in calls] == [action]


@pytest.mark.parametrize("request_text", [
    "Do not summarize document notice.txt",
    "What if I summarize document notice.txt?",
    "How do I summarize document notice.txt?",
    "Summarize this PDF",
    "Compare these two documents",
])
def test_document_routes_require_executable_intent_and_named_target(workspace, monkeypatch, request_text):
    def unexpected_action(*args, **kwargs):
        pytest.fail("This request must not dispatch a registry action.")

    monkeypatch.setattr(default_registry, "execute", unexpected_action)
    CognitiveCore().process_turn(request_text, SessionContext(mode="offline", session_key="m3"))


@pytest.mark.parametrize("change", ["none", "identity", "bytes", "session", "expiry", "cancel"])
def test_document_followup_requires_current_verified_source(workspace, change):
    now = [100.0]
    core = CognitiveCore(clock=lambda: now[0])
    session = SessionContext(mode="offline", session_key="document-owner")
    selected = core.process_turn("Inspect document notice.txt", session)
    assert "notice.txt" in selected.response
    assert session.document_reference is not None

    source = workspace / "notice.txt"
    if change == "identity":
        replacement = workspace / "replacement.txt"
        replacement.write_bytes(source.read_bytes())
        replacement.replace(source)
    elif change == "bytes":
        source.write_text("Application deadline: 2030-09-01\n")
    elif change == "session":
        session.session_key = "another-conversation"
    elif change == "expiry":
        now[0] += 121
    elif change == "cancel":
        core.process_turn("Cancel visual analysis", session)

    answer = core.process_turn("What is its deadline?", session)
    assert "2030-09-01" not in answer.response
    assert ("2027-01-18" in answer.response) is (change == "none")
    assert answer.effects.local_only
    if change != "none":
        assert session.document_reference is None


def test_interactive_app_retains_verified_document_selection(workspace, monkeypatch, capsys):
    from friday import app, runtime_mode

    monkeypatch.setenv("FRIDAY_MODE", "offline")
    monkeypatch.setenv("FRIDAY_MEMORY_ENABLED", "false")
    monkeypatch.setattr(runtime_mode, "start_connectivity_monitor", lambda: None)
    turns = iter(("Inspect document notice.txt", "What is its deadline?", "exit"))
    monkeypatch.setattr("builtins.input", lambda _: next(turns))
    app.run_friday()
    assert "Matching evidence [Page 1]: Application deadline: 2027-01-18" in capsys.readouterr().out
