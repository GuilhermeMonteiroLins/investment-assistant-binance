"""Servidor MCP "binance-investimentos".

Expõe ferramentas SOMENTE LEITURA para o assistente:
  • dados de mercado da Binance via API pública (preço, 24h, candles, livro, regras do par);
  • status da base de documentos indexada pelo RAG;
  • (opcional) saldos da conta, com chave somente leitura verificada.

Execução:
    python -m investment_assistant_binance.mcp_server.server                    # stdio (padrão)
    python -m investment_assistant_binance.mcp_server.server --transport streamable-http --port 8765

Nenhuma ferramenta cria, altera ou cancela ordens, nem movimenta fundos.
"""

from __future__ import annotations

import argparse
import logging
import sys

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations

from investment_assistant_binance.config import get_settings
from investment_assistant_binance.mcp_server.binance_client import BinanceAPIError, BinanceClient, now_iso
from investment_assistant_binance.rag.retriever import read_manifest

# Em transporte stdio, stdout é o canal do protocolo: logs vão para stderr.
logging.basicConfig(stream=sys.stderr, level=logging.WARNING)

READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=True)
LOCAL_READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)

mcp = FastMCP(
    "binance-investimentos",
    instructions=(
        "Ferramentas somente leitura sobre a Binance: cotações e dados de mercado ao vivo "
        "da API pública e status da base de documentos do assistente. Não executa ordens. "
        "Sempre informe ao usuário a fonte e o horário (retrieved_at) dos dados."
    ),
)

_client: BinanceClient | None = None


def client() -> BinanceClient:
    global _client
    if _client is None:
        _client = BinanceClient()
    return _client


def _call(fn, *args, **kwargs) -> dict:
    try:
        return fn(*args, **kwargs)
    except BinanceAPIError as exc:
        raise ToolError(str(exc)) from exc


# ----------------------------------------------------------------- mercado
@mcp.tool(annotations=READ_ONLY)
def get_price(symbol: str) -> dict:
    """Preço atual (último negócio) de um par Spot da Binance.

    Args:
        symbol: Par completo, ex.: BTCUSDT, ETHBRL, SOLUSDT.
    """
    return _call(client().price, symbol)


@mcp.tool(annotations=READ_ONLY)
def get_24h_ticker(symbol: str) -> dict:
    """Estatísticas das últimas 24h de um par: variação %, máxima, mínima, volume e nº de negócios.

    Args:
        symbol: Par completo, ex.: BTCUSDT.
    """
    return _call(client().ticker_24h, symbol)


@mcp.tool(annotations=READ_ONLY)
def get_price_history(symbol: str, interval: str = "1d", limit: int = 7) -> dict:
    """Histórico de candles (OHLCV) e resumo do período: abertura, fechamento, máxima, mínima, variação %.

    Args:
        symbol: Par completo, ex.: BTCUSDT.
        interval: 1m, 5m, 15m, 30m, 1h, 4h, 12h, 1d, 1w ou 1M.
        limit: Quantidade de candles (1 a 100).
    """
    return _call(client().klines, symbol, interval, limit)


@mcp.tool(annotations=READ_ONLY)
def get_order_book(symbol: str, depth: int = 5) -> dict:
    """Melhores ofertas de compra/venda e spread atual do livro de ofertas.

    Args:
        symbol: Par completo, ex.: BTCUSDT.
        depth: Níveis do livro (5, 10, 20, 50 ou 100).
    """
    return _call(client().order_book, symbol, depth)


@mcp.tool(annotations=READ_ONLY)
def get_symbol_info(symbol: str) -> dict:
    """Regras de negociação do par: status, ativos base/cotação, tipos de ordem, valor mínimo (min notional).

    Args:
        symbol: Par completo, ex.: BTCUSDT.
    """
    return _call(client().symbol_info, symbol)


# --------------------------------------------------------- base documental
@mcp.tool(annotations=LOCAL_READ_ONLY)
def get_index_status() -> dict:
    """Status da base de documentos do RAG: documentos indexados, nº de chunks, modelo de embeddings e data da indexação."""
    manifest = read_manifest(get_settings().index_dir)
    if manifest is None:
        return {
            "indexed": False,
            "message": "Nenhum índice encontrado. Rode: python -m investment_assistant_binance.rag.ingest",
            "retrieved_at": now_iso(),
            "source": "Manifesto local do índice RAG",
        }
    return {
        "indexed": True,
        "built_at": manifest["built_at"],
        "embedding_model": manifest["embedding_model"],
        "vector_store": manifest["vector_store"],
        "total_documents": manifest["total_documents"],
        "total_chunks": manifest["total_chunks"],
        "documents": [
            {k: d[k] for k in ("source", "title", "type", "chunks", "modified_at")} for d in manifest["documents"]
        ],
        "skipped": manifest.get("skipped", []),
        "retrieved_at": now_iso(),
        "source": "Manifesto local do índice RAG (data/index/manifest.json)",
    }


# ------------------------------------------------ conta (opt-in, só leitura)
def _register_account_tools() -> None:
    @mcp.tool(annotations=READ_ONLY)
    def get_account_overview() -> dict:
        """Visão geral da conta Binance: tipo de conta, permissões e saldos não nulos.

        Requer chave SOMENTE LEITURA nas variáveis de ambiente. A ferramenta verifica
        as permissões da chave e se recusa a funcionar caso ela permita negociar,
        transferir ou sacar.
        """
        return _call(client().account_overview)

    @mcp.tool(annotations=READ_ONLY)
    def get_account_balances() -> dict:
        """Saldos não nulos da conta Binance do usuário (requer chave SOMENTE LEITURA nas variáveis de ambiente).

        A ferramenta verifica as permissões da chave e se recusa a funcionar caso ela
        permita negociar, transferir ou sacar.
        """
        return _call(client().account_balances)

    @mcp.tool(annotations=READ_ONLY)
    def get_open_orders(symbol: str = "") -> dict:
        """Ordens abertas na conta (só leitura). Sem símbolo, lista todas as ordens abertas.

        Args:
            symbol: Par completo, ex.: BTCUSDT. Opcional.
        """
        return _call(client().open_orders, symbol or None)

    @mcp.tool(annotations=READ_ONLY)
    def get_trade_history(symbol: str, limit: int = 20) -> dict:
        """Histórico de execuções (trades) de um par na conta, do mais recente para o mais antigo.

        Args:
            symbol: Par completo, ex.: BTCUSDT.
            limit: Quantidade de trades (1 a 1000).
        """
        return _call(client().trade_history, symbol, limit)

    @mcp.tool(annotations=READ_ONLY)
    def get_order_history(symbol: str, limit: int = 20) -> dict:
        """Histórico de ordens (preenchidas, canceladas etc.) de um par na conta.

        Args:
            symbol: Par completo, ex.: BTCUSDT.
            limit: Quantidade de ordens (1 a 1000).
        """
        return _call(client().order_history, symbol, limit)


if get_settings().enable_account_tools:
    _register_account_tools()


def main() -> None:
    parser = argparse.ArgumentParser(description="Servidor MCP de investimentos Binance (somente leitura).")
    parser.add_argument("--transport", choices=["stdio", "streamable-http", "sse"], default="stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if args.transport != "stdio":
        mcp.settings.host = args.host
        mcp.settings.port = args.port
    mcp.run(transport=args.transport)


if __name__ == "__main__":
    main()
