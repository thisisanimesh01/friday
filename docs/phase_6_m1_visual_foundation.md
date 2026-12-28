# Phase 6 M1 — Privacy-safe capture and visual observation

## Native capture and authorization

Friday supports one screenshot of the reviewed foreground system Calculator
window. On the installed macOS CLI, `screencapture -l <windowid>` selects a
Quartz window. `screencapture -D <display>` selects a one-based display index.
The previous display branch passed a display ordinal to `-l`. Fullscreen,
display and region capture are unavailable because the current integration
cannot establish adequate privacy and targeting guarantees for those modes.
They return a refusal before authorization or native dispatch. No capture ever
falls back to the screen.

The CLI keeps a session key for the conversation. Review binds a one-use grant
to that key, the capture mode, the output request, the Calculator bundle and
PID, the Quartz window ID, the window bounds, and the display identity, ordered
topology and backing scale. Confirmation requires the code for that session.
The capture adapter claims the grant under a lock, independently reads the
target, and consumes the grant only after matching that observation. Expiry
uses a monotonic clock. Cancellation invalidates the claim before dispatch
or prevents publication if the operation is already underway.

The native helper passively checks Screen Recording permission and returns
fresh, nonce-bound metadata. Capture inspection protocol version 3 includes the
display IDs, order, Quartz bounds and scale. A window must lie wholly inside
one uniquely identified display. Missing metadata, changed order or bounds,
ambiguous overlap and unsupported scaling fail closed. Friday verifies the
target before and after the native call and verifies the PNG dimensions against
the approved window points and backing scale. Title and window metadata are risk
signals. They cannot establish that there are no sensitive pixels or rule out a
transient visual change between observations.

## Artifacts and read-only commands

The native command writes to a private temporary directory. Friday validates
the PNG, strips metadata, publishes exclusively inside the authorized workspace
screenshots directory and reads the artifact back relative to that verified
directory. A failed readback is not registered as the latest Calculator capture.
Only a successful Calculator capture updates that registration. Read-only
display and window queries use existing scoped metadata observers. They do not
acquire pixels and report unavailable metadata as unavailable.

## Automated verification

The machine-readable case inventory is `tests/phase6_m1_capture_cases.json`.
Each contract exercises the actual conversation, registry and capture path
against independently recorded simulator observations. The same evaluator
grades genuine runs and injected negative controls. Codes and temporary paths
are omitted from reports. The benchmark measures the same scenario execution
and derives its violation counters from the observed evidence.

```sh
bash .github/ci/offline-test.sh python -m pytest -q \
  tests/test_phase6_m1_visual_foundation.py \
  tests/test_phase6_m1_acceptance_integrity.py \
  tests/test_capture_execution_boundary.py tests/test_desktop_observation.py
bash .github/ci/offline-test.sh python benchmarks/phase6_m1_visual_benchmark.py
```

The optional `FRIDAY_PHASE6_REPORT` and `FRIDAY_PHASE6_NEGATIVE_REPORT`
environment variables name JSON files for the scenario observations and control
rejections. To pass them through the isolation wrapper, place
`env FRIDAY_PHASE6_REPORT=... FRIDAY_PHASE6_NEGATIVE_REPORT=...` before
`python -m pytest` within the wrapped command.

## Operator-controlled acceptance

Physical acceptance remains pending. Only the operator may perform these steps
with a cleared disposable Calculator window and the system’s existing permissions.

1. Build the metadata helper from the current checkout. Use the repository
   virtual environment for Friday and retain its ordinary permission controls.

   ```sh
   swiftc src/friday/macos/bin/friday_desktop_context.swift \
     -o src/friday/macos/bin/friday_capture_context
   PYTHON_DOTENV_DISABLED=1 python main.py --mode offline
   ```

2. Ask “Show screen information”, “Show the screen information”, “Show display
   information” and “Show my active window geometry”. Record whether the displayed
   metadata agrees with macOS. A missing helper or permission should yield
   unavailable metadata.
3. With only the disposable Calculator window selected, request a screenshot and
   say “Cancel the capture.” Confirm that no screenshot appears. In a new
   review, change the target or display arrangement before replying with the code.
   Friday should refuse or discard the capture.
4. If satisfied that the Calculator window contains only disposable material,
   request a fresh capture and confirm with the displayed code. Verify the
   selected window, dimensions, and single workspace artifact. Repeat the same
   code and verify that no additional file appears.
5. Requests for whole-screen, secondary-display and region screenshots should
   be refused. Record those outcomes separately from the Calculator check.

A successful simulated run verifies dispatch and artifact handling under the
fixture conditions. It does not establish native pixel correctness or physical
acceptance.

To check local OCR on the same approved Calculator artifact, continue in the
same conversation with [the M2 operator steps](phase_6_m2_local_ocr.md#operator-controlled-acceptance).
