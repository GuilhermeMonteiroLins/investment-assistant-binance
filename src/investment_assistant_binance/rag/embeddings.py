"""Fábrica de embeddings.

Usa FastEmbed (ONNX, roda localmente na CPU, sem chave de API) com um modelo
multilíngue, adequado a documentos e perguntas em português.
"""

from __future__ import annotations

import warnings
from functools import lru_cache

from langchain_core.embeddings import Embeddings

from investment_assistant_binance.config import get_settings


@lru_cache(maxsize=2)
def get_embeddings(model_name: str | None = None) -> Embeddings:
    with warnings.catch_warnings():
        # langchain-community emite um aviso de descontinuação ao ser importado.
        warnings.simplefilter("ignore", DeprecationWarning)
        from langchain_community.embeddings import FastEmbedEmbeddings

    return FastEmbedEmbeddings(model_name=model_name or get_settings().embedding_model)
