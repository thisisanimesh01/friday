"""Intelligent static & AST-based code analysis for Phase 9.2."""

from __future__ import annotations

import ast
import hashlib
import os
import re
import stat
import threading
import time
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from friday.workspace.scanner import ProjectIndex
from friday.workspace.security import (
    is_excluded_file,
    is_safe_project_path,
    sanitize_untrusted_content,
)

DEFAULT_MAX_ANALYZED_FILES = 500
DEFAULT_MAX_SOURCE_BYTES = 256 * 1024  # 256 KB
COMPLEXITY_WARNING_THRESHOLD = 10


@dataclass(frozen=True)
class SymbolInfo:
    """Extracted function, class, or method symbol with location and signature."""

    name: str
    kind: str  # function, async_function, class, method
    rel_path: str
    line: int
    end_line: int
    signature: str
    parameters: list[str] = field(default_factory=list)
    return_annotation: str | None = None
    docstring: str | None = None
    complexity: int = 1


@dataclass(frozen=True)
class ImportInfo:
    """Extracted import or include statement."""

    module: str
    names: list[str]
    rel_path: str
    line: int


@dataclass(frozen=True)
class DiagnosticFinding:
    """Deterministic code quality, bug, or complexity finding with citation."""

    kind: str  # unused_import, potential_bug, high_complexity, duplicate_code, syntax_error
    severity: str  # info, warning, error
    rel_path: str
    line: int
    message: str


@dataclass
class FileCodeAnalysis:
    """Analysis results for a single source file."""

    rel_path: str
    language: str
    symbols: list[SymbolInfo] = field(default_factory=list)
    imports: list[ImportInfo] = field(default_factory=list)
    calls: list[tuple[str, int]] = field(default_factory=list)
    diagnostics: list[DiagnosticFinding] = field(default_factory=list)
    lines_of_code: int = 0
    max_complexity: int = 1
    mtime: float = 0.0
    size_bytes: int = 0
    duplicate_blocks: list[tuple[str, int]] = field(default_factory=list)


@dataclass
class CodebaseAnalysis:
    """Aggregated codebase analysis with symbol index, cross-references, and call graph."""

    project_root: Path
    files: dict[str, FileCodeAnalysis] = field(default_factory=dict)
    symbol_index: dict[str, list[SymbolInfo]] = field(default_factory=dict)
    cross_references: dict[str, list[tuple[str, int]]] = field(default_factory=dict)
    call_graph: dict[str, list[str]] = field(default_factory=dict)
    diagnostics: list[DiagnosticFinding] = field(default_factory=list)
    cancelled: bool = False
    analyzed_at: float = field(default_factory=time.time)


def _read_verified_file(
    project_root: Path,
    rel_path: str,
    max_bytes: int = DEFAULT_MAX_SOURCE_BYTES,
) -> str | None:
    """Revalidate path safety and read file using O_NOFOLLOW to mitigate TOCTOU races."""
    target = project_root / rel_path
    if is_excluded_file(target):
        return None
    if not is_safe_project_path(project_root, target, block_hardlinks=True):
        return None

    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(target, flags)
    except OSError:
        return None

    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink > 1 or st.st_size > max_bytes:
            return None
        chunks: list[bytes] = []
        remaining = max_bytes
        while remaining > 0:
            chunk = os.read(fd, min(65536, remaining))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        return b"".join(chunks).decode("utf-8", errors="replace")
    except OSError:
        return None
    finally:
        os.close(fd)


def _cyclomatic_complexity(node: ast.AST) -> int:
    """Compute McCabe cyclomatic complexity for a Python AST function/method."""
    complexity = 1
    for child in ast.walk(node):
        if isinstance(
            child,
            (ast.If, ast.For, ast.AsyncFor, ast.While, ast.With, ast.AsyncWith, ast.ExceptHandler, ast.IfExp),
        ):
            complexity += 1
        elif isinstance(child, ast.BoolOp):
            complexity += max(0, len(child.values) - 1)
        elif isinstance(child, ast.comprehension):
            complexity += 1 + len(child.ifs)
    return complexity


