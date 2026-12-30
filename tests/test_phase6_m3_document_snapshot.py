"""Exercise the real workspace and parser boundary with synthetic documents."""

import zipfile

import pytest

from friday.macos.document_intelligence import process_document
from friday.security import privacy_guard


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    monkeypatch.setattr(privacy_guard, "WORKSPACE_ROOT", root)
    return root


@pytest.mark.parametrize("suffix", [".txt", ".csv", ".docx"])
@pytest.mark.parametrize("link", ["symlink", "hardlink"])
def test_document_ingestion_rejects_links(workspace, suffix, link):
    source = workspace / f"source{suffix}"
    source.write_bytes(b"Synthetic content")
    linked = workspace / f"linked{suffix}"
    if link == "symlink":
        linked.symlink_to(source)
    else:
        linked.hardlink_to(source)
    result = process_document(linked)
    assert result.status == "failed"
    assert result.full_text == ""


def test_csv_quoted_cells_and_duplicate_rows_survive_ingestion(workspace):
    (workspace / "invoice.csv").write_bytes(b'Item,Note,Cost\r\nA,"a,b",1.25\r\nA,"a,b",1.25\r\n')
    result = process_document("invoice.csv")
    assert result.status == "success"
    assert result.pages[0].tables == [
        ["Item", "Note", "Cost"], ["A", "a,b", "1.25"], ["A", "a,b", "1.25"],
    ]


def test_malformed_csv_reports_failure(workspace):
    (workspace / "invoice.csv").write_bytes(b'Item,Cost\r\n"unclosed,1.25\r\n')
    result = process_document("invoice.csv")
    assert result.status == "failed"
    assert result.full_text == ""


@pytest.mark.parametrize("member", ["../escape", "/absolute", "word/../escape", "word\\escape"])
def test_docx_rejects_unsafe_archive_members(workspace, member):
    with zipfile.ZipFile(workspace / "invoice.docx", "w") as archive:
        archive.writestr(
            "word/document.xml",
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            "<w:body><w:p><w:r><w:t>Synthetic invoice</w:t></w:r></w:p></w:body></w:document>",
        )
        archive.writestr(member, "synthetic")
    result = process_document("invoice.docx")
    assert result.status == "failed"
    assert result.full_text == ""


def test_summary_and_question_use_page_evidence(workspace, monkeypatch):
    from friday import runtime_mode
    from friday.macos.document_intelligence import answer_document_question, summarize_document

    def unexpected_model(*args, **kwargs):
        pytest.fail("Document excerpts must not be sent to a model.")

    monkeypatch.setattr(runtime_mode, "post_to_local_ollama", unexpected_model)
    (workspace / "notice.txt").write_text("Program notice\nApplication deadline: 2027-01-18\n")
    summary = summarize_document("notice.txt")
    assert "[Page 1] Application deadline: 2027-01-18" in summary
    assert answer_document_question("notice.txt", "What is the application deadline?") == (
        "Matching evidence [Page 1]: Application deadline: 2027-01-18"
    )
    assert "insufficient" in answer_document_question("notice.txt", "What is the application fee?")


def test_calculation_refuses_to_combine_currencies():
    from friday.macos.document_intelligence import calculate_numeric_totals

    result = calculate_numeric_totals("Item A: USD 10.11\nItem B: EUR 20.22")
    assert result["currencies"] == ["EUR", "USD"]
    assert result["calculated_sum"] is None
    assert result["calculated_sum_decimal"] is None
    assert result["discrepancy"] is None


def test_csv_compare_reports_cell_source_position(workspace):
    from friday.macos.document_intelligence import compare_documents

    (workspace / "a.csv").write_text("ID,Value\nA,5.00\nB,7.00\n")
    (workspace / "b.csv").write_text("ID,Value\nA,6.00\nB,7.00\n")
    result = compare_documents("a.csv", "b.csv")
    assert result["cell_alignment_verified"]
    assert result["changed_cells"] == [{"page": 1, "row": 2, "column": 2, "a": "5.00", "b": "6.00"}]


def test_csv_compare_counts_duplicates_and_refuses_ambiguous_alignment(workspace):
    from friday.macos.document_intelligence import compare_documents

    (workspace / "a.csv").write_text("ID,Value\nA,5.00\nA,5.00\n")
    (workspace / "b.csv").write_text("ID,Value\nA,5.00\nA,6.00\n")
    result = compare_documents("a.csv", "b.csv")
    assert result["shared_rows"] == 2
    assert result["rows_only_in_a"] == result["rows_only_in_b"] == 1
    assert not result["cell_alignment_verified"]
    assert result["changed_cell_count"] is None


def test_document_export_does_not_replace_existing_output(workspace):
    from friday.macos.document_intelligence import export_document_analysis

    (workspace / "exports").mkdir()
    (workspace / "notice.txt").write_text("Synthetic notice")
    analysis = process_document("notice.txt")
    artifact = export_document_analysis(analysis, custom_filename="notice")
    original = artifact.read_bytes()
    with pytest.raises(FileExistsError):
        export_document_analysis(analysis, custom_filename="notice")
    assert artifact.read_bytes() == original
    assert list(artifact.parent.iterdir()) == [artifact]
