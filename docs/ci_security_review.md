# Security gate review for PR #233

These are the original 12 gate-level findings from Bandit 1.9.4. Paths are
relative to `src/friday`. The review preserves the released voice profile and
does not touch Phase 5.2 files.

| Rule | Severity / confidence | Module and function | Implication, safeguards and resolution |
| --- | --- | --- | --- |
| B104 | Medium / medium | `browser.security.BrowserSecurityEnforcer.validate_navigation_url` | Justified denylist use. The literal was a blocked destination, with scheme, runtime policy and gateway checks. Explicitly reject unspecified IPs through the IP parser. A test verifies early denial. |
| B314 | Medium / high | `macos.document_intelligence._read_docx` | Parser hardening gap for untrusted markup and encodings. The existing code bounded ZIP member bytes, avoided extraction and rejected DTD keywords. Pass the bounded bytes to defusedxml with DTD rejection and entity/external-reference protection. Tests cover UTF-8, UTF-16 and member limits. |
| B108 | Medium / medium | `macos.document_intelligence.create_synthetic_pdf` | Genuine shared-directory temporary-file risk. The helper validated the output workspace and cleaned up the temporary file, but opened Swift source in a predictable shared location. Use a private temporary directory and pass JSON on stdin to fixed Swift code. Tests cover data separation and cleanup on success and timeout. |
| B108 | Medium / medium | `macos.ocr.get_ocr_helper_binary_path` | Genuine executable trust failure. The shared-directory fallback checked executability without checking provenance. Remove it and use the packaged helper and system compiler. Tests prove lookup stays in the package and compiler invocation has a fixed executable and bounded arguments. |
| B108 | Medium / medium | `macos.ocr.create_synthetic_ground_truth_image` | Genuine shared-directory and source interpolation risk. The output was workspace-validated, but input text and other values were substituted into a shared-file Swift script. Use a private temporary directory and pass JSON on stdin to fixed Swift code. Tests cover data separation and cleanup. |
| B324 | High / high | `memory.embedder.embed`, word unigrams | Justified lexical bucketing. The digest selects a vector index and sign without enforcing identity, integrity or authorization. Mark non-security use explicitly and preserve existing vectors. |
| B324 | High / high | `memory.embedder.embed`, character trigrams | Justified lexical bucketing. The digest is used only for offline similarity features. Mark non-security use explicitly and retain the deterministic embedding regression. |
| B608 | Medium / medium | `memory.local.get_memory_record` | Justified SQL. The projection is a fixed module constant and SQLite binds the record ID. Keep a line-specific B608 exception. A synthetic database test checks successful lookup and literal quoted input. |
| B608 | Medium / medium | `memory.local.get_entity` | Justified SQL. The relationship gate still runs before the query. The projection is a fixed module constant and SQLite binds the entity ID. Keep a line-specific B608 exception and test actual lookup. |
| B324 | High / high | `memory.relationships._eid` | Justified legacy entity key. The digest is a deterministic lookup identifier, with memory access controlled independently. Changing the algorithm would alter persisted references. Mark non-security use and verify the stable key. |
| B324 | High / high | `memory.relationships.record_from_text`, explicit relation | Justified legacy link key built from the existing endpoint IDs and relation type. Relationship authorization and storage rules remain in force. Mark non-security use while preserving the persisted key format. |
| B324 | High / high | `memory.relationships.record_from_text`, inferred association | Justified legacy link key with the same independent memory safeguards. Mark non-security use and preserve the ID derivation. |

Swift execution stays an argument-list subprocess with fixed system executable
paths and timeouts. The new tests stub both the compiler and Swift interpreter.
Production helper binaries continue to assume the package installation is
trusted. No device or native process was exercised by these tests.

## Ruff cleanup plan

The original 110 findings were 35 F401, 25 I001, 15 W292, 11 F821, 10 E402,
5 F841, 3 E702, 2 F541, and one each of E741, W293, E701 and F811.
The security patch resolves one I001 without introducing a new finding.
Triage the 11 undefined names first against executable paths. Then review the
redefinition and unused code, checking whether imports have load-order or
registration effects. Keep import-order and formatting fixes in separate
module-sized commits. Continue blocking newly introduced findings while
reducing the baseline in reviewed batches.

## Optional voice dependencies

CI now resolves and audits the published `project.optional-dependencies.audio`
extra using the manifest from `pyproject.toml`. This covers the declared
sounddevice, soundfile and Kokoro bindings with their resolved dependencies.
It does not initialize hardware, download voice models or run inference.
Platform-specific manual tools and private model assets remain outside the
scope of the advisory check. The existing provider payload and Simran tests
remain active.

## Local verification

The isolated full suite collected 3,003 tests. It passed 2,961, skipped 42,
failed 0 and deselected 0 in 102.42 seconds. The focused security, privacy
and memory checks passed 35/35 after the final helper-path test adjustment.
The change adds 15 collected cases. Line coverage was 68.25% and branch
coverage was 56.30%. Bandit reported zero gate-level findings, with 228 low
and four below-threshold medium findings still visible in the scan summary.
Ruff, compileall, workflow validation and Git whitespace checks passed.
The local optional audio advisory audit reported no known vulnerabilities.
