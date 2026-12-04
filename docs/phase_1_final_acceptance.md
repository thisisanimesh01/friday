# FRIDAY — Phase 1 Final Voice and HYBRID Acceptance Report

## Verified Baseline
- Merged main: `7ab6267b8ab52160f50af500778358c4b052a563` (PR #172).
- Local candidate tree verified tree-equivalent to main at branch point.
- Milestone #2 (Phase 1 — Core Intelligence) remains **open** pending physical acceptance.

## English Text Acceptance (conditional)
- Terminal dry-run: **13/15** passed.
- Regression: **1924** passed.
- Safety and authorization checks passed as reported (PR #172).
- PR #172 merged.
- This is **conditional** acceptance. Complete intelligence accuracy is **not** claimed.

### Unresolved defects (tracked, no sentence-specific patches)
1. **Multi-turn arithmetic** — spending 200 from a previous result of 900 did not produce 700.
2. **Semantic preference retrieval** — "Which fruit do I prefer?" failed after a successful correction.

## Automated Voice Readiness (synthetic fixtures — no physical mic/camera, no protected assets)
`tests/phase_1_final_voice_readiness.py` — **10/10** checks passed:
- Microphone enumeration + initialization (synthetic device).
- Speech recognition pipeline (VAD speech/silence discrimination).
- Complete utterance handling + silence endpointing.
- TTS initialization + approved speed **1.14x** (hinata, 200 wpm / 175).
- Streaming response playback.
- Microphone recovery after playback (state restored to LISTENING).
- Self-listening prevention (mic muted during playback).
- Cancellation and graceful exit.
- Resource cleanup (streams closed == opened).
- Cold vs warm latency measured separately (synthetic pipeline; not physical device latency).

## HYBRID Intelligence Validation (simulated providers)
`tests/phase_1_final_hybrid_validation.py` — **9/9** checks passed:
- Deterministic reasoning for suitable calculations (DETERMINISTIC, 0 model calls).
- Local model for ordinary conversation offline (LOCAL_OLLAMA).
- Authorized online capability when available (**SIMULATED** CLOUD for a non-conversation complex request in online mode).
- Cloud fallback only when explicitly permitted (no permission → not CLOUD).
- Private sessions never transmit (never CLOUD).
- Graceful offline fallback (LOCAL_OLLAMA; provider-unavailable message when local is down).
- No duplicate model requests (exactly 1; bounded continuation only).
- No fabricated execution claims.

## Actual vs Simulated Validation
- **Actual**: local Ollama qwen2.5:3b routing, deterministic reasoner, memory readback, negation/action dispatch (synthetic fixture), full regression, voice pipeline logic with synthetic devices.
- **Simulated**: hosted cloud provider selection (no credentials, no paid services, no live hosted calls). Live provider verification was **not** performed.
- **Not performed**: physical microphone capture, physical playback, camera (never activated).

## Latency and Resource Measurements (synthetic)
- Voice pipeline cold ≈ 3.77 ms, warm avg ≈ 3.77 ms (synthetic; not physical device latency).
- Deterministic turns < 4 ms; local model turns ~1–11 s (qwen2.5:3b, Apple M1).
- Streams opened == closed (no leaks) in the readiness run.

## Regression Results
- `pytest`: **1924 passed, 0 failed**.
- `ruff check tests/`: **clean**.
- `python -m compileall -q .`: **pass**.

## Privacy Verdict
- No protected personal directories or production memory accessed by the agent.
- Voice assets (Kokoro ONNX, Hinata embedding) are read only by the user's own authorized run; the agent did not read them.
- Synthetic/redacted evidence only; local secret/identifier scan clean.
- No credentials/private paths published; reviewed files staged explicitly (no `git add .`).
- No unauthorized microphone/camera/screen capture.

## GitHub Issue and PR Status
- Acceptance issue: #173 (milestone #2).
- Branch: `test/friday-phase-1-final-acceptance`.
- PR: linked under milestone #2 (number/URL in final report); exact-SHA CI verified.
- Not pushed to main; not merged without approval; milestone #2 not closed.

## Exact Isolated Voice Launch Command (English, HYBRID, text+voice; Python 3.11.13)
Does not modify the stable global launcher. Isolates memory, logs, adaptive preferences and runtime storage in a secure temp dir; preserves the approved voice assets and 1.14x speed. The user runs this for the physical test.

```bash
cd ~/Desktop/project/friday-development
WRAP="$(mktemp -t friday_voice.XXXXXX).py"
cat > "$WRAP" <<'PY'
import os, sys, tempfile, logging
root = tempfile.mkdtemp(prefix="friday-voice-"); os.chmod(root, 0o700)
os.environ.update({
    "FRIDAY_MODE": "hybrid", "FRIDAY_LANGUAGE_MODE": "english", "FRIDAY_LANGUAGE": "en",
    "LLM_PROVIDER": "auto", "OLLAMA_MODEL": "qwen2.5:3b", "FRIDAY_MEMORY_ENABLED": "true",
    "TTS_ENGINE": "neural", "TTS_VOICE": "hinata", "TTS_VOICE_PROFILE": "hinata",
    "FRIDAY_STARTUP_GREETING": "false", "FRIDAY_TERMINAL_COLOR": "false", "NO_COLOR": "1",
    "TMPDIR": root,
})
sys.path.insert(0, "src")
import friday.memory.local as local
local.DB = os.path.join(root, "memory.db"); local.init_db()
import friday.logger as lg
for h in list(logging.getLogger().handlers):
    if isinstance(h, lg._PrivateModeFileHandler):
        logging.getLogger().removeHandler(h); h.close()
fh = lg._PrivateModeFileHandler(os.path.join(root, "friday.log"), maxBytes=5*1024*1024, backupCount=3, encoding="utf-8")
fh.setLevel(logging.DEBUG); fh.setFormatter(lg.formatter); logging.getLogger().addHandler(fh)
import friday.adaptive_policy as ap
from pathlib import Path
ap._policy_path = lambda: Path(root) / "adaptive_policy.json"
print("[voice] isolated root:", root, file=sys.stderr)
from friday.cli import main
sys.argv = ["main.py", "--quiet", "--voice"]
raise SystemExit(main())
PY
.venv/bin/python "$WRAP"
```

## Supervised Physical Test (user performs; agent does not)
1. Natural greeting — FRIDAY greets and speaks.
2. Complete spoken sentence recognition — speak one full sentence; it is transcribed.
3. Conversational follow-up — ask a follow-up that depends on the prior turn.
4. Mathematical reasoning — ask a rate/arithmetic question; verify the number.
5. Memory storage and recall — state a preference, change it, recall it.
6. Voice clarity and approved speed — confirm clear speech at 1.14x.
7. Microphone recovery after speech — speak again after FRIDAY talks.
8. Offline capability awareness — ask what it can do offline.
9. Authorized online capability — ask a live-info question (only if online).
10. Graceful conversation exit — say goodbye; confirm clean shutdown.

## Remaining Limitations
- Conditional text acceptance only; complete intelligence accuracy not claimed.
- Multi-turn arithmetic chaining and "which … do I prefer" recall remain unresolved (tracked).
- Cloud provider validation is simulated; live provider not verified.
- Physical microphone/playback not tested by the agent (user performs).
- Conversational feedback adaptation → Phase 2; advanced memory/summaries → Phase 3; advanced factual verification → Phase 8.
- Hindi/Hinglish paused. Approved personality, voice (Kokoro/Hinata), 1.14x speed, qwen2.5:3b, English-only, automatic HYBRID, stable launcher unchanged.