# FRIDAY AppleScript and Shortcuts

## AppleScript

The registry exposes two reviewed templates. \`get_output_volume\` reuses the
read-only settings adapter and checks the value format. \`echo_text\` accepts
1–128 printable characters and passes them after the CLI option separator to a
fixed AppleScript handler. FRIDAY checks the returned value exactly. Neither
template requests permissions from another application. macOS controls launcher
availability and any permission denial.

The generic runner rejects all source text, including source passed to the old
raw-script endpoint. Legacy notification, playback, track lookup, Notes and
Trash templates are unavailable through this runner. Existing settings actions
retain their separate registry entries and authorization boundaries.

## Shortcuts

FRIDAY can request a bounded local inventory from the system CLI. Names are
filtered for control characters and protected references. Discovery cannot
establish workflow identity, contents or side effects. The approved list is
empty, and name-only approvals, execution, file inputs, and file outputs are
unavailable. Legacy approval files are preserved and ignored. FRIDAY does
not install, import or create shortcuts.

Automation results stay local to the current UI. Private inputs are redacted
in audit metadata. Dry runs validate without starting a native process. A
timed-out launcher reports an unverified outcome. Launcher termination does
not establish that external automation stopped. FRIDAY does not retry or claim
to cancel an in-flight native request.

## Usage

- \`--run-script get_output_volume --dry-run\` verifies template routing.
- \`--run-script echo_text --script-message "Synthetic FRIDAY check" --dry-run\`
  verifies the synthetic-text template without executing AppleScript.
- From the project checkout, run `.venv/bin/python main.py --list-shortcuts`
  for local installed-name discovery. Append `--dry-run` to preview routing.
- In a FRIDAY conversation, “Friday, list my approved shortcuts” shows the
  empty approved list.
- “Friday, mera study shortcut chala do” returns an execution-unavailable result.

Supervised acceptance may run the read-only volume template. Shortcuts
execution remains unavailable even for a manually reviewed synthetic shortcut
because FRIDAY cannot bind approval to an immutable executable definition.
