# Changelog

All notable changes to **Friday** are documented in this file.

## [Phase 10 M2]: Final Product Acceptance
- **Docs:** Added `docs/phase_10_m2_final_acceptance.md` with the automated verification matrix, area-by-area verification (natural conversation/contextual memory, Hannah speech quality/latency/interruption/continuous listening, desktop automation/workflows/OCR/document intelligence, autonomous planning/execution/proactive assistance, offline recovery/quotas/confirmations/privacy, installation/startup/shutdown/extended-session stability), the operator-controlled physical acceptance procedure (pending), the VoiceOS comparison (unverified where not executed), release notes, installation instructions, and final evidence.
- **Validation:** Full offline regression 6022 passed / 19 skipped / 0 failed (6041 collected, 205.68 s); focused suites 43 (acceptance), 189 (isolation + conversation), 210 (privacy and isolation), 178 (voice intelligence and memory) passed; ruff, ruff delta, compileall, bandit, publication scan, and pip-audit clean.

## [Phase 10 M1]: Product Polish and Installation Experience
- **Startup (`src/friday/app.py`):** Added a truthful `[Connectivity: ...]` startup indicator derived from the assessed startup connectivity status; startup output now shows the animation, `Friday is ready.`, and the indicator.
- **Audio State Surface (`src/friday/audio/lifecycle.py`, `src/friday/app.py`):** Added lifecycle observer support (`add_observer`/`remove_observer`) and surfaced pipeline states (`[Listening]`, `[Transcribing]`, `[Thinking]`, `[Speaking]`, `[Recovering]`, `[Idle]`, `[Standby]`, `[Interrupted]`) on the terminal from real state transitions only.
- **Mic Fallback Message (`src/friday/app.py`):** Corrected the recovery-budget message to the truthful `[Microphone unavailable for this turn; type to continue.]`.
- **Help Accuracy (`src/friday/cli.py`):** Corrected `--mode`, `--speak`, `--benchmark-tts`, `--test-tts`, `--check-connectivity`, and `--owner-voice` help texts.
- **Install/Dependency Sync:** `pyproject.toml` now declares `faster-whisper` and `sherpa-onnx`; `scripts/install.sh` installs the `audio` extra and creates `.env` from `.env.example` on first run.
- **Docs:** Added `docs/TROUBLESHOOTING.md` and `docs/phase_10_m1_product_polish_runbook.md`.
- **Dry-Run Fix:** `scripts/interactive_dry_run_10_turns.py` and `scripts/benchmark_phase02.py` now assert the current truthful startup output and connectivity indicator.
- **Tests:** Added `tests/test_phase10_m1_polish.py`.

## [Maintenance]: Speech Recognition, Response Latency & Startup Animation (PR #138)
- **STT Error Propagation (`src/friday/audio/stt.py`):** Added `error: Optional[str] = None` to `TranscriptionResult` and returned `text=""` with `error` set when no local STT engine is configured, preventing diagnostic strings from being treated as user speech.
- **Voice Speech Buffering & Startup Animation (`src/friday/app.py`):** Accumulated active speech chunks into `speech_buffer` so `transcribe_pcm16` receives the full utterance, handled `res.error` cleanly, and cleared `Starting Friday...` with `\r\033[2K` before printing `friday is online!`.
- **Benchmarks (`qwen2.5:3b`, 20 samples):** TTFT median `0.169s` (p95 `0.23s`, max `0.243s`), total median `2.881s` (p95 `21.711s`, max `21.774s`), `11.25 MB` RSS.
- **Validation:** 1,476 passing tests in `pytest -q`, including `tests/test_stt_and_startup_fixes.py`.

## [Maintenance]: Functional Reliability & Bug Fixes
- **System Monitor (`src/friday/plugins/system_monitor.py`):** Fixed word-boundary matching (`\b(?:system status|cpu|ram|disk)\b`) so `"programming"` no longer triggers `ram`, and fixed RAM GB calculation (`(ram.total - ram.available) / 1024**3` with `:.1f` formatting) to match `ram.percent`.
- **Intent Routing (`src/friday/llm_router.py`):** Added early `parse_memory_command` guard so memory statements (`remember that ...`) never route to reminders or folder creation.
- **Startup Animation (`src/friday/app.py`):** Preserved both `Starting Friday...` and `friday is online!` lines visibly after animation completes.
- **Validation:** Added 304 tests (including 300 parameterized scenarios) in `tests/test_functional_reliability.py`.

## [Phase 10.6]: Proactive Intelligence Security & Integration Audit
- **AppleScript Injection Hardening (`src/friday/proactive/background_service.py`):** Escaped quotes, backslashes, and newlines in `NotificationService.send()` before passing strings to `osascript`.
- **End-to-End & 200-Scenario Audit (`tests/test_phase_10_6_audit.py`):** Verified complete 14-step proactive workflow across Phases 10.1–10.5, AppleScript escaping, and 200 security/privacy/integration scenarios (1,170 total passing tests).
- **Performance Measured (Apple M1):** `3.09 ms` Phase 10 E2E latency (schedule + context + routine), `95.3 MB` RSS.

## [Phase 10.5]: Background Intelligence & Notifications
- **Background Scheduler & Notifications (`src/friday/proactive/background_service.py`):** Added `BackgroundSchedulerService` (disabled by default), `SingleInstanceLock` (`fcntl.flock`), `NotificationService` (quiet hours, cooldowns, duplicate suppression, sensitive content masking by default), and `build_launch_agent_plist` / `save_launch_agent_template` (user-level LaunchAgent template confined to FRIDAY workspace).
- **ActionRegistry & CLI Integration:** Added `background_service_status` action and `--bg-status` / `--bg-plist` CLI flags.
- **Validation:** Added 43 tests (including 40 parameterized scenarios) in `tests/test_background_service.py` (968 total passing tests).

## [Phase 10.4]: Personalized Routines & Automated Workflows
- **Personalized Routines (`src/friday/proactive/routines.py`):** Added `RoutineManager`, `RoutineDefinition`, `RoutineStep`, `RoutineApproval` (single-use, hash-bound, thread-safe), and 7 built-in templates (`morning_briefing`, `developer_routine`, `study_routine`, `focus_routine`, `night_routine`, `daily_progress_review`, `system_health_check`).
- **Multi-Step Execution & Security:** Supports dependency ordering (`depends_on`), conditional steps (`condition_key`), bounded retries, pause/resume/emergency stop, and private-session blocking.
- **ActionRegistry & CLI Integration:** Added `list_routines` action and `--run-routine` CLI flag.
- **Validation:** Added 43 tests (including 40 parameterized scenarios) in `tests/test_routines.py` (925 total passing tests).

## [Phase 10.3]: Contextual Awareness & Intelligent Suggestions
- **Local IANA Timezone Detection (`src/friday/proactive/reminders.py`):** Added `detect_local_timezone()` (reads `TZ` or `/etc/localtime` symlink, e.g., `Asia/Kolkata`) and defaulted `parse_schedule_text` / `propose_reminder` to the local timezone instead of UTC.
- **Contextual Awareness Engine (`src/friday/proactive/context_engine.py`):** Added `ContextEngine` (disabled by default, advisory-only `Suggestion` objects) for overdue tasks, schedule conflicts, authorized project continuation, and conversation continuation, with cooldowns, quiet hours, dismissal/feedback, and private-session / disabled-memory enforcement.
- **ActionRegistry Integration:** Added `context_suggestions_status` action.
- **Validation:** Added 44 tests (including 40 parameterized scenarios) in `tests/test_contextual_suggestions.py` (882 total passing tests).

## [Phase 10.2]: Reminders, Scheduling & Task Management
- **Reminders & Scheduling (`src/friday/proactive/reminders.py`):** Added deterministic English, Hindi, and Hinglish date/time parsing (`parse_schedule_text`), ambiguous-date clarification, `DAILY`/`WEEKLY`/`MONTHLY` recurrence, `ReminderService` (propose, confirm, snooze, complete, today/tomorrow/upcoming/overdue summaries, duplicate-free delivery).
- **Workspace DB Confinement Audit:** Confined `FRIDAY_PROACTIVE_DB` to `get_workspace_path("proactive")` in production (`store.py`) and blocked private-session reminder persistence.
- **ActionRegistry & CLI Integration:** Added `parse_reminder` action and `--parse-reminder` CLI flag.
- **Validation:** Added 44 tests (including 40 parameterized scenarios) in `tests/test_reminders_scheduling.py`.

