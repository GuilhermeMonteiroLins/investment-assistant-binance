"""Persistência do índice FAISS independente de caminho.

`FAISS.save_local/load_local` delegam a abertura de arquivo ao C++ do FAISS, que no
Windows falha com caminhos contendo acentos (ex.: "PÓS", "CONSTRUÇÃO"). Aqui o índice
é serializado em memória e o I/O de arquivo fica a cargo do Python, que lida bem com
Unicode. O formato em disco é o mesmo do LangChain (index.faiss + index.pkl).
"""

from __future__ import annotations

import pickle
import warnings
from pathlib import Path

import numpy as np
from langchain_core.embeddings import Embeddings


def save_store(store, folder: Path) -> None:
    import faiss

    folder.mkdir(parents=True, exist_ok=True)
    (folder / "index.faiss").write_bytes(faiss.serialize_index(store.index).tobytes())
    with (folder / "index.pkl").open("wb") as f:
        pickle.dump((store.docstore, store.index_to_docstore_id), f)


def load_store(folder: Path, embeddings: Embeddings):
    import faiss

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        from langchain_community.vectorstores import FAISS

    raw = np.frombuffer((folder / "index.faiss").read_bytes(), dtype=np.uint8)
    index = faiss.deserialize_index(raw)
    # O índice é produzido localmente por `ingest.py`. pickle só deve ser usado com
    # arquivos de origem confiável — não carregue índices recebidos de terceiros.
    with (folder / "index.pkl").open("rb") as f:
        docstore, index_to_docstore_id = pickle.load(f)  # noqa: S301
    return FAISS(embeddings, index, docstore, index_to_docstore_id, normalize_L2=True)
