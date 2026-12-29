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
