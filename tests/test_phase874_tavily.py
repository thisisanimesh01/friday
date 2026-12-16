"""Production Tavily routing and transactional credit tests with no external traffic."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import pytest

from friday import cli
from friday.network import tavily_quota as quota
from friday.network.credentials import CredentialError, get_credential_provider
from friday.network.gateway import NetworkError, NetworkRequest, get_network_gateway
from friday.network.search import get_web_search_engine

pytest_plugins = ("tests.test_phase83_lookup",)


def test_reservations_survive_restart_and_compete_for_last_credit(tmp_path):
    path = tmp_path / "credits"
    quota.initialize(path)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE credits SET used=899")

    def attempt():
        try:
            quota.reserve(path)
        except quota.QuotaExhausted:
            return 0
        return 1

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sum(pool.map(lambda _: attempt(), range(10))) == 1
    quota.initialize(path)
    with pytest.raises(quota.QuotaExhausted):
        quota.reserve(path)


def test_utc_rollover_and_clock_rollback(tmp_path, monkeypatch):
    path = tmp_path / "credits"
    monkeypatch.setattr(quota, "_month", lambda: 202612)
    quota.initialize(path)
    quota.reserve(path)
    monkeypatch.setattr(quota, "_month", lambda: 202701)
    quota.reserve(path)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT month, used FROM credits").fetchone() == (202701, 1)
    monkeypatch.setattr(quota, "_month", lambda: 202612)
    with pytest.raises(quota.QuotaUnavailable):
        quota.reserve(path)


def test_missing_and_corrupt_states_cannot_be_used(tmp_path):
    path = tmp_path / "credits"
    with pytest.raises(quota.QuotaUnavailable):
        quota.reserve(path)
    path.write_bytes(b"x")
    path.chmod(0o600)
    with pytest.raises(quota.QuotaUnavailable):
        quota.reserve(path)


@pytest.mark.parametrize("error,reason", [
    (quota.QuotaExhausted, "quota_exhausted"), (quota.QuotaUnavailable, "quota_unavailable"),
])
def test_cli_blocks_request_when_reservation_fails(transport, monkeypatch, capsys, error, reason):
    def denied():
        raise error

    monkeypatch.setattr(quota, "reserve", denied)
    monkeypatch.setattr("builtins.input", lambda _: "yes")
    assert cli.main(["--mode", "online", "--no-memory", "--research-diagnostic", "leadership"]) == 1
    assert reason in capsys.readouterr().out
    transport.assert_not_called()


def test_missing_key_stops_before_transport(transport, monkeypatch, capsys):
    monkeypatch.delenv("TAVILY_API_KEY")
    monkeypatch.setattr("builtins.input", lambda _: "yes")
    assert cli.main(["--mode", "online", "--research-diagnostic", "leadership"]) == 1
    assert "tavily_setup_required" in capsys.readouterr().out
    transport.assert_not_called()


@pytest.mark.parametrize("provider", ["duckduckgo", "brave", "other"])
def test_retired_search_routes_do_not_send(provider, transport):
    with pytest.raises(NetworkError):
        get_web_search_engine().search("ocean currents", provider=provider)
    transport.assert_not_called()


@pytest.mark.parametrize("url", [
    "https://api.tavily.com/search", "https://api.tavily.com/extract",
    "https://api.tavily.com/search?x=1", "https://api.search.brave.com/res/v1/web/search",
])
def test_gateway_rejects_unreviewed_requests(url, transport):
    gw = get_network_gateway()
    gw.allow_domain("api.search.brave.com")
    req = NetworkRequest(url=url, method="POST", capability="web_search")
    with pytest.raises(NetworkError):
        gw.execute(req, authorization=gw.authorize_request(req))
    transport.assert_not_called()


def test_credential_scope(transport):
    with pytest.raises(CredentialError):
        get_credential_provider().get_credential("tavily", "elsewhere.example")
    transport.assert_not_called()


def test_failed_response_keeps_credit_and_closes_response(transport, capsys, monkeypatch):
    path = quota.ledger_path()
    response = transport.return_value
    response.status_code = 401
    monkeypatch.setattr("builtins.input", lambda _: "yes")
    assert cli.main(["--research-diagnostic", "leadership", "--mode", "online"]) == 1
    assert "tavily_authentication_failed" in capsys.readouterr().out
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT used FROM credits").fetchone() == (1,)
    assert response.close.called


def test_provider_echo_of_credential_cannot_be_rendered(transport, capsys, monkeypatch):
    transport.return_value.iter_content.return_value = [
        b'{"results":[{"title":"Synthetic","url":"https://agency.example/",'
        b'"content":"Orion synthetic-credential"}]}'
    ]
    monkeypatch.setattr("builtins.input", lambda _: "yes")
    assert cli.main(["--web-search", "Orion", "--mode", "online"]) == 1
    output = capsys.readouterr().out
    assert "invalid_response" in output and "synthetic-credential" not in output
