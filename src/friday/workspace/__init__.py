"""Developer workspace & project understanding package (Phase 9.1)."""

from friday.workspace.analyzer import (
    DependencyInfo,
    GitMetadata,
    ProjectAnalysis,
    analyze_project_structure,
)
from friday.workspace.code_analyzer import (
    CodebaseAnalysis,
    DiagnosticFinding,
    FileCodeAnalysis,
    ImportInfo,
    SymbolInfo,
    analyze_codebase,
    search_codebase,
)
from friday.workspace.debugger import (
    DebugReport,
    ErrorFrame,
    RankedCause,
    analyze_error_log,
    sanitize_error_log,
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
    "CodebaseAnalysis",
    "DebugReport",
    "DependencyInfo",
    "DiagnosticFinding",
    "ErrorFrame",
    "FileCodeAnalysis",
    "FileEntry",
    "GitMetadata",
    "ImportInfo",
    "ProjectAnalysis",
    "ProjectIndex",
    "ProjectSummary",
    "RankedCause",
    "SymbolInfo",
    "WorkspaceAuthError",
    "WorkspaceAuthorization",
    "WorkspaceAuthorizer",
    "WorkspaceIntelligence",
    "WorkspaceSecurityError",
    "analyze_codebase",
    "analyze_error_log",
    "analyze_project_structure",
    "get_workspace_intelligence",
    "is_excluded_dir",
    "is_excluded_file",
    "is_safe_project_path",
    "refresh_index",
    "sanitize_error_log",
    "sanitize_untrusted_content",
    "scan_project",
    "search_codebase",
]
