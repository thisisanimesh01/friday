# FRIDAY

## Introduction

FRIDAY is a macOS assistant for text and voice conversation in English, Hindi
and Hinglish.

## Working Architecture

FRIDAY operates online first with Groq as the primary intelligence provider and
Gemini as the secondary provider. Voice recognition uses Groq
`whisper-large-v3`. Production spoken replies use Hannah in English through Groq
`canopylabs/orpheus-v1-english`. Other replies remain available as text.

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
friday --mode online --speak --confirm-cloud-tts --confirm-free-tier
friday --voice-info
```

The CLI starts in text mode. `--speak` enables voice output for a text session
and automatically selects Hannah. `--hannah` is an equivalent explicit
selection. Microphone input requires a separate input option. The two
confirmation flags authorize cloud speech and attest to free-tier eligibility
for the invocation. Production speech requires online mode and working Groq
credentials. Offline or private mode, unavailable connectivity, missing
authorization or credentials, exhausted quota, provider errors, and invalid
audio leave the response in text.

Legacy voice, profile, and provider selections have no effect on production
speech. `--voice-info` reports the production voice and availability under
the current authorization. Use the mocked Hannah dry-run check for validation
without live inference.