## [Phase 10.1]: Proactive Intelligence Foundation
- **Proactive Intelligence Package (`src/friday/proactive/`):** Added `models.py`, `store.py` (SQLite persistence inside FRIDAY workspace), and `manager.py` (`ProactiveManager`).
- **Security & Lifecycle:** Disabled by default (`enabled=False`), requires single-use hash-bound `TaskApproval`, supports global pause/resume/emergency stop, bounded queue (`max_queue_size=200`), timezone-aware scheduling, restart recovery (`MISSED`/`EXPIRED`), and execution history.
- **ActionRegistry & CLI Integration:** Added `proactive_status` action and `--proactive-status` CLI flag.
- **Validation:** Added 43 tests (including 40 parameterized scenarios) in `tests/test_proactive_foundation.py`.

## [Phase 9.7]: Developer Security & Integration Audit
- **Concurrent Approval Hardening:** Added `threading.Lock` to `GitApproval` and `CommandApproval` consumption in `git_github.py` and `terminal_runner.py` to prevent concurrent single-use token replay.
- **End-to-End & 200-Scenario Audit (`tests/test_phase_9_7_audit.py`):** Verified complete 13-step developer workflow across Phases 9.1–9.6, concurrent approval rejection, and 200 security/privacy/integration scenarios (751 total passing tests).
- **Performance Measured (Apple M1):** `419.3 ms` project indexing (238 files), `3307.6 ms` AST/static code analysis (1248 symbols), `37.5 MB` process RSS.

## [Phase 9.6]: Safe Terminal & Development Workflows
- **Typed Terminal Runner (`src/friday/workspace/terminal_runner.py`):** Added `validate_command` (`shell=False`, allowlisted executables, blocked shell chaining/substitution/privilege escalation), `build_sanitized_env` (strips inherited secrets), `approve_command` (single-use, hash-bound), `execute_approved_command` (bounded output, timeout, cancellation, process-tree `SIGKILL` cleanup, automatic Phase 9.3 failure diagnosis), and `plan_dev_workflow`.
- **Workspace Confinement:** Executable workflows are restricted to authorized FRIDAY workspace projects; external projects receive read-only manual command suggestions.
- **ActionRegistry & CLI Integration:** Added `plan_dev_workflow` action and `--plan-workflow` CLI flag.
- **Validation:** Added 43 tests (including 40 parameterized scenarios) in `tests/test_terminal_workflows.py` (549 total passing tests).

## [Phase 9.5]: Git & GitHub Development Integration
- **Controlled Git & GitHub Integration (`src/friday/workspace/git_github.py`):** Added read-only Git status, bounded commit history, sanitized diff inspection, commit message suggestions, GitHub repository inspection (explicitly network-gated), PR description generation, and GitHub Actions CI failure diagnosis.
- **Single-Use Approvals & Secret Scanning:** Added `GitApproval` (bound to repo, branch, operation, content hash), `scan_for_secrets`, and permanent blocks on force-push, hard reset, rebase, auto-merge, and direct main pushes.
- **ActionRegistry & CLI Integration:** Added `git_status_workspace` action and `--git-status` CLI flag.
- **Validation:** Added 44 tests (including 40 parameterized scenarios) in `tests/test_git_github.py` (506 total passing tests).

## [Phase 9.4]: Controlled Code Generation & Editing
- **Controlled Code Editor (`src/friday/workspace/code_editor.py`):** Added `create_edit_proposal`, `approve_proposal`, `apply_approved_edits`, `rollback_transaction`, `save_external_patch_proposal`, `validate_generated_syntax`, and `generate_code_proposal`.
- **Hash-Bound Approval & Conflict Detection:** Approvals are bound to exact target path, original SHA-256, and proposed SHA-256; external modifications trigger `EditConflictError` before any write.
- **Workspace Confinement & Transactional Rollback:** Direct writes are strictly confined to FRIDAY's authorized workspace with versioned backups in `backups/`; external projects receive `.patch` proposals in `patches/`.
- **ActionRegistry & CLI Integration:** Added `propose_code_edit` action and `--generate-code` CLI flag.
- **Validation:** Added 44 tests (including 40 parameterized scenarios) in `tests/test_code_editor.py` (462 total passing tests).

## [Phase 9.3]: Debugging & Error Resolution
- **Read-Only Error & Traceback Analyzer (`src/friday/workspace/debugger.py`):** Added Python traceback, Pytest failure, JS/TS/Node.js, C/C++ compiler/linker, and dependency/import error diagnosis.
- **Cross-File Correlation & Ranked Causes:** Correlates stack frames with Phase 9.2 `CodebaseAnalysis` and ranks causes as `confirmed`, `probable`, or `unverified` with suggested fixes and non-executed verification commands.
- **Credential Redaction & Privacy:** Redacts API keys, tokens, Bearer headers, and `PrivacyGuard` strings from untrusted error logs; saves debug reports exclusively inside FRIDAY's `reports/` workspace.
- **ActionRegistry & CLI Integration:** Added `debug_error` action and `--debug-log` CLI flag.
- **Validation:** Added 45 tests (including 40 parameterized scenarios) in `tests/test_debugger.py` (418 total passing tests).

## [Phase 9.2]: Intelligent Code Analysis & Understanding
- **AST & Static Code Analyzer (`src/friday/workspace/code_analyzer.py`):** Added Python AST analysis (functions, async functions, classes, methods, signatures, parameters, return annotations, docstrings, McCabe cyclomatic complexity, unused imports, bare `except:`, mutable defaults, tuple `assert`, syntax error handling) and safe static analysis for JS/TS/React and C/C++.
- **Cross-File References, Call Graph & Duplicate Detection:** Added project-wide `symbol_index`, `cross_references`, `call_graph`, and 5-line normalized duplicate block detection with file:line citations.
- **Natural-Language Code Search & TOCTOU Hardening:** Added `search_codebase` and `O_NOFOLLOW` + `fstat` revalidation before reading source files.
- **ActionRegistry & CLI Integration:** Added `analyze_code` and `search_code` actions and `--analyze-code` / `--search-code` CLI flags.
- **Validation:** Added 47 tests (including 40 parameterized scenarios) in `tests/test_code_analysis.py` (373 total passing tests).

## [Phase 9.1]: Developer Workspace & Project Understanding
- **Modular Developer Workspace Package (`src/friday/workspace/`):** Added `security.py`, `scanner.py`, `analyzer.py`, and `intelligence.py` for read-only developer project understanding.
- **Scoped Read-Only Authorization & Privacy:** Implemented explicit project authorization (`WorkspaceAuthorizer`), fail-closed access control, `PrivacyGuard` integration, symlink/hardlink/traversal blocking, and exclusion of `.env`, keys, binaries, `node_modules`, `venv`, and `.git` internals.
- **Bounded Incremental Indexing:** Added bounded scanning (`max_files=2000`, `max_depth=8`, `max_file_size_bytes=512KB`), cancellation support, and incremental index refresh for Apple M1 (8 GB RAM).
- **Deterministic Project Analysis:** Added language/framework detection (Python/Django/FastAPI/Flask/Pytest, JS/TS/React/Next.js/Vite/Tailwind, HTML/CSS, C/C++/CMake/Make), dependency manifest parsing (`requirements.txt`, `pyproject.toml`, `package.json`), entrypoint identification, README excerpting, and read-only Git metadata.
- **ActionRegistry, Router & CLI Integration:** Registered `authorize_workspace`, `analyze_workspace`, `query_workspace`, and `list_workspaces`, and added `--analyze-project`, `--ask-project`, and `--save-project-report` CLI flags.
- **Validation:** Added 53 tests (including 40 parameterized validation scenarios) in `tests/test_developer_workspace.py`.

