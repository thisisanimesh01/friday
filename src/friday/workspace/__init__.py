"""Developer workspace & project understanding package (Phase 9.1)."""

from friday.workspace.analyzer import (
    DependencyInfo,
    GitMetadata,
    ProjectAnalysis,
    analyze_project_structure,
)
from friday.workspace.intelligence import (
    ProjectSummary,
    WorkspaceIntelligence,
    get_workspace_intelligence,
)
from friday.workspace.scanner import (
    FileEntry,
    ProjectIndex,
    refresh_index,
    scan_project,
)
from friday.workspace.security import (
    WorkspaceAuthError,
    WorkspaceAuthorization,
    WorkspaceAuthorizer,
    WorkspaceSecurityError,
    is_excluded_dir,
    is_excluded_file,
    is_safe_project_path,
    sanitize_untrusted_content,
)

__all__ = [
    "DependencyInfo",
    "FileEntry",
    "GitMetadata",
    "ProjectAnalysis",
    "ProjectIndex",
    "ProjectSummary",
    "WorkspaceAuthError",
    "WorkspaceAuthorization",
    "WorkspaceAuthorizer",
    "WorkspaceIntelligence",
    "WorkspaceSecurityError",
    "analyze_project_structure",
    "get_workspace_intelligence",
    "is_excluded_dir",
    "is_excluded_file",
    "is_safe_project_path",
    "refresh_index",
    "sanitize_untrusted_content",
    "scan_project",
]
