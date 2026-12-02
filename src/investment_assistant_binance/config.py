"""Configuração central do assistente.

Todos os segredos (chave do LLM e chaves Binance) vêm EXCLUSIVAMENTE de variáveis de
ambiente (ou de um arquivo `.env` local, ignorado pelo git). Nada é embutido no código.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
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


def _env_int(name: str, default: int) -> int:
    raw = _env(name, str(default))
    try:
        return int(raw)
    except ValueError:
        return default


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
    # Chave do provedor escolhido em LLM_PROVIDER. repr=False: nunca aparece em logs/prints.
    llm_api_key: str = field(repr=False)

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
    # Chave HMAC de uso SOMENTE LEITURA (só é lida se ENABLE_ACCOUNT_TOOLS=true).
    # repr=False: nunca aparece em logs, erros ou prints.
    binance_api_key: str = field(repr=False, default="")
    binance_api_secret: str = field(repr=False, default="")
    # Janela de validade da assinatura (ms; máx. 60000). Base para endpoints assinados.
    binance_recv_window: int = 5000
    binance_account_base_url: str = "https://api.binance.com"

    @property
    def manifest_path(self) -> Path:
        return self.index_dir / "manifest.json"

    @property
    def use_llm(self) -> bool:
        """auto → usa LLM se LLM_API_KEY estiver definida."""
        if self.assistant_mode == "offline":
            return False
        if self.assistant_mode == "llm":
            return True
        return bool(self.llm_api_key)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings(
        assistant_mode=_env("ASSISTANT_MODE", "auto").lower(),
        llm_provider=_env("LLM_PROVIDER", "anthropic").lower(),
        llm_model=_env("LLM_MODEL", ""),
        llm_api_key=_env("LLM_API_KEY", ""),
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
        binance_api_key=_env("BINANCE_API_KEY", ""),
        binance_api_secret=_env("BINANCE_API_SECRET", ""),
        binance_recv_window=min(_env_int("BINANCE_RECV_WINDOW", 5000), 60000),
        binance_account_base_url=_env("BINANCE_ACCOUNT_BASE_URL", "https://api.binance.com").rstrip("/"),
    )
