# Phase 9.3: Debugging & Error Resolution

Extends `src/friday/workspace/` with `debugger.py`:
- Read-only analysis of Python tracebacks, Pytest failures, JS/TS/Node.js errors, C/C++ compiler/linker errors, and dependency/import errors.
- Credential/token redaction (`sanitize_error_log`) and bounded log parsing (`16,000` chars).
- Cross-file frame correlation with Phase 9.2 `CodebaseAnalysis`.
- Ranked causes (`confirmed`, `probable`, `unverified`) with suggested fixes and non-executed verification commands.
- Integrated into `WorkspaceIntelligence`, `ActionRegistry` (`debug_error`), and `cli.py` (`--debug-log`).
