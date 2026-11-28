# Milestone 8.3: Intelligent Web Research & Real-Time Information

## Overview
Milestone 8.3 delivers an autonomous, verifiable, and hallucination-resistant web research engine integrated with Friday's centralized NetworkGateway and local Ollama (`qwen2.5:3b`). It introduces multi-source research synthesis, claim-level evidence verification, contradiction detection, and public keyless adapters for live real-time information (weather, currency rates, and academic publications).

---

## Architecture & Components

```
User Intent / CLI (--research / --weather / --exchange-rate / --find-papers)
       │
       ▼
macOS Router / ActionRegistry (Risk: READ_ONLY)
       │
       ├─────────────────────────────────┬─────────────────────────────────┐
       ▼                                 ▼                                 ▼
IntelligentResearchEngine         RealTimeInfoEngine              WebSearchEngine
(Subquestion Decomposition,       (Open-Meteo Weather,            (DuckDuckGo HTML POST,
 Multi-Source Deduplication,       Crossref Papers,                Brave Search API)
 Evidence & Contradictions)        Frankfurter Exchange Rates)             │
       │                                 │                                 │
       └─────────────────────────────────┴─────────────────────────────────┘
                                         │
                                         ▼
                                   NetworkGateway
            (SSRF, IP Validation, Cryptographic Tokens, Domain Allowlist)
```

### 1. Research Engine (`src/friday/network/research.py`)
- **Topic Decomposition**: Splits research queries into structured subquestions based on intent heuristics (overview, architecture, comparison, evolution).
- **Multi-Source Retrieval**:
  - `quick`: 3 sources
  - `standard`: 5 sources
  - `deep`: 10 sources
- **Deduplication**: Content hashing (`SHA256`) rejects syndicated mirror articles.
- **Evidence Model**: `EvidenceItem` tracks the exact claim, source URL, domain, confidence rating, and verbatim quotation.
- **Contradiction Detection**: Detects divergence in claims across independent domains.
- **Local Synthesis**: Uses local Ollama (`qwen2.5:3b`) with source-grounded prompts and extractive fallback.
- **Exports**: Saves reports cleanly to `~/Desktop/friday workspace/exports/` in `.txt`, `.md`, or `.json`.
- **Bounded Session Context**: Supports up to 5 multi-turn follow-ups per session.

### 2. Real-Time Information Adapters (`src/friday/network/realtime.py`)
- **Weather**: Open-Meteo API (`api.open-meteo.com`) provides temperature, wind speed, and weather condition without requiring API keys.
- **Currency Exchange Rates**: Frankfurter API (`api.frankfurter.dev`) provides fiat exchange rates.
- **Academic Paper Discovery**: Crossref API (`api.crossref.org`) returns DOI, authors, and metadata.
- **News Headlines**: DuckDuckGo search queries for public news topics.

---

## CLI Usage

```bash
# Intelligent Research
friday --research "Quantum Computing algorithms" --research-depth standard
friday --fact-check "Is python an interpreted language?"

# Real-Time Information
friday --weather Delhi
friday --exchange-rate USD INR
friday --find-papers "Attention Is All You Need"
friday --news "Robotics"
```
