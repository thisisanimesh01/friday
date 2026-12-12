# FRIDAY 7.3 Desktop Context

FRIDAY accepts on-demand metadata requests for the foreground app, focused
window, active displays and focused window display. App disclosure is
restricted to fixed labels for the canonical system copies of Calculator,
TextEdit and Terminal. Other apps return a generic restriction. App-only
and display-only requests require no Accessibility permission.

The existing Swift helper uses NSWorkspace for foreground identity and
Accessibility to identify the focused window owned by that process. The
native code rechecks the foreground process, its launch identity, and the
focused window and geometry before returning. Window position and size
are in points with a top-left origin. Fullscreen and minimized states
appear only when macOS reports them, and a minimized window may have no
eligible focus. An untrusted Accessibility caller receives a permission
status without a permission prompt.

Display configuration comes from Core Graphics without recording screen
pixels. Resolution is in pixels. FRIDAY uses the largest window overlap
for display association and declines ties or windows with no overlap.
Display numbers identify displays in the current result.

Desktop observation omits window titles, paths, URLs, contents, and lists
of unrelated apps or windows at the provider boundary. The decoder
rejects unexpected fields and unverified identity. Results stay in the
terminal and outside providers, conversation history and audit logs.
Speech may acknowledge completion with a generic phrase. Screen capture
and OCR retain their existing separate authorization boundaries.

## Verified simulated commands

Run from the repository with the existing project virtual environment.

```sh
.venv/bin/python main.py --foreground-app --dry-run
.venv/bin/python main.py --active-window --dry-run
.venv/bin/python main.py --display-layout --dry-run
.venv/bin/python main.py --active-window-display --dry-run
.venv/bin/python main.py --ask-desktop 'Tell me about this window' --dry-run
```

The preview confirms that no desktop metadata was read. To verify
synthetic privacy and local-only behavior under the test guard, run:

```sh
bash .github/ci/offline-test.sh .venv/bin/python -m pytest -q \
  tests/test_desktop_context.py tests/test_desktop_observation.py
```

## Supervised live acceptance

Use Calculator and a blank TextEdit window. The four-second delay gives
you time to select the harmless app manually. Run each command separately.

1. Run `sleep 4 && .venv/bin/python main.py --foreground-app` and bring
   Calculator forward. Expect Calculator as the foreground app. Repeat
   with blank TextEdit and verify that the fresh request reports TextEdit.
2. Run `sleep 4 && .venv/bin/python main.py --active-window` and bring
   Calculator forward. Verify the bounds and any supported state fields.
   If Accessibility is unavailable, verify the permission message.
3. Run `.venv/bin/python main.py --display-layout` and verify the display
   count and resolutions. Run `sleep 4 && .venv/bin/python main.py
   --active-window-display` with Calculator in focus. Verify its display
   association or the accurate unavailable or ambiguous status.
4. Run `sleep 4 && .venv/bin/python main.py --ask-desktop 'Which application
   am I using?'` and bring Calculator forward. Verify the local answer.
   `Read text on my screen` should produce a capability limitation.
5. Use the synthetic privacy tests above to check protected app names,
   sensitive title rejection, stale responses and missing permission.
   Confirm the supervised commands produced no screenshot, capture prompt
   or unintended system changes.

Automated verification type-checks Swift and mocks desktop observation.
The live steps are reserved for personal acceptance.

## Phase 7.4 supervised acceptance

Keep Calculator and a blank TextEdit window available. Focused-window fields
require macOS Accessibility authorization. Use an approved Calculator window
as the first foreground target. Launch from the repository with the existing
project virtual environment.

For the typed sequence, focus Calculator during the first eight seconds.
When the terminal prints the TextEdit instruction, switch to blank TextEdit
and keep it focused until the sequence ends. The pipe feeds one interactive
FRIDAY session, so the questions share one reference.

```sh
{
  sleep 8
  printf '%s\n' 'Which application am I using?' 'Is it fullscreen?' \
    'What is its size?' 'Which display is it on?' 'What about it?'
  sleep 15
  printf '%s\n' 'Switch to blank TextEdit now.' >&2
  sleep 8
  printf '%s\n' 'Is it fullscreen?' 'Which application am I using?' 'exit'
} | .venv/bin/python main.py --mode offline --no-memory
```

Check that the initial result identifies Calculator, then shows the
fullscreen state, dimensions, and associated display or an explicit display
limitation. “What about it?” should ask which detail you mean. The first
follow-up after the switch should report a context change. The explicit app
query should identify TextEdit.

For supervised voice acceptance, start the existing voice entry with the
approved provider configuration. Do not add a wake-word option.

```sh
.venv/bin/python main.py --voice-input --speak --mode online --no-memory
```

Focus Calculator, ask “Which application am I using?” and wait for the
response. Ask “Is it fullscreen?” and verify the result in the terminal.
Any audible acknowledgment should be generic. Stop the session after testing.
Confirm both sessions created no screenshots, capture prompts or unintended
system changes. Share only pass/fail and any general limitation.

One display is sufficient for personal acceptance. The offline tests cover
a synthetic single display, a window spanning multiple displays, equal
overlap, missing displays, and invalid geometry.

```sh
bash .github/ci/offline-test.sh .venv/bin/python -m pytest -q \
  tests/test_desktop_followup.py tests/test_desktop_observation.py \
  tests/test_candidate_voice_entry.py
```

An app-only question binds app identity without reading a window. The first
successful window follow-up binds that window. An explicit new app or window
query can establish a new reference. A display layout request is standalone.
A reference expires after 60 seconds of inactivity and is cleared when the
conversation changes topic or the observation fails verification.