## [Phase 8, Phase 8.8.1]: Restore Original Appearance & Personality
- **Original Startup Animation Restored:** Replaced all banners and mode indicator text with the user's exact original typing animation (`Starting Friday...` at 0.1s character delay) followed by `print("friday is online!")`, clean greeting, and `admin:` prompt across both `friday` and `friday m`. Removed mode indicators, version strings, and external connectivity banners from the startup sequence.
- **Original Conversational System Prompt Restored:** Restored the exact original personality prompt verbatim in `src/friday/personality/prompts.py` (female AI assistant named Friday, witty, friendly, Jarvis-like, Hinglish understanding, natural tone, occasional "sir").
- **Local Ollama Model Default Corrected:** Resolved terminal Ollama 404 client warnings by updating the default model in `src/friday/llm_router.py` from `"llama3.2"` to the locally installed `"qwen2.5:3b"`.
- **Early Terminal Diagnostic Silencing:** Added early `configure_logging()` invocation at the entry of `src/friday/cli.py:main()` prior to argument parsing, ensuring zero technical warnings or HTTP errors leak to the interactive terminal.
- **Secret Scanning Alert #1 Remediation:** Resolved GitHub secret scanning alert #1 (detected synthetic Google API key shape in test fixtures) by replacing hardcoded credential test strings in `tests/test_phase_8_8_interactive.py` with dynamic synthetic generators assembled at test runtime. Audited repository to ensure zero actual credentials exist in source, documentation, or git history.
- **Regression Tests & Dry Run Validation:** Updated `tests/test_personality.py` to match the restored prompt verbatim. All 271 unit and integration regression tests passing cleanly. Performed 10-turn real interactive dry run validating clean terminal output and authentic conversational tone.

## [Phase 8, Phase 8.8]: Interactive Experience & Runtime Stabilization
- **Clean Terminal Output & Diagnostic Redirection:** Updated `src/friday/logger.py` to route all technical logs, warnings, 404 client errors, and stack traces to rotating local log files (`src/friday/friday.log`, 5MB max, 3 backups) with secrets redaction (`_RedactingFormatter`) scrubbing Groq, Gemini, GitHub tokens, Bearer auth, and Telegram bot keys. Provided `--debug` and `--verbose` (`-v`) flags for diagnostics. Private mode completely suppresses disk persistence.
- **Local Ollama Reliability & Privacy Enforcement:** Fixed `/api/chat` routing and refactored conversation summarization in `src/friday/memory/memory_manager.py` to prefer local Ollama (`qwen2.5:3b`) without automatic unapproved cloud fallbacks. Local conversational memory is strictly preserved on-device.
- **Automatic Hybrid Intelligence Default:** Made automatic hybrid mode default on `friday` and `friday m` interactive activations. Deterministic local tools and Ollama handle offline queries; external capabilities execute when authorized and online. Added 3-second result caching for on-demand socket connectivity checks without polling, and hardware Wi-Fi/Ethernet presence detection (`has_local_network_interface()`).
- **Startup Appearance & Greeting:** Restored interactive typing animation (`Starting Friday...`), adaptive connectivity indicator (`friday is online!` / `friday is offline! [Mode: hybrid]`), welcoming greeting, and clean `admin:` prompt.
- **Deterministic Voice Commands:** Integrated natural voice commands directly into interactive terminal loop (`"voice mode"`, `"enable voice"`, `"disable voice"`, `"say hello"`, `"say [text]"`, `"speak [text]"`, `"start listening"`, `"stop listening"`), preserving Hinata voice profile (`hinata_voice.npy`) and Kokoro-82M ONNX locked at 1.14x speed.
- **Capability Router & macOS Control Integration:** Seamlessly wired interactive loop to `UnifiedCapabilityRouter` and `ActionRegistry`. Math queries execute deterministically via AST `SafeCalculator`, RAM and hardware telemetry route to `SystemMonitorPlugin` / macOS actions, and multiline pasted commands are sanitized.
- **Dry Runs, Benchmarks & Regression Suite:** Executed 30-turn interactive dry run suite (`scripts/manual_dry_run_30_turns.py`) with 0 leaked diagnostics and bounded memory RSS (32.66 MB vs 150MB limit). Added 14 comprehensive unit tests in `tests/test_phase_8_8_interactive.py`, passing all 271 pytest regression tests cleanly.


## [Phase 8, Milestone 8.7]: Online Security, Optimization & Integration Audit
- **Network Security & Payload-Bound Authorization:** Hardened `src/friday/network/gateway.py` with payload SHA-256 bound `NetworkAuthorization` (`payload_hash`), atomic single-use nonce consumption, replay defense, destination DNS rebinding checks, TLS-only enforcement, and 2MB response ceilings.
- **Academic Paper Exact-Title Ranking:** Hardened `src/friday/network/realtime.py` with exact normalized title precedence (`_rank_key`), ensuring landmark papers such as "Attention Is All You Need" (Vaswani et al., 2017) rank first ahead of derivative works.
- **AST Mathematical Calculator Security:** Hardened `src/friday/plugins/framework.py` with strict defensive bounds (`MAX_AST_NODES = 100`, `MAX_AST_DEPTH = 20`, `MAX_NUMERIC_DIGITS = 1000`, character length <= 2000, safe exponentiation caps).
- **Controlled Browser Architecture & Isolation:** Audited `src/friday/browser/engine.py` confirming ephemeral directory sandboxing (`/tmp/friday_browser_XXXXXX`), zero personal profile coupling (Brave, Chrome, Safari), and explicit disabling of unverified live browser engines in favor of secure gateway-mediated DOM access.
- **Privacy & Prompt Injection Defense:** Verified `PrivacyGuard` permanent protection of `~/Desktop/me and she/` across symlinks and hardlinks, and verified structural framing of all external content via `UntrustedExternalData`.
- **Apple Silicon M1 Optimization:** Profiled sub-millisecond capability routing (< 0.02ms avg), bounded process-tree memory RSS (< 40MB vs 150MB ceiling), and 30-turn multi-capability stress runs.
- **Comprehensive 200-Scenario Audit Suite:** Implemented and passed all 200 validation scenarios across 9 categories in `scripts/milestone_8_7_audit.py` (200/200 passed) and all 257 unit/integration regression tests in `tests/`.
- **Phase 8 Final Architecture Report:** Published comprehensive audit documentation in `docs/phase_8_final_audit.md`.

## [Phase 8, Milestone 8.6]: Hybrid Online/Offline Intelligence
- **Unified Capability Router:** Implemented `src/friday/core/router.py` with multi-dimensional classification (intent, capability, freshness, network, privacy, resource tier, authorization) and sub-millisecond decision latency (< 0.1ms).
- **Four Runtime Operating Modes:** Updated `src/friday/runtime_mode.py` supporting `offline` (default, 0 external network), `online`, `hybrid` (previews external requests and prompts for approval), and `private` (0 external network, 0 persistence, 0 disk caching, loopback Ollama allowed).
- **Circuit Breaker & Connectivity:** Implemented `src/friday/network/circuit.py` providing on-demand socket connectivity checks (zero background polling) and service-level circuit breakers (`CLOSED`, `OPEN`, `HALF_OPEN`) with cooldowns.
- **Public Information Cache:** Implemented `src/friday/network/cache.py` with bounded in-memory LRU/TTL caching of non-sensitive public web/API data, strict sensitivity filters, source URL attribution, and freshness classification (`CURRENT`, `CACHED`, `STALE`, `LOCALLY_INFERRED`, `UNAVAILABLE`).
- **AST Calculator Hardening:** Added strict AST complexity bounds (`MAX_AST_NODES = 100`, `MAX_AST_DEPTH = 20`, `MAX_NUMERIC_DIGITS = 1000`) and power attack defenses.
- **ActionRegistry, CLI & Intent Routing:** Registered 5 actions (`inspect_route`, `preview_capability`, `provider_availability`, `inspect_cache`, `clear_cache`), CLI flags (`--mode hybrid`, `--inspect-route`, `--preview-capability`, `--provider-availability`, `--inspect-cache`, `--clear-cache`), and English/Hinglish intent routing (`"work offline"`, `"switch to hybrid"`, `"cache dikhao"`, `"cache saaf karo"`).
- **Validation Suite:** Implemented 120-scenario validation suite in `scripts/milestone_8_6_validation.py` (120/120 passed) and unit tests in `tests/test_hybrid_intelligence.py` (257 total pytest tests passing).

