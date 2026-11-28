# Milestone 8.4: Controlled Browser Automation

## Overview
Milestone 8.4 introduces a controlled, security-confined browser automation engine for Friday. Designed specifically for macOS on Apple Silicon (M1 8GB memory footprint targeting < 350MB), it isolates every browsing session inside a dedicated ephemeral profile (`/tmp/friday_browser_XXXXXX`) that is purged immediately upon session close. It operates with zero profile coupling—never touching the user's personal Brave, Chrome, or Safari profiles, cookies, browsing history, or saved credentials.

---

## Architecture & Components

```
User Command / CLI Flag (--browser-open / --browser-read / --browser-click / --browser-tabs)
       │
       ▼
macOS Router / ActionRegistry (Risk: READ_ONLY / LOW / MEDIUM)
       │
       ├─────────────────────────────────┬─────────────────────────────────┐
       ▼                                 ▼                                 ▼
ControlledBrowserEngine          BrowserSecurityEnforcer             NetworkGateway
(Ephemeral Profile, Tabs,        (SSRF, Loopback, Private IPs,      (Token Issuance, Domain
 DOM Accessibility Tree,         Blocked Schemes, Prompt Injection   Allowlist, Atomic Auth)
 Navigation, Bounded History)    & Extension Defense)                      │
       │                                 │                                 │
       └─────────────────────────────────┴─────────────────────────────────┘
                                         │
                                         ▼
                            Isolated Chromium Execution
                         (Ephemeral user-data-dir in /tmp)
```

### 1. Browser Engine (`src/friday/browser/engine.py`)
- **Ephemeral Profile Isolation:** Uses a fresh temporary profile per session, automatically purged on close.
- **Tab Management:** Manages bounded tab creation (hard capped at 5 tabs max), tab switching, listing, and closing.
- **Semantic Element Discovery:** Extracts accessible interactive elements (buttons, inputs, links) rather than relying on fragile CSS selectors.
- **User Actions:** Supports `navigate`, `back`, `forward`, `reload`, `read_page`, `click`, `type_text`, `scroll`, and `download_file`.
- **Sensitive Field Protection:** Disallows typing into fields containing `password`, `card`, `cvv`, `token`, or `secret`.
- **Download Confinement:** Streams confirmed downloads strictly into `~/Desktop/friday workspace/downloads/` with atomic writes, blocking executable/installer extensions.

### 2. Browser Security & Prompt Injection (`src/friday/browser/security.py`)
- **Prohibited Schemes:** Blocks `file://`, `chrome://`, `brave://`, `about:`, `javascript:`, `data:`, `blob:`, `ftp:`, `gopher:`.
- **SSRF Prevention:** Enforces pre-resolution checks rejecting loopback (`127.0.0.1`, `localhost`), link-local, private IPv4/IPv6 subnets, and cloud metadata (`169.254.169.254`, `metadata.google.internal`).
- **Prompt Injection Defense:** Scans DOM text and page content for system override markers (`ignore previous instructions`, `developer mode`, `delete all files`).
- **Operating Mode Enforcement:** Prohibits external browser traffic in offline or private modes.

---

## CLI Usage

```bash
# Launch and close browser
friday --browser-launch
friday --browser-close

# Navigation and page inspection
friday --browser-open "https://example.com"
friday --browser-read
friday --browser-scroll down

# Interaction
friday --browser-click "Submit"
friday --browser-type search "quantum computing"
friday --browser-tabs list

# Download with confirmation
friday --browser-download "https://example.com/dataset.csv" --yes
```