def _format_python_signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> tuple[str, list[str], str | None]:
    params: list[str] = []
    for arg in node.args.posonlyargs + node.args.args + node.args.kwonlyargs:
        params.append(arg.arg)
    if node.args.vararg:
        params.append(f"*{node.args.vararg.arg}")
    if node.args.kwarg:
        params.append(f"**{node.args.kwarg.arg}")
    ret = ast.unparse(node.returns) if node.returns is not None else None
    prefix = "async def " if isinstance(node, ast.AsyncFunctionDef) else "def "
    sig = f"{prefix}{node.name}({', '.join(params)})" + (f" -> {ret}" if ret else "")
    return sig, params, ret


def _compute_duplicate_blocks(source: str, window: int = 5) -> list[tuple[str, int]]:
    """Compute hashes of normalized non-trivial line windows for duplicate detection."""
    lines = [ln.strip() for ln in source.splitlines()]
    blocks: list[tuple[str, int]] = []
    if len(lines) < window:
        return blocks
    for i in range(len(lines) - window + 1):
        chunk = lines[i : i + window]
        if any(not ln or ln.startswith(("#", "//", "/*", "*")) for ln in chunk):
            continue
        joined = "\n".join(chunk)
        if len(joined) < 40:
            continue
        digest = hashlib.sha256(joined.encode("utf-8")).hexdigest()[:16]
        blocks.append((digest, i + 1))
    return blocks


