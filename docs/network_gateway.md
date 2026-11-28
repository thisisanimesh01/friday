# Network Foundation & Online Permission Gateway (Milestone 8.1)

## 1. Architecture Overview
Milestone 8.1 establishes a centralized, deny-by-default outbound network gateway (`src/friday/network/gateway.py`) and scoped credential provider (`src/friday/network/credentials.py`) for all future online capabilities.

## 2. Operating Modes (`src/friday/runtime_mode.py`)
- **Offline (Default):** All external network access is prohibited. Local Ollama loopback (`http://localhost:11434`) remains available.
- **Online:** Explicitly authorized external requests are permitted through `NetworkGateway`.
- **Private (`FRIDAY_MODE=private`):** External network access and persistent conversation/audit storage are prohibited.

## 3. Security & Privacy Controls
- **Cryptographic Authorization:** 32-hex single-use or bounded-TTL tokens bound to `(domain, capability, method)`.
- **SSRF & Destination Validation:** Enforces HTTPS-only, port 443, domain allowlists, pre-connect DNS resolution blocking private/loopback/link-local/reserved IPv4 & IPv6 addresses, and `trust_env = False` to block proxy environment-variable bypasses.
- **Outbound Data Minimization:** Integrates `PrivacyGuard` and `SensitiveDataRedactor` to block outbound payloads referencing protected directories or containing API keys, tokens, or Luhn-verified financial cards.
- **Untrusted External Data Boundary:** Wraps all external responses in `UntrustedExternalData` (`trusted=False`, `execution_allowed=False`).
- **Scoped Credential Provider:** Supports environment variables and macOS Keychain (`security find-generic-password`) for explicitly approved services without enumerating unrelated entries or logging secrets.
