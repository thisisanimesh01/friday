# Web Search & Website Understanding Engine (Milestone 8.2)

## 1. Executive Summary & Architecture Overview
Milestone 8.2 introduces the modular **Web Search Engine** and **Website Understanding Engine** to Phase 8 (Online Intelligence & Plugins), fully integrated with the centralized `NetworkGateway` and local intelligence via `qwen2.5:3b`.

```text
User CLI / Intent Router ("search web for...", "summarize website https://...")
                        │
                        ▼
           ActionRegistry & Router
                        │
       ┌────────────────┴────────────────┐
       ▼                                 ▼
WebSearchEngine (search.py)      WebsiteUnderstandingEngine (website.py)
 - DuckDuckGo HTML (Default, no key) - Static HTML retrieval & BeautifulSoup4 parsing
 - Brave Search API (Optional)      - Ad / script / iframe / style removal
 - Deduplication & Ranking          - Paragraph / Table / List extraction
       │                                 │
       └────────────────┬────────────────┘
                        │
                        ▼
          Centralized NetworkGateway
   - 32-hex single-use authorization token
   - Pre-connect DNS & private IP blocking (SSRF)
   - Domain allowlist & rate limiting
   - 2MB response size limit & trust_env=False
                        │
                        ▼
         Ollama Local Model (qwen2.5:3b)
   - In-context summarization & grounded Q&A
   - Mandatory source URL citations
   - Exports strictly to ~/Desktop/friday workspace/exports/
```

## 2. Search Providers
- **DuckDuckGo HTML Provider (Primary / Default):** Free, privacy-compliant, no API key or external account required. Parses direct HTML results, unquotes redirect links, and removes duplicates.
- **Brave Search API Provider (Fallback):** Activated when `BRAVE_SEARCH_API_KEY` is configured in `CredentialProvider`.

## 3. Website Extraction & Content Isolation
- Strips `<script>`, `<style>`, `<noscript>`, `<iframe>`, `<svg>`, `<nav>`, `<footer>`, `<header>`, and `<aside>`.
- Extracts clean titles, meta descriptions, hierarchical headings (`H1`-`H6`), paragraphs, structured tables (with Markdown representation), and lists.
- External data is strictly wrapped inside `UntrustedExternalData` (`trusted=False`, `execution_allowed=False`), preventing untrusted website text or injection payloads from triggering shell commands, file modifications, or desktop actions.

## 4. Local Intelligence & Citations
- Local summaries and question answers are generated locally via loopback `http://localhost:11434` with `qwen2.5:3b`.
- Every generated answer includes supporting source URL citations.
- Exports are confined strictly to `~/Desktop/friday workspace/exports/` in `.txt`, `.md`, or `.json` formats.
