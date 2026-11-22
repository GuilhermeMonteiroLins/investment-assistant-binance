"""Recuperação sobre o índice FAISS, com score de similaridade e rótulos de citação."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path

from investment_assistant_binance.config import get_settings
from investment_assistant_binance.rag.embeddings import get_embeddings
from investment_assistant_binance.rag.faiss_io import load_store


@dataclass
class RetrievedChunk:
    chunk_id: str
    source: str
    title: str
    section: str
    page: int | None
    content: str
    similarity: float  # similaridade de cosseno em [-1, 1]

    @property
    def citation(self) -> str:
        """Rótulo legível da fonte, ex.: `02-taxas-binance.md › Taxas… › Maker e taker`."""
        parts = [self.source]
        if self.section and self.section != self.title:
            parts.append(self.section)
        label = " › ".join(parts)
        if self.page:
            label += f" (p. {self.page})"
        return label

    def to_dict(self) -> dict:
        return {**asdict(self), "citation": self.citation}


class IndexNotBuiltError(RuntimeError):
    pass


def read_manifest(index_dir: Path | None = None) -> dict | None:
    """Lê o manifesto do índice sem carregar embeddings (usado também pelo servidor MCP)."""
    path = (index_dir or get_settings().index_dir) / "manifest.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


class KnowledgeBase:
    def __init__(self, index_dir: Path | None = None) -> None:
        settings = get_settings()
        self.index_dir = index_dir or settings.index_dir
        manifest = read_manifest(self.index_dir)
        if manifest is None or not (self.index_dir / "index.faiss").exists():
            raise IndexNotBuiltError(
                f"Índice não encontrado em {self.index_dir}. "
                "Rode: python -m investment_assistant_binance.rag.ingest"
            )
        self.manifest = manifest
        self.store = load_store(self.index_dir, get_embeddings(manifest["embedding_model"]))

    def search(self, query: str, k: int | None = None) -> list[RetrievedChunk]:
        k = k or get_settings().retrieval_k
        results = self.store.similarity_search_with_score(query, k=k)
        chunks = []
        for doc, sq_l2 in results:
            md = doc.metadata
            chunks.append(
                RetrievedChunk(
                    chunk_id=md.get("chunk_id", ""),
                    source=md.get("source", "?"),
                    title=md.get("title", ""),
                    section=md.get("section", ""),
                    page=md.get("page"),
                    content=doc.page_content,
                    similarity=round(1.0 - float(sq_l2) / 2.0, 4),
                )
            )
        return chunks


@lru_cache(maxsize=1)
def get_knowledge_base() -> KnowledgeBase:
    return KnowledgeBase()
