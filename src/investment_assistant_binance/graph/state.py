"""Estado compartilhado do grafo LangGraph."""

from __future__ import annotations

from typing import Annotated, Literal, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages

Route = Literal["rag", "live", "hybrid", "clarify", "out_of_scope", "trade_request"]


class AssistantState(TypedDict, total=False):
    # Entrada do turno
    question: str
    effective_question: str  # pergunta + contexto de um esclarecimento pendente
    # Memória da conversa (persistida pelo checkpointer entre turnos)
    history: Annotated[list[AnyMessage], add_messages]
    pending_question: str  # pergunta que aguardava esclarecimento

    # Decisão de roteamento
    route: Route
    route_reason: str
    symbols: list[str]
    search_query: str
    clarifying_question: str

    # RAG
    documents: list[dict]  # RetrievedChunk.to_dict() acima do limiar de relevância

    # Dados ao vivo (MCP)
    live_messages: list[AnyMessage]  # rascunho do laço LLM ↔ ferramentas
    live_data: list[dict]  # resultados normalizados das ferramentas, com fonte/horário
    tool_rounds: int

    # Saída
    answer: str
    final_answer: str
    mode: Literal["llm", "offline"]
    notes: list[str]
