"""Mantém o servidor MCP e o grafo vivos para a interface web.

O Streamlit reexecuta o script a cada interação, em threads diferentes. Para não abrir um
subprocesso MCP a cada pergunta, o `AssistantRunner` roda um event loop próprio numa thread
em segundo plano, abre a sessão MCP uma única vez e recebe as perguntas por
`asyncio.run_coroutine_threadsafe`. O histórico de cada conversa fica no checkpointer,
separado por `thread_id`.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import threading

from langgraph.checkpoint.memory import InMemorySaver

from investment_assistant_binance.graph.builder import build_graph
from investment_assistant_binance.mcp_client import open_mcp_tools


class AssistantRunner:
    def __init__(self, use_llm: bool, startup_timeout: float = 120) -> None:
        self.use_llm = use_llm
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, name="assistant-loop", daemon=True)
        self._thread.start()
        self._ready: concurrent.futures.Future = concurrent.futures.Future()
        self._stop: asyncio.Event | None = None
        self._main = asyncio.run_coroutine_threadsafe(self._serve(), self._loop)
        try:
            self.tool_names, self._graph = self._ready.result(timeout=startup_timeout)
        except BaseException:
            self.close()
            raise

    async def _serve(self) -> None:
        self._stop = asyncio.Event()
        try:
            async with open_mcp_tools() as tools:
                graph = build_graph(tools, use_llm=self.use_llm, checkpointer=InMemorySaver())
                self._ready.set_result(([t.name for t in tools], graph))
                await self._stop.wait()
        except BaseException as exc:
            if not self._ready.done():
                self._ready.set_exception(exc)
            raise

    def ask(self, question: str, thread_id: str, timeout: float = 300) -> dict:
        """Executa um turno do grafo e devolve o estado final (resposta, rota, fontes...)."""
        coro = self._graph.ainvoke({"question": question}, {"configurable": {"thread_id": thread_id}})
        return asyncio.run_coroutine_threadsafe(coro, self._loop).result(timeout=timeout)

    def close(self) -> None:
        if self._stop is not None:
            self._loop.call_soon_threadsafe(self._stop.set)
        try:
            self._main.result(timeout=10)
        except BaseException:  # noqa: BLE001 — encerramento em melhor esforço
            pass
        self._loop.call_soon_threadsafe(self._loop.stop)