## [Phase 8, Milestone 8.5]: Plugin Framework & External API Integration
- **Modular Plugin Framework:** Implemented `src/friday/plugins/framework.py` with typed `PluginManifest` schema validation, semantic versioning, risk-level permission declarations, crash-isolated lazy execution (`initialize()`, `execute()`, `cleanup()`), and health monitoring.
- **External API Adapter Layer:** Implemented `src/friday/network/api_adapter.py` providing HTTPS-only enforcement, integration with `NetworkGateway` (SSRF defenses, DNS validation, 2MB payload ceiling), scoped credential lookups via `CredentialProvider`, and normalized JSON responses.
- **Built-in First-Party Plugins:** Delivered 8 curated plugins (`src/friday/plugins/builtin/`):
  - `github`: Read-only public repository inspection (metadata, issues, releases).
  - `weather`: Public, keyless weather conditions via Open-Meteo.
  - `academic_research`: Scholarly preprint and paper searches via Crossref and arXiv.
  - `currency_exchange`: Exchange rate conversions via ECB / Frankfurter API.
  - `web_intelligence`: Unified search, site reader, and research synthesis.
  - `system_monitor`: Local macOS hardware metrics, CPU/RAM/disk via `psutil`.
  - `workspace_manager`: Safe inspection and listing of authorized `~/Desktop/friday workspace/`.
  - `calculator`: Safe AST mathematical expression evaluator blocking code execution (`eval`/`exec`).
- **ActionRegistry, CLI & Intent Routing:** Registered 6 plugin actions (`list_plugins`, `plugin_info`, `enable_plugin`, `disable_plugin`, `plugin_health`, `run_plugin`), CLI flags (`--list-plugins`, `--plugin-info`, `--enable-plugin`, `--disable-plugin`, `--plugin-health`, `--run-plugin`, `--plugin-arg`), and English/Hinglish intent routing.
- **Validation Suite:** Created and passed 120-scenario validation suite in `scripts/milestone_8_5_validation.py` (123/123 passed) and 5 unit tests in `tests/test_plugin_framework.py` (252 total pytest tests passing).

## [Unreleased] - Maintenance: Permanent CLI Import & Launcher Stabilization
- **Absolute Package Namespace Migration:** Replaced all 87+ fragile unanchored imports across 34 files in `src/friday` and all test modules with absolute `friday.<module>` imports (`friday.brain`, `friday.commands`, `friday.personality`, `friday.macos`, `friday.network`, `friday.memory`, etc.).
- **Setuptools & pyproject.toml Package Finding:** Configured `pyproject.toml` package finding explicitly (`[tool.setuptools.packages.find] where = ["src"] include = ["friday*"]`), making editable installs work out of the box without manual `.pth` hacks.
- **Global Launcher Hardening:** Hardened `/usr/local/bin/friday` and `scripts/install.sh` to enforce absolute paths to the project virtual environment Python and `main.py` entrypoint, guaranteeing execution regardless of working directory or shell activation status.
- **Cross-Directory Execution Tests:** Added comprehensive regression tests in `tests/test_cli_launcher_regression.py` testing `--version`, `-h`, and `m` activations across home directory (`~`), workspace (`~/Desktop/friday workspace`), project root, and arbitrary temp directories (`/tmp`).
- **Test Isolation Hardening:** Scoped streaming mock fixtures in `tests/test_streaming.py` to prevent global `sys.modules` pollution across test suites.

## [Phase 8, Milestone 8.4]: Controlled Browser Automation
- **Controlled Browser Engine:** Implemented `src/friday/browser/engine.py` supporting ephemeral profile directories (`/tmp/friday_browser_XXXXXX`), zero profile/cookie/history coupling with personal browsers, tab bounds (max 5 tabs), semantic accessible DOM element discovery, navigation, clicking, typing, scrolling, and downloads.
- **Browser Security & Prompt-Injection Defense:** Implemented `src/friday/browser/security.py` enforcing NetworkGateway destination validation, blocking unsafe schemes (`file://`, `chrome://`, `about:`, `javascript:`), SSRF destinations (loopback, RFC1918, link-local, cloud metadata), sensitive input field typing (passwords, tokens, cards), and prompt-injection detection.
- **ActionRegistry, CLI & Multilingual Routing:** Registered 9 browser actions (`browser_launch`, `browser_close`, `browser_navigate`, `browser_read_page`, `browser_click`, `browser_type`, `browser_scroll`, `browser_tabs`, `browser_download`), added CLI flags, and English/Hindi/Hinglish intent routing.
- **Testing & Benchmarks:** Added 120-scenario validation suite in `scripts/milestone_8_4_validation.py` (120/120 passed) and unit tests in `tests/test_controlled_browser.py` (245 total pytest tests passing).

## [Phase 8, Milestone 8.3]: Intelligent Web Research & Real-Time Information
- **Intelligent Web Research Engine:** Implemented `src/friday/network/research.py` with multi-query topic decomposition, bounded multi-source retrieval (quick=3, standard=5, deep=10 sources), syndicated duplicate detection via SHA256 content hashing, and bounded research session history.
- **Evidence & Contradiction Verification:** Structured `EvidenceItem` tracking claim-level source URLs, canonical titles, confidence scores, and direct quotation verification; added contradiction detection across divergent reporting.
- **Real-Time Information Adapters:** Implemented `src/friday/network/realtime.py` providing public, keyless adapters for Open-Meteo weather forecasts (`api.open-meteo.com`), Frankfurter currency exchange rates (`api.frankfurter.dev`), and Crossref academic paper discovery (`api.crossref.org`).
- **ActionRegistry, Router & CLI:** Registered 6 new actions (`research_topic`, `get_weather`, `get_news`, `find_papers`, `get_exchange_rate`, `fact_check`), mapped natural language routing intents, and added CLI flags (`--research`, `--research-depth`, `--weather`, `--news`, `--find-papers`, `--exchange-rate`, `--fact-check`).
- **Network Gateway Hardening:** Added `api.open-meteo.com`, `api.crossref.org`, `export.arxiv.org`, and `api.frankfurter.dev` to allowlisted domains with dedicated capabilities (`research`, `weather`, `news`, `papers`, `market`).
- **Validation & Test Suite:** Added 100-scenario validation suite in `scripts/milestone_8_3_validation.py` (100/100 passed) and unit tests in `tests/test_intelligent_research.py` (237 total pytest tests passing).

## [Phase 8, Milestone 8.2]: Web Search & Website Understanding
- **Modular Web Search Engine:** Implemented `src/friday/network/search.py` supporting DuckDuckGo HTML search (default, zero credentials required, free, privacy-friendly) and Brave Search API (fallback), with duplicate URL removal, relevance ranking, and publication date detection.
- **Website Understanding Engine:** Implemented `src/friday/network/website.py` using BeautifulSoup4 for clean static HTML extraction (title, meta description, H1-H6 headings, paragraphs, tables, lists) and automatic removal of ads, scripts, styles, iframes, and navbars.
- **Local Intelligence Integration:** Integrated local Ollama `qwen2.5:3b` for in-context website summarization and grounded Q&A with mandatory source URL citations.
- **Workspace Confinement:** Confined all website exports (`.txt`, `.md`, `.json`) strictly to `~/Desktop/friday workspace/exports/`.
- **ActionRegistry, CLI & Intent Routing:** Registered 5 actions (`web_search`, `read_url`, `summarize_url`, `ask_url`, `export_website`), added CLI flags (`--web-search`, `--read-url`, `--summarize-url`, `--ask-url`, `--export-website`), and English/Hindi/Hinglish intent routing.
- **Network Gateway Hardening:** Added dynamic domain authorization, allowlisted DuckDuckGo, Brave, Wikipedia, and Python documentation domains, and maintained single-hop redirect and SSRF validation.
- **Tests & Validation:** Added 5 unit tests in `tests/test_web_search_understanding.py` (223 passing tests total) and 80-scenario validation suite in `scripts/milestone_8_2_validation.py` (80/80 passed).

