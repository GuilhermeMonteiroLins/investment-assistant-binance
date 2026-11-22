"""Ingestão de documentos → chunks → embeddings → índice FAISS + manifesto.

Uso:
    python -m investment_assistant_binance.rag.ingest            # usa DOCS_DIR / INDEX_DIR do .env
    python -m investment_assistant_binance.rag.ingest --docs caminho/para/docs

Formatos suportados: .md, .markdown, .txt e .pdf.
Cada chunk recebe metadados de citação: arquivo, título, seção e página (PDF).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import shutil
import warnings
from datetime import datetime, timezone
from pathlib import Path

from langchain_core.documents import Document
from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter

from investment_assistant_binance.config import get_settings
from investment_assistant_binance.rag.embeddings import get_embeddings
from investment_assistant_binance.rag.faiss_io import save_store

log = logging.getLogger(__name__)

SUPPORTED_SUFFIXES = {".md", ".markdown", ".txt", ".pdf"}
_MD_HEADERS = [("#", "h1"), ("##", "h2"), ("###", "h3")]


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def _load_markdown(path: Path, rel: str) -> list[Document]:
    text = path.read_text(encoding="utf-8")
    sections = MarkdownHeaderTextSplitter(_MD_HEADERS, strip_headers=False).split_text(text)
    title = next((s.metadata["h1"] for s in sections if s.metadata.get("h1")), path.stem)
    docs = []
    for s in sections:
        section = " › ".join(s.metadata[k] for k in ("h1", "h2", "h3") if s.metadata.get(k))
        docs.append(
            Document(
                page_content=s.page_content,
                metadata={"source": rel, "title": title, "section": section or title},
            )
        )
    return docs


def _load_text(path: Path, rel: str) -> list[Document]:
    text = path.read_text(encoding="utf-8")
    return [Document(page_content=text, metadata={"source": rel, "title": path.stem, "section": ""})]


def _load_pdf(path: Path, rel: str) -> list[Document]:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        from langchain_community.document_loaders import PyPDFLoader

    pages = PyPDFLoader(str(path)).load()
    docs = []
    for p in pages:
        page_number = int(p.metadata.get("page", 0)) + 1  # PyPDF é 0-indexado
        docs.append(
            Document(
                page_content=p.page_content,
                metadata={"source": rel, "title": path.stem, "section": "", "page": page_number},
            )
        )
    return docs


def load_documents(docs_dir: Path) -> tuple[list[Document], list[dict], list[dict]]:
    """Carrega todos os arquivos suportados. Retorna (docs, arquivos_ok, arquivos_ignorados)."""
    docs: list[Document] = []
    files: list[dict] = []
    skipped: list[dict] = []
    for path in sorted(p for p in docs_dir.rglob("*") if p.is_file()):
        rel = path.relative_to(docs_dir).as_posix()
        suffix = path.suffix.lower()
        if suffix not in SUPPORTED_SUFFIXES:
            skipped.append({"source": rel, "reason": f"extensão não suportada ({suffix or 'sem extensão'})"})
            continue
        try:
            if suffix in {".md", ".markdown"}:
                loaded = _load_markdown(path, rel)
            elif suffix == ".pdf":
                loaded = _load_pdf(path, rel)
            else:
                loaded = _load_text(path, rel)
        except Exception as exc:  # noqa: BLE001 — registramos e seguimos com os demais
            log.warning("Falha ao ler %s: %s", rel, exc)
            skipped.append({"source": rel, "reason": f"erro de leitura: {exc}"})
            continue
        loaded = [d for d in loaded if d.page_content.strip()]
        if not loaded:
            skipped.append({"source": rel, "reason": "sem texto extraível"})
            continue
        docs.extend(loaded)
        stat = path.stat()
        files.append(
            {
                "source": rel,
                "title": loaded[0].metadata.get("title", path.stem),
                "type": suffix.lstrip("."),
                "sha256": _sha256(path),
                "size_bytes": stat.st_size,
                "modified_at": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(),
            }
        )
    return docs, files, skipped


def split_documents(docs: list[Document], chunk_size: int, chunk_overlap: int) -> list[Document]:
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=["\n## ", "\n### ", "\n\n", "\n", ". ", " ", ""],
    )
    chunks = splitter.split_documents(docs)
    counters: dict[str, int] = {}
    for c in chunks:
        src = c.metadata["source"]
        counters[src] = counters.get(src, 0) + 1
        c.metadata["chunk_index"] = counters[src]
        c.metadata["chunk_id"] = f"{src}#{counters[src]}"
    return chunks


def build_index(docs_dir: Path | None = None, index_dir: Path | None = None) -> dict:
    """Executa a pipeline completa e grava o índice FAISS + manifest.json. Retorna o manifesto."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        from langchain_community.vectorstores import FAISS

    settings = get_settings()
    docs_dir = docs_dir or settings.docs_dir
    index_dir = index_dir or settings.index_dir
    if not docs_dir.is_dir():
        raise FileNotFoundError(f"Pasta de documentos não encontrada: {docs_dir}")

    docs, files, skipped = load_documents(docs_dir)
    if not docs:
        raise ValueError(f"Nenhum documento suportado encontrado em {docs_dir}")

    chunks = split_documents(docs, settings.chunk_size, settings.chunk_overlap)
    per_file: dict[str, int] = {}
    for c in chunks:
        per_file[c.metadata["source"]] = per_file.get(c.metadata["source"], 0) + 1
    for f in files:
        f["chunks"] = per_file.get(f["source"], 0)

    log.info("Gerando embeddings de %d chunks com %s…", len(chunks), settings.embedding_model)
    # normalize_L2=True → a distância L2² entre vetores unitários equivale a 2 − 2·cos,
    # o que permite converter o score em similaridade de cosseno na recuperação.
    store = FAISS.from_documents(chunks, get_embeddings(settings.embedding_model), normalize_L2=True)

    tmp_dir = index_dir.with_name(index_dir.name + ".tmp")
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir)
    save_store(store, tmp_dir)

    manifest = {
        "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "docs_dir": str(docs_dir),
        "embedding_model": settings.embedding_model,
        "vector_store": "FAISS (IndexFlatL2, vetores normalizados)",
        "chunk_size": settings.chunk_size,
        "chunk_overlap": settings.chunk_overlap,
        "total_documents": len(files),
        "total_chunks": len(chunks),
        "documents": files,
        "skipped": skipped,
    }
    (tmp_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    # Troca atômica (o mais próximo possível) do índice antigo pelo novo.
    if index_dir.exists():
        shutil.rmtree(index_dir)
    tmp_dir.rename(index_dir)
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Indexa documentos para o RAG do assistente Binance.")
    parser.add_argument("--docs", type=Path, help="Pasta com os documentos (padrão: DOCS_DIR)")
    parser.add_argument("--index", type=Path, help="Pasta de saída do índice (padrão: INDEX_DIR)")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    manifest = build_index(args.docs, args.index)
    print(f"Índice criado: {manifest['total_documents']} documento(s), {manifest['total_chunks']} chunks.")
    for f in manifest["documents"]:
        print(f"  [OK]  {f['source']:<40} {f['chunks']:>3} chunks  ({f['title']})")
    for s in manifest["skipped"]:
        print(f"  [IGNORADO] {s['source']:<40} ignorado: {s['reason']}")


if __name__ == "__main__":
    main()
