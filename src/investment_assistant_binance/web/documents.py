"""Gestão dos arquivos da base documental, usada pela interface web.

Não depende do Streamlit: lista os arquivos de DOCS_DIR comparando-os com o manifesto do
índice, salva uploads com nome seguro e remove arquivos sem sair da pasta de documentos.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from investment_assistant_binance.rag.ingest import SUPPORTED_SUFFIXES

TEXT_SUFFIXES = {".md", ".markdown", ".txt"}

INDEXED = "indexado"
CHANGED = "alterado desde a indexação"
NEW = "ainda não indexado"
SKIPPED = "ignorado na indexação"
REMOVED = "removido (ainda está no índice)"
UNSUPPORTED = "formato não suportado"

# Status que indicam que o índice não reflete mais a pasta de documentos.
STALE_STATUSES = {CHANGED, NEW, REMOVED}


class DocumentError(ValueError):
    """Erro de validação ao salvar ou remover um documento (mensagem pronta para o usuário)."""


@dataclass(frozen=True)
class DocumentFile:
    source: str  # caminho relativo a DOCS_DIR, com "/"
    status: str
    size_bytes: int | None = None
    modified_at: datetime | None = None
    chunks: int | None = None
    detail: str = ""


@dataclass(frozen=True)
class SavedDocument:
    source: str
    replaced: bool  # já existia um arquivo com o mesmo nome
    converted_to_utf8: bool  # texto em outra codificação (ex.: Windows-1252) convertido


def _sha256(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def scan_documents(docs_dir: Path, manifest: dict | None) -> list[DocumentFile]:
    """Lista os arquivos de `docs_dir` e o status de cada um em relação ao índice."""
    indexed = {d["source"]: d for d in (manifest or {}).get("documents", [])}
    skipped = {s["source"]: s["reason"] for s in (manifest or {}).get("skipped", [])}
    files: list[DocumentFile] = []
    seen: set[str] = set()
    paths = sorted(p for p in docs_dir.rglob("*") if p.is_file()) if docs_dir.is_dir() else []
    for path in paths:
        rel = path.relative_to(docs_dir).as_posix()
        seen.add(rel)
        stat = path.stat()
        info = {"size_bytes": stat.st_size, "modified_at": datetime.fromtimestamp(stat.st_mtime, timezone.utc)}
        if path.suffix.lower() not in SUPPORTED_SUFFIXES:
            files.append(DocumentFile(rel, UNSUPPORTED, **info))
        elif rel in indexed:
            entry = indexed[rel]
            status = INDEXED if entry.get("sha256") == _sha256(path) else CHANGED
            files.append(DocumentFile(rel, status, chunks=entry.get("chunks"), **info))
        elif rel in skipped:
            files.append(DocumentFile(rel, SKIPPED, detail=skipped[rel], **info))
        else:
            files.append(DocumentFile(rel, NEW, **info))
    for rel, entry in indexed.items():
        if rel not in seen:
            files.append(DocumentFile(rel, REMOVED, chunks=entry.get("chunks")))
    return files


def index_is_stale(files: list[DocumentFile]) -> bool:
    return any(f.status in STALE_STATUSES for f in files)


def safe_filename(name: str) -> str:
    """Usa só o nome do arquivo (sem pastas) e rejeita formatos e nomes inválidos."""
    base = name.replace("\\", "/").rsplit("/", 1)[-1].strip()
    base = re.sub(r'[<>:"|?*\x00-\x1f]', "_", base)
    if not base or base.startswith(".") or base in {".", ".."}:
        raise DocumentError(f"Nome de arquivo inválido: {name!r}")
    suffix = Path(base).suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        allowed = ", ".join(sorted(SUPPORTED_SUFFIXES))
        raise DocumentError(f"{base}: formato não suportado ({suffix or 'sem extensão'}). Use {allowed}.")
    return base


def _to_utf8(data: bytes) -> tuple[bytes, bool]:
    """A ingestão lê texto em UTF-8; textos salvos no Windows costumam vir em Windows-1252."""
    try:
        data.decode("utf-8-sig")
        return data, False
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace").encode("utf-8"), True


def save_upload(docs_dir: Path, name: str, data: bytes, *, overwrite: bool = False) -> SavedDocument:
    """Grava um arquivo enviado em `docs_dir` (na raiz da pasta)."""
    filename = safe_filename(name)
    if not data:
        raise DocumentError(f"{filename}: arquivo vazio.")
    suffix = Path(filename).suffix.lower()
    converted = False
    if suffix in TEXT_SUFFIXES:
        data, converted = _to_utf8(data)
    elif suffix == ".pdf" and not data.lstrip()[:5] == b"%PDF-":
        raise DocumentError(f"{filename}: o conteúdo não é um PDF válido.")

    target = docs_dir / filename
    replaced = target.exists()
    if replaced and not overwrite:
        raise DocumentError(f"{filename}: já existe um arquivo com esse nome. Marque 'Substituir' para trocar.")
    docs_dir.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".upload")
    tmp.write_bytes(data)
    tmp.replace(target)
    return SavedDocument(filename, replaced, converted)


def delete_document(docs_dir: Path, source: str) -> None:
    """Remove um arquivo da base, desde que esteja dentro de `docs_dir`."""
    root = docs_dir.resolve()
    target = (docs_dir / source).resolve()
    if not target.is_relative_to(root) or target == root:
        raise DocumentError(f"Caminho fora da pasta de documentos: {source!r}")
    if not target.is_file():
        raise DocumentError(f"Arquivo não encontrado: {source}")
    target.unlink()