## [Phase 8, Milestone 8.1]: Network Foundation & Online Permission Gateway
- **Centralized Network Gateway:** Implemented `src/friday/network/gateway.py` with typed request/response/error models, 32-hex cryptographic authorization tokens, domain/capability allowlists, rate limiting, bounded retries with exponential backoff, timeouts, cancellation, and 2MB max response-size enforcement.
- **SSRF & Destination Security:** Enforced HTTPS-only, port 443, pre-connect DNS resolution blocking private/loopback/link-local/reserved IPv4 & IPv6 addresses, single-hop redirect validation, and `trust_env = False` proxy bypass protection.
- **Consolidated Operating Modes:** Updated `src/friday/runtime_mode.py` with `offline` (default), `online`, and `private` modes while keeping local Ollama loopback independent.
- **Secure Credential Provider:** Added `src/friday/network/credentials.py` supporting scoped environment variables and macOS Keychain lookups without enumerating entries or logging secrets.
- **Untrusted External Data Boundary:** Added `UntrustedExternalData` structural framing (`trusted=False`, `execution_allowed=False`).
- **ActionRegistry, Router & CLI:** Registered 7 network actions, added English/Hindi/Hinglish intent routing, added `--network-status`, `--network-permissions`, `--check-connectivity`, `--network-diagnostics`, `--preview-request`, `--cancel-request`, and preserved `friday m` activation.
- **Validation & Tests:** Added 8 unit tests in `tests/test_network_gateway.py` (218 total pytest tests passing) and 80-scenario validation suite in `scripts/milestone_8_1_validation.py` (80/80 passed).

## [Phase 7, Milestone 7.5]: Vision Privacy, Redaction & Real-World Validation
- **Sensitive Data Redaction Engine:** Implemented modular multi-entity redaction (`src/friday/macos/redaction.py`) detecting API keys (OpenAI, GitHub, Anthropic, AWS), cryptographic PEM private keys, Luhn-verified financial payment cards, emails, phone numbers, file paths, sensitive URL query parameters, and private chat titles.
- **Visual Bounding Box Masking:** Added Swift CoreGraphics (`CGContextFillRect`) and Pillow image masking supporting solid black, blur, and redaction bar styles, saving exclusively to `~/Desktop/friday workspace/exports/` without mutating source files.
- **Cryptographic Capture Authorization Hardening:** Enhanced `SingleUseCaptureAuthorization` with 32-hex cryptographic tokens (`secrets.token_hex(16)`), explicit binding to capture mode, display target, and geometry coordinates, atomic consumption (`consume()`), and automatic expiration timeouts.
- **Multi-Link & Hard-Link Inode Protection:** Hardened `privacy_guard.py` to audit `st_nlink > 1` and cross-reference inode/device numbers against blocked roots, preventing hard-link attacks against protected personal directories.
- **Exact Decimal Financial Arithmetic:** Integrated Python `Decimal` arithmetic (`ROUND_HALF_UP`) into `document_intelligence.py` for receipt, tax, and discount totals, with multi-currency refusal and calculation error reporting.
- **Untrusted Document Containment:** Enforced markdown quoting, prompt-injection scanners, and read-only inference paths for untrusted document data.
- **Ephemeral Private Mode (`FRIDAY_MODE=private`):** Verified strictly in-memory execution, zero disk exports or audit trails, and loopback-only network isolation.
- **ActionRegistry, CLI & Intent Routing:** Registered `redact_text` and `redact_image`. Added CLI flags (`--redact-text`, `--mask-style`, `--audit-vision-privacy`) with English and Hinglish intent classification.
- **Validation Suite:** Created `scripts/milestone_7_5_validation.py` executing 100 comprehensive validation scenarios across 8 security categories with 100% pass rate.
- **Full Pytest Regression Suite:** Preserved all 202 existing tests and added 8 new unit tests in `tests/test_vision_privacy_redaction.py` for a total of 210 passing tests.
- **Voice Preservation:** Maintained approved Hinata neural voice embedding (`hinata_voice.npy`) at locked 1.14x speaking speed.

## [Phase 7, Milestone 7.4]: Visual Document Understanding
- **Document Intelligence Engine:** Implemented modular document intelligence engine (`src/friday/macos/document_intelligence.py` & `src/friday/macos/bin/friday_pdf_extract.swift`) supporting digital PDFs, scanned PDFs, images (PNG, JPEG), TXT, Markdown, CSV, and DOCX.
- **Dual Extraction Strategy:** High-performance native text extraction via CoreGraphics/PDFKit (~10-30ms per page) falling back to page-by-page Apple Vision Swift OCR (`VNRecognizeTextRequest`) for scanned pages.
- **Bounded Page-by-Page Memory Safety:** Enforced bounded processing (`MAX_PDF_PAGES = 50`) releasing image buffers page-by-page to prevent M1 8GB memory pressure (RSS < 20MB).
- **Deterministic Intelligence & Safety:**
  - Automated invoice and receipt math calculation with deterministic discrepancy detection.
  - Pipe-delimited Markdown and CSV table reconstruction.
  - Strict grounding citations (`[Page 1]`) and refusal to hallucinate out-of-scope details.
  - Untrusted data containment and prompt-injection scanner for malicious document payloads.
- **PrivacyGuard Enclosure:** Deny-by-default access protection against `me and she` and sensitive OS folders; workspace exports confined exclusively to `~/Desktop/friday workspace/exports/` with in-memory ephemeral mode (`FRIDAY_MODE=private`).
- **ActionRegistry, CLI & Intent Routing:** Registered `inspect_document`, `summarize_document`, and `ask_document`. Added CLI flags (`--inspect-document`, `--summarize-doc`, `--ask-doc`, `--extract-table`, `--export-doc`, `--benchmark-doc`) with English and Hinglish intents.
- **Milestone 7.3 Desktop Context Metadata Fix:** Enhanced sensitive window title scrubbing to censor social media messaging titles (Instagram, Discord, Slack, URLs) to eliminate private chat metadata leakage.
- **Validation Suite:** Created `scripts/milestone_7_4_validation.py` executing 70 automated validation scenarios with 100% pass rate.
- **Full Pytest Regression Suite:** Preserved all 195 existing tests and added 7 new tests in `tests/test_document_intelligence.py` for a total of 202 passing tests.
- **Voice Preservation:** Maintained approved Hinata neural voice embedding (`hinata_voice.npy`) at 1.14x speed multiplier.

## [Phase 7, Milestone 7.3]: Active Window Awareness & Desktop Context
- **Desktop Context Engine:** Implemented modular desktop context engine (`src/friday/macos/desktop_context.py` & `src/friday/macos/bin/friday_desktop_context.swift`) discovering frontmost application, bundle identifier, active window geometry, layer, and state using NSWorkspace, Quartz Window Server, and CGWindowList.
- **Zero-Pixel Metadata Invariant:** Strictly enforced metadata retrieval without pixel acquisition or screen recording privileges.
- **PrivacyGuard Title Scrubbing:** Masked sensitive window titles, document names, and paths referencing the permanently protected directory (`me and she`) or sensitive repositories (`Keychain`, `Messages`, `Photos Library`).
- **Contextual Intelligence with Ollama qwen2.5:3b:** Added situational reasoning answering user inquiries (*"Which application am I using?"*, *"What window is active?"*, *"Screen par kya khula hai?"*) while refusing to hallucinate document contents from titles alone.
- **Intent Classification (Metadata vs Visual):** Structured intent routing distinguishing metadata queries from visual/OCR queries requiring separate single-use capture authorization.
- **ActionRegistry, CLI & Intent Routing:** Registered `get_desktop_context`, `get_active_window_context`, and `get_display_layout`. Added CLI flags (`--desktop-context`, `--active-window`, `--display-layout`, `--ask-desktop`, `--benchmark-desktop-context`) with English and Hinglish intents.
- **Milestone 7.2 OCR Engine Audit & Corrections:**
  - Audited combined process tree RSS memory (Python + Swift helper: 12.67 MB).
  - Accurately reported installed Tesseract languages (`eng`, `osd`, `snum`) and confirmed Hindi fallback is unsupported in Tesseract (native Vision supported).
  - Added `recognition_mode="code"` disabling language correction to improve operator, bracket, and identifier recognition in code snippets.
- **Validation Suite:** Created `scripts/milestone_7_3_validation.py` executing 60 automated validation scenarios with 100% pass rate.
- **Full Pytest Regression Suite:** Preserved all 188 existing tests and added 7 new tests in `tests/test_desktop_context.py` for a total of 195 passing tests.
- **Voice Preservation:** Maintained approved Hinata neural voice embedding (`hinata_voice.npy`) at 1.14x speed multiplier.

