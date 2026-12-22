"""Regression tests for Phase 1 M2: protected directories & workspace confinement.

Covers the centralized fail-closed filesystem security policy:
* M2 protected directories ``~/Documents/me`` and ``~/Documents/she`` are
  permanently denied (M1 ``~/Desktop/me and she`` remains preserved).
* Authorized artifact workspace ``~/Desktop/friday_workspace`` with lazy
  subdirectory creation.
* Centralized authorization: workspace allowed, protected always denied,
  other locations require explicit scoped authorization (fail closed).
* Bypass prevention: traversal, tilde/env references, symlinks, hard links,
  case-insensitive macOS matching, Unicode normalization, recursive operations,
  source/destination authorization, archive-entry traversal.

All tests run against temporary synthetic fixtures only. The real protected
directories are never inspected, read, or listed.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from friday.sandbox import workspace_io
from friday.security import path_validator, privacy_guard
from friday.security.privacy_guard import (
    AuthorizationDecision,
    PrivacyViolationError,
    authorize_filesystem_operation,
    ensure_workspace_layout,
    get_workspace_path,
    grant_scoped_authorization,
    is_path_permanently_protected,
    is_scoped_authorized,
    is_within_workspace,
    references_protected_location,
    revoke_scoped_authorization,
    sanitize_privacy_string,
    validate_archive_entry,
    validate_workspace_path,
)

# ── Helpers ─────────────────────────────────────────────────────────────────


def _make_fake_protected(tmp_path: Path) -> tuple[Path, Path]:
    """Create synthetic M2 protected directories in a temp fixture.

    Returns (me_dir, she_dir). Neither is ever read or listed.
    """
    me = tmp_path / "Documents" / "me"
    she = tmp_path / "Documents" / "she"
    me.mkdir(parents=True)
    she.mkdir(parents=True)
    return me, she


def _patch_protected(monkeypatch, tmp_path: Path) -> tuple[Path, Path]:
    me, she = _make_fake_protected(tmp_path)
    monkeypatch.setattr(
        privacy_guard,
        "BLOCKED_LOCATIONS",
        [me, she,
         tmp_path / "Pictures" / "Photos Library.photoslibrary",
         tmp_path / "Library" / "Messages",
         tmp_path / "Library" / "Keychains",
         tmp_path / "Library" / "Mail",
         tmp_path / ".ssh",
         tmp_path / ".aws",
         tmp_path / ".gnupg"],
    )
    return me, she


def _patch_workspace(monkeypatch, tmp_path: Path) -> Path:
    workspace = tmp_path / "friday_workspace"
    workspace.mkdir()
    monkeypatch.setattr(privacy_guard, "WORKSPACE_ROOT", workspace)
    return workspace


# ── M2 protected directories are permanently denied ─────────────────────────


def test_m2_protected_directories_denied(tmp_path, monkeypatch):
    me, she = _patch_protected(monkeypatch, tmp_path)
    assert is_path_permanently_protected(me) is True
    assert is_path_permanently_protected(she) is True
    assert is_path_permanently_protected(me / "notes.txt") is True
    assert is_path_permanently_protected(she / "sub" / "deep" / "file.png") is True


def test_m2_protected_case_insensitive(tmp_path, monkeypatch):
    me, she = _patch_protected(monkeypatch, tmp_path)
    assert is_path_permanently_protected(me.parent / "ME") is True
    assert is_path_permanently_protected(she.parent / "SHE" / "SECRET.JPG") is True
    assert is_path_permanently_protected(str(me) + "/../Me/data.pdf") is True


def test_m2_protected_unicode_normalization(tmp_path, monkeypatch):
    me, she = _patch_protected(monkeypatch, tmp_path)
    accented = tmp_path / "Documents" / "caf\u00e9"
    accented.mkdir()
    monkeypatch.setattr(
        privacy_guard, "BLOCKED_LOCATIONS",
        privacy_guard.BLOCKED_LOCATIONS + [accented],
    )
    decomposed = tmp_path / "Documents" / "cafe\u0301"
    assert references_protected_location(decomposed) is True
    assert is_path_permanently_protected(decomposed) is True


def test_m2_protected_tilde_expansion(monkeypatch, tmp_path):
    me, she = _patch_protected(monkeypatch, tmp_path)
    home = tmp_path
    monkeypatch.setattr(Path, "home", lambda: home)
    # Repoint blocked locations to the synthetic home so tilde expansion lands
    # on the fake protected directory (never the real user directory).
    monkeypatch.setattr(
        privacy_guard, "BLOCKED_LOCATIONS",
        [me, she],
    )
    assert is_path_permanently_protected("~/Documents/me") is True
    assert is_path_permanently_protected("~/Documents/she/photo.jpg") is True
    assert is_path_permanently_protected("~/DOCUMENTS/ME") is True


def test_m1_protected_folder_preserved(tmp_path, monkeypatch):
    # M1 baseline remains protected alongside M2.
    me, she = _patch_protected(monkeypatch, tmp_path)
    m1 = tmp_path / "Desktop" / "me and she"
    monkeypatch.setattr(
        privacy_guard, "BLOCKED_LOCATIONS",
        [m1, me, she],
    )
    assert is_path_permanently_protected(m1) is True
    assert is_path_permanently_protected(m1 / "secret.jpg") is True
    assert is_path_permanently_protected("~/Desktop/me and she") is True


def test_m2_protected_denial_overrides_authorization(tmp_path, monkeypatch):
    me, she = _patch_protected(monkeypatch, tmp_path)
    _patch_workspace(monkeypatch, tmp_path)
    # A path inside the workspace would normally be allowed, but a protected
    # target nested under it is always denied.
    assert authorize_filesystem_operation(me, "read") is AuthorizationDecision.DENIED
    assert authorize_filesystem_operation(she / "notes.txt", "write") is AuthorizationDecision.DENIED
    assert is_within_workspace(me) is False


def test_protected_path_cannot_be_scope_authorized(tmp_path, monkeypatch):
    me, _ = _patch_protected(monkeypatch, tmp_path)
    with pytest.raises(PermissionError):
        grant_scoped_authorization(me, ["read", "write"])
    assert is_scoped_authorized(me, "read") is False


# ── Centralized authorization ───────────────────────────────────────────────


def test_authorize_workspace_path_allowed(tmp_path, monkeypatch):
    _patch_protected(monkeypatch, tmp_path)
    workspace = _patch_workspace(monkeypatch, tmp_path)
    assert authorize_filesystem_operation(workspace / "documents" / "a.txt", "read") is AuthorizationDecision.ALLOWED
    assert authorize_filesystem_operation(workspace / "exports" / "out.json", "write") is AuthorizationDecision.ALLOWED
    assert authorize_filesystem_operation(workspace, "list") is AuthorizationDecision.ALLOWED


def test_authorize_outside_workspace_requires_scoped_authorization(tmp_path, monkeypatch):
    _patch_protected(monkeypatch, tmp_path)
    _patch_workspace(monkeypatch, tmp_path)
    assert authorize_filesystem_operation("/etc/hosts", "read") is AuthorizationDecision.REQUIRES_SCOPED_AUTHORIZATION
    assert authorize_filesystem_operation(str(tmp_path / "outside.txt"), "write") is AuthorizationDecision.REQUIRES_SCOPED_AUTHORIZATION
    assert authorize_filesystem_operation("", "read") is AuthorizationDecision.DENIED
    assert authorize_filesystem_operation(None, "read") is AuthorizationDecision.DENIED  # type: ignore[arg-type]


def test_authorize_scoped_authorization_granted(tmp_path, monkeypatch):
    _patch_protected(monkeypatch, tmp_path)
    _patch_workspace(monkeypatch, tmp_path)
    outside = tmp_path / "outside" / "allowed.txt"
    grant_scoped_authorization(outside, ["read", "write"])
    assert authorize_filesystem_operation(outside, "read") is AuthorizationDecision.ALLOWED
    assert authorize_filesystem_operation(outside, "write") is AuthorizationDecision.ALLOWED
    assert authorize_filesystem_operation(outside, "delete") is AuthorizationDecision.REQUIRES_SCOPED_AUTHORIZATION
    revoke_scoped_authorization(outside)
    assert authorize_filesystem_operation(outside, "read") is AuthorizationDecision.REQUIRES_SCOPED_AUTHORIZATION


def test_authorize_star_scoped_authorization(tmp_path, monkeypatch):
    _patch_protected(monkeypatch, tmp_path)
    _patch_workspace(monkeypatch, tmp_path)
    outside = tmp_path / "outside" / "star.txt"
    grant_scoped_authorization(outside, ["*"])
    assert authorize_filesystem_operation(outside, "read") is AuthorizationDecision.ALLOWED
    assert authorize_filesystem_operation(outside, "delete") is AuthorizationDecision.ALLOWED


# ── Workspace confinement & lazy subdirectory creation ──────────────────────


def test_ensure_workspace_layout_creates_authorized_subdirs(tmp_path, monkeypatch):
    _patch_protected(monkeypatch, tmp_path)
    workspace = _patch_workspace(monkeypatch, tmp_path)
    root = ensure_workspace_layout()
    assert root == workspace
    for sub in privacy_guard.WORKSPACE_SUBDIRS:
        assert (workspace / sub).is_dir()


def test_get_workspace_path_lazy_creation(tmp_path, monkeypatch):
    _patch_protected(monkeypatch, tmp_path)
    _patch_workspace(monkeypatch, tmp_path)
    notes = get_workspace_path("notes")
    assert notes == privacy_guard.WORKSPACE_ROOT / "notes"
    assert notes.is_dir()
    screenshots = get_workspace_path("screenshots")
    assert screenshots == privacy_guard.WORKSPACE_ROOT / "screenshots"


def test_validate_workspace_path_confinement(tmp_path, monkeypatch):
    _patch_protected(monkeypatch, tmp_path)
    workspace = _patch_workspace(monkeypatch, tmp_path)
    assert validate_workspace_path("test.txt") == workspace / "test.txt"
    assert validate_workspace_path("shot.jpg", subfolder="screenshots") == workspace / "screenshots" / "shot.jpg"


def test_validate_workspace_path_blocks_traversal(tmp_path, monkeypatch):
    _patch_protected(monkeypatch, tmp_path)
    _patch_workspace(monkeypatch, tmp_path)
    for evil in ("../outside.txt", "../../etc/passwd", "/etc/hosts", "~/.ssh/id_rsa"):
        with pytest.raises(PrivacyViolationError):
            validate_workspace_path(evil)


def test_validate_workspace_path_blocks_protected(tmp_path, monkeypatch):
    me, she = _patch_protected(monkeypatch, tmp_path)
    _patch_workspace(monkeypatch, tmp_path)
    with pytest.raises(PrivacyViolationError):
        validate_workspace_path(str(me / "notes.txt"))
    with pytest.raises(PrivacyViolationError):
        validate_workspace_path("~/Documents/she/photo.jpg")


# ── Bypass prevention ───────────────────────────────────────────────────────


def test_symlink_escape_outside_workspace_blocked(tmp_path, monkeypatch):
    _patch_protected(monkeypatch, tmp_path)
    workspace = _patch_workspace(monkeypatch, tmp_path)
    outside = tmp_path / "outside_secret.txt"
    outside.write_text("secret")
    link = workspace / "link.txt"
    os.symlink(outside, link)
    # Resolving the symlink escapes the workspace: not authorized.
    assert authorize_filesystem_operation(link, "read") is not AuthorizationDecision.ALLOWED
    with pytest.raises(PrivacyViolationError):
        validate_workspace_path("link.txt")


def test_symlink_to_protected_blocked(tmp_path, monkeypatch):
    me, _ = _patch_protected(monkeypatch, tmp_path)
    workspace = _patch_workspace(monkeypatch, tmp_path)
    link = workspace / "to_protected"
    os.symlink(me, link)
    assert is_path_permanently_protected(link) is True
    assert authorize_filesystem_operation(link, "read") is AuthorizationDecision.DENIED


def test_nonexistent_destination_fail_closed(tmp_path, monkeypatch):
    _patch_protected(monkeypatch, tmp_path)
    _patch_workspace(monkeypatch, tmp_path)
    # A nonexistent path outside the workspace is never implicitly authorized.
    assert authorize_filesystem_operation("/tmp/nonexistent/foo.txt", "write") is AuthorizationDecision.REQUIRES_SCOPED_AUTHORIZATION
    with pytest.raises(PrivacyViolationError):
        validate_workspace_path("../../nonexistent/x.txt")


def test_hard_link_alias_blocked(tmp_path, monkeypatch):
    me, _ = _patch_protected(monkeypatch, tmp_path)
    secret = me / "confidential.txt"
    secret.write_text("top secret")
    hardlink = tmp_path / "innocent.txt"
    os.link(secret, hardlink)
    assert is_path_permanently_protected(hardlink) is True


def test_recursive_listing_stays_within_workspace(tmp_path, monkeypatch):
    _patch_protected(monkeypatch, tmp_path)
    workspace = _patch_workspace(monkeypatch, tmp_path)
    (workspace / "documents").mkdir(parents=True, exist_ok=True)
    (workspace / "documents" / "a.txt").write_text("a")
    (workspace / "notes").mkdir(parents=True, exist_ok=True)
    (workspace / "notes" / "b.md").write_text("b")
    result = workspace_io.operate("find", path=".", query="txt")
    assert result["status"] == "success"
    paths = [e["path"] for e in result["entries"]]
    assert "documents/a.txt" in paths
    # Nothing escapes the workspace root.
    for p in paths:
        assert Path(p).parts[:1] != ("..",)


def test_source_and_destination_authorization(tmp_path, monkeypatch):
    _patch_protected(monkeypatch, tmp_path)
    workspace = _patch_workspace(monkeypatch, tmp_path)
    src = workspace / "documents" / "src.txt"
    src.parent.mkdir(parents=True, exist_ok=True)
    src.write_text("data")
    dst = workspace / "exports" / "dst.txt"
    # Both source and destination inside the workspace: authorized.
    assert authorize_filesystem_operation(src, "read") is AuthorizationDecision.ALLOWED
    assert authorize_filesystem_operation(dst, "write") is AuthorizationDecision.ALLOWED
    # Destination outside the workspace: not authorized by default.
    outside = tmp_path / "outside" / "dst.txt"
    assert authorize_filesystem_operation(outside, "write") is AuthorizationDecision.REQUIRES_SCOPED_AUTHORIZATION


def test_archive_entry_traversal_rejected():
    for evil in ("../../etc/passwd", "/etc/passwd", "a/../../b", "..\\..\\etc\\passwd"):
        with pytest.raises(ValueError):
            validate_archive_entry(evil)
    assert validate_archive_entry("documents/report.txt") == "documents/report.txt"


# ── Document processing output confined to workspace ────────────────────────


def test_document_export_confined_to_workspace(tmp_path, monkeypatch):
    _patch_protected(monkeypatch, tmp_path)
    workspace = _patch_workspace(monkeypatch, tmp_path)
    exports_dir = get_workspace_path("exports")
    out = validate_workspace_path(exports_dir / "report.txt", subfolder="exports")
    assert out == exports_dir / "report.txt"
    assert out.is_relative_to(workspace)


# ── Sanitization never leaks protected paths ────────────────────────────────


def test_sanitize_redacts_m2_paths():
    text = "read ~/Documents/me/photo.jpg and ~/Desktop/me and she/x and ~/Documents/she/note"
    sanitized = sanitize_privacy_string(text)
    assert "Documents/me" not in sanitized
    assert "Documents/she" not in sanitized
    assert "me and she" not in sanitized.lower()
    assert "[PROTECTED_DIRECTORY]" in sanitized
    assert "[PROTECTED_FOLDER]" in sanitized


# ── path_validator consolidation ────────────────────────────────────────────


def test_get_safe_path_stays_in_workspace(tmp_path, monkeypatch):
    monkeypatch.setattr(path_validator, "BASE_DIR", str(tmp_path))
    safe = path_validator.get_safe_path("report.txt")
    assert safe == os.path.realpath(str(tmp_path / "report.txt"))


def test_get_safe_path_blocks_external_symlink(tmp_path, monkeypatch):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.setattr(path_validator, "BASE_DIR", str(workspace))
    outside = tmp_path / "outside.txt"
    outside.write_text("secret")
    link = workspace / "link.txt"
    os.symlink(outside, link)
    with pytest.raises(PermissionError, match="outside workspace"):
        path_validator.get_safe_path("link.txt")
