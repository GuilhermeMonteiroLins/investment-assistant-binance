"""Páginas Mercado e Conta: renderização com clientes simulados (sem rede, sem chave real)."""

import pytest

pytest.importorskip("streamlit")
import streamlit as st  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

from investment_assistant_binance.config import get_settings  # noqa: E402


class FakeClient:
    """Cliente Binance simulado, no mesmo formato dos payloads do cliente real."""

    def price(self, symbol):
        return {
            "symbol": symbol, "price": "100.0",
            "retrieved_at": "2026-01-03T00:00:00+00:00",
            "source": "Binance API pública — GET https://api.test/api/v3/ticker/price",
        }

    def ticker_24h(self, symbol):
        return {
            "symbol": symbol, "last_price": "100.5", "price_change": "2.5",
            "price_change_percent": "2.53", "open_price": "98.0", "high_price": "110.0",
            "low_price": "90.0", "weighted_avg_price": "101.0", "volume_base": "1000",
            "volume_quote": "100000", "trades": "42",
            "window_start": "2026-01-01T00:00:00+00:00",
            "window_end": "2026-01-02T00:00:00+00:00",
            "retrieved_at": "2026-01-02T00:00:00+00:00",
            "source": "Binance API pública — GET https://api.test/api/v3/ticker/24hr",
        }

    def klines(self, symbol, interval="1d", limit=7):
        candles = [
            {
                "open_time": "2026-01-01T00:00:00+00:00", "open": "90", "high": "110",
                "low": "85", "close": "100.5", "volume_base": "10",
                "close_time": "2026-01-02T00:00:00+00:00",
            },
            {
                "open_time": "2026-01-02T00:00:00+00:00", "open": "100.5", "high": "120",
                "low": "95", "close": "110", "volume_base": "12",
                "close_time": "2026-01-03T00:00:00+00:00",
            },
        ]
        return {
            "symbol": symbol, "interval": interval, "candles": candles,
            "summary": {
                "period_open": "90", "period_close": "110", "period_high": "120",
                "period_low": "85", "period_change_percent": 22.22,
            },
            "retrieved_at": "2026-01-03T00:00:00+00:00",
            "source": "Binance API pública — GET https://api.test/api/v3/klines",
        }

    def order_book(self, symbol, depth=5):
        return {
            "symbol": symbol, "best_bid": 100.0, "best_ask": 100.5, "spread": 0.5,
            "spread_percent": 0.0498,
            "bids": [["100.0", "1.0"], ["99.5", "2.0"]],
            "asks": [["100.5", "1.5"], ["101.0", "2.5"]],
            "retrieved_at": "2026-01-03T00:00:00+00:00",
            "source": "Binance API pública — GET https://api.test/api/v3/depth",
        }

    def symbol_info(self, symbol):
        return {
            "symbol": symbol, "status": "TRADING", "base_asset": symbol[:3],
            "quote_asset": symbol[3:], "order_types": ["LIMIT", "MARKET"],
            "tick_size": "0.01", "step_size": "0.00001", "min_qty": "0.00001",
            "min_notional": "5", "retrieved_at": "2026-01-03T00:00:00+00:00",
            "source": "Binance API pública — GET https://api.test/api/v3/exchangeInfo",
        }

    def account_overview(self):
        return {
            "account_type": "SPOT", "can_trade": False, "can_withdraw": False,
            "can_deposit": True, "permissions": ["SPOT"],
            "key_restrictions": {"enableReading": True},
            "balances": [
                {"asset": "USDT", "free": "100.0", "locked": "0.0"},
                {"asset": "BTC", "free": "0.5", "locked": "0.1"},
            ],
            "retrieved_at": "2026-01-03T00:00:00+00:00",
            "source": "Binance API autenticada (somente leitura) — GET https://api.test/api/v3/account",
        }

    def open_orders(self, symbol=None):
        return {
            "symbol": symbol, "count": 1,
            "orders": [{
                "order_id": 1, "client_order_id": "c1", "symbol": "BTCUSDT",
                "side": "BUY", "type": "LIMIT", "status": "NEW", "price": "100.0",
                "orig_qty": "0.1", "executed_qty": "0.0", "quote_qty": "0",
                "time": "2026-01-03T00:00:00+00:00",
                "update_time": "2026-01-03T00:00:00+00:00",
            }],
            "retrieved_at": "2026-01-03T00:00:00+00:00",
            "source": "Binance API autenticada (somente leitura) — GET https://api.test/api/v3/openOrders",
        }

    def order_history(self, symbol, limit=20):
        return {
            "symbol": symbol, "count": 1,
            "orders": [{
                "order_id": 2, "client_order_id": "c2", "symbol": symbol,
                "side": "SELL", "type": "MARKET", "status": "FILLED", "price": "110.0",
                "orig_qty": "0.2", "executed_qty": "0.2", "quote_qty": "22.0",
                "time": "2026-01-02T00:00:00+00:00",
                "update_time": "2026-01-02T00:00:00+00:00",
            }],
            "retrieved_at": "2026-01-03T00:00:00+00:00",
            "source": "Binance API autenticada (somente leitura) — GET https://api.test/api/v3/allOrders",
        }

    def trade_history(self, symbol, limit=20):
        return {
            "symbol": symbol, "count": 1,
            "trades": [{
                "trade_id": 9, "order_id": 2, "symbol": symbol, "side": "SELL",
                "maker": False, "price": "110.0", "qty": "0.2", "quote_qty": "22.0",
                "commission": "0.0002", "commission_asset": "USDT",
                "time": "2026-01-02T00:00:00+00:00",
            }],
            "retrieved_at": "2026-01-03T00:00:00+00:00",
            "source": "Binance API autenticada (somente leitura) — GET https://api.test/api/v3/myTrades",
        }


def _run(fn) -> AppTest:
    st.cache_data.clear()
    page = AppTest.from_function(fn, default_timeout=60).run()
    st.cache_data.clear()
    return page


def _market_page_script():
    from investment_assistant_binance.web.market import market_page

    market_page()


def _account_page_script():
    from investment_assistant_binance.web.account import account_page

    account_page()


def test_market_page_renders_with_mocked_client(monkeypatch):
    import investment_assistant_binance.web.market as market

    monkeypatch.setattr(market, "_client", lambda: FakeClient())
    page = _run(_market_page_script)
    assert not page.exception
    # livro de ofertas: tabelas de compras e vendas
    assert len(page.dataframe) >= 2


def test_account_page_without_key_shows_setup_guide(monkeypatch):
    monkeypatch.delenv("BINANCE_API_KEY", raising=False)
    monkeypatch.delenv("BINANCE_API_SECRET", raising=False)
    get_settings.cache_clear()
    try:
        page = _run(_account_page_script)
        assert not page.exception
        assert any("Reinicie a aplicação" in i.value for i in page.info)
    finally:
        get_settings.cache_clear()


def test_account_page_with_key_renders_balances_and_orders(monkeypatch):
    monkeypatch.setenv("BINANCE_API_KEY", "k")
    monkeypatch.setenv("BINANCE_API_SECRET", "s")
    monkeypatch.setenv("ENABLE_ACCOUNT_TOOLS", "true")
    get_settings.cache_clear()
    import investment_assistant_binance.web.account as account

    monkeypatch.setattr(account, "_client", lambda: FakeClient())
    try:
        page = _run(_account_page_script)
        assert not page.exception
        # saldos + ordens abertas + ordens do histórico + trades
        assert len(page.dataframe) >= 3
    finally:
        get_settings.cache_clear()
