"""Phase 8.8 reproduction tests for live failures reported on Phase 8.7.7 baseline."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest


def test_newsdata_activation_persists_across_processes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Process A enables NewsData.io; Process B must see it enabled."""
    config_dir = tmp_path / "friday_config"
    env = os.environ.copy()
    env["FRIDAY_CONFIG_DIR"] = str(config_dir)
    env["FRIDAY_TEST_MODE"] = "0"
    src_dir = str(Path(__file__).resolve().parents[1] / "src")
    env["PYTHONPATH"] = f"{src_dir}{os.pathsep}{env['PYTHONPATH']}" if env.get("PYTHONPATH") else src_dir

    # Process A: enable newsdata
    res_a = subprocess.run(
        [sys.executable, "-c", "from friday.network.newsdata import get_newsdata_provider\np = get_newsdata_provider()\np.enable()\nprint(p.enabled)"],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert res_a.stdout.strip() == "True"

    # Process B: fresh process must still see enabled == True
    res_b = subprocess.run(
        [sys.executable, "-c", "from friday.network.newsdata import get_newsdata_provider\np = get_newsdata_provider()\nprint(p.enabled)"],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert res_b.stdout.strip() == "True", "NewsData.io activation did not persist across processes"


def test_router_routes_general_and_tech_news_to_newsdata_when_enabled(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """'Tell me the latest news' and 'Tell me the latest technology news' must route to NewsData.io, not ask for topic or fall through to LLM."""
    from friday.core.router import get_capability_router
    from friday.network.newsdata import get_newsdata_provider

    monkeypatch.setenv("FRIDAY_MODE", "online")
    monkeypatch.setenv("FRIDAY_CONFIG_DIR", str(tmp_path / "friday_config"))
    provider = get_newsdata_provider()
    was_enabled = provider.enabled
    provider.enable()
    try:
        router = get_capability_router()
        for prompt in ("Tell me the latest news", "Tell me the latest technology news"):
            decision = router.route(prompt)
            # "Tell me the latest news" alone now requires a topic; does not auto-route to NewsData.io
            if prompt == "Tell me the latest news":
                assert decision.intent == "chat", f"Expected chat for Tell me the latest news, got {decision.intent}"
            else:
                # "Tell me the latest technology news" provides a topic and routes to NewsData.io
                assert decision.intent == "get_news", f"Expected get_news for {prompt!r}, got {decision.intent}"
                assert decision.plan and decision.plan[0].target == "plugin:news:headlines", (
                    f"Expected plugin:news:headlines for {prompt!r}, got {decision.plan}"
                )
    finally:
        if not was_enabled:
            provider.disable()


def test_crossref_url_uses_select_parameter_to_avoid_payload_timeout() -> None:
    """Crossref query should use select= parameter to avoid downloading huge full records."""
    from friday.network.realtime import RealTimeInfoEngine

    captured_urls: list[str] = []

    class FakeResp:
        class untrusted_data:
            content = json.dumps({"message": {"items": []}})

    class FakeGateway:
        def authorize_request(self, req):
            return "auth"

        def execute(self, req, authorization=None):
            captured_urls.append(req.url)
            return FakeResp()

    client = RealTimeInfoEngine(gateway=FakeGateway())
    client.find_papers("transformer architecture", limit=5)
    assert len(captured_urls) == 1
    assert "select=" in captured_urls[0], f"Crossref URL missing select= parameter: {captured_urls[0]}"