## [Phase 7, Milestone 7.2] - Local OCR & Text Extraction Engine
- **Modular Local OCR Engine:** Implemented offline OCR engine (`src/friday/macos/ocr.py`) with native Apple Vision Framework (`VNRecognizeTextRequest`) compiled via Swift helper as primary backend, with lightweight Tesseract CLI (`/opt/homebrew/bin/tesseract`) fallback.
- **Runtime Language & Revision Inspection:** Added dynamic recognition language inspection discovering 33 supported Apple Vision languages (including English `en-US` and Hindi `hi-IN`), supported API revisions (Revisions 1, 2, 3), and Tesseract language lists.
- **Multilingual Support & Accuracy:** Validated character accuracy across English, Hindi (Devanagari script), mixed Hinglish, code snippets, and numeric strings with 0.0% CER on standard ground-truth images.
- **Structured Bounding Boxes & Confidence Scoring:** Extracted normalized bounding boxes (`[x, y, width, height]`), confidence scores (`0.0 .. 1.0`), and image dimensions without external third-party dependencies.
- **Zero-Dependency Pure Python Image Parsers:** Implemented pure Python PNG chunk parsers and header dimension extractors for PNG, JPEG, and BMP formats.
- **PrivacyGuard Enclosure & Boundary Enforcement:** Enforced deny-by-default access protection against `~/Desktop/me and she/`, macOS Photos Library, Messages, Mail, and Keychain. Strictly validated realpaths to eliminate symlink traps and path traversal escapes.
- **Prompt Injection Defense:** Added regex-based prompt injection detection flagging and neutralizing suspicious override attempts (`ignore previous instructions`, `rm -rf`, system prompt leaks).
- **Sensitive Credential Redaction:** Automated sanitization redacting API keys, private tokens, passwords, and AWS credentials before logging.
- **Export Confinement:** User-requested plain text (`.txt`) and structured JSON (`.json`) exports confined strictly inside `~/Desktop/friday workspace/exports/`.
- **Private Session In-Memory Processing:** In private mode, OCR inference executes strictly in-memory without disk exports, caches, or audit trails.
- **ActionRegistry, CLI & Intent Routing:** Registered `extract_text`, `ocr_image`, `inspect_ocr_languages`, and `get_ocr_engine_status`. Added CLI flags (`--ocr-image`, `--ocr-languages`, `--ocr-engine`, `--ocr-export`, `--inspect-ocr-languages`, `--ocr-status`, `--benchmark-ocr`) and English/Hinglish intent matching.
- **Comprehensive Validation Suite:** Created `scripts/milestone_7_2_validation.py` executing 50 validation scenarios (English/Hindi OCR, Quality & Format, Geometry, Privacy/Prompt Injection, Offline/Dependencies, Performance/Memory) with 100% pass rate.
- **Full Pytest Regression Suite:** Preserved all 179 existing tests and added 9 new tests in `tests/test_ocr.py` for a total of 188 passing tests.
- **Voice Preservation:** Maintained approved Hinata neural voice embedding (`hinata_voice.npy`) at 1.14x speed multiplier.

## [Phase 7, Milestone 7.1] - Screen Capture Foundation & Permission Hardening
- **Screen Capture Engine:** Implemented single-use screen capture (`src/friday/macos/media_capture.py`) supporting Fullscreen (`-D <index>`), Active Window (`-w`), and Rectangular Region (`-R x,y,w,h`) capture modes.
- **Retina Scaling & Display Discovery:** Implemented display detection (`discover_displays`) identifying display resolution, Retina scaling factors (`2.0x`), and primary/secondary display indicators.
- **Frontmost Window Geometry:** Added frontmost window bounds querying (`get_frontmost_window_bounds`) reporting application names, window titles, and position/dimension coordinates.
- **Screen Recording TCC Detection:** Added non-interactive Screen Recording permission verification (`check_screen_recording_permission`) providing actionable System Settings guidance when access is denied.
- **Strict Single-Use Authorization:** Implemented token authorization framework (`issue_single_use_capture_authorization`, `revoke_capture_authorization`) binding every capture to an exact mode and target, expiring after 30s, and preventing authorization replay.
- **PrivacyGuard Screen Protection:** Enforced pre-capture visible window title scanning (`is_protected_content_visible_on_screen`) failing closed if protected folder references (`me and she`) or sensitive repositories are detected.
- **Zero-Dependency PNG Validation & Stripping:** Implemented pure Python PNG chunk parser and metadata stripper removing auxiliary chunks (`tEXt`, `zTXt`, `iTXt`, `pHYs`) and ensuring atomic temporary-to-permanent file creation.
- **Dedicated Workspace Confinement:** Confined all screenshots exclusively to `~/Desktop/friday workspace/screenshots/` with unique non-overwriting timestamped filenames.
- **ActionRegistry & Router Integration:** Registered `capture_screen`, `check_screen_recording_permission`, `discover_displays`, `get_window_geometry`, and `cancel_capture` with English, Hindi, and Hinglish natural language routing.
- **CLI Commands:** Added `--take-screenshot`, `--check-screen-permission`, `--discover-displays`, `--capture-region`, `--display-index`, `--cancel-capture`, and `--simulated-capture`.
- **Comprehensive Validation Suite:** Created `scripts/milestone_7_1_validation.py` executing 50 automated validation scenarios with 100% pass rate.
- **Full Pytest Regression Suite:** Preserved all 179 passing tests across the test suite.
- **Voice Preservation:** Maintained approved Hinata neural voice embedding (`hinata_voice.npy`) at 1.14x speed multiplier.

## [Phase 6, Milestone 6.5] - Multi-Step Desktop Workflows
- **Desktop Workflow Engine:** Implemented sequential execution engine (`src/friday/macos/workflows.py`) converting natural language requests and structured definitions into allowlisted `ActionRegistry` operations.
- **Built-in Workflow Catalog:** Configured 8 out-of-the-box workflows:
  - `developer_mode`: Switches appearance to dark mode, lowers focused volume, launches Terminal, snaps window to left-half.
  - `study_mode`: Enables Do Not Disturb Focus Mode and mutes audio output.
  - `system_health_check`: Samples battery, thermal warnings, CPU/RAM/Disk metrics, and generates a health report in workspace reports.
  - `python_project_setup`: Initializes template Python project structure inside `~/Desktop/friday workspace/projects/<name>/`.
  - `morning_routine`: Switches to daytime light mode, sets volume to 45%, and reports battery status.
  - `night_mode`: Switches to dark mode, dims volume to 15%, and enables Do Not Disturb.
  - `focus_mode`: Activates Do Not Disturb and mutes background notifications.
  - `workspace_organization`: Ensures standard workspace folders (`reports/`, `workflows/`, `projects/`, `exports/`, `logs/`) exist.
- **Custom Workflow Management (CRUD):** Created custom workflow definition storage strictly inside `~/Desktop/friday workspace/workflows/<id>.json` with schema validation, preview, execution, and deletion controls.
- **Execution Resilience & Control:**
  - Enforced dependency gating: prerequisite failure immediately stops dependent step execution.
  - Added bounded retries (maximum 2 retries, 3 total attempts) preventing infinite execution loops.
  - Implemented safe rollback of reversible operations upon failure or cancellation.
  - Added real-time workflow cancellation signaling ("Friday, stop the workflow", "workflow roko", `--stop-workflow`).
  - Enforced step and overall workflow timeouts.
- **Privacy & Security Guardrails:**
  - Single-use media authorization invariant: automated workflows cannot schedule or inherit camera captures or screenshots.
  - Disallows arbitrary shell, Python, or script execution in workflow steps.
  - Preserved deny-by-default isolation for `~/Desktop/me and she/`.
- **System Monitoring Refinements:**
  - Corrected RAM metric calculations to report Active vs Total memory aligned with macOS Activity Monitor conventions.
  - Eliminated 0.0% CPU sampling artifacts using delta sampling with load average fallbacks.
  - Handled APFS pool disk dimensions cleanly via `shutil.disk_usage`.
