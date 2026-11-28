"""Unit tests for Milestone 8.2: Web Search & Website Understanding."""

from __future__ import annotations

from friday.macos.registry import create_default_registry
from friday.macos.router import route_macos_intent
from friday.network.search import DuckDuckGoSearchProvider, WebSearchEngine
from friday.network.website import WebsiteUnderstandingEngine
from friday.runtime_mode import set_mode


def test_duckduckgo_html_parser():
    mock_html = """
    <div class="result results_links results_links_deep web-result">
      <div class="links_main links_deep result__body">
        <h2 class="result__title">
          <a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fpython.org%2F">Welcome to Python.org</a>
        </h2>
        <a class="result__snippet" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fpython.org%2F">The official home of the Python Programming Language.</a>
      </div>
    </div>
    """
    results = DuckDuckGoSearchProvider.parse_html_results(mock_html, limit=5)
    assert len(results) == 1
    assert results[0].title == "Welcome to Python.org"
    assert results[0].url == "https://python.org/"
    assert "Python Programming Language" in results[0].snippet
    assert results[0].source_domain == "python.org"


def test_website_understanding_html_parser():
    sample_html = """
    <!DOCTYPE html>
    <html>
      <head>
        <title>Python Documentation Overview</title>
        <meta name="description" content="Comprehensive guides and language reference.">
      </head>
      <body>
        <nav><a href="/home">Home</a></nav>
        <script>alert('malicious script');</script>
        <article>
          <h1>Python Documentation</h1>
          <p>Python is an easy to learn, powerful programming language with efficient high-level data structures.</p>
          <p>It has an elegant syntax and dynamic typing, together with its interpreted nature.</p>
          <table>
            <tr><th>Version</th><th>Release Year</th></tr>
            <tr><td>Python 3.10</td><td>2021</td></tr>
            <tr><td>Python 3.11</td><td>2022</td></tr>
          </table>
          <ul>
            <li>Readable syntax</li>
            <li>Batteries included</li>
          </ul>
        </article>
      </body>
    </html>
    """
    parsed = WebsiteUnderstandingEngine.parse_html("https://docs.python.org/3/", sample_html)
    assert parsed.title == "Python Documentation Overview"
    assert parsed.meta_description == "Comprehensive guides and language reference."
    assert len(parsed.headings) == 1
    assert parsed.headings[0] == ("H1", "Python Documentation")
    assert len(parsed.paragraphs) == 2
    assert len(parsed.tables) == 1
    assert len(parsed.tables[0].rows) == 2
    assert len(parsed.lists) == 1
    assert "alert" not in parsed.clean_text  # Script stripped


def test_search_and_website_dry_run_zero_traffic(monkeypatch):
    set_mode("offline")
    search_eng = WebSearchEngine()
    s_res = search_eng.search("python tutorials", dry_run=True)
    assert s_res.dry_run is True
    assert s_res.total_results == 0

    web_eng = WebsiteUnderstandingEngine()
    w_res = web_eng.fetch_and_parse("https://docs.python.org/3/", dry_run=True)
    assert w_res.dry_run is True
    assert w_res.clean_text == "[DRY_RUN]"


def test_action_registry_milestone_8_2_actions():
    reg = create_default_registry()
    for act in ["web_search", "read_url", "summarize_url", "ask_url", "export_website"]:
        assert reg.get(act) is not None


def test_router_milestone_8_2_intents():
    m1, res1 = route_macos_intent("search web for Python tutorial", dry_run=True)
    assert m1 is True
    assert res1.action_name == "web_search"

    m2, res2 = route_macos_intent("summarize website https://docs.python.org/3/", dry_run=True)
    assert m2 is True
    assert res2.action_name == "summarize_url"

    m3, res3 = route_macos_intent("read website https://docs.python.org/3/", dry_run=True)
    assert m3 is True
    assert res3.action_name == "read_url"
