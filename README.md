# FRIDAY

## Introduction

FRIDAY is a macOS assistant for text and voice conversation in English, Hindi
and Hinglish.

## Working Architecture

FRIDAY operates online first with Groq as the primary intelligence provider and
Gemini as the secondary provider. Voice recognition uses Groq
`whisper-large-v3`. Spoken replies use one voice across all three languages:
Sarvam `bulbul:v4-flash`, speaker `simran_enhi_customer`, profile
`sarvam-simran`, at 1.00× pace.

Automatic mode falls back to local Ollama for text-only operation when offline
and resumes cloud operation when connectivity returns. Conversational context
is bounded to the session.

## CLI Usage

On macOS, install FRIDAY inside a Python virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[audio]"
```

Use `.env.example` to configure the project-local `.env`. Keep the file
private with `chmod 600 .env`. Configure `GROQ_API`, `GEMINI_API` and
`SARVAM_API_KEY` for the cloud providers you use. Enable
`ALLOW_CLOUD_FALLBACK`, `CLOUD_STT_AUTHORIZED` and `CLOUD_TTS_AUTHORIZED`
only when you authorize those services. Install Ollama and the configured local
model before testing offline operation.

```bash
friday --help
friday --mode auto --no-memory
friday --mode offline --provider ollama --no-memory
friday --conversation-test --mode auto --language auto
```

Conversation test mode uses the live microphone and cloud speech providers
with desktop actions and persistent memory disabled. Use synthetic prompts
when testing. Type `quit` in text mode or press Ctrl+C to end the session.