- **Comprehensive Validation Suite:** Created `scripts/milestone_6_5_validation.py` executing 60 automated scenarios across Built-ins (20), Custom CRUD (10), Resilience & Control (10), Privacy & Security (10), and System Monitoring & Regressions (10) with 100% pass rate.
- **Phase 6 Architecture Audit:** Authored `docs/phase_6_audit.md` auditing Phase 6 completion across Milestones 6.1 through 6.5.
- **Voice Preservation:** Maintained approved Hinata neural voice embedding (`hinata_voice.npy`) at 1.14x speed multiplier.

## [Phase 6, Milestone 6.4] - System Settings & Audio/Display Controls
- **System Settings & Hardware Controls:** Implemented volume get/set/mute/unmute, audio input/output device discovery, display brightness management, dark/light appearance toggles, and Focus Mode/DND controls (`src/friday/macos/system_settings.py`).
- **Comprehensive Hardware Monitoring:** Implemented real-time monitoring of CPU usage, RAM utilization, root disk space, battery charge/charging state, thermal warning state/throttling alerts, Wi-Fi status/SSID, and Bluetooth power state.
- **System Health Report Generation:** Added `generate_system_health_report` creating structured Markdown audit summaries saved strictly into `~/Desktop/friday workspace/reports/`.
- **Confirmation-Guarded Disruptive Controls:** Enforced explicit confirmation gates for `set_wifi_power`, `set_bluetooth_power`, `lock_screen`, and `system_sleep` (HIGH risk), and fresh action-specific confirmations for `system_restart` and `system_shutdown` (CRITICAL risk). Force restart/shutdown is strictly prohibited.
- **Mandatory Security Corrections:**
  - Permanently disabled the global `empty_trash` template to ensure files outside `~/Desktop/friday workspace/` are never deleted.
  - Audited default shortcuts and disabled unverified external shortcuts (`Quick Note`).
  - Disabled Apple Notes output templates to preserve dedicated workspace confinement.
  - Established distinction between Python path validation and OS-level sandboxing, verified via synthetic fixtures.
- **Intent Routing & CLI Controls:** Added 23 new regex intent patterns for English, Hindi, and Hinglish queries, and CLI flags (`--mute`, `--unmute`, `--brightness`, `--appearance`, `--list-audio-devices`, `--focus-mode`, `--system-metrics`, `--thermal-status`, `--wifi`, `--bluetooth`, `--lock-screen`, `--sleep`, `--restart`, `--shutdown`, `--health-report`).
- **50-Scenario Validation Suite:** Implemented `scripts/milestone_6_4_validation.py` passing 50/50 test scenarios across hardware controls, monitoring, confirmation gates, and privacy regressions.
- **Voice Preservation:** Maintained approved Hinata neural voice embedding (`hinata_voice.npy`) and 1.14x speed multiplier.

## [Phase 6, Milestone 6.3] - AppleScript & Shortcuts Automation
- **Allowlisted AppleScript Templates:** Implemented modular AppleScript templates framework (`src/friday/macos/applescript_automation.py`) with strict argument sanitization (`_sanitize_applescript_arg`) and schema enforcement. Never runs arbitrary LLM-generated code.
- **Prohibited Token Security Gates:** Rejects scripts containing `do shell script`, `administrator privileges`, `sudo`, or `rm -rf` prior to compilation or execution.
- **Process Group Timeout & Cleanup:** Implemented POSIX process group spawning (`os.setsid`) and clean group termination (`os.killpg`) preventing zombie or hanging child processes during automation timeouts.
- **macOS Shortcuts Automation:** Created `ShortcutsManager` (`src/friday/macos/shortcuts_automation.py`) integrating with `/usr/bin/shortcuts`. Discovers installed shortcuts, manages approval registry, and blocks unverified shortcuts by default.
- **PrivacyGuard Automation Protection:** Enforced permanent deny-by-default for `~/Desktop/me and she/` across all template arguments, script contents, and shortcut input parameters.
- **Dedicated Workspace Output Confinement:** Confined all automation outputs strictly to `~/Desktop/friday workspace/reports/`.
- **ActionRegistry & Intent Routing Integration:** Registered `run_script_template`, `list_script_templates`, `run_shortcut`, and `list_shortcuts` in `ActionRegistry`. Added English, Hindi, and Hinglish intent routing (e.g. `show notification`, `note banao`, `gaana bajao`, `trash khali karo`, `run shortcut <name>`).
- **CLI Commands:** Added `--run-script`, `--list-scripts`, `--run-shortcut`, `--list-shortcuts`, `--script-title`, `--script-message`, `--shortcut-input`, `--shortcut-output`, and `--approve-shortcut`.
- **Comprehensive Validation Suite:** Created `scripts/milestone_6_3_validation.py` executing 20 functional runs and 20 security/bypass runs (40/40 passed).
- **Voice Preservation:** Preserved approved Hinata neural voice embedding and 1.14x speed multiplier.

## [Phase 6, Milestone 6.2.1] - Privacy Hardening & Real-World Validation
- **Inode Hard-Link Protection:** Hardened `is_path_permanently_protected` in `src/friday/security/privacy_guard.py` to compare filesystem inode (`st_ino`, `st_dev`) numbers, blocking hard-link bypasses of synthetic or protected targets.
- **Pre-Flight Screen Visibility Scan:** Added `is_protected_content_visible_on_screen` in `src/friday/macos/media_capture.py` scanning visible macOS window titles for protected folder or sensitive repository mentions before capturing screenshots.
- **Process-Specific Force-Quit:** Replaced unverified `pkill -9 -f` regex termination with verified exact-name PID resolution (`pgrep -x` and System Events PID queries) and targeted `os.kill(pid, 9)`.
- **Private-Session Audit Suppression:** Suppressed all structured disk audit logging (`AUDIT_LOG_FILE`) during active private sessions (`is_private_session()`).
- **Global Memory Wipe Confirmation:** Enforced natural-language confirmation requirement (`forget_all` requires explicit `confirmed=True`) preventing accidental or prompt-injected complete memory wipes.
- **Real-World Validation Suite:** Added `scripts/milestone_6_2_1_validation.py` executing 30 real-world functional, security, and permission validation checks with 100% success rate.
- **Technical Documentation:** Authored comprehensive `docs/privacy_and_security.md` detailing macOS isolation, workspace confinement, and media authorization invariants.
- **Voice Preservation:** Benchmarked Hinata neural voice embedding and 1.14x speed multiplier: cold start 5.35s, warm average 3.36s, RSS ~119MB.

## [Phase 6, Milestone 6.2] - Application Management, Window Control & Privacy Protection
- **Permanent PrivacyGuard Protection:** Implemented deterministic, deny-by-default `PrivacyGuard` (`src/friday/security/privacy_guard.py`) providing absolute isolation for `~/Desktop/me and she/` across all case variants, symlinks, aliases, and traversal attempts. Blocks macOS Photos Library, Messages, Keychain, Mail, SSH, AWS, and GPG by default. Cannot be overridden by voice, CLI, or confirmation.
- **Dedicated Friday Workspace Confinement:** Established strict workspace boundary at `~/Desktop/friday workspace/` with 10 standard subdirectories (`documents`, `images`, `videos`, `screenshots`, `camera`, `projects`, `downloads`, `reports`, `exports`, `temp`).
- **Application Lifecycle Management:** Implemented application discovery, alias resolution, fuzzy matching (`difflib`), launch (`open -a`), graceful quit (`osascript`), confirmation-guarded force-quit (`pkill -9`), switch (`activate`), hide, and active application detection.
- **Window Management Handlers:** Added window operations for minimize, restore, fullscreen toggle, and snapping/positioning (`left_half`, `right_half`, `center`, `maximize`) via macOS System Events.
- **Explicit On-Demand Media Capture:** Created single-use, on-demand camera capture (`src/friday/macos/media_capture.py`) saved strictly to `friday workspace/camera/` and screenshot capture saved strictly to `friday workspace/screenshots/`. Device hardware is immediately released upon capture completion.
- **English, Hindi, and Hinglish Intent Routing:** Expanded macOS intent router (`src/friday/macos/router.py`) to handle natural-language queries (e.g., `open calculator`, `terminal kholo`, `calculator band karo`, `window minimize karo`, `left half karo`, `take a photo`, `screenshot lo`).
- **CLI & Inspection Flags:** Added `--launch-app <name>`, `--quit-app <name>`, `--window-action <action>`, `--take-photo`, `--take-screenshot`, and `--target-app <name>` with `--dry-run` and `--yes` support.
- **Voice & Resource Preservation:** Verified preserved approved Hinata neural voice embedding and 1.14x speed multiplier, cold-start latency ~7.5s, warm latency ~4.9s, and RSS <70MB.

