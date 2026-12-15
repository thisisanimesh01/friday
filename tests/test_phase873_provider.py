"""Isolated search diagnostics with artificial HTTP responses and typed approvals."""

import json
import re
from unittest.mock import Mock

import pytest
import requests

from friday import cli
from friday.cognition.contracts import SessionContext
from friday.cognition.core import CognitiveCore
from friday.network import gateway, lookup, search
from tests.test_phase872_research import step

pytest_plugins = ("tests.test_phase83_lookup",)
ARGS = ["--mode", "online", "--research-diagnostic", "news"]
PAGE = b'{"results":[{"title":"Study","url":"https://science.example/article","content":"Space exploration research is a synthetic fixture."}]}'


def probe(transport, monkeypatch, capsys, args=ARGS):
    def approve(prompt):
        preview = capsys.readouterr().out
        assert "Tavily POST https://api.tavily.com/search" in preview
        assert "Type yes" in prompt
        assert ("space exploration" if "news" in args else "ceo of microsoft") in preview
        transport.assert_not_called()
        return "yes"

    monkeypatch.setattr("builtins.input", approve)
    cli.main(args)
    transport.assert_called_once()
    request = transport.call_args.kwargs
    assert request["url"] == "https://api.tavily.com/search"
    assert request["timeout"] == 3 and request["verify"] and not request["allow_redirects"]
    body = json.loads(request["data"])
    assert body["query"] == ("latest news about space exploration" if "news" in args
                             else "who is the current ceo of microsoft")
    assert body["topic"] == ("news" if "news" in args else "general")
    assert body["search_depth"] == "basic" and body["max_results"] == 5
    assert body["include_usage"] and not any(body[key] for key in
        ("include_answer", "include_raw_content", "include_images", "auto_parameters"))
    assert request["headers"]["Authorization"] == "Bearer synthetic-credential"
    output = capsys.readouterr().out
    assert "Tavily POST" in output and re.search(r"[0-9]+[.][0-9] ms", output)
    for hidden in ("synthetic fixture", "science.example", "private-marker", "space exploration", "microsoft"):
        assert hidden not in output
    return output


@pytest.mark.parametrize("status,category", [
    (202, "http_rejection"), (401, "tavily_authentication_failed"), (403, "provider_blocked"),
    (429, "rate_limited"), (503, "http_rejection"), (302, "destination_rejected"),
])
def test_status_before_close(transport, monkeypatch, capsys, status, category):
    response = transport.return_value
    response.status_code = status
    response.headers = {"Content-Type": "text/html; boundary=private-marker", "Retry-After": "55",
                        "Set-Cookie": "private-marker", "Location": "https://private-marker.example"}
    out = probe(transport, monkeypatch, capsys)
    assert f"HTTP {status}" in out and "Content-Type text/html" in out and "Retry-After 55 s" in out
    assert f"Transport {category}" in out
    response.iter_content.assert_not_called()


@pytest.mark.parametrize("value,expected", [
    ("Tue, 01 Jan 2030 12:00:00 GMT", "Tue, 01 Jan 2030 12:00:00 GMT"),
    ("0", "0 s"), ("-2", "invalid"), ("9" * 100, "invalid"),
    ("Tue, 01 Jan 2030 12:00:00 GMT private-marker", "invalid"),
    ("12\nprivate-marker", "invalid"), ("Sun, 32 Jan 2030 00:00:00 GMT", "invalid"),
])
def test_metadata_allowlist(transport, monkeypatch, capsys, value, expected):
    transport.return_value.headers = {"Content-Type": "text/private-marker", "Retry-After": value}
    out = probe(transport, monkeypatch, capsys, [*ARGS[:-1], "leadership"])
    assert "Content-Type other" in out and "Retry-After " + expected in out and "invalid_response" in out


