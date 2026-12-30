"""Defensive checks for untrusted documents and isolated native helper calls."""

import hashlib
import json
import sqlite3
import stat
import subprocess
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from friday.browser import security
from friday.macos import document_intelligence as documents
from friday.macos import ocr
from friday.memory import embedder, local, relationships

WORD_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def test_unspecified_browser_destination_is_denied_before_gateway(monkeypatch):
    monkeypatch.setattr(security, "external_network_available", lambda: True)
    enforcer = security.BrowserSecurityEnforcer(gateway=object())
    allowed, message = enforcer.validate_navigation_url("https://" + ".".join(["0"] * 4))
    assert not allowed
    assert "private IP" in message


@pytest.mark.parametrize("encoding", ["utf-8", "utf-16"])
@pytest.mark.parametrize("dtd", ["", "<!DOCTYPE document>"])
def test_docx_reads_bounded_text_and_denies_dtd(tmp_path, encoding, dtd):
    path = tmp_path / "sample.docx"
    document = f'{dtd}<w:document xmlns:w="{WORD_NS}"><w:body><w:p><w:r><w:t>Sample</w:t></w:r></w:p></w:body></w:document>'
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("word/document.xml", document.encode(encoding))
    if dtd:
        with pytest.raises(documents.DefusedXmlException):
            documents._read_docx(path.read_bytes())
    else:
        assert documents._read_docx(path.read_bytes()) == ("Sample", [])


def test_docx_member_limit_precedes_parsing(tmp_path):
    path = tmp_path / "large.docx"
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", b" " * (4 * 1024 * 1024 + 1))
    with pytest.raises(ValueError, match="size limit"):
        documents._read_docx(path.read_bytes())


@pytest.mark.parametrize(("module", "helper", "filename"), [
    (ocr, ocr.get_ocr_helper_binary_path, "friday_vision_ocr"),
    (documents, documents.get_pdf_extract_helper_path, "friday_pdf_extract"),
])
def test_swift_helper_uses_packaged_source_and_fixed_compiler(tmp_path, monkeypatch, module, helper, filename):
    monkeypatch.setattr(module, "__file__", str(tmp_path / "module.py"))
    binary = tmp_path / "bin" / filename
    original_exists = Path.exists

    def only_packaged_paths(path):
        assert path.is_relative_to(tmp_path), "helper searched outside its package directory"
        return original_exists(path)

    monkeypatch.setattr(Path, "exists", only_packaged_paths)
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: pytest.fail("unexpected subprocess"))
    assert helper() == binary
    binary.parent.mkdir()
    binary.with_suffix(".swift").write_text("// synthetic placeholder", encoding="utf-8")
    invocations = []

    def compile_stub(args, **kwargs):
        invocations.append(args)
        binary.touch()
        return SimpleNamespace(returncode=0)

    if module is ocr:
        def compile_ocr(args, timeout):
            invocations.append(args)
            target = Path(args[-1])
            assert target.parent.parent == binary.parent and target.name == binary.name
            assert not binary.exists()
            target.touch()
            return subprocess.CompletedProcess(args, 0, b"")

        monkeypatch.setattr(ocr, "_run_local", compile_ocr)
        assert helper() == binary and binary.is_file()
        assert len(invocations) == 1
        assert invocations[0][:-1] == ["/usr/bin/swiftc", "-O", str(binary.with_suffix(".swift")), "-o"]
    else:
        monkeypatch.setattr(subprocess, "run", compile_stub)
        assert helper() == binary
        assert invocations == [["/usr/bin/swiftc", "-O", str(binary.with_suffix(".swift")), "-o", str(binary)]]


@pytest.mark.parametrize(("module", "generator", "extension"), [
    (ocr, ocr.create_synthetic_ground_truth_image, ".png"),
    (documents, documents.create_synthetic_pdf, ".pdf"),
])
@pytest.mark.parametrize("fails", [False, True])
def test_swift_fixture_content_stays_in_stdin_and_temp_source_is_cleaned(
    tmp_path, monkeypatch, module, generator, extension, fails,
):
    if module is not ocr:
        monkeypatch.setattr(module, "get_workspace_path", lambda subfolder: tmp_path)
        monkeypatch.setattr(module, "validate_workspace_path", lambda path, **kwargs: path)
    text = 'Synthetic "quotes" and \\ literal\nनमस्ते'
    observed = []

    def swift_stub(argv, *, input, capture_output, text, timeout):
        assert argv[0] == "/usr/bin/swift" and len(argv) == 2
        source = Path(argv[1])
        observed.append(source.parent)
        assert stat.S_IMODE(source.parent.stat().st_mode) == 0o700
        assert "Synthetic" not in source.read_text(encoding="utf-8")
        data = json.loads(input)
        assert data["text"] == 'Synthetic "quotes" and \\ literal\nनमस्ते'
        if fails:
            raise subprocess.TimeoutExpired(argv, timeout)
        Path(data["outputPath"]).touch()
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(subprocess, "run", swift_stub)
    options = {"directory": tmp_path} if module is ocr else {}
    if fails:
        with pytest.raises(subprocess.TimeoutExpired):
            generator(text, "sample" + extension, **options)
    else:
        assert generator(text, "sample" + extension, **options).is_file()
    assert len(observed) == 1 and not observed[0].exists()


def test_nonsecurity_digests_preserve_embedding_and_entity_format(monkeypatch):
    monkeypatch.setattr(embedder, "_load_sentence_transformer", lambda: None)
    vector = embedder.embed("a")
    assert len(vector) == 128
    assert sum(value != 0 for value in vector) == 2
    assert embedder.embed(" A ") == vector
    expected = hashlib.sha1(b"person|alex", usedforsecurity=False).hexdigest()[:16]
    assert relationships._eid("person", "alex") == f"ent_{expected}"


@pytest.mark.parametrize(("getter", "table", "column", "projection"), [
    (local.get_memory_record, "memory_records", "uid", local._RECORD_COLUMNS),
    (local.get_entity, "memory_entities", "eid", local._ENTITY_COLUMNS),
])
def test_memory_id_lookup_binds_quoted_value(tmp_path, monkeypatch, getter, table, column, projection):
    db = tmp_path / "synthetic.db"
    columns = projection.replace(",", ", ")
    with sqlite3.connect(db) as connection:
        connection.execute(f"CREATE TABLE {table} ({columns})")
        connection.execute(f"INSERT INTO {table} ({column}) VALUES (?)", ("ordinary-id",))
    monkeypatch.setattr(local, "_connect", lambda: sqlite3.connect(db))
    monkeypatch.setattr(local, "_schema_unsupported", False)
    monkeypatch.setattr("friday.memory.memory_manager.is_memory_enabled", lambda: True)
    monkeypatch.setattr("friday.memory.memory_manager.is_private_session", lambda: False)
    assert getter("ordinary-id")[column] == "ordinary-id"
    # Quotes and SQL-like punctuation are literal characters in an identifier.
    assert getter("missing ' id; --") is None
