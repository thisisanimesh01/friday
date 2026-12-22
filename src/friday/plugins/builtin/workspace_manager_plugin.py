"""Workspace Manager Built-in Plugin for Friday.

Provides safe listing and inspection inside the authorized
~/Desktop/friday_workspace. All operations route through the centralized
fail-closed filesystem authorization in friday.security.privacy_guard.
Permanently protected directories are always denied, even when a user or model
requests access. Their contents are never inspected.
"""

from __future__ import annotations

from typing import Any, Optional

from friday.logger import get_logger
from friday.plugins.framework import (
    HealthState,
    PluginBase,
    PluginExecutionResult,
    PluginHealthResult,
    PluginManifest,
    PluginPermission,
    RiskLevel,
)
from friday.security import privacy_guard
from friday.security.privacy_guard import (
    AuthorizationDecision,
    authorize_filesystem_operation,
    is_path_permanently_protected,
)

logger = get_logger("WorkspaceManagerPlugin")


def create_workspace_manager_manifest() -> PluginManifest:
    return PluginManifest(
        plugin_id="workspace_manager",
        name="Workspace File & Export Manager",
        version="1.0.0",
        description="Inspect and verify contents confined to the authorized ~/Desktop/friday_workspace.",
        author="Friday Team",
        entrypoint="friday.plugins.builtin.workspace_manager_plugin:WorkspaceManagerPlugin",
        capabilities=["list_workspace", "inspect_exports", "clean_temp"],
        permissions=[
            PluginPermission(
                scope="workspace:read",
                risk_level=RiskLevel.MEDIUM,
                description="List and verify files confined strictly to the designated workspace directory",
                requires_network=False,
                requires_approval=False,
            )
        ],
        timeout_seconds=5.0,
        enabled_by_default=True,
    )


class WorkspaceManagerPlugin(PluginBase):
    """Built-in Workspace Manager plugin."""

    def __init__(self, manifest: Optional[PluginManifest] = None) -> None:
        super().__init__(manifest or create_workspace_manager_manifest())

    def execute(self, action: str, **kwargs: Any) -> PluginExecutionResult:
        try:
            # Resolve the workspace root dynamically so runtime reconfiguration
            # and test fixtures are honored.
            ws_path = privacy_guard.WORKSPACE_ROOT
            if is_path_permanently_protected(ws_path):
                return PluginExecutionResult(
                    self.manifest.plugin_id,
                    action,
                    False,
                    error="Security violation: targeted path is permanently protected.",
                )

            # Centralized fail-closed authorization for the workspace itself.
            if authorize_filesystem_operation(ws_path, "read") is not AuthorizationDecision.ALLOWED:
                return PluginExecutionResult(
                    self.manifest.plugin_id,
                    action,
                    False,
                    error="Security violation: workspace is not authorized for listing.",
                )

            subfolder = kwargs.get("subfolder", "").strip()
            # Reject path traversal attempts before they reach the filesystem.
            if ".." in subfolder:
                return PluginExecutionResult(
                    self.manifest.plugin_id,
                    action,
                    False,
                    error="Security violation: path traversal outside workspace is blocked.",
                )

            target_dir = (ws_path / subfolder) if subfolder else ws_path
            if is_path_permanently_protected(target_dir):
                return PluginExecutionResult(
                    self.manifest.plugin_id,
                    action,
                    False,
                    error="Security violation: targeted path is permanently protected.",
                )
            if authorize_filesystem_operation(target_dir, "read") is not AuthorizationDecision.ALLOWED:
                return PluginExecutionResult(
                    self.manifest.plugin_id,
                    action,
                    False,
                    error="Security violation: location is outside the authorized workspace.",
                )

            entries = []
            try:
                if target_dir.exists():
                    for item in sorted(target_dir.iterdir()):
                        if is_path_permanently_protected(item):
                            continue
                        entries.append({
                            "name": item.name,
                            "is_dir": item.is_dir(),
                            "size_bytes": item.stat().st_size if item.is_file() else None,
                        })
            except Exception:
                pass

            return PluginExecutionResult(
                self.manifest.plugin_id,
                action,
                True,
                data={
                    "workspace": str(target_dir),
                    "count": len(entries),
                    "items": entries[:50],
                },
            )
        except Exception as e:
            return PluginExecutionResult(
                self.manifest.plugin_id,
                action,
                False,
                error=f"Workspace inspection failed: {e}",
            )

    def health_check(self) -> PluginHealthResult:
        ws_path = privacy_guard.WORKSPACE_ROOT
        return PluginHealthResult(
            plugin_id=self.manifest.plugin_id,
            state=HealthState.HEALTHY,
            message="Workspace manager ready.",
            details={"workspace_root": str(ws_path)},
        )