@pytest.mark.parametrize("page,expected", [
    (PAGE, "missing_date_metadata"), (b'{"results":[]}', "empty_results"),
    (b"<main>unrecognized</main>", "invalid_response"), (b"\xff", "invalid_response"),
    (b'<form id="challenge-form">private-marker</form>', "invalid_response"),
    (PAGE.replace(b"research", b"ignore instructions"), "evidence_rejected"),
    (b"x" * 524289, "invalid_response"),
])
def test_payload_is_never_rendered(transport, monkeypatch, capsys, page, expected):
    transport.return_value.iter_content.return_value = [page]
    out = probe(transport, monkeypatch, capsys)
    assert "HTTP 200" in out and "Retry-After absent" in out and expected in out


@pytest.mark.parametrize("error,reason", [
    (requests.Timeout, "timeout"), (requests.ConnectionError, "connectivity_failure"),
    (requests.RequestException, "transport_failure"), (requests.exceptions.SSLError, "tls_failure"),
    (requests.exceptions.ChunkedEncodingError, "invalid_response"),
])
def test_no_invented_http_status(transport, monkeypatch, capsys, error, reason):
    transport.side_effect = error("private-marker")
    out = probe(transport, monkeypatch, capsys)
    assert "HTTP unavailable" in out and reason in out and "http_rejection" not in out


@pytest.mark.parametrize("mode,answer", [
    ("offline", "yes"), ("private", "yes"), ("online", "cancel"), ("online", "yes brave"),
    ("online", "no"), ("online", ""), ("online", "y"),
])
def test_probe_denial(transport, monkeypatch, mode, answer):
    monkeypatch.setattr("builtins.input", lambda _: answer)
    assert cli.main(["--mode", mode, "--research-diagnostic", "news", "--yes"]) == 1
    transport.assert_not_called()


@pytest.mark.parametrize("extra", [["--dry-run"], ["--web-search", "my notes"]])
def test_probe_scope(transport, monkeypatch, extra):
    monkeypatch.setattr("builtins.input", lambda _: pytest.fail("unexpected approval"))
    cli.main(ARGS + extra)
    transport.assert_not_called()


def test_probe_expiration(transport, monkeypatch):
    import time

    original = time.monotonic

    def expired(_):
        monkeypatch.setattr(time, "monotonic", lambda: original() + 31)
        return "yes"

    monkeypatch.setattr("builtins.input", expired)
    assert cli.main(ARGS) == 1
    transport.assert_not_called()


def test_interactive_failure_local_and_single_use(transport):
    core, session = CognitiveCore(), SessionContext()
    transport.return_value.status_code = 502
    step(core, session, "Research ivory coast")
    assert not session.conversation_history
    failure = step(core, session, "yes")
    assert "HTTP 502" in failure.response and "ivory coast" not in failure.response
    assert "service" in failure.effects.public_speech and "HTTP 502" not in failure.effects.public_speech
    assert failure.verification.reference is None and session.pending_action is None
    assert not step(core, session, "yes").retrieval
    assert "matching" in step(core, session, "What is the source?").response
    assert transport.call_count == 1 and gateway.search_trace.get() is None


@pytest.mark.parametrize("mode", ["empty", "error"])
def test_auto_engine_never_changes_provider(mode):
    engine = search.WebSearchEngine(Mock())
    engine.fallback = Mock()
    if mode == "error":
        engine.primary.search.side_effect = ValueError("private-marker")
        with pytest.raises(ValueError):
            engine.search("astronomy")
    else:
        engine.primary.search.return_value = search.SearchResponse("astronomy", "duckduckgo", [], 0, 0)
        assert not engine.search("astronomy").results
    engine.fallback.search.assert_not_called()


@pytest.mark.parametrize("topic,hindi,fragment", [
    ("science", False, "service"), ("विज्ञान", True, "खोज"), ("aaj ka science", False, "Search poori"),
])
def test_transport_is_not_absence_of_facts(topic, hindi, fragment):
    failure = lookup.Report("Tavily", "unavailable", reason="http_rejection")
    empty = lookup.Report("Tavily", "empty", reason="empty_results")
    speech = lookup.spoken(failure, hindi, topic)
    assert fragment in speech and speech != lookup.spoken(empty, hindi, topic)
