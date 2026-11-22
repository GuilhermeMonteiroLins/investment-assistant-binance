"""Configuração central do assistente.

Todos os segredos (chaves Anthropic e Binance) vêm EXCLUSIVAMENTE de variáveis de
ambiente (ou de um arquivo `.env` local, ignorado pelo git). Nada é embutido no código.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Carrega `.env` da raiz do projeto, sem sobrescrever variáveis já definidas no shell.
load_dotenv(PROJECT_ROOT / ".env", override=False)


def _env(name: str, default: str) -> str:
    value = os.getenv(name)
    return value.strip() if value and value.strip() else default


def _env_bool(name: str, default: bool = False) -> bool:
    return _env(name, str(default)).lower() in {"1", "true", "yes", "sim", "on"}


def _path(name: str, default: Path) -> Path:
    raw = os.getenv(name)
    if not raw:
        return default
    p = Path(raw)
    return p if p.is_absolute() else PROJECT_ROOT / p


@dataclass(frozen=True)
class Settings:
    # --- LLM ---------------------------------------------------------------------
    assistant_mode: str  # "auto" | "llm" | "offline"
    llm_provider: str  # "anthropic" | "openai" | "google" | "deepseek"
    llm_model: str  # vazio = modelo padrão do provedor
    anthropic_model: str
    anthropic_effort: str
    anthropic_router_effort: str
    anthropic_fallbacks: str  # "default" | "off"

    # --- RAG -------------------------------------------------------------------
    docs_dir: Path
    index_dir: Path
    embedding_model: str
    chunk_size: int
    chunk_overlap: int
    retrieval_k: int
    relevance_threshold: float

    # --- Binance / MCP -------------------------------------------------------
    binance_base_url: str
    binance_timeout: float
    enable_account_tools: bool

    @property
    def manifest_path(self) -> Path:
        return self.index_dir / "manifest.json"

    @property
    def use_llm(self) -> bool:
        """auto → usa LLM se houver chave do provedor configurado em LLM_PROVIDER."""
        if self.assistant_mode == "offline":
            return False
        if self.assistant_mode == "llm":
            return True
        from investment_assistant_binance.graph.llm import provider_api_key, resolve_provider

        return provider_api_key(resolve_provider(self.llm_provider)) is not None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings(
        assistant_mode=_env("ASSISTANT_MODE", "auto").lower(),
        llm_provider=_env("LLM_PROVIDER", "anthropic").lower(),
        llm_model=_env("LLM_MODEL", ""),
        anthropic_model=_env("ANTHROPIC_MODEL", "claude-opus-5-5"),
        anthropic_effort=_env("ANTHROPIC_EFFORT", "medium"),
        anthropic_router_effort=_env("ANTHROPIC_ROUTER_EFFORT", "low"),
        anthropic_fallbacks=_env("ANTHROPIC_FALLBACKS", "default").lower(),
        docs_dir=_path("DOCS_DIR", PROJECT_ROOT / "data" / "docs"),
        index_dir=_path("INDEX_DIR", PROJECT_ROOT / "data" / "index"),
        embedding_model=_env(
            "EMBEDDING_MODEL", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
        ),
        chunk_size=int(_env("CHUNK_SIZE", "900")),
        chunk_overlap=int(_env("CHUNK_OVERLAP", "150")),
        retrieval_k=int(_env("RETRIEVAL_K", "4")),
        relevance_threshold=float(_env("RELEVANCE_THRESHOLD", "0.35")),
        binance_base_url=_env("BINANCE_BASE_URL", "https://api.binance.com").rstrip("/"),
        binance_timeout=float(_env("BINANCE_TIMEOUT", "10")),
        enable_account_tools=_env_bool("ENABLE_ACCOUNT_TOOLS", False),
    )
