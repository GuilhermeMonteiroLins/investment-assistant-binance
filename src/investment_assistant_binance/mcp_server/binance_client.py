"""Cliente HTTP mínimo e SOMENTE LEITURA para a API REST da Binance.

- Dados de mercado usam endpoints públicos (sem chave).
- O único endpoint autenticado (saldos da conta) é opcional, desativado por padrão,
  usa credenciais de variáveis de ambiente e se recusa a operar se a chave tiver
  permissão de negociação ou saque.
- Não existe nenhum método que envie ordens, transfira ou saque: apenas GET.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import time
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlencode

import httpx

from investment_assistant_binance.config import get_settings

KLINE_INTERVALS = {"1m", "3m", "5m", "15m", "30m", "1h", "2h", "4h", "6h", "8h", "12h", "1d", "3d", "1w", "1M"}
_SYMBOL_RE = re.compile(r"^[A-Z0-9]{5,20}$")


class BinanceAPIError(RuntimeError):
    """Erro retornado pela Binance ou de validação de entrada."""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def ms_to_iso(ms: int | str) -> str:
    return datetime.fromtimestamp(int(ms) / 1000, timezone.utc).isoformat(timespec="seconds")


def normalize_symbol(symbol: str) -> str:
    """'btc/usdt', 'BTC-USDT', ' btcusdt ' → 'BTCUSDT'."""
    s = re.sub(r"[\s/\-_]", "", (symbol or "").upper())
    if not _SYMBOL_RE.match(s):
        raise BinanceAPIError(
            f"Símbolo inválido: {symbol!r}. Use o par completo, por exemplo BTCUSDT ou ETHBRL."
        )
    return s


class BinanceClient:
    def __init__(
        self,
        base_url: str | None = None,
        timeout: float | None = None,
        transport: httpx.BaseTransport | None = None,  # injetável para testes
    ) -> None:
        settings = get_settings()
        self.base_url = (base_url or settings.binance_base_url).rstrip("/")
        self._http = httpx.Client(
            base_url=self.base_url,
            timeout=timeout or settings.binance_timeout,
            headers={"User-Agent": "investment-assistant-binance/0.1 (read-only)"},
            transport=transport,
        )

    # ------------------------------------------------------------------ infra
    def _get(self, path: str, params: dict[str, Any] | None = None, headers: dict | None = None) -> Any:
        try:
            resp = self._http.get(path, params=params, headers=headers)
        except httpx.HTTPError as exc:
            raise BinanceAPIError(f"Falha de rede ao consultar a Binance ({path}): {exc}") from exc
        if resp.status_code == 451:
            raise BinanceAPIError(
                "A Binance recusou o acesso a partir desta região (HTTP 451). "
                "Configure BINANCE_BASE_URL=https://data-api.binance.vision para dados públicos."
            )
        try:
            data = resp.json()
        except ValueError as exc:
            raise BinanceAPIError(f"Resposta inválida da Binance (HTTP {resp.status_code}).") from exc
        if resp.status_code >= 400 or (isinstance(data, dict) and "code" in data and "msg" in data):
            raise BinanceAPIError(f"Binance retornou erro {data.get('code')}: {data.get('msg')}")
        return data

    def _source(self, path: str) -> str:
        return f"Binance API pública — GET {self.base_url}{path}"

    # --------------------------------------------------------- dados públicos
    def price(self, symbol: str) -> dict:
        sym = normalize_symbol(symbol)
        data = self._get("/api/v3/ticker/price", {"symbol": sym})
        return {
            "symbol": sym,
            "price": data["price"],
            "retrieved_at": now_iso(),
            "source": self._source("/api/v3/ticker/price"),
        }

    def ticker_24h(self, symbol: str) -> dict:
        sym = normalize_symbol(symbol)
        d = self._get("/api/v3/ticker/24hr", {"symbol": sym})
        return {
            "symbol": sym,
            "last_price": d["lastPrice"],
            "price_change": d["priceChange"],
            "price_change_percent": d["priceChangePercent"],
            "open_price": d["openPrice"],
            "high_price": d["highPrice"],
            "low_price": d["lowPrice"],
            "weighted_avg_price": d["weightedAvgPrice"],
            "volume_base": d["volume"],
            "volume_quote": d["quoteVolume"],
            "trades": d["count"],
            "window_start": ms_to_iso(d["openTime"]),
            "window_end": ms_to_iso(d["closeTime"]),
            "retrieved_at": now_iso(),
            "source": self._source("/api/v3/ticker/24hr"),
        }

    def klines(self, symbol: str, interval: str = "1d", limit: int = 7) -> dict:
        sym = normalize_symbol(symbol)
        if interval not in KLINE_INTERVALS:
            raise BinanceAPIError(f"Intervalo inválido: {interval}. Válidos: {sorted(KLINE_INTERVALS)}")
        limit = max(1, min(int(limit), 100))
        rows = self._get("/api/v3/klines", {"symbol": sym, "interval": interval, "limit": limit})
        candles = [
            {
                "open_time": ms_to_iso(r[0]),
                "open": r[1],
                "high": r[2],
                "low": r[3],
                "close": r[4],
                "volume_base": r[5],
                "close_time": ms_to_iso(r[6]),
            }
            for r in rows
        ]
        closes = [float(c["close"]) for c in candles]
        summary = {}
        if closes:
            first_open = float(candles[0]["open"])
            summary = {
                "period_open": candles[0]["open"],
                "period_close": candles[-1]["close"],
                "period_high": max((c["high"] for c in candles), key=float),
                "period_low": min((c["low"] for c in candles), key=float),
                "period_change_percent": round((closes[-1] / first_open - 1) * 100, 2) if first_open else None,
            }
        return {
            "symbol": sym,
            "interval": interval,
            "candles": candles,
            "summary": summary,
            "retrieved_at": now_iso(),
            "source": self._source("/api/v3/klines"),
        }

    def order_book(self, symbol: str, depth: int = 5) -> dict:
        sym = normalize_symbol(symbol)
        depth = depth if depth in (5, 10, 20, 50, 100) else 5
        d = self._get("/api/v3/depth", {"symbol": sym, "limit": depth})
        best_bid = float(d["bids"][0][0]) if d["bids"] else None
        best_ask = float(d["asks"][0][0]) if d["asks"] else None
        spread = (best_ask - best_bid) if best_bid and best_ask else None
        return {
            "symbol": sym,
            "best_bid": best_bid,
            "best_ask": best_ask,
            "spread": spread,
            "spread_percent": round(spread / best_ask * 100, 5) if spread and best_ask else None,
            "bids": d["bids"],
            "asks": d["asks"],
            "retrieved_at": now_iso(),
            "source": self._source("/api/v3/depth"),
        }

    def symbol_info(self, symbol: str) -> dict:
        sym = normalize_symbol(symbol)
        d = self._get("/api/v3/exchangeInfo", {"symbol": sym})
        if not d.get("symbols"):
            raise BinanceAPIError(f"Par {sym} não encontrado na Binance.")
        s = d["symbols"][0]
        filters = {f["filterType"]: f for f in s.get("filters", [])}
        notional = filters.get("NOTIONAL") or filters.get("MIN_NOTIONAL") or {}
        return {
            "symbol": sym,
            "status": s.get("status"),
            "base_asset": s.get("baseAsset"),
            "quote_asset": s.get("quoteAsset"),
            "order_types": s.get("orderTypes"),
            "tick_size": filters.get("PRICE_FILTER", {}).get("tickSize"),
            "step_size": filters.get("LOT_SIZE", {}).get("stepSize"),
            "min_qty": filters.get("LOT_SIZE", {}).get("minQty"),
            "min_notional": notional.get("minNotional"),
            "retrieved_at": now_iso(),
            "source": self._source("/api/v3/exchangeInfo"),
        }

    # ------------------------------------------- conta (opcional, só leitura)
    def _signed_get(self, path: str, params: dict | None = None) -> Any:
        api_key = os.getenv("BINANCE_API_KEY")
        api_secret = os.getenv("BINANCE_API_SECRET")
        if not api_key or not api_secret:
            raise BinanceAPIError("BINANCE_API_KEY/BINANCE_API_SECRET não configuradas no ambiente.")
        query = {**(params or {}), "timestamp": int(time.time() * 1000), "recvWindow": 5000}
        qs = urlencode(query)
        signature = hmac.new(api_secret.encode(), qs.encode(), hashlib.sha256).hexdigest()
        return self._get(f"{path}?{qs}&signature={signature}", headers={"X-MBX-APIKEY": api_key})

    def assert_read_only_key(self) -> dict:
        """Confere em /sapi/v1/account/apiRestrictions que a chave NÃO pode negociar nem sacar."""
        r = self._signed_get("/sapi/v1/account/apiRestrictions")
        dangerous = [
            k
            for k in (
                "enableSpotAndMarginTrading",
                "enableWithdrawals",
                "enableInternalTransfer",
                "enableMargin",
                "enableFutures",
                "permitsUniversalTransfer",
                "enableVanillaOptions",
            )
            if r.get(k)
        ]
        if dangerous:
            raise BinanceAPIError(
                "Por segurança, a chave configurada precisa ser SOMENTE LEITURA. "
                f"Permissões perigosas habilitadas: {', '.join(dangerous)}. "
                "Crie uma nova chave apenas com 'Enable Reading'."
            )
        return r

    def account_balances(self) -> dict:
        self.assert_read_only_key()
        d = self._signed_get("/api/v3/account", {"omitZeroBalances": "true"})
        balances = [
            {"asset": b["asset"], "free": b["free"], "locked": b["locked"]}
            for b in d.get("balances", [])
            if float(b["free"]) or float(b["locked"])
        ]
        return {
            "balances": balances,
            "retrieved_at": now_iso(),
            "source": f"Binance API autenticada (somente leitura) — GET {self.base_url}/api/v3/account",
        }
