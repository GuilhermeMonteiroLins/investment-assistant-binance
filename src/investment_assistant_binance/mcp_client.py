"""Conexão do assistente (cliente) com o servidor MCP, via langchain-mcp-adapters.

Por padrão o servidor é iniciado como subprocesso (stdio) e mantido em uma única sessão
durante toda a execução. Defina MCP_SERVER_URL para usar um servidor HTTP já em execução
(ex.: http://127.0.0.1:8765/mcp).
"""

from __future__ import annotations

import os
import sys
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.tools import load_mcp_tools

from investment_assistant_binance.config import PROJECT_ROOT

SERVER_NAME = "binance"

from investment_assistant_binance.graph.llm import LLM_SECRET_ENVS

# Configuração e segredos de LLM que o servidor MCP não precisa: não são repassados ao subprocesso.
_ENV_DENYLIST_PREFIXES = ("LLM_", "ANTHROPIC_", "OPENAI_", "DEEPSEEK_", "GEMINI_")


def _server_env() -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(_ENV_DENYLIST_PREFIXES) and k not in LLM_SECRET_ENVS
    }
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def connection_config() -> dict:
    url = os.getenv("MCP_SERVER_URL")
    if url:
        return {"transport": "streamable_http", "url": url}
    return {
        "transport": "stdio",
        "command": sys.executable,
        "args": ["-m", "investment_assistant_binance.mcp_server.server"],
        "env": _server_env(),
        "cwd": str(PROJECT_ROOT),
    }


@asynccontextmanager
async def open_mcp_tools() -> AsyncGenerator[list[BaseTool], None]:
    """Abre uma sessão MCP persistente e devolve as ferramentas como tools do LangChain."""
    client = MultiServerMCPClient({SERVER_NAME: connection_config()})
    async with client.session(SERVER_NAME) as session:
        tools = await load_mcp_tools(session, server_name=SERVER_NAME)
        yield tools
