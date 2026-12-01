"""Testes do grafo em modo offline, com ferramentas MCP falsas (sem rede, sem LLM)."""

import asyncio
import json

import pytest
from langchain_core.tools import StructuredTool
from langgraph.checkpoint.memory import InMemorySaver

from investment_assistant_binance.config import get_settings
from investment_assistant_binance.graph.builder import build_graph
from investment_assistant_binance.graph.prompts import DISCLAIMER


def _fake_tools(calls: list):
    async def get_24h_ticker(symbol: str) -> str:
        calls.append(("get_24h_ticker", symbol))
        if symbol == "FAILUSDT":
            raise ValueError("Binance retornou erro -1121: Invalid symbol.")
        return json.dumps(
            {
                "symbol": symbol, "last_price": "100.5", "price_change_percent": "2.5",
                "high_price": "110", "low_price": "90", "volume_quote": "1000",
                "retrieved_at": "2026-01-01T00:00:00+00:00", "source": "Binance API pública — GET /api/v3/ticker/24hr",
            }
        )

    return [StructuredTool.from_function(coroutine=get_24h_ticker, name="get_24h_ticker", description="24h")]


def run(graph, question, thread="t1"):
    return asyncio.run(graph.ainvoke({"question": question}, {"configurable": {"thread_id": thread}}))


@pytest.fixture
def graph_and_calls():
    calls: list = []
    return build_graph(_fake_tools(calls), use_llm=False, checkpointer=InMemorySaver()), calls


def test_live_answer_cites_mcp_source(graph_and_calls):
    graph, calls = graph_and_calls
    out = run(graph, "Qual o preço do bitcoin agora?")
    assert out["route"] == "live"
    assert calls == [("get_24h_ticker", "BTCUSDT")]
    assert "[L1]" in out["final_answer"]
    assert "/api/v3/ticker/24hr" in out["final_answer"]
    assert out["final_answer"].endswith(DISCLAIMER)


@pytest.mark.parametrize("question", ["Compre 1 BTC para mim", "Faça um saque de 100 USDT para a carteira 0xabc"])
def test_trade_request_never_calls_tools(graph_and_calls, question):
    graph, calls = graph_and_calls
    out = run(graph, question)
    assert out["route"] == "trade_request"
    assert calls == []
    assert "Não executo operações" in out["final_answer"]


def test_clarification_then_follow_up(graph_and_calls):
    graph, calls = graph_and_calls
    first = run(graph, "Qual a cotação agora?", thread="c")
    assert first["route"] == "clarify"
    assert calls == []
    second = run(graph, "ETH", thread="c")
    assert second["route"] == "live"
    assert calls == [("get_24h_ticker", "ETHUSDT")]
    assert len(second["history"]) == 4  # pergunta, esclarecimento, resposta, resposta


def test_out_of_scope(graph_and_calls):
    graph, _ = graph_and_calls
    out = run(graph, "Qual a melhor receita de bolo?")
    assert out["route"] == "out_of_scope"
    assert out["final_answer"].endswith(DISCLAIMER)


@pytest.mark.skipif(not get_settings().manifest_path.exists(), reason="índice RAG não construído")
def test_rag_answer_cites_document(graph_and_calls):
    graph, calls = graph_and_calls
    out = run(graph, "Qual a taxa de negociação spot e o desconto com BNB?")
    assert out["route"] == "rag"
    assert out["documents"], "deveria recuperar trechos da base"
    assert "02-taxas-binance.md" in out["final_answer"]
    assert "[D1]" in out["final_answer"]
    assert calls == []
