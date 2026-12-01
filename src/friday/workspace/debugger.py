"""Read-only intelligent debugging and error resolution for Phase 9.3."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from friday.workspace.code_analyzer import CodebaseAnalysis
from friday.workspace.security import sanitize_untrusted_content

DEFAULT_MAX_LOG_CHARS = 16000

_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(sk-[A-Za-z0-9]{12,}|ghp_[A-Za-z0-9]{12,}|github_pat_[A-Za-z0-9_]{12,})\b"), "[REDACTED_TOKEN]"),
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-]{8,}"), r"\1[REDACTED]"),
    (re.compile(r"(?i)((?:api[_-]?key|secret|password|passwd|token)\s*[:=]\s*['\"]?)[^\s'\"]+"), r"\1[REDACTED]"),
)


def sanitize_error_log(raw_log: str, max_chars: int = DEFAULT_MAX_LOG_CHARS) -> str:
    """Sanitize and redact credentials/tokens from untrusted error logs."""
    if not raw_log or not isinstance(raw_log, str):
        return ""
    cleaned = sanitize_untrusted_content(raw_log, max_chars=max_chars)
    for pat, repl in _SECRET_PATTERNS:
        cleaned = pat.sub(repl, cleaned)
    return cleaned


@dataclass(frozen=True)
class ErrorFrame:
    """Single stack or compiler error location."""

    file_path: str
    line: int
    function: str | None = None


@dataclass(frozen=True)
class RankedCause:
    """Ranked root-cause hypothesis with explicit confidence tier."""

    confidence: str  # confirmed, probable, unverified
    title: str
    evidence: str
    suggested_fix: str
    verification_command: str | None = None


@dataclass
class DebugReport:
    """Structured read-only debugging analysis report."""

    error_category: str
    exception_type: str
    error_message: str
    frames: list[ErrorFrame] = field(default_factory=list)
    causes: list[RankedCause] = field(default_factory=list)
    markdown_report: str = ""


def _parse_python_traceback(log: str) -> tuple[str, str, list[ErrorFrame]]:
    frames: list[ErrorFrame] = []
    frame_re = re.compile(r'File "([^"]+)", line (\d+)(?:, in ([^\n]+))?')
    for m in frame_re.finditer(log):
        frames.append(ErrorFrame(file_path=m.group(1), line=int(m.group(2)), function=m.group(3)))

    exc_type = "PythonException"
    exc_msg = ""
    for line in reversed(log.splitlines()):
        s = line.strip()
        m_exc = re.match(r"^([A-Za-z_]\w*(?:Error|Exception|Warning|Interrupt|Exit)):\s*(.*)$", s)
        if m_exc:
            exc_type = m_exc.group(1)
            exc_msg = m_exc.group(2)
            break
    return exc_type, exc_msg, frames


def _parse_js_ts_error(log: str) -> tuple[str, str, list[ErrorFrame]]:
    frames: list[ErrorFrame] = []
    frame_re = re.compile(r"at\s+(?:([^\s(]+)\s+\()?([^():\n]+):(\d+):\d+\)?")
    for m in frame_re.finditer(log):
        frames.append(ErrorFrame(file_path=m.group(2), line=int(m.group(3)), function=m.group(1)))

    exc_type = "JSError"
    exc_msg = ""
    for line in log.splitlines():
        s = line.strip()
        if m := re.match(r"^(TypeError|ReferenceError|SyntaxError|RangeError|Error):\s*(.+)$", s):
            exc_type, exc_msg = m.group(1), m.group(2)
            break
        if m := re.match(r"^(.+?)\((\d+),(\d+)\):\s+error\s+(TS\d+):\s*(.+)$", s):
            frames.append(ErrorFrame(file_path=m.group(1), line=int(m.group(2))))
            exc_type, exc_msg = m.group(4), m.group(5)
            break
    return exc_type, exc_msg, frames


def _parse_cpp_error(log: str) -> tuple[str, str, list[ErrorFrame]]:
    frames: list[ErrorFrame] = []
    exc_type = "CompilerError"
    exc_msg = ""
    comp_re = re.compile(r"^([^:\n]+):(\d+)(?::\d+)?:\s*(?:fatal\s+)?error:\s*(.+)$", re.MULTILINE)
    for m in comp_re.finditer(log):
        frames.append(ErrorFrame(file_path=m.group(1), line=int(m.group(2))))
        if not exc_msg:
            exc_msg = m.group(3).strip()
    if not exc_msg and "undefined reference to" in log:
        exc_type = "LinkerError"
        m_ld = re.search(r"undefined reference to\s+[`'\"]?([^`'\n\"]+)", log)
        exc_msg = f"Undefined reference to {m_ld.group(1)}" if m_ld else "Undefined reference"
    return exc_type, exc_msg, frames


def _format_debug_markdown(report: DebugReport) -> str:
    lines = [
        f"# Debugging Analysis ({report.error_category})",
        "",
        f"- **Error**: `{report.exception_type}` — {report.error_message or 'No message'}",
    ]
    if report.frames:
        lines.append("")
        lines.append("## Referenced Locations")
        for fr in report.frames[:10]:
            fn = f" in `{fr.function}`" if fr.function else ""
            lines.append(f"- `{fr.file_path}:{fr.line}`{fn}")

    if report.causes:
        lines.append("")
        lines.append("## Ranked Causes & Suggested Fixes (Read-Only)")
        for idx, c in enumerate(report.causes, start=1):
            lines.append(f"{idx}. **[{c.confidence.upper()}] {c.title}**")
            lines.append(f"   - Evidence: {c.evidence}")
            lines.append(f"   - Suggested Fix: {c.suggested_fix}")
            if c.verification_command:
                lines.append(f"   - Verification (not executed): `{c.verification_command}`")

    return "\n".join(lines)


def analyze_error_log(
    raw_log: str,
    *,
    code_analysis: CodebaseAnalysis | None = None,
) -> DebugReport:
    """Analyze a terminal, CI, or compiler error log in read-only mode."""
    log = sanitize_error_log(raw_log)
    causes: list[RankedCause] = []

    if "FAILED " in log and ("pytest" in log.lower() or "::" in log or "AssertionError" in log):
        category = "pytest_failure"
        exc_type, exc_msg, frames = _parse_python_traceback(log)
        if exc_type == "PythonException":
            exc_type = "PytestFailure"
        m_fail = re.search(r"FAILED\s+([^\s]+)", log)
        target_test = m_fail.group(1) if m_fail else "tests/"
        causes.append(
            RankedCause(
                confidence="probable",
                title="Test assertion or fixture failure",
                evidence=f"Pytest reported failure in `{target_test}`: {exc_msg or exc_type}",
                suggested_fix="Inspect the failing assertion and test fixture setup at the cited line.",
                verification_command=f"pytest {target_test}",
            )
        )
    elif re.search(r"(error TS\d+|Cannot find module|ReferenceError:|TypeError:.*at\s+|\bat\s+\S+\s+\([^)]+:\d+:\d+\))", log, re.DOTALL):
        category = "js_ts_node"
        exc_type, exc_msg, frames = _parse_js_ts_error(log)
        causes.append(
            RankedCause(
                confidence="probable",
                title=f"JavaScript/TypeScript {exc_type}",
                evidence=exc_msg or "JS/TS runtime or type error",
                suggested_fix="Check module imports, type definitions, and null/undefined guards.",
            )
        )
    elif "Traceback (most recent call last):" in log or re.search(
        r"\b(ModuleNotFoundError|ImportError|SyntaxError|IndentationError|AttributeError|KeyError|TypeError|ValueError|PermissionError|FileNotFoundError):",
        log,
    ):
        exc_type, exc_msg, frames = _parse_python_traceback(log)
        if exc_type in {"ModuleNotFoundError", "ImportError"}:
            category = "dependency_import"
            causes.append(
                RankedCause(
                    confidence="confirmed",
                    title=f"Missing or unresolvable Python module/symbol ({exc_type})",
                    evidence=exc_msg or log.splitlines()[-1],
                    suggested_fix="Verify the package is installed in the active virtual environment and check import paths.",
                    verification_command="python3 -m pip list",
                )
            )
        elif exc_type in {"SyntaxError", "IndentationError"}:
            category = "python_traceback"
            causes.append(
                RankedCause(
                    confidence="confirmed",
                    title=f"Python {exc_type}",
                    evidence=exc_msg or "Invalid Python syntax",
                    suggested_fix="Fix the syntax or indentation at the cited file and line.",
                    verification_command="python3 -m compileall -q .",
                )
            )
        else:
            category = "python_traceback"
            causes.append(
                RankedCause(
                    confidence="probable",
                    title=f"Unhandled {exc_type}",
                    evidence=exc_msg or exc_type,
                    suggested_fix="Validate input types/values and guard edge cases at the cited frame.",
                )
            )
    elif re.search(r"(error TS\d+|Cannot find module|ReferenceError:|TypeError:.*at\s+)", log):
        category = "js_ts_node"
        exc_type, exc_msg, frames = _parse_js_ts_error(log)
        causes.append(
            RankedCause(
                confidence="probable",
                title=f"JavaScript/TypeScript {exc_type}",
                evidence=exc_msg or "JS/TS runtime or type error",
                suggested_fix="Check module imports, type definitions, and null/undefined guards.",
            )
        )
    elif re.search(r"(:\d+(?::\d+)?:\s*(?:fatal\s+)?error:|undefined reference to)", log):
        category = "cpp_compiler"
        exc_type, exc_msg, frames = _parse_cpp_error(log)
        causes.append(
            RankedCause(
                confidence="confirmed" if frames else "probable",
                title=f"C/C++ {exc_type}",
                evidence=exc_msg or "Compiler or linker error",
                suggested_fix="Check header includes, symbol declarations, and linker libraries.",
            )
        )
    else:
        category = "unknown"
        exc_type = "UnclassifiedError"
        exc_msg = log.splitlines()[0][:200] if log.splitlines() else ""
        frames = []
        causes.append(
            RankedCause(
                confidence="unverified",
                title="Unclassified error log",
                evidence=exc_msg or "No standard traceback or compiler pattern matched.",
                suggested_fix="Provide the full traceback or compiler output for deeper correlation.",
            )
        )

    # Correlate frames with Phase 9.2 CodebaseAnalysis if available
    if code_analysis is not None and frames:
        for fr in frames:
            rel_candidate = fr.file_path.replace("\\", "/")
            for rel_path, fa in code_analysis.files.items():
                if rel_candidate.endswith(rel_path):
                    for diag in fa.diagnostics:
                        if abs(diag.line - fr.line) <= 3:
                            causes.insert(
                                0,
                                RankedCause(
                                    confidence="confirmed",
                                    title=f"Correlated static diagnostic ({diag.kind})",
                                    evidence=f"`{rel_path}:{diag.line}` — {diag.message}",
                                    suggested_fix="Resolve the static diagnostic at the cited location.",
                                ),
                            )

    report = DebugReport(
        error_category=category,
        exception_type=exc_type,
        error_message=exc_msg,
        frames=frames,
        causes=causes,
    )
    report.markdown_report = _format_debug_markdown(report)
    return report
