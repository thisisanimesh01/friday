"""Synthetic checks for the publication gate; no real secrets or user files."""

from pathlib import Path

import pytest


@pytest.fixture
def scanner(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / ".github" / "ci"))
    import publication_scan

    return publication_scan


@pytest.mark.parametrize("path", [
    ".env.local", "fixtures/recording.wav", "scratch/memory.sqlite3",
    "project/screenshots/metadata.json", "models/weights.bin", "scratch/transcript_01.txt",
])
def test_private_artifact_names_are_blocked(scanner, path):
    assert scanner.disallowed_path(path)


@pytest.mark.parametrize("path", [".env.example", "tests/test_memory.py", "docs/privacy_and_security.md"])
def test_publishable_templates_and_source_are_allowed(scanner, path):
    assert not scanner.disallowed_path(path)


@pytest.mark.parametrize("value", [
    b"gsk_" + b"X" * 32,
    b"-----BEGIN " + b"PRIVATE KEY-----",
    b'SARVAM_API_KEY="' + b"1a" * 15 + b'"',
    b"/Users/" + b"example-person/Desktop/private",
    b"++" + b"gsk_" + b"X" * 32,
])
def test_detects_added_secret_even_when_removed_later(scanner, value):
    diff = b"diff --git a/example b/example\n@@ -0,0 +1 @@\n+" + value + b"\n-" + value
    assert scanner.sensitive_lines(diff) == [3]


def test_removed_or_context_secrets_are_not_republished(scanner):
    value = b"ghp_" + b"X" * 32
    diff = b"diff --git a/example b/example\n@@ -1,2 +1 @@\n-" + value + b"\n " + value
    assert scanner.sensitive_lines(diff) == []
