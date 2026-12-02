"""Grafo LangGraph do assistente: nós, arestas e decisões de roteamento.

    START → start_turn ─┬─(pedido de execução de ordem)──────────────→ trade_blocked ─┐
                        └→ router ─┬─ rag ──────→ retrieve ─┬─ docs ok ─→ generate ──┤
                                   ├─ hybrid ───→ retrieve ─┤             ↑          │
                                   │                        ├─ hybrid ─→ live_agent ⇄ call_tools
                                   ├─ live ─────────────────┼──────────→ live_agent  │
                                   │                        └─ sem docs → insufficient┤
                                   ├─ clarify ──→ clarify ────────────────────────────┤
                                   ├─ out_of_scope → out_of_scope ────────────────────┤
                                   └─ trade_request → trade_blocked ──────────────────┤
                                                                         finalize ←───┘ → END
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Literal

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from investment_assistant_binance.config import get_settings
from investment_assistant_binance.graph import heuristics as H
from investment_assistant_binance.graph.llm import (
    ROUTER_EFFORT,
    WRITER_EFFORT,
    is_refusal,
    make_chat_model,
    message_text,
    structured_output_method,
)
from investment_assistant_binance.graph.prompts import (
    DISCLAIMER,
    GENERATE_SYSTEM,
    INSUFFICIENT_MESSAGE,
    LIVE_AGENT_SYSTEM,
    OUT_OF_SCOPE_MESSAGE,
    ROUTER_SYSTEM,
    TRADE_BLOCKED_MESSAGE,
)
from investment_assistant_binance.graph.state import AssistantState
from investment_assistant_binance.rag.retriever import IndexNotBuiltError, get_knowledge_base

log = logging.getLogger(__name__)

MAX_TOOL_ROUNDS = 3
HISTORY_WINDOW = 8
_SYMBOL_OK = re.compile(r"^[A-Z0-9]{5,20}$")


class RouteDecision(BaseModel):
    """Saída estruturada do roteador."""

    route: Literal["rag", "live", "hybrid", "clarify", "out_of_scope", "trade_request"]
    symbols: list[str] = Field(description="Pares Spot da Binance, ex.: BTCUSDT")
    search_query: str = Field(description="Pergunta autocontida para busca semântica")
    clarifying_question: str = Field(description="Pergunta de esclarecimento ou string vazia")
    reason: str = Field(description="Justificativa curta")


def _tool_text(msg: ToolMessage) -> str:
    content = msg.content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in content)
    return str(content)


def build_graph(
    tools: list[BaseTool],
    *,
    use_llm: bool | None = None,
    checkpointer=None,
):
    settings = get_settings()
    use_llm = settings.use_llm if use_llm is None else use_llm
    tools_by_name = {t.name: t for t in tools}

    router_llm = agent_llm = writer_llm = None
    if use_llm:
        # O método de saída estruturada varia por provedor (JSON Schema ou chamada de função).
        router_llm = make_chat_model(ROUTER_EFFORT, max_tokens=4000).with_structured_output(
            RouteDecision, method=structured_output_method()
        )
        # tool_choice="auto": o modelo decide quais ferramentas MCP chamar. Funciona em todos
        # os provedores (forçar uma ferramenta não é aceito pelos modelos Claude recentes).
        agent_llm = make_chat_model(ROUTER_EFFORT, max_tokens=8000).bind_tools(
            tools, tool_choice="auto"
        ) if tools else None
        writer_llm = make_chat_model(WRITER_EFFORT, max_tokens=16000)

    # ------------------------------------------------------------------ nós
    async def start_turn(state: AssistantState) -> dict:
        """Inicia o turno: zera o rascunho, registra a pergunta e aplica o guardrail."""
        question = state["question"].strip()
        pending = state.get("pending_question") or ""
        effective = f"{pending}\n(Esclarecimento do usuário: {question})" if pending else question
        blocked = H.is_trade_execution_request(question)
        return {
            "effective_question": effective,
            "pending_question": "",
            "history": [HumanMessage(question)],
            "route": "trade_request" if blocked else None,
            "route_reason": "guardrail: pedido de execução de operação" if blocked else "",
            "symbols": [],
            "search_query": effective,
            "clarifying_question": "",
            "documents": [],
            "live_messages": [],
            "live_data": [],
            "tool_rounds": 0,
            "answer": "",
            "final_answer": "",
            "mode": "llm" if use_llm else "offline",
            "notes": [],
        }

    async def router(state: AssistantState) -> dict:
        """Decide: base documental, dados ao vivo (MCP), ambos, esclarecer ou recusar."""
        question = state["effective_question"]
        notes = list(state.get("notes", []))
        decision: dict
        if router_llm is not None:
            prior = state.get("history", [])[:-1][-HISTORY_WINDOW:]
            try:
                result = await router_llm.ainvoke(
                    [SystemMessage(ROUTER_SYSTEM), *prior, HumanMessage(question)]
                )
                decision = result.model_dump()
            except Exception as exc:  # noqa: BLE001 — degrada para a heurística
                log.warning("Roteador LLM falhou: %s", exc)
                notes.append(f"Roteador LLM indisponível ({type(exc).__name__}); usei a heurística.")
                decision = H.offline_route(question)
        else:
            decision = H.offline_route(question)

        symbols = [s.upper().replace("/", "") for s in decision.get("symbols", [])]
        symbols = [s for s in symbols if _SYMBOL_OK.match(s)]
        if decision["route"] in ("live", "hybrid") and not symbols:
            # Sem ativo identificado: completa pela heurística (ex.: "e o ether?").
            symbols = H.extract_symbols(question)
        return {
            "route": decision["route"],
            "route_reason": decision.get("reason", ""),
            "symbols": symbols,
            "search_query": decision.get("search_query") or question,
            "clarifying_question": decision.get("clarifying_question") or "",
            "notes": notes,
        }

    async def retrieve(state: AssistantState) -> dict:
        """RAG: busca semântica no FAISS e filtra pelo limiar de relevância."""
        notes = list(state.get("notes", []))
        try:
            kb = get_knowledge_base()
            chunks = await asyncio.to_thread(kb.search, state.get("search_query") or state["effective_question"])
        except IndexNotBuiltError as exc:
            notes.append(str(exc))
            return {"documents": [], "notes": notes}
        relevant = [c.to_dict() for c in chunks if c.similarity >= settings.relevance_threshold]
        for i, d in enumerate(relevant, start=1):
            d["label"] = f"D{i}"
        return {"documents": relevant, "notes": notes}

    async def live_agent(state: AssistantState) -> dict:
        """Decide quais ferramentas MCP chamar (LLM com tools ou plano heurístico)."""
        rounds = state.get("tool_rounds", 0)
        question = state["effective_question"]
        messages = list(state.get("live_messages") or [])
        if not messages:
            messages = [
                SystemMessage(LIVE_AGENT_SYSTEM.format(symbols=", ".join(state.get("symbols", [])) or "nenhum")),
                HumanMessage(question),
            ]
        if rounds >= MAX_TOOL_ROUNDS:
            return {"live_messages": [*messages, AIMessage("OK")]}

        if agent_llm is not None:
            try:
                ai = await agent_llm.ainvoke(messages)
                return {"live_messages": [*messages, ai]}
            except Exception as exc:  # noqa: BLE001
                log.warning("Agente de ferramentas falhou: %s", exc)
                notes = [*state.get("notes", []), f"Agente LLM indisponível ({type(exc).__name__}); usei plano heurístico."]
                if rounds > 0:
                    return {"live_messages": [*messages, AIMessage("OK")], "notes": notes}
                state = {**state, "notes": notes}  # segue para o plano heurístico abaixo

        if rounds == 0:
            plan = H.offline_tool_plan(question, state.get("symbols", []))
            # Só agenda ferramentas realmente registradas no servidor MCP
            # (ex.: as da conta só existem com ENABLE_ACCOUNT_TOOLS=true).
            plan = [(n, a) for n, a in plan if n in tools_by_name]
            ai = AIMessage(
                content="",
                tool_calls=[{"name": n, "args": a, "id": f"plan-{i}", "type": "tool_call"} for i, (n, a) in enumerate(plan)],
            )
        else:
            ai = AIMessage("OK")
        return {"live_messages": [*messages, ai], "notes": state.get("notes", [])}

    async def call_tools(state: AssistantState) -> dict:
        """Executa as chamadas de ferramenta no servidor MCP (em paralelo) e normaliza os resultados."""
        messages = list(state["live_messages"])
        ai: AIMessage = messages[-1]
        live_data = list(state.get("live_data", []))

        async def run(tc: dict) -> ToolMessage:
            tool = tools_by_name.get(tc["name"])
            if tool is None:
                return ToolMessage(f"Ferramenta desconhecida: {tc['name']}", tool_call_id=tc["id"], status="error")
            return await tool.ainvoke({**tc, "type": "tool_call"})

        results = await asyncio.gather(*(run(tc) for tc in ai.tool_calls))
        for tc, tm in zip(ai.tool_calls, results):
            text = _tool_text(tm)
            ok = getattr(tm, "status", "success") != "error" and not text.startswith("Error executing tool")
            data = None
            if ok:
                try:
                    data = json.loads(text)
                except ValueError:
                    data = {"raw": text}
            live_data.append(
                {
                    "label": f"L{len(live_data) + 1}",
                    "tool": tc["name"],
                    "args": tc.get("args", {}),
                    "ok": ok,
                    "data": data,
                    "error": None if ok else text.replace("Error executing tool ", ""),
                    "source": (data or {}).get("source", "Servidor MCP binance-investimentos"),
                    "retrieved_at": (data or {}).get("retrieved_at"),
                }
            )
        return {
            "live_messages": [*messages, *results],
            "live_data": live_data,
            "tool_rounds": state.get("tool_rounds", 0) + 1,
        }

    async def generate(state: AssistantState) -> dict:
        """Redige a resposta com citações [D#] (documentos) e [L#] (dados ao vivo)."""
        notes = list(state.get("notes", []))
        if writer_llm is not None:
            try:
                ai = await writer_llm.ainvoke(
                    [
                        SystemMessage(GENERATE_SYSTEM),
                        *state.get("history", [])[:-1][-HISTORY_WINDOW:],
                        HumanMessage(_build_context(state)),
                    ]
                )
                if is_refusal(ai):
                    return {"answer": "Não posso responder a essa solicitação.", "notes": notes}
                text = message_text(ai)
                if text:
                    return {"answer": text, "notes": notes}
                notes.append("O LLM retornou resposta vazia; usei a redação extrativa.")
            except Exception as exc:  # noqa: BLE001
                log.warning("Geração com LLM falhou: %s", exc)
                notes.append(f"LLM indisponível ({type(exc).__name__}); usei a redação extrativa.")
        return {"answer": _offline_answer(state), "notes": notes}

    async def clarify(state: AssistantState) -> dict:
        q = state.get("clarifying_question") or (
            "Pode detalhar um pouco mais a sua pergunta? Por exemplo, qual ativo/par (BTCUSDT, ETHBRL…) "
            "ou qual produto da Binance você tem em mente?"
        )
        return {"answer": q}

    async def insufficient(state: AssistantState) -> dict:
        return {"answer": INSUFFICIENT_MESSAGE}

    async def out_of_scope(state: AssistantState) -> dict:
        return {"answer": OUT_OF_SCOPE_MESSAGE}

    async def trade_blocked(state: AssistantState) -> dict:
        return {"answer": TRADE_BLOCKED_MESSAGE}

    async def finalize(state: AssistantState) -> dict:
        """Anexa a lista de fontes e o aviso obrigatório; grava a resposta no histórico."""
        parts = [state["answer"].strip()]
        if state.get("route") in ("rag", "live", "hybrid"):
            sources = _sources_section(state)
            if sources:
                parts.append(sources)
        parts.append(DISCLAIMER)
        final = "\n\n".join(parts)
        update = {"final_answer": final, "history": [AIMessage(final)]}
        if state.get("route") == "clarify":
            update["pending_question"] = state["effective_question"]
        return update

    # ------------------------------------------------------ arestas condicionais
    def after_start(state: AssistantState) -> str:
        return "trade_blocked" if state.get("route") == "trade_request" else "router"

    def after_router(state: AssistantState) -> str:
        return {
            "rag": "retrieve",
            "hybrid": "retrieve",
            "live": "live_agent",
            "clarify": "clarify",
            "out_of_scope": "out_of_scope",
            "trade_request": "trade_blocked",
        }[state["route"]]

    def after_retrieve(state: AssistantState) -> str:
        if state["route"] == "hybrid":
            return "live_agent"
        return "generate" if state.get("documents") else "insufficient"

    def after_live_agent(state: AssistantState) -> str:
        last = state["live_messages"][-1]
        return "call_tools" if getattr(last, "tool_calls", None) else "generate"

    # ------------------------------------------------------------- montagem
    g = StateGraph(AssistantState)
    for name, fn in [
        ("start_turn", start_turn),
        ("router", router),
        ("retrieve", retrieve),
        ("live_agent", live_agent),
        ("call_tools", call_tools),
        ("generate", generate),
        ("clarify", clarify),
        ("insufficient", insufficient),
        ("out_of_scope", out_of_scope),
        ("trade_blocked", trade_blocked),
        ("finalize", finalize),
    ]:
        g.add_node(name, fn)

    g.add_edge(START, "start_turn")
    g.add_conditional_edges("start_turn", after_start, ["router", "trade_blocked"])
    g.add_conditional_edges(
        "router", after_router, ["retrieve", "live_agent", "clarify", "out_of_scope", "trade_blocked"]
    )
    g.add_conditional_edges("retrieve", after_retrieve, ["live_agent", "generate", "insufficient"])
    g.add_conditional_edges("live_agent", after_live_agent, ["call_tools", "generate"])
    g.add_edge("call_tools", "live_agent")
    for terminal in ("generate", "clarify", "insufficient", "out_of_scope", "trade_blocked"):
        g.add_edge(terminal, "finalize")
    g.add_edge("finalize", END)
    return g.compile(checkpointer=checkpointer)


# ------------------------------------------------------------------ auxiliares
def _build_context(state: AssistantState) -> str:
    docs = state.get("documents", [])
    live = state.get("live_data", [])
    blocks = [f"Pergunta do usuário: {state['effective_question']}", ""]
    blocks.append("<documentos>")
    if docs:
        for d in docs:
            blocks.append(f"[{d['label']}] fonte: {d['citation']} (similaridade {d['similarity']:.2f})\n{d['content']}\n")
    else:
        blocks.append("(nenhum trecho relevante encontrado na base)")
    blocks.append("</documentos>\n<dados_ao_vivo>")
    if live:
        for item in live:
            head = f"[{item['label']}] ferramenta MCP {item['tool']}({json.dumps(item['args'], ensure_ascii=False)})"
            if item["ok"]:
                blocks.append(f"{head} — fonte: {item['source']} — consultado em {item['retrieved_at']} UTC")
                blocks.append(json.dumps(item["data"], ensure_ascii=False))
            else:
                blocks.append(f"{head} — FALHOU: {item['error']}")
    else:
        blocks.append("(nenhum dado ao vivo consultado)")
    blocks.append("</dados_ao_vivo>")
    return "\n".join(blocks)


def _offline_answer(state: AssistantState) -> str:
    question = state["effective_question"]
    docs = state.get("documents", [])
    live = state.get("live_data", [])
    parts = ["_(Modo offline: resposta extrativa montada sem LLM, diretamente das fontes.)_"]
    if docs:
        lines = []
        for d in docs[:3]:
            sentences = H.best_sentences(question, d["content"]) or H.best_sentences(d["content"][:300], d["content"], 1)
            if sentences:
                lines.append(f"- {' '.join(sentences)} [{d['label']}]")
        if lines:
            parts.append("**Da base de documentos**\n" + "\n".join(lines))
    if live:
        lines = []
        for item in live:
            when = f" (consultado em {item['retrieved_at']} UTC)" if item.get("retrieved_at") else ""
            lines.append(f"- {H.describe_live_item(item)} [{item['label']}]{when}")
        market = any(i["tool"] != "get_index_status" for i in live)
        parts.append(
            f"**Dados ao vivo ({'Binance, via servidor MCP' if market else 'servidor MCP'})**\n"
            + "\n".join(lines)
            + ("\n\nValores de mercado mudam a todo momento." if market else "")
        )
    elif state.get("route") in ("live", "hybrid"):
        parts.append("Não consegui obter dados ao vivo para esta pergunta, então não vou estimar valores.")
    if len(parts) == 1:
        parts.append("Não encontrei informação suficiente nas fontes disponíveis para responder com segurança.")
    return "\n\n".join(parts)


def _sources_section(state: AssistantState) -> str:
    answer = state.get("answer", "")
    cited = set(re.findall(r"\[([DL]\d+)\]", answer))
    docs = state.get("documents", [])
    live = state.get("live_data", [])
    lines = []
    for d in docs:
        if d["label"] in cited:
            lines.append(f"[{d['label']}] {d['citation']} (base de documentos, similaridade {d['similarity']:.2f})")
    for item in live:
        if item["label"] in cited:
            args = ", ".join(f"{k}={v}" for k, v in item["args"].items())
            when = f", consultado em {item['retrieved_at']} UTC" if item.get("retrieved_at") else ""
            lines.append(f"[{item['label']}] MCP — {item['source']} via `{item['tool']}({args})`{when}")
    # Só lista o que a resposta efetivamente citou; trechos recuperados mas não usados
    # não aparecem, para não sugerir uma base que a resposta não tem.
    return "**Fontes**\n" + "\n".join(lines) if lines else ""
