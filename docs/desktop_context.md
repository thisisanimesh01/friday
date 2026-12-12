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
