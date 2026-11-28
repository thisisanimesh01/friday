# Hybrid Online/Offline Intelligence Architecture

## Overview
Milestone 8.6 implements the unified hybrid capability routing architecture (`friday.core.router`), on-demand connectivity assessment with circuit breakers (`friday.network.circuit`), bounded non-sensitive public caching (`friday.network.cache`), and strict four-mode runtime policy enforcement (`offline`, `online`, `hybrid`, `private`) for Project FRIDAY.

---

## 1. Unified Capability Router Architecture

### 1.1 Priority Hierarchy
1. **Priority 1: Deterministic Local Tools & ActionRegistry**
   - AST-based SafeCalculator (`calculate`, `math_eval`).
   - macOS application, system controls, display, and window management.
   - Local memory storage (`remember`) and retrieval (`recall`).
   - Workspace file operations strictly confined to `~/Desktop/friday workspace/`.
   - Plugin actions that require zero external network (`system_monitor`, `workspace_manager`, `calculator`).
2. **Priority 2: Local Ollama (`qwen2.5:3b`)**
   - General conversation, in-context website summarization, question answering, and synthesis.
   - Executes offline and in private mode via local loopback (`http://localhost:11434`).
3. **Priority 3: Approved Plugins & External Capabilities**
   - External APIs (`weather`, `currency_exchange`, `academic_research`).
   - Web intelligence and deep multi-source research (`web_search`, `research_topic`).
   - Requires explicit network mode authorization (`online` or approved `hybrid`).

### 1.2 Multi-Dimensional Request Classification
Every user request is classified across seven structural dimensions:
- **`intent`**: Action or operational goal.
- **`primary_capability`**: `LOCAL_DETERMINISTIC`, `LOCAL_INFERENCE`, `EXTERNAL_API`, `EXTERNAL_SEARCH`, `PLUGIN`.
- **`information_freshness`**: `CURRENT`, `CACHED`, `STALE`, `LOCALLY_INFERRED`, `UNAVAILABLE`.
- **`requires_network`**: Boolean flag indicating external network dependency.
- **`privacy_sensitivity`**: `PUBLIC`, `WORKSPACE`, `PERSONAL`, `RESTRICTED`.
- **`resource_tier`**: `LIGHT` (< 5ms, < 1MB), `MEDIUM` (< 500ms, < 10MB), `HEAVY` (> 1s, > 50MB).
- **`authorized` / `authorization_reason`**: Explicit permission status based on operating mode.

---

## 2. Operating Modes & Enforcement

| Mode | External Network | Local Tools | Local Ollama | Persistence / Caching | User Approval Prompt |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Offline (Default)** | 🚫 Blocked | ✅ Allowed | ✅ Allowed | ✅ Workspace & Memory | Not Applicable |
| **Online** | ✅ Allowed | ✅ Allowed | ✅ Allowed | ✅ Permitted | Pre-authorized for allowed domains |
| **Hybrid** | ⚠️ On-demand | ✅ Allowed | ✅ Allowed | ✅ Permitted | **Required** before external queries |
| **Private (Incognito)**| 🚫 Blocked | ✅ Allowed | ✅ Allowed | 🚫 **0 persistence, 0 disk cache, 0 export logs** | Not Applicable |

---

## 3. Circuit Breaker & Connectivity

- **Zero Background Polling**: No timers, threads, or recurring heartbeats polling external hosts.
- **On-Demand Socket Probing**: Evaluates TCP connectivity only when explicitly requested (`--provider-availability` or natural language intent).
- **Circuit Breaker State Machine**:
  - `CLOSED`: Normal operation; requests pass through.
  - `OPEN`: Tripped after 3 consecutive errors (e.g. DNS failure, HTTP 503, connection timeout). Rejects subsequent calls immediately.
  - `HALF_OPEN`: Probes a single request after a 30-second cooldown period.

---

## 4. Public Information Cache & Freshness

- **Non-Sensitive Public Data Only**: Caches responses from public APIs (weather, currency rates, academic metadata).
- **Strict Exclusion**: Rejects passwords, tokens, API keys, credentials, private paths (`~/Desktop/me and she/`), and memory transcripts.
- **Attribution & Expiration**: Tracks source URL, retrieval timestamp, and TTL (default 3600s).
- **Inspection & Invalidation**: Supported via CLI (`--inspect-cache`, `--clear-cache`) and Hinglish natural language (`"cache dikhao"`, `"cache saaf karo"`).
- **Private Mode Suppression**: In private mode, cache retrieval returns `None` and writes are dropped.

---

## 5. Security & Isolation Defenses

- **Deny-by-Default Permanent Directory Protection**: Rejects any request referencing `~/Desktop/me and she/` with `RESTRICTED` sensitivity and empty execution plan.
- **AST SafeCalculator Hardening**: Bounded to max 100 AST nodes, max 20 recursion depth, max 1,000 numeric digits, and exponent limits (`base <= 10^6`, `exp <= 1000`).
- **Prompt Injection Containment**: External web content and OCR text cannot grant permissions, invoke shell tools, or mutate memory.
