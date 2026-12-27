# Phase 5 Mandatory Operator Acceptance

These commands are preparation only. Run them manually on macOS only after
reviewing the risks and granting the required permissions. Automated tests
must continue to use synthetic fixtures and mock native adapters.

## M1 - Application and Window Operations

Prerequisites: Automation and Accessibility permissions; a safe disposable app
such as Calculator.

```bash
FRIDAY_TEST_MODE=0 friday "open calculator"
FRIDAY_TEST_MODE=0 friday "move calculator to the left"
FRIDAY_TEST_MODE=0 friday "list windows"
```

Expected: each mutating step asks for confirmation, reports verification
separately from launch, and does not claim success when the postcondition
cannot be read.

## M2 - Settings and Authorized Workspace

Prerequisites: restore initial volume and appearance; use disposable synthetic
files only in `~/Desktop/friday_workspace/`.

```bash
FRIDAY_TEST_MODE=0 friday "show battery status"
FRIDAY_TEST_MODE=0 friday "create a Study folder in my workspace"
```

Expected: protected paths are denied, the volume/appearance is unchanged until
approval, workspace writes remain inside the authorized root, and readback is
reported accurately.

## M3 - Workflow Preview, Approval, Execution and Cancellation

```bash
FRIDAY_TEST_MODE=0 friday "Open Calculator and move it to the left."
FRIDAY_TEST_MODE=0 friday "Preview this workflow"
FRIDAY_TEST_MODE=0 friday "Remove the second step"
FRIDAY_TEST_MODE=0 friday "cancel this workflow"
```

Expected: preview performs no mutation, approval is single-use and expires,
editing invalidates the old approval, cancellation prevents pending steps,
and already-dispatched uncertainty is never described as verified success.

Do not execute live DR during coding or regression runs. Preserve initial
volume, appearance and open-window state, and stop if permissions or state
cannot be verified.
