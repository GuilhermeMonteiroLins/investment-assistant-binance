"""Interface Streamlit em modo offline, com o executor do grafo simulado (sem MCP, sem rede)."""

from pathlib import Path

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

from investment_assistant_binance.config import get_settings  # noqa: E402

APP = Path(__file__).resolve().parents[1] / "src" / "investment_assistant_binance" / "web" / "app.py"


class FakeRunner:
    def __init__(self, use_llm):
        self.questions = []

    def ask(self, question, thread_id):
        self.questions.append(question)
        return {
            "final_answer": "Resposta com R$ 100 e [D1].\nFontes\n[D1] doc.md",
            "route": "rag", "route_reason": "teste", "mode": "offline", "symbols": [],
            "documents": [{"label": "D1", "citation": "doc.md", "similarity": 0.5}],
            "live_data": [], "notes": [],
        }


@pytest.fixture
def app(monkeypatch, tmp_path):
    monkeypatch.setenv("ASSISTANT_MODE", "offline")
    monkeypatch.setenv("DOCS_DIR", str(tmp_path / "docs"))
    monkeypatch.setenv("INDEX_DIR", str(tmp_path / "index"))
    get_settings.cache_clear()
    monkeypatch.setattr("investment_assistant_binance.web.runner.AssistantRunner", FakeRunner)
    import streamlit as st

    st.cache_resource.clear()
    yield AppTest.from_file(str(APP), default_timeout=30)
    st.cache_resource.clear()
    get_settings.cache_clear()


def test_chat_page_answers_and_shows_trace(app):
    app.run()
    assert not app.exception
    assert any("Índice ainda não gerado" in w.value for w in app.sidebar.warning)
    app.chat_input[0].set_value("O que é staking?").run()
    assert not app.exception
    texts = [m.value for m in app.markdown]
    assert any("R\\$ 100" in t for t in texts)  # "$" escapado: não vira fórmula
    assert any(e.label == "Como cheguei nesta resposta" for e in app.expander)


def _documents_page_script():
    from investment_assistant_binance.web.app import documents_page

    documents_page()


def test_documents_page_lists_files(app, tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.md").write_text("# A", encoding="utf-8")
    page = AppTest.from_function(_documents_page_script, default_timeout=30).run()
    assert not page.exception
    assert any("ainda não foi gerado" in w.value for w in page.warning)
    table = page.dataframe[0].value
    assert list(table["arquivo"]) == ["a.md"]
    assert "ainda não indexado" in table["status"][0]
