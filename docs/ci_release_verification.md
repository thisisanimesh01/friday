# CI infrastructure and release verification

Tracking issue [#232](https://github.com/thisisanimesh01/friday/issues/232).
Baseline is main at `c5b696a`, the Phase 5.1 release. This branch changes CI,
test tooling and tests. The Phase 5.2 implementation and shared release records
are outside its scope.

The initial security findings are resolved in the [security gate review](ci_security_review.md).

## Existing coverage and gaps

The original workflow ran Ruff on tests, compiled Python and ran all pytest
cases on Ubuntu 3.12. There was no CI coverage report, dependency or static
security scan, outgoing-history scan, or runner matrix. The test suite already
has substantial privacy, macOS isolation, CLI and released Simran coverage.
The added cases exercise publication detection and independent recognition and
synthesis consent against actual production adapters with a fake HTTP boundary.

Identical test bodies exist for unhealthy semantic database handling,
deterministic math routing, model residency, and processor-query mapping.
Their phase-specific fixtures and intent should be compared before removal.
Several phase scenario tables reuse mocks and verify coarse return shapes.
A fake provider can verify routing and payloads while saying little about
acoustic quality. No repeatable timing failure was observed locally.
Keep physical and model-backed validation separate from CI.

## Checks

| Check name | Evidence |
| --- | --- |
| Ruff Lint | Existing rules, all tests and CI utilities. Production Ruff runs across all source files and rejects new path/code/message findings against the merge base. |
| Python Syntax | Compile applicable source and tests and verify the project entrypoint imports. |
| Pytest | Full regression and explicit results, including collection errors and deselection. |
| Static Security | Bandit reports medium or high severity at medium or high confidence. Existing findings remain visible and fail the gate. |
| Dependency Vulnerability Audit | Strict PyPI advisory lookup for the resolved runtime and test manifests. Lookup failure fails the check. |
| Secret and Artifact Detection | Signature, restricted path and staged/outgoing Git checks with redacted findings. |
| Privacy and Isolation | Focused privacy, provider consent, workspace and device-action isolation cases. |
| Voice Intelligence and Memory | Existing production-path conversation, fallback, streaming, silence and memory cases. |
| CLI and Platform (ubuntu-latest, Python 3.10) | Installed launcher, imports, arguments and isolated CLI cases. |
| CLI and Platform (macos-15, Python 3.11) | The same smoke checks on a standard macOS runner. |
| Coverage step in Pytest | Reuses the full execution for line and branch measurements with module groups. No percentage threshold until a baseline is reviewed. |

GitHub exposes ten job status names. The CLI check expands to two platform
statuses and coverage shares the Pytest status. Public standard runners are
free under the [GitHub runner reference](https://docs.github.com/en/actions/reference/runners/github-hosted-runners).
Actions are enabled. Main had no branch protection or applicable rules when
checked. The workflow pins first-party action SHAs, uses a read-only token,
disables checkout credential persistence, caches dependencies and cancels
superseded runs. Test jobs use a disposable home, filtered environment and an
OS network boundary in addition to the existing simulation fixtures.

## Local reproduction

Run from the dedicated worktree with its project venv. Job test selections
are in [ci.yml](../.github/workflows/ci.yml).

```bash
export PATH="$PWD/.venv/bin:$PATH"
ruff check --no-cache tests .github/ci
python .github/ci/ruff_delta.py
python -m compileall -q main.py src tests .github/ci
bash .github/ci/offline-test.sh python -m pytest -ra --durations=10 --cov=friday --cov-branch --cov-report=term-missing
python -m coverage json -o .venv/coverage-report.json
python .github/ci/coverage_summary.py .venv/coverage-report.json
python .github/ci/static_security.py
pip-audit --strict -r requirements.txt
pip-audit --strict -r .github/ci/requirements-test.txt
python .github/ci/publication_scan.py
bash .github/ci/offline-test.sh friday --version
bash .github/ci/offline-test.sh friday --help
actionlint -color=false
bash -n .github/ci/offline-test.sh
git diff --check
git diff --cached --check
```

Production Ruff recorded 110 existing findings and zero new findings.
The initial Bandit baseline returned 12 gate-level findings. The wildcard bind literal
is a denylist value. Five hash findings occur in feature bucketing or stable
identifiers, and two SQL findings interpolate fixed column lists with bound
user inputs. The document parser has existing size and markup checks that
warrant separate review. Three temporary-file or helper-path findings remain
unresolved. The initial infrastructure commit left these findings visible and did not change production code.
The full Bandit metrics also show 228 low, 11 medium and 5 high severity
findings across all confidence levels.

Initial test-manifest audit flagged pytest 9.0.2 (PYSEC-2026-1845).
After pinning 9.2.0, both audited manifests resolved successfully with no known
vulnerabilities locally. This covers the CI runtime and test manifests.
The follow-up security review adds a separate audit of the published optional audio extra.

The skipped tests are model-backed Libra variants, two live Ollama cases and
one WAV compatibility case requiring optional `soundfile`. These jobs do not
download user weights or start local services. CI coverage does not measure
physical mic/speaker behaviour, real provider timing, or subjective listening
quality. Treat these as separate supervised release evidence when required.
The publication scanner checks known signatures and typical private paths.
Human review remains mandatory for novel token formats and arbitrary text.

## Measured local baseline

Full regression on Python 3.11.13 collected **2,988**. **2,946 passed**,
**42 skipped**, **0 failed**, **0 deselected** and **0 errors** in **59.60 s**.
Privacy passed 194/194, voice and memory passed 98 with 4 optional skips, and
the CLI group passed 14/14. The change adds **18** collected cases.

| Coverage scope | Lines | Branches |
| --- | ---: | ---: |
| Overall | 68.05% | 56.14% |
| Privacy and isolation | 82.49% | 76.00% |
| Intelligence routing | 73.52% | 60.51% |
| Memory | 80.43% | 70.00% |
| Audio lifecycle and streaming | 74.94% | 61.70% |

Provider timeout and error branches, optional model initialization, and
legacy integration routes lack complete coverage. Real devices stay outside
automation. Initial hosted runtime estimate is **2–4 minutes** excluding
runner queueing. The Actions run records the actual durations.

## Release and integration policy

1. Keep this PR in draft while Phase 5.2 prepares its independent release. The
   user will choose the merge order. Refresh the second PR from the new main,
   account for any source or workflow changes, and let CI run on its new head.
2. Before any milestone merge, confirm the reviewed PR head SHA still matches
   GitHub. Require successful full regression and coverage reporting, all
   mandatory jobs, the privacy and credential audit, and approval of any live
   acceptance gate. An unresolved mandatory security finding or a merge
   conflict blocks the merge.
3. Use the normal protected merge path with a head-match condition. Kilo Code's
   user authorization for future milestone merges applies only after the
   checks and any branch rules pass. Do not use admin overrides or an
   unconditional merge workflow. Verify the resulting main SHA and its
   post-merge CI before declaring release.
4. After this workflow lands and all checks are green at least once, review
   the pending Phase 5.2 PR before proposing activation. Select the exact job
   status names in the table above in a main ruleset or branch protection.
   Require branches to be up to date if that matches the agreed merge process.
   Verify the policy on a test PR before delegating any automatic merge.
