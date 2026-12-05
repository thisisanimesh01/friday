# FRIDAY

## Introduction

FRIDAY is a terminal-based intelligent personal assistant for macOS. It runs
local-first, keeping reasoning and inference on your own machine, and layers on
natural, context-aware conversation with memory so interactions feel continuous
rather than transactional.

- **Local-first intelligence** — deterministic reasoning and local model
  inference by default; no data leaves the machine unless you explicitly enable
  an online mode.
- **Natural conversational interaction** — a single authoritative cognitive core
  handles each turn, with concise, human-like expression layered on top of an
  unchanged core personality.
- **Context-aware reasoning and memory** — follow-ups, corrections and
  cross-language references are resolved against the recent exchange, and
  durable facts are stored locally with bounded, privacy-aware retention.
- **Text and voice interaction** — type in the terminal or speak; voice input is
  transcribed locally and replies can be spoken aloud.
- **Permission-aware macOS automation** — allowlisted system actions are gated
  by a fail-closed authorization guard, so mentioning an action never executes
  it.
- **Privacy-conscious architecture** — protected locations are blocked before any
  model call, sensitive input is never persisted, and private sessions keep zero
  memory.

FRIDAY is an assistant, not a conscious being; it does not experience genuine
human emotions.

## Working Architecture

```mermaid
flowchart TD
    T["CLI text input<br/>(friday / python3 main.py)"] --> CORE
    M["Microphone input, authorized<br/>(friday m)"] --> VAD["Voice activity detection"]
    VAD --> STT["Speech recognition<br/>Whisper base (EN) / IndicConformer (HI)"]
    STT --> CORE

    CORE["CognitiveCore<br/>one authoritative decision per turn"] --> GUARD["Deterministic guards<br/>privacy · confirmation · memory · session control"]
    GUARD --> INTERP["Contextual interpretation + NLU pre-pass"]
    INTERP --> REASON["Bounded reasoning<br/>math · units · time · logic (model-free)"]
    REASON --> LANG["Language detection"]
    LANG --> AUTH["Authorization guard (fail-closed)"]
    AUTH --> DECISION{"Turn outcome"}

    DECISION -->|"RESPOND or EXIT<br/>(deterministic, no LLM call)"| RESP
    DECISION -->|"MODEL<br/>(one request per turn)"| SELECT["Model selection + session residency<br/>qwen2.5:3b (EN) / qwen3:1.7b (multilingual)"]
    SELECT --> LOCAL["Local inference (Ollama)"]
    SELECT -.->|"online / hybrid modes only"| CLOUD["Authorized optional cloud inference"]
    LOCAL --> RESP
    CLOUD --> RESP

    RESP["Apply TurnEffects"] --> MEM["Memory persistence<br/>(skipped if private or memory-disabled)"]
    MEM --> OUT["Terminal output"]
    OUT --> SPEECH["Speech synthesis<br/>Hinata 1.14x (EN) / hf_beta (HI) / text fallback (Hinglish)"]

    SAFEGUARD["Privacy and authorization safeguards<br/>protected-location block · mode-gated egress"] -.-> GUARD
    SAFEGUARD -.-> AUTH
    SAFEGUARD -.-> CLOUD
```

FRIDAY uses a single authoritative cognitive core. Text and voice inputs both
converge on `CognitiveCore.process_turn`, which makes exactly one decision per
turn and returns a typed outcome: a deterministic **RESPOND**/**EXIT** (answered
with no model call, e.g. math, unit and time conversion, session control), or a
**MODEL** request.

Only the MODEL path invokes a model, and only once per turn. The session fixes a
single resident conversational model up front — `qwen2.5:3b` for English-only
sessions, `qwen3:1.7b` for multilingual sessions — and inference runs locally via
Ollama. Authorized cloud inference is used only in explicit online or hybrid
modes; offline and private modes stay entirely local.

The privacy guard and the fail-closed authorization guard are independent of the
model and sit on the critical path: protected locations are blocked before any
inference, and action dispatch is authorized only from the original user input —
never from model output. The entry point then applies the turn's effects:
memory persistence (unless private or memory-disabled), terminal output, and
optional speech synthesis.

## CLI Usage

### Prerequisites

- macOS on Apple Silicon
- Python 3.10 or newer
- Git
- (Optional) [Ollama](https://ollama.com) for local model inference
- (Optional) The `audio` extra for voice input and spoken replies:
  `pip install -e ".[audio]"`

### Environment setup

```bash
git clone https://github.com/thisisanimesh01/friday.git
cd friday

python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

Alternatively, the one-step installer creates the virtual environment, installs
dependencies, and adds a global `friday` launcher:

```bash
chmod +x scripts/install.sh
./scripts/install.sh
```

### Required model setup

FRIDAY reasons locally with Ollama. Pull the conversational models once:

```bash
ollama pull qwen2.5:3b      # English sessions
ollama pull qwen3:1.7b      # multilingual (Hindi / Hinglish) sessions
```

Copy `.env.example` to `.env` to configure optional providers and features. Cloud
providers are optional and only used when an online or hybrid mode is explicitly
enabled; leave the API keys blank to stay fully local.

### Launch

```bash
friday                  # standard interactive text session
python3 main.py         # equivalent, without the global launcher
friday m                # microphone mode: speak commands, hear spoken replies
```

### Language selection

```bash
friday --language en    # English speech recognition
friday --language hi    # Hindi speech recognition
friday --language auto  # automatic (default)
```

English is the default experience. Pure Hindi speech is supported when
multilingual mode is enabled (`FRIDAY_LANGUAGE_MODE=multilingual`). Romanized
Hinglish text is understood and answered in text; natural Hinglish *speech* is
not available, so Hinglish replies fall back to on-screen text.

### Private and memory controls

```bash
friday --private        # incognito session, zero memory persistence
friday --no-memory      # disable memory persistence for this run
```

### Help and exit

```bash
friday --help           # list all supported commands and flags
friday --version        # show the installed version
```

Exit a session safely by typing `exit` or `quit`, saying a farewell such as
"goodbye", or pressing `Ctrl+C`.