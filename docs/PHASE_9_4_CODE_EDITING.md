# Phase 9.4: Controlled Code Generation & Editing

Extends `src/friday/workspace/` with `code_editor.py`:
- Workflow: `Understand -> Generate -> Validate -> Preview -> Approve -> Apply -> Verify`.
- Syntax validation via `ast.parse` / `json.loads` without executing generated code.
- Hash-bound `EditApproval` (target path, original SHA-256, proposed SHA-256) and `EditConflictError` on stale/conflicting files.
- Transactional multi-file editing with versioned backups (`backups/`) and `rollback_transaction`.
- Direct writes strictly confined to FRIDAY workspace; external projects receive `.patch` proposals in `patches/`.
- Integrated into `ActionRegistry` (`propose_code_edit`) and `cli.py` (`--generate-code`).