## [Phase 6, Milestone 6.1] - macOS Control Foundation & Permission Framework
- **Modular Action Registry:** Implemented typed action registry (`src/friday/macos/registry.py`) with risk classification tiers (`READ_ONLY`, `LOW`, `MEDIUM`, `HIGH`, `CRITICAL`), strict argument schemas, and execution timeout protection.
- **Deterministic Intent Routing:** Added macOS natural-language intent router (`src/friday/macos/router.py`) mapping queries directly to allowlisted system actions without executing unrestricted LLM shell commands.
- **Harmless Read-Only Actions:** Added built-in allowlisted handlers for `get_battery`, `get_volume`, `set_volume`, `list_apps`, `get_appearance` (Dark/Light mode), and `get_storage`.
- **Privacy-Safe Audit Logging:** Structured audit log (`~/Library/Application Support/Friday/logs/macos_actions.jsonl`) recording action type, risk, duration, and parameter sanitization (redacting passwords, keys, and tokens).
- **CLI & Dry-Run Controls:** Added `--list-actions`, `--mac-action <name>`, and `--dry-run` to inspect and safely simulate system actions.
- **Preserved Approved Voice:** Maintained approved Hinata neural voice model and 1.14x speaking speed.

## [Phase 5, Milestone 5.4] - Memory Privacy & Management
- **Privacy & Memory Toggles:** Added `is_memory_enabled()`, `set_memory_enabled()`, `is_private_session()`, and `set_private_session()` providing instant incognito execution without touching persistent disk storage.
- **Natural-Language Remember & Forget Commands:** Supported conversational memory directives (e.g. `remember that I prefer Vim`, `forget my editor preference`, `forget about project FRIDAY`, `forget everything you know about me`).
- **Prompt Injection Defense:** Added `sanitize_memory_text()` to strip injected `<system>` tags, instruction overrides, and role-spoofing prefixes before injecting memories into LLM prompts.
- **Selective Deletion & Complete Invalidation:** Ensured deleted memories and forgotten preferences are purged from both SQLite and active in-memory session history and caches.
- **Automated Retention Policies:** Implemented `prune_retention_policy(days)` and CLI `--prune-memory <days>` to clean records older than a configured time window.
- **Export & Restore:** Added `--export-memory <file.json>` and `--import-memory <file.json>` for local encrypted/portable backups.
- **Destructive Confirmation Guards:** Guarded `--clear-memory` to require `--yes` / `-y` before executing destructive operations.
- **Preserved Approved Voice:** Hinata neural voice embedding (`hinata_voice.npy`) and 1.14x speed multiplier preserved permanently.

## [Phase 5, Milestone 5.3] - Intelligent Memory & Personalization
- **Intelligent Memory Selection:** Added filtering in `src/friday/memory/intelligence.py` to prevent saving sensitive information (passwords, API keys, tokens, credit cards) and transient/ephemeral noise (greetings, short acknowledgments, diagnostics).
- **Preference Recognition & Upserting:** Extracted and categorized user preferences (name, primary programming language, project, database, editor, UI theme) into dedicated `user_preferences` SQLite table.
- **Contradiction Resolution & Fact Updates:** Implemented fact correction detection (e.g. "Actually I switched to...") that updates preferences and purges contradictory or superseded past memories.
- **Personalized Context Assembly:** Injected recognized user preferences directly into LLM prompts in `src/friday/brain.py` alongside short-term dialogue context and relevant semantic memories.
- **CLI Commands:** Added `--list-preferences` and updated `--list-memory` in `src/friday/cli.py` for full transparency and inspection.
- **Preserved Approved Voice:** Hinata neural voice embedding and 1.14x speed multiplier preserved permanently.

## [Phase 5, Milestone 5.2] - Contextual Memory Improvements
- **Short-Term Conversational Context:** Injected recent multi-turn conversation context (`full_history`) directly into local LLM generation.
- **Persistent Long-Term Memory:** Stored conversation turns and memory items offline in SQLite (`memory.db`) with zero external cloud dependencies.
- **Semantic Retrieval & Cosine Similarity:** Integrated feature hashing and vector similarity scoring to automatically recall relevant facts and preferences during conversation and post-restart sessions.
- **Duplicate Prevention:** Added semantic deduplication (similarity cutoff >= 0.95) to prevent storing duplicate user turns.
- **Memory Deletion & Inspection CLI:** Added CLI flags `--list-memory`, `--search-memory <query>`, `--delete-memory <id_or_text>`, and `--clear-memory` for transparency and user control.
- **Preserved Approved Voice:** Maintained approved Hinata neural voice embedding and 1.14x speaking speed.

## [Phase 5, Milestone 5.1.1] - Hinata Neural Voice Integration
- **Kokoro-82M ONNX Integration:** Replaced native macOS fallback with approved Hinata Hyuga neural voice model at 1.14x speed.

## [Phase 5, Milestone 5.1] - Consistent Friday Personality & Terminal-Only Architecture
- **Centralized Identity & Profile:** Added `src/friday/personality/` defining single source of truth for Friday's assistant identity, calm professional traits, and Hinata-inspired gentle warmth.
- **Terminal-Only Architecture:** Audited codebase confirming 0 HTML/CSS/JS frontend files, 0 GUI frameworks, and 0 web UI servers. Sanitized terminal escape sequences against ANSI/OSC injection.
- **Compact Personality Prompts:** Implemented compact personality prompt generator (<140 tokens) preserving Apple Silicon M1 context windows while strictly isolating personality from structured tool routing.
- **Honest Action Statuses:** Added `format_action_acknowledgement` guaranteeing transparent reporting across received, pending, confirming, executing, succeeded, failed, and cancelled states.
- **CLI & Configuration:** Added `--personality`, `--no-color`, and `--quiet` flags in `src/friday/cli.py`, with support for `NO_COLOR` standard.
- **Evaluation & Benchmarks:** Added reproducible 18-scenario dataset `tests/personality_dataset.py`, benchmark utility `scripts/benchmark_personality.py`, and comprehensive documentation in `docs/personality.md`.

## [Phase 4] - Speech Synthesis & Voice Pipeline
- **Hands-Free Conversation (PR #41):** Added `HandsFreeController` orchestrating wake-word standby, streaming TTS, and spoken barge-in.
- **Streaming Speech & Emotional Expression (PR #39):** Added `StreamingTTSCoordinator`, `SpeechSegmenter`, and `SpeechExpression` context delivery.
- **Authorized Voice Reference Tuning (PR #37):** Added `VoiceReferenceValidator` for 16-bit PCM WAV reference audio validation.
- **Voice Model Feasibility (PR #35):** Evaluated local TTS models for Apple M1 8GB memory footprint and registered `friday-gentle`.
- **Local TTS & Playback (PR #33):** Added `TTSEngine`, `PlaybackManager`, and half-duplex microphone gating.

## [Phase 1] - Engineering Foundation
- **CLI & README Polish:** Added `argparse` CLI (`--help`, `--version`, `--debug`, `--provider`) in `src/friday/cli.py`, package entry point `friday`, `CHANGELOG.md`, and polished `README.md`.
- **Package Restructuring (PR #11):** Organized modules into `src/friday/` with backward-compatible `main.py` and 3-job parallel CI (`Ruff Lint`, `Python Syntax`, `Pytest`).
- **Unit Tests & CI (PR #9):** Added offline `pytest` suite under `tests/` and upgraded GitHub Actions CI.
- **Error Handling (PR #7):** Replaced all 11 bare `except:` clauses with specific exceptions and structured logging.
- **Packaging Standardization (PR #5):** Added `pyproject.toml` and MIT `LICENSE`; removed unused `utils.py` and duplicate `requirement.txt`.
- **Ollama Integration (PR #4):** Added local Ollama support to `llm_router.py` and `brain.py`.
- **Repository Hygiene (PR #2):** Added GitHub Issue/PR templates, initial CI workflow, and `requirements.txt`.
