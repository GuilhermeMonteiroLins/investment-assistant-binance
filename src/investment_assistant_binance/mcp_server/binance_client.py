"""Cliente HTTP mínimo e SOMENTE LEITURA para a API REST da Binance.

- Dados de mercado usam endpoints públicos (sem chave).
- Endpoints autenticados (conta, ordens abertas, histórico de trades/ordens) usam
  assinatura HMAC-SHA256 com `BINANCE_API_KEY`/`BINANCE_API_SECRET` e exigem
  `ENABLE_ACCOUNT_TOOLS=true`.
- Antes de qualquer consulta autenticada, o cliente confere em
  `/sapi/v1/account/apiRestrictions` que a chave NÃO pode negociar nem sacar.
- Não existe nenhum método que envie ordens, transfira ou saque: apenas GET.

Referência da assinatura (HMAC):
https://developers.binance.com/docs/binance-spot-api-docs/rest-api/general-api-information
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

# Offset do relógio local em relação ao servidor: sincronizado antes das assinaturas.
_TIME_SYNC_TTL = 300.0  # segundos
# Resultado de /sapi/v1/account/apiRestrictions fica em cache por esse tempo.
_RESTRICTIONS_TTL = 600.0


class BinanceAPIError(RuntimeError):
    """Erro retornado pela Binance ou de validação de entrada.

    `code` guarda o código numérico da API quando disponível (ex.: -1021, -2015).
    """

    def __init__(self, message: str, code: Any = None) -> None:
        super().__init__(message)
        self.code = code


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


def _order_row(o: dict) -> dict:
    """Normaliza uma ordem (openOrders / allOrders) para campos legíveis."""
    return {
        "order_id": o.get("orderId"),
        "client_order_id": o.get("clientOrderId"),
        "symbol": o.get("symbol"),
        "side": o.get("side"),
        "type": o.get("type"),
        "status": o.get("status"),
        "price": o.get("price"),
        "orig_qty": o.get("origQty"),
        "executed_qty": o.get("executedQty"),
        "quote_qty": o.get("cummulativeQuoteQty"),
        "time": ms_to_iso(o["time"]) if o.get("time") else None,
        "update_time": ms_to_iso(o["updateTime"]) if o.get("updateTime") else None,
    }


def _trade_row(t: dict) -> dict:
    """Normaliza um trade (myTrades) para campos legíveis."""
    return {
        "trade_id": t.get("id"),
        "order_id": t.get("orderId"),
        "symbol": t.get("symbol"),
        "side": "BUY" if t.get("isBuyer") else "SELL",
        "maker": bool(t.get("isMaker")),
        "price": t.get("price"),
        "qty": t.get("qty"),
        "quote_qty": t.get("quoteQty"),
        "commission": t.get("commission"),
        "commission_asset": t.get("commissionAsset"),
        "time": ms_to_iso(t["time"]) if t.get("time") else None,
    }


class BinanceClient:
    def __init__(
        self,
        base_url: str | None = None,
        timeout: float | None = None,
        transport: httpx.BaseTransport | None = None,  # injetável para testes
    ) -> None:
        settings = get_settings()
        # Público: `BINANCE_BASE_URL` (pode ser data-api.binance.vision para dados públicos).
        self.base_url = (base_url or settings.binance_base_url).rstrip("/")
        # Autenticado: precisa ser api.binance.com (data-api.binance.vision não assina).
        self.account_base_url = (base_url or settings.binance_account_base_url).rstrip("/")
        self._timeout = timeout or settings.binance_timeout
        self._recv_window = settings.binance_recv_window

        agent = {"User-Agent": "investment-assistant-binance/0.1 (read-only)"}
        self._http = httpx.Client(
            base_url=self.base_url,
            timeout=self._timeout,
            headers=agent,
            transport=transport,
        )
        self._account_http = httpx.Client(
            base_url=self.account_base_url,
            timeout=self._timeout,
            headers=agent,
            transport=transport,
        )

        self._offset_ms = 0
        self._offset_synced_at = 0.0
        self._restrictions: dict | None = None
        self._restrictions_checked_at = 0.0

    # ------------------------------------------------------------------ infra
    def _get(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        headers: dict | None = None,
        *,
        account: bool = False,
    ) -> Any:
        http = self._account_http if account else self._http
        try:
            resp = http.get(path, params=params, headers=headers)
        except httpx.HTTPError as exc:
            raise BinanceAPIError(f"Falha de rede ao consultar a Binance ({path}): {exc}") from exc
        if resp.status_code == 451:
            raise BinanceAPIError(
                "A Binance recusou o acesso a partir desta região (HTTP 451). "
                "Configure BINANCE_BASE_URL=https://data-api.binance.vision para dados públicos."
            )
        if resp.status_code == 418:
            raise BinanceAPIError(
                "A Binance baniu temporariamente este IP por excesso de requisições (HTTP 418). "
                "Aguarde o tempo indicado no header Retry-After antes de tentar de novo."
            )
        if resp.status_code == 429:
            raise BinanceAPIError(
                "Limite de requisições atingido na Binance (HTTP 429). "
                "Aguarde alguns segundos e tente de novo (Retry-After)."
            )
        try:
            data = resp.json()
        except ValueError as exc:
            raise BinanceAPIError(f"Resposta inválida da Binance (HTTP {resp.status_code}).") from exc
        if resp.status_code >= 400 or (isinstance(data, dict) and "code" in data and "msg" in data):
            raise BinanceAPIError(
                f"Binance retornou erro {data.get('code')}: {data.get('msg')}",
                data.get("code") if isinstance(data, dict) else None,
            )
        return data

    def _source(self, path: str) -> str:
        return f"Binance API pública — GET {self.base_url}{path}"

    def _account_source(self, path: str) -> str:
        return f"Binance API autenticada (somente leitura) — GET {self.account_base_url}{path}"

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
    def _sync_time_offset(self, force: bool = False) -> None:
        """Sincroniza o relógio local com /api/v3/time (melhor esforço).

        Sem isso, o `timestamp` assinado pode cair fora da `recvWindow` quando o
        relógio local está desalinhado. Falha na sincronização usa offset zero.
        """
        now = time.monotonic()
        if not force and now - self._offset_synced_at < _TIME_SYNC_TTL:
            return
        try:
            data = self._get("/api/v3/time", account=True)
            self._offset_ms = int(data["serverTime"]) - int(time.time() * 1000)
        except Exception:  # noqa: BLE001 — melhor esforço: segue com offset 0
            self._offset_ms = 0
        self._offset_synced_at = now

    def _timestamp_ms(self) -> int:
        return int(time.time() * 1000) + self._offset_ms

    def _credentials(self) -> tuple[str, str]:
        """Chave HMAC (API key, secret).

        Lidas do ambiente a cada assinatura (o `.env` já é carregado em `config.py`),
        com fallback para as `Settings`, que são cacheadas no processo.
        """
        settings = get_settings()
        return (
            os.getenv("BINANCE_API_KEY") or settings.binance_api_key,
            os.getenv("BINANCE_API_SECRET") or settings.binance_api_secret,
        )

    def _signed_get(self, path: str, params: dict | None = None) -> Any:
        """GET assinado com HMAC-SHA256 (parâmetros `timestamp` e `signature`)."""
        api_key, api_secret = self._credentials()
        if not api_key or not api_secret:
            raise BinanceAPIError("BINANCE_API_KEY/BINANCE_API_SECRET não configuradas no ambiente.")
        self._sync_time_offset()
        query: dict[str, Any] = {**(params or {}), "recvWindow": self._recv_window}
        for attempt in range(2):
            query["timestamp"] = self._timestamp_ms()
            payload = urlencode(query)
            signature = hmac.new(api_secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
            try:
                return self._get(
                    path,
                    params={**query, "signature": signature},
                    headers={"X-MBX-APIKEY": api_key},
                    account=True,
                )
            except BinanceAPIError as exc:
                # -1021: timestamp fora da recvWindow → ressincroniza e tenta uma vez mais.
                if exc.code == -1021 and attempt == 0:
                    self._sync_time_offset(force=True)
                    continue
                raise
        raise BinanceAPIError(f"Não foi possível assinar a requisição para {path}.")

    def assert_read_only_key(self, force: bool = False) -> dict:
        """Confere em /sapi/v1/account/apiRestrictions que a chave NÃO pode negociar nem sacar."""
        now = time.monotonic()
        if not force and self._restrictions is not None and now - self._restrictions_checked_at < _RESTRICTIONS_TTL:
            return self._restrictions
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
        self._restrictions = r
        self._restrictions_checked_at = now
        return r

    @staticmethod
    def _balances(d: dict) -> list[dict]:
        return [
            {"asset": b["asset"], "free": b["free"], "locked": b["locked"]}
            for b in d.get("balances", [])
            if float(b["free"]) or float(b["locked"])
        ]

    def account_overview(self) -> dict:
        """Conta (só leitura): permissões, tipo de conta e saldos não nulos."""
        restrictions = self.assert_read_only_key()
        d = self._signed_get("/api/v3/account", {"omitZeroBalances": "true"})
        return {
            "account_type": d.get("accountType"),
            "can_trade": d.get("canTrade"),
            "can_withdraw": d.get("canWithdraw"),
            "can_deposit": d.get("canDeposit"),
            "permissions": d.get("permissions"),
            "key_restrictions": {
                k: v for k, v in sorted(restrictions.items()) if isinstance(v, bool)
            },
            "balances": self._balances(d),
            "retrieved_at": now_iso(),
            "source": self._account_source("/api/v3/account"),
        }

    def account_balances(self) -> dict:
        """Saldos não nulos da conta (só leitura, chave HMAC verificada)."""
        self.assert_read_only_key()
        d = self._signed_get("/api/v3/account", {"omitZeroBalances": "true"})
        return {
            "balances": self._balances(d),
            "retrieved_at": now_iso(),
            "source": self._account_source("/api/v3/account"),
        }

    def open_orders(self, symbol: str | None = None) -> dict:
        """Ordens abertas (só leitura). Sem símbolo, lista todas as ordens abertas."""
        self.assert_read_only_key()
        params: dict[str, Any] = {}
        if symbol:
            params["symbol"] = normalize_symbol(symbol)
        orders = self._signed_get("/api/v3/openOrders", params or None)
        rows = [_order_row(o) for o in orders]
        return {
            "symbol": params.get("symbol"),
            "orders": rows,
            "count": len(rows),
            "retrieved_at": now_iso(),
            "source": self._account_source("/api/v3/openOrders"),
        }

    def trade_history(self, symbol: str, limit: int = 20) -> dict:
        """Histórico de execuções (myTrades) de um par (só leitura)."""
        self.assert_read_only_key()
        sym = normalize_symbol(symbol)
        limit = max(1, min(int(limit), 1000))
        trades = self._signed_get("/api/v3/myTrades", {"symbol": sym, "limit": limit})
        rows = [_trade_row(t) for t in trades]
        return {
            "symbol": sym,
            "trades": rows,
            "count": len(rows),
            "retrieved_at": now_iso(),
            "source": self._account_source("/api/v3/myTrades"),
        }

    def order_history(self, symbol: str, limit: int = 20) -> dict:
        """Histórico de ordens (allOrders) de um par (só leitura)."""
        self.assert_read_only_key()
        sym = normalize_symbol(symbol)
        limit = max(1, min(int(limit), 1000))
        orders = self._signed_get("/api/v3/allOrders", {"symbol": sym, "limit": limit})
        rows = [_order_row(o) for o in orders]
        return {
            "symbol": sym,
            "orders": rows,
            "count": len(rows),
            "retrieved_at": now_iso(),
            "source": self._account_source("/api/v3/allOrders"),
        }
