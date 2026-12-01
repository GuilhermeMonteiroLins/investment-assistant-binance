"""Gestão de documentos da interface web (sem Streamlit, sem embeddings)."""

import hashlib

import pytest

from investment_assistant_binance.web import documents as D


def _manifest(docs_dir, *names, skipped=()):
    return {
        "documents": [
            {"source": n, "sha256": hashlib.sha256((docs_dir / n).read_bytes()).hexdigest(), "chunks": 3} for n in names
        ],
        "skipped": [{"source": s, "reason": "sem texto extraível"} for s in skipped],
    }


def test_save_and_scan_statuses(tmp_path):
    D.save_upload(tmp_path, "a.md", b"# A\ntexto")
    D.save_upload(tmp_path, "b.txt", b"texto b")
    D.save_upload(tmp_path, "vazio.pdf", b"%PDF-1.4 ...")
    manifest = _manifest(tmp_path, "a.md", "b.txt", skipped=["vazio.pdf"])
    manifest["documents"].append({"source": "apagado.md", "sha256": "x", "chunks": 2})
    (tmp_path / "b.txt").write_bytes(b"texto b alterado")
    D.save_upload(tmp_path, "novo.md", b"# Novo")
    (tmp_path / "planilha.xlsx").write_bytes(b"PK")

    status = {f.source: f.status for f in D.scan_documents(tmp_path, manifest)}
    assert status == {
        "a.md": D.INDEXED,
        "b.txt": D.CHANGED,
        "vazio.pdf": D.SKIPPED,
        "novo.md": D.NEW,
        "planilha.xlsx": D.UNSUPPORTED,
        "apagado.md": D.REMOVED,
    }
    assert D.index_is_stale(D.scan_documents(tmp_path, manifest))


def test_fresh_index_is_not_stale(tmp_path):
    D.save_upload(tmp_path, "a.md", b"# A")
    assert not D.index_is_stale(D.scan_documents(tmp_path, _manifest(tmp_path, "a.md")))


def test_no_manifest_marks_everything_new(tmp_path):
    D.save_upload(tmp_path, "a.md", b"# A")
    assert [f.status for f in D.scan_documents(tmp_path, None)] == [D.NEW]


@pytest.mark.parametrize("name", ["../../etc/passwd.md", "..\\..\\x.txt", "C:\\temp\\y.pdf"])
def test_upload_keeps_only_the_file_name(tmp_path, name):
    docs = tmp_path / "docs"
    data = b"%PDF-1.4" if name.endswith(".pdf") else b"texto"
    saved = D.save_upload(docs, name, data)
    assert (docs / saved.source).is_file()
    assert "/" not in saved.source and "\\" not in saved.source
    assert sorted(p.name for p in tmp_path.iterdir()) == ["docs"]


@pytest.mark.parametrize("name", ["planilha.xlsx", "script.py", "sem_extensao", ".env", ""])
def test_upload_rejects_unsupported_names(tmp_path, name):
    with pytest.raises(D.DocumentError):
        D.save_upload(tmp_path, name, b"x")


def test_upload_rejects_fake_pdf_and_empty_file(tmp_path):
    with pytest.raises(D.DocumentError, match="PDF"):
        D.save_upload(tmp_path, "falso.pdf", b"<html>")
    with pytest.raises(D.DocumentError, match="vazio"):
        D.save_upload(tmp_path, "a.txt", b"")


def test_upload_does_not_overwrite_without_permission(tmp_path):
    D.save_upload(tmp_path, "a.md", b"v1")
    with pytest.raises(D.DocumentError, match="já existe"):
        D.save_upload(tmp_path, "a.md", b"v2")
    assert D.save_upload(tmp_path, "a.md", b"v2", overwrite=True).replaced
    assert (tmp_path / "a.md").read_bytes() == b"v2"


def test_windows_1252_text_is_converted_to_utf8(tmp_path):
    saved = D.save_upload(tmp_path, "nota.txt", "Cotação e saque".encode("cp1252"))
    assert saved.converted_to_utf8
    assert (tmp_path / "nota.txt").read_text(encoding="utf-8") == "Cotação e saque"
    assert not D.save_upload(tmp_path, "ok.txt", "já é UTF-8".encode()).converted_to_utf8


def test_delete_stays_inside_docs_dir(tmp_path):
    docs = tmp_path / "docs"
    D.save_upload(docs, "a.md", b"# A")
    (tmp_path / "fora.md").write_text("não apagar")
    with pytest.raises(D.DocumentError, match="fora da pasta"):
        D.delete_document(docs, "../fora.md")
    with pytest.raises(D.DocumentError, match="não encontrado"):
        D.delete_document(docs, "inexistente.md")
    D.delete_document(docs, "a.md")
    assert not (docs / "a.md").exists()
    assert (tmp_path / "fora.md").exists()