def _analyze_python_ast(rel_path: str, source: str, mtime: float, size_bytes: int) -> FileCodeAnalysis:
    analysis = FileCodeAnalysis(
        rel_path=rel_path,
        language="Python",
        lines_of_code=len(source.splitlines()),
        mtime=mtime,
        size_bytes=size_bytes,
        duplicate_blocks=_compute_duplicate_blocks(source),
    )

    try:
        tree = ast.parse(source, filename=rel_path)
    except SyntaxError as exc:
        analysis.diagnostics.append(
            DiagnosticFinding(
                kind="syntax_error",
                severity="error",
                rel_path=rel_path,
                line=exc.lineno or 1,
                message=f"Python syntax error: {exc.msg}",
            )
        )
        return analysis

    imported_names: list[tuple[str, int]] = []
    used_names: set[str] = set()

    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            used_names.add(node.id)
        elif isinstance(node, ast.Attribute):
            used_names.add(node.attr)
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                analysis.calls.append((node.func.id, node.lineno))
            elif isinstance(node.func, ast.Attribute):
                analysis.calls.append((node.func.attr, node.lineno))
        elif isinstance(node, ast.ExceptHandler) and node.type is None:
            analysis.diagnostics.append(
                DiagnosticFinding(
                    kind="potential_bug",
                    severity="warning",
                    rel_path=rel_path,
                    line=node.lineno,
                    message="Bare 'except:' catches SystemExit and KeyboardInterrupt; specify an exception type.",
                )
            )
        elif isinstance(node, ast.Assert) and isinstance(node.test, ast.Tuple) and len(node.test.elts) > 0:
            analysis.diagnostics.append(
                DiagnosticFinding(
                    kind="potential_bug",
                    severity="warning",
                    rel_path=rel_path,
                    line=node.lineno,
                    message="Assert on a non-empty tuple is always True.",
                )
            )

    def _visit_body(body: list[ast.stmt], class_name: str | None = None) -> None:
        for stmt in body:
            if isinstance(stmt, ast.Import):
                names = [alias.asname or alias.name.split(".")[0] for alias in stmt.names]
                analysis.imports.append(
                    ImportInfo(module=stmt.names[0].name, names=names, rel_path=rel_path, line=stmt.lineno)
                )
                for n in names:
                    imported_names.append((n, stmt.lineno))
            elif isinstance(stmt, ast.ImportFrom):
                mod = stmt.module or ""
                names = [alias.asname or alias.name for alias in stmt.names]
                analysis.imports.append(
                    ImportInfo(module=mod, names=names, rel_path=rel_path, line=stmt.lineno)
                )
                for n in names:
                    if n != "*":
                        imported_names.append((n, stmt.lineno))
            elif isinstance(stmt, ast.ClassDef):
                doc = ast.get_docstring(stmt)
                analysis.symbols.append(
                    SymbolInfo(
                        name=stmt.name,
                        kind="class",
                        rel_path=rel_path,
                        line=stmt.lineno,
                        end_line=getattr(stmt, "end_lineno", stmt.lineno) or stmt.lineno,
                        signature=f"class {stmt.name}",
                        docstring=doc[:200] if doc else None,
                    )
                )
                _visit_body(stmt.body, class_name=stmt.name)
            elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                sig, params, ret = _format_python_signature(stmt)
                comp = _cyclomatic_complexity(stmt)
                analysis.max_complexity = max(analysis.max_complexity, comp)
                doc = ast.get_docstring(stmt)
                kind = "method" if class_name else ("async_function" if isinstance(stmt, ast.AsyncFunctionDef) else "function")
                full_name = f"{class_name}.{stmt.name}" if class_name else stmt.name
                analysis.symbols.append(
                    SymbolInfo(
                        name=full_name,
                        kind=kind,
                        rel_path=rel_path,
                        line=stmt.lineno,
                        end_line=getattr(stmt, "end_lineno", stmt.lineno) or stmt.lineno,
                        signature=sig,
                        parameters=params,
                        return_annotation=ret,
                        docstring=doc[:200] if doc else None,
                        complexity=comp,
                    )
                )
                # Check mutable defaults
                for default in stmt.args.defaults + [d for d in stmt.args.kw_defaults if d is not None]:
                    if isinstance(default, (ast.List, ast.Dict, ast.Set)):
                        analysis.diagnostics.append(
                            DiagnosticFinding(
                                kind="potential_bug",
                                severity="warning",
                                rel_path=rel_path,
                                line=stmt.lineno,
                                message=f"Mutable default argument in '{full_name}'.",
                            )
                        )
                if comp >= COMPLEXITY_WARNING_THRESHOLD:
                    analysis.diagnostics.append(
                        DiagnosticFinding(
                            kind="high_complexity",
                            severity="warning",
                            rel_path=rel_path,
                            line=stmt.lineno,
                            message=f"High cyclomatic complexity ({comp}) in '{full_name}'.",
                        )
                    )

    _visit_body(tree.body)

    for name, line in imported_names:
        if name not in used_names:
            analysis.diagnostics.append(
                DiagnosticFinding(
                    kind="unused_import",
                    severity="info",
                    rel_path=rel_path,
                    line=line,
                    message=f"Unused import '{name}'.",
                )
            )

    return analysis


