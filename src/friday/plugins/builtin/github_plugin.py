"""GitHub Built-in Plugin for Friday.

Provides read-only access to public GitHub repositories:
- Repository metadata, stars, language, description
- Recent open issues and pull requests
- Latest releases and release notes
Uses official GitHub REST API (api.github.com) through NetworkGateway.
"""

from __future__ import annotations

from typing import Any, Optional

from friday.logger import get_logger
from friday.network.api_adapter import ExternalAPIAdapter
from friday.plugins.framework import (
    HealthState,
    PluginBase,
    PluginExecutionResult,
    PluginHealthResult,
    PluginManifest,
    PluginPermission,
    RiskLevel,
)

logger = get_logger("GitHubPlugin")


def create_github_manifest() -> PluginManifest:
    return PluginManifest(
        plugin_id="github",
        name="GitHub Integration",
        version="1.0.0",
        description="Read-only access to public GitHub repository metadata, issues, and releases.",
        author="Friday Team",
        entrypoint="friday.plugins.builtin.github_plugin:GitHubPlugin",
        capabilities=["github_repo_info", "github_issues", "github_releases"],
        permissions=[
            PluginPermission(
                scope="network:github_api",
                risk_level=RiskLevel.LOW,
                description="Read-only queries to public GitHub REST API endpoints",
                requires_network=True,
                requires_approval=False,
            )
        ],
        timeout_seconds=10.0,
        enabled_by_default=True,
    )


class GitHubPlugin(PluginBase):
    """Built-in GitHub plugin providing read-only public repository inspection."""

    def __init__(self, manifest: Optional[PluginManifest] = None) -> None:
        super().__init__(manifest or create_github_manifest())
        self._adapter: Optional[ExternalAPIAdapter] = None

    def initialize(self) -> None:
        super().initialize()
        self._adapter = ExternalAPIAdapter(
            base_url="https://api.github.com",
            service_name="github",
            timeout_seconds=self.manifest.timeout_seconds,
            requires_auth=False,
        )

    def execute(self, action: str, **kwargs: Any) -> PluginExecutionResult:
        if not self._adapter:
            self.initialize()

        repo = kwargs.get("repo", "").strip()
        if not repo or "/" not in repo:
            return PluginExecutionResult(
                plugin_id=self.manifest.plugin_id,
                action=action,
                success=False,
                error="Parameter 'repo' must be in 'owner/repo' format (e.g. 'psf/requests').",
            )

        try:
            if action == "repo_info":
                return self._get_repo_info(repo)
            elif action == "issues":
                limit = int(kwargs.get("limit", 5))
                return self._get_issues(repo, limit)
            elif action == "releases":
                return self._get_latest_release(repo)
            else:
                return PluginExecutionResult(
                    plugin_id=self.manifest.plugin_id,
                    action=action,
                    success=False,
                    error=f"Unknown GitHub action: '{action}'. Supported: repo_info, issues, releases.",
                )
        except Exception as e:
            return PluginExecutionResult(
                plugin_id=self.manifest.plugin_id,
                action=action,
                success=False,
                error=f"GitHub API query failed: {e}",
            )

    def _get_repo_info(self, repo: str) -> PluginExecutionResult:
        assert self._adapter is not None
        resp = self._adapter.request(f"/repos/{repo}")
        data = resp.data
        if not isinstance(data, dict) or "name" not in data:
            return PluginExecutionResult(
                plugin_id=self.manifest.plugin_id,
                action="repo_info",
                success=False,
                error=f"Repository '{repo}' not found or invalid response.",
            )

        info = {
            "name": data.get("full_name"),
            "description": data.get("description"),
            "stars": data.get("stargazers_count", 0),
            "forks": data.get("forks_count", 0),
            "open_issues": data.get("open_issues_count", 0),
            "language": data.get("language"),
            "license": (data.get("license") or {}).get("spdx_id") if isinstance(data.get("license"), dict) else None,
            "url": data.get("html_url"),
        }
        return PluginExecutionResult(
            plugin_id=self.manifest.plugin_id,
            action="repo_info",
            success=True,
            data=info,
        )

    def _get_issues(self, repo: str, limit: int) -> PluginExecutionResult:
        assert self._adapter is not None
        resp = self._adapter.request(f"/repos/{repo}/issues", params={"state": "open", "per_page": min(limit, 20)})
        items = resp.data if isinstance(resp.data, list) else []
        issues = []
        for it in items[:limit]:
            if isinstance(it, dict) and "pull_request" not in it:
                issues.append({
                    "number": it.get("number"),
                    "title": it.get("title"),
                    "user": (it.get("user") or {}).get("login"),
                    "created_at": it.get("created_at"),
                    "url": it.get("html_url"),
                })
        return PluginExecutionResult(
            plugin_id=self.manifest.plugin_id,
            action="issues",
            success=True,
            data={"repo": repo, "count": len(issues), "issues": issues},
        )

    def _get_latest_release(self, repo: str) -> PluginExecutionResult:
        assert self._adapter is not None
        try:
            resp = self._adapter.request(f"/repos/{repo}/releases/latest")
            data = resp.data
            if isinstance(data, dict) and "tag_name" in data:
                rel = {
                    "tag": data.get("tag_name"),
                    "name": data.get("name"),
                    "published_at": data.get("published_at"),
                    "url": data.get("html_url"),
                    "body": (data.get("body") or "")[:500],
                }
                return PluginExecutionResult(
                    plugin_id=self.manifest.plugin_id,
                    action="releases",
                    success=True,
                    data=rel,
                )
        except Exception:
            pass
        return PluginExecutionResult(
            plugin_id=self.manifest.plugin_id,
            action="releases",
            success=True,
            data={"message": f"No releases found for {repo}"},
        )

    def health_check(self) -> PluginHealthResult:
        return PluginHealthResult(
            plugin_id=self.manifest.plugin_id,
            state=HealthState.HEALTHY,
            message="GitHub plugin ready. Public REST endpoints available.",
            details={"api_base": "https://api.github.com", "auth": bool(self._adapter and self._adapter.get_auth_token())},
        )
