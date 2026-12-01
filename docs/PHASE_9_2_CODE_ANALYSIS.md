# Phase 9.2: Intelligent Code Analysis & Understanding

Extends `src/friday/workspace/` with `code_analyzer.py`:
- Python AST parsing (no `eval`/`exec`) for symbols, signatures, complexity, unused imports, and potential bugs.
- Static regex/line analysis for JavaScript, TypeScript, React, and C/C++.
- Cross-file symbol references, static call graph, duplicate code detection, and natural-language codebase search with `file:line` citations.
- `O_NOFOLLOW` + `fstat` TOCTOU-hardened file reads and incremental caching.
- Integrated into `WorkspaceIntelligence`, `ActionRegistry` (`analyze_code`, `search_code`), and `cli.py` (`--analyze-code`, `--search-code`).