def _analyze_js_ts_static(rel_path: str, language: str, source: str, mtime: float, size_bytes: int) -> FileCodeAnalysis:
    analysis = FileCodeAnalysis(
        rel_path=rel_path,
        language=language,
        lines_of_code=len(source.splitlines()),
        mtime=mtime,
        size_bytes=size_bytes,
        duplicate_blocks=_compute_duplicate_blocks(source),
    )

    fn_re = re.compile(r"^\s*(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\(([^)]*)\)")
    arrow_re = re.compile(r"^\s*(?:export\s+)?(?:const|let)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s+)?\(([^)]*)\)\s*=>")
    cls_re = re.compile(r"^\s*(?:export\s+)?class\s+([A-Za-z_$][\w$]*)")
    imp_re = re.compile(r"""^\s*import\s+(.+?)\s+from\s+['"]([^'"]+)['"]""")

    for idx, line in enumerate(source.splitlines(), start=1):
        if m := imp_re.match(line):
            analysis.imports.append(ImportInfo(module=m.group(2), names=[m.group(1).strip()], rel_path=rel_path, line=idx))
        elif m := fn_re.match(line):
            params = [p.strip() for p in m.group(2).split(",") if p.strip()]
            analysis.symbols.append(
                SymbolInfo(
                    name=m.group(1),
                    kind="function",
                    rel_path=rel_path,
                    line=idx,
                    end_line=idx,
                    signature=f"function {m.group(1)}({m.group(2)})",
                    parameters=params,
                )
            )
        elif m := arrow_re.match(line):
            params = [p.strip() for p in m.group(2).split(",") if p.strip()]
            analysis.symbols.append(
                SymbolInfo(
                    name=m.group(1),
                    kind="function",
                    rel_path=rel_path,
                    line=idx,
                    end_line=idx,
                    signature=f"const {m.group(1)} = ({m.group(2)}) =>",
                    parameters=params,
                )
            )
        elif m := cls_re.match(line):
            analysis.symbols.append(
                SymbolInfo(
                    name=m.group(1),
                    kind="class",
                    rel_path=rel_path,
                    line=idx,
                    end_line=idx,
                    signature=f"class {m.group(1)}",
                )
            )

    return analysis


def _analyze_cpp_static(rel_path: str, language: str, source: str, mtime: float, size_bytes: int) -> FileCodeAnalysis:
    analysis = FileCodeAnalysis(
        rel_path=rel_path,
        language=language,
        lines_of_code=len(source.splitlines()),
        mtime=mtime,
        size_bytes=size_bytes,
        duplicate_blocks=_compute_duplicate_blocks(source),
    )

    inc_re = re.compile(r'^\s*#include\s+[<"]([^>"]+)[>"]')
    cls_re = re.compile(r"^\s*(?:class|struct)\s+([A-Za-z_]\w*)")
    fn_re = re.compile(r"^\s*(?:[\w:*&<>]+\s+)+([A-Za-z_]\w*)\s*\(([^;]*)\)\s*(?:const\s*)?\{")

    for idx, line in enumerate(source.splitlines(), start=1):
        if m := inc_re.match(line):
            analysis.imports.append(ImportInfo(module=m.group(1), names=[], rel_path=rel_path, line=idx))
        elif m := cls_re.match(line):
            analysis.symbols.append(
                SymbolInfo(
                    name=m.group(1),
                    kind="class",
                    rel_path=rel_path,
                    line=idx,
                    end_line=idx,
                    signature=f"class/struct {m.group(1)}",
                )
            )
        elif m := fn_re.match(line):
            name = m.group(1)
            if name not in {"if", "for", "while", "switch", "catch"}:
                params = [p.strip() for p in m.group(2).split(",") if p.strip()]
                analysis.symbols.append(
                    SymbolInfo(
                        name=name,
                        kind="function",
                        rel_path=rel_path,
                        line=idx,
                        end_line=idx,
                        signature=f"{name}({m.group(2)})",
                        parameters=params,
                    )
                )

    return analysis


