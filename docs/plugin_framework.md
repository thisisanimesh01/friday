# Plugin Framework & External API Integration Architecture

## Overview
Milestone 8.5 establishes a secure, modular, typed plugin framework (`friday.plugins.framework`) and external API adapter integration layer (`friday.network.api_adapter`) for Project FRIDAY. The architecture adheres strictly to first-party curated capabilities, least-privilege permission isolation, AST-based safe mathematical evaluation, and NetworkGateway enforcement.

---

## 1. Core Architecture

### 1.1 Manifest Schema & Typed Models
Every plugin is declared via a strictly validated `PluginManifest`:
- **`plugin_id`**: Lowercase alphanumeric identifier (`[a-z0-9_-]+`).
- **`name`**: Descriptive human-readable display name.
- **`version`**: Semantic versioning string (`X.Y.Z`).
- **`description`**: Summary of plugin responsibilities.
- **`author`**: First-party author tag (`Friday Team`).
- **`entrypoint`**: Fully qualified Python import path (`package.module:Class`).
- **`capabilities`**: List of declared capabilities (`PluginCapability`).
- **`permissions`**: List of declared permissions (`PluginPermission`) with `RiskLevel` (`LOW`, `MEDIUM`, `HIGH`, `CRITICAL`), `requires_network`, and `requires_approval`.
- **`timeout_seconds`**: Positive execution timeout bound (default 10.0s).
- **`enabled_by_default`**: Boolean registration state flag.

### 1.2 Plugin Lifecycle & Health Monitoring
Plugins implement the `PluginBase` interface:
- **`initialize()`**: Executed lazily on first action invocation to minimize startup memory and latency.
- **`execute(action: str, **kwargs) -> PluginExecutionResult`**: Typed execution yielding structured output, execution duration, and error isolation.
- **`health_check() -> PluginHealthResult`**: Returns `HealthState.HEALTHY`, `DEGRADED`, or `UNHEALTHY` with diagnostics.
- **`cleanup()`**: Executed upon explicit disable or shutdown to release sockets and resources.

Crash isolation is guaranteed: unhandled plugin exceptions (e.g. `MemoryError`, runtime errors) are captured, logged, and returned as structured failure results without destabilizing the host process or ActionRegistry.

---

## 2. External API Adapter Layer

The `ExternalAPIAdapter` (`friday.network.api_adapter`) connects plugins to remote HTTP/JSON APIs with defense-in-depth:
- **HTTPS Enforcement**: Strictly prohibits unencrypted `http://` schemes.
- **Gateway Integration**: Routes all outbound traffic through `NetworkGateway` for SSRF defenses, private IP blocking, single-hop redirect validation, and 2MB payload truncation.
- **Credential Scoping**: Scoped credential retrieval via `CredentialProvider` without secret exposure or logging.
- **JSON Normalization & Response Metadata**: Parses JSON payloads, tracks response headers, cache status, and normalized endpoints.

---

## 3. Built-in First-Party Plugins

| Plugin ID | Name | Capabilities | Risk | Network | Description |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`github`** | GitHub Integration | `repo_info`, `list_issues`, `latest_release` | Low | Yes | Read-only inspection of public GitHub repository metadata, issues, and releases. |
| **`weather`** | Open-Meteo Weather | `current_weather`, `forecast` | Low | Yes | Public, keyless weather conditions and forecasts via Open-Meteo API. |
| **`academic_research`** | Academic Literature | `search_papers`, `get_paper_summary` | Low | Yes | Scholarly article and preprint discovery across Crossref and arXiv. |
| **`currency_exchange`** | Currency Exchange | `exchange_rate`, `convert_currency` | Low | Yes | Fiat exchange rates via European Central Bank / Frankfurter API. |
| **`web_intelligence`** | Web Intelligence | `search`, `summarize_page`, `research` | Low | Yes | Unified search, website understanding, and multi-source research synthesis. |
| **`system_monitor`** | macOS System Monitor | `get_metrics`, `battery_status` | Low | No | Local hardware metrics, CPU/memory consumption, and disk status via `psutil`. |
| **`workspace_manager`** | Workspace Manager | `list_files`, `verify_workspace` | Medium | No | Safe listing and verification of files within `~/Desktop/friday workspace/`. |
| **`calculator`** | Safe Calculator | `calculate`, `math_eval` | Low | No | AST mathematical evaluation preventing code execution (`eval`/`exec`/dunders). |

---

## 4. AST-Based Safe Calculator

The `SafeCalculator` evaluates mathematical expressions using Python's `ast` module:
- **Allowed AST Nodes**: `Expression`, `BinOp`, `UnaryOp`, `Constant`/`Num`, mathematical operators (`Add`, `Sub`, `Mult`, `Div`, `FloorDiv`, `Mod`, `Pow`, `USub`, `UAdd`).
- **Security Defenses**:
  - Rejects function calls (`Call`), attribute access (`Attribute`), name lookups (`Name`), imports, and statements.
  - Mitigates denial-of-service / algorithmic complexity attacks: enforces exponent ceiling (`base ** exp` where `exp <= 1000` and `base <= 10**6`).
  - Gracefully traps division by zero (`ZeroDivisionError`).

---

## 5. CLI & Intent Routing Integration

### 5.1 CLI Commands
- `friday --list-plugins`: Formatted inventory of all registered plugins, versions, and states.
- `friday --plugin-info <plugin_id>`: Detailed manifest metadata, capabilities, permissions, and timeout.
- `friday --enable-plugin <plugin_id>`: Enable an installed plugin.
- `friday --disable-plugin <plugin_id>`: Disable an installed plugin.
- `friday --plugin-health <plugin_id>`: Query health check diagnostics.
- `friday --run-plugin <plugin_id> <action> [--plugin-arg key=value]`: Execute a specific plugin action with key-value arguments.

### 5.2 Multilingual Natural Language Intents
- **List plugins**: `"list plugins"`, `"show all plugins"`, `"plugins dikhao"`, `"kaun se plugins hain"`
- **Enable plugin**: `"enable plugin weather"`, `"turn on plugin calculator"`, `"plugin weather chalu karo"`
- **Disable plugin**: `"disable plugin weather"`, `"turn off plugin github"`, `"plugin weather band karo"`
- **Plugin info**: `"plugin info calculator"`, `"describe plugin weather"`, `"plugin calculator ki details"`
- **Plugin health**: `"plugin health github"`, `"check plugin health weather"`, `"plugin weather status"`