def analyze_codebase(
    index: ProjectIndex,
    *,
    previous: CodebaseAnalysis | None = None,
    max_files: int = DEFAULT_MAX_ANALYZED_FILES,
    max_source_bytes: int = DEFAULT_MAX_SOURCE_BYTES,
    cancel_event: threading.Event | None = None,
) -> CodebaseAnalysis:
    """Perform bounded, incremental static & AST analysis across an indexed project."""
    root = index.project_root
    result = CodebaseAnalysis(project_root=root)

    supported_langs = {
        "Python",
        "JavaScript",
        "TypeScript",
        "React (JSX)",
        "React (TSX)",
        "C",
        "C++",
        "C/C++ Header",
        "C++ Header",
    }

    analyzed_count = 0
    for rel_path, entry in sorted(index.files.items()):
        if cancel_event is not None and cancel_event.is_set():
            result.cancelled = True
            break
        if entry.language not in supported_langs:
            continue
        if analyzed_count >= max_files:
            break

        if previous is not None and rel_path in previous.files:
            prev_file = previous.files[rel_path]
            if prev_file.mtime == entry.mtime and prev_file.size_bytes == entry.size_bytes:
                result.files[rel_path] = prev_file
                analyzed_count += 1
                continue

        source = _read_verified_file(root, rel_path, max_bytes=max_source_bytes)
        if source is None:
            continue

        if entry.language == "Python":
            fa = _analyze_python_ast(rel_path, source, entry.mtime, entry.size_bytes)
        elif entry.language in {"JavaScript", "TypeScript", "React (JSX)", "React (TSX)"}:
            fa = _analyze_js_ts_static(rel_path, entry.language, source, entry.mtime, entry.size_bytes)
        else:
            fa = _analyze_cpp_static(rel_path, entry.language, source, entry.mtime, entry.size_bytes)

        result.files[rel_path] = fa
        analyzed_count += 1

    # Build symbol index, cross-references, call graph, and duplicate code diagnostics
    dup_map: dict[str, list[tuple[str, int]]] = defaultdict(list)
    for rel_path, fa in result.files.items():
        for sym in fa.symbols:
            result.symbol_index.setdefault(sym.name, []).append(sym)
            short_name = sym.name.split(".")[-1]
            if short_name != sym.name:
                result.symbol_index.setdefault(short_name, []).append(sym)
        result.diagnostics.extend(fa.diagnostics)
        for digest, line in fa.duplicate_blocks:
            dup_map[digest].append((rel_path, line))

    for rel_path, fa in result.files.items():
        for callee, line in fa.calls:
            if callee in result.symbol_index:
                result.cross_references.setdefault(callee, []).append((rel_path, line))
                result.call_graph.setdefault(rel_path, [])
                if callee not in result.call_graph[rel_path]:
                    result.call_graph[rel_path].append(callee)

    for digest, locs in dup_map.items():
        if len(locs) > 1:
            first_path, first_line = locs[0]
            second_path, second_line = locs[1]
            result.diagnostics.append(
                DiagnosticFinding(
                    kind="duplicate_code",
                    severity="info",
                    rel_path=second_path,
                    line=second_line,
                    message=f"Duplicated code block (hash {digest[:8]}) also seen at {first_path}:{first_line}.",
                )
            )

    result.analyzed_at = time.time()
    return result


def search_codebase(analysis: CodebaseAnalysis, query: str, limit: int = 10) -> list[str]:
    """Search symbols and diagnostics in CodebaseAnalysis with file and line citations."""
    tokens = [t.lower() for t in re.findall(r"[A-Za-z0-9_]+", query) if len(t) >= 2]
    if not tokens:
        return []

    hits: list[tuple[int, str]] = []
    for sym_name, syms in analysis.symbol_index.items():
        score = sum(1 for t in tokens if t in sym_name.lower())
        if score > 0:
            for s in syms[:3]:
                hits.append(
                    (score + 2, f"[Symbol] `{s.signature}` at `{s.rel_path}:{s.line}` (complexity={s.complexity})")
                )

    for diag in analysis.diagnostics:
        score = sum(1 for t in tokens if t in diag.message.lower() or t in diag.kind.lower())
        if score > 0:
            hits.append(
                (score, f"[{diag.kind}] `{diag.rel_path}:{diag.line}` — {sanitize_untrusted_content(diag.message, 200)}")
            )

    hits.sort(key=lambda x: x[0], reverse=True)
    seen: set[str] = set()
    results: list[str] = []
    for _, text in hits:
        if text not in seen:
            seen.add(text)
            results.append(text)
        if len(results) >= limit:
            break
    return results
