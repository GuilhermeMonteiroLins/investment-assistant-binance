import hashlib
import hmac
import time

import httpx
import pytest

from investment_assistant_binance.config import get_settings
from investment_assistant_binance.mcp_server.binance_client import BinanceAPIError, BinanceClient, normalize_symbol


def make_client(handler) -> BinanceClient:
    return BinanceClient(base_url="https://api.test", transport=httpx.MockTransport(handler))


def test_normalize_symbol():
    assert normalize_symbol(" btc/usdt ") == "BTCUSDT"
    assert normalize_symbol("eth-brl") == "ETHBRL"
    with pytest.raises(BinanceAPIError):
        normalize_symbol("btc; DROP")


def test_price_includes_source_and_timestamp():
    def handler(req: httpx.Request):
        assert req.method == "GET"
        assert req.url.path == "/api/v3/ticker/price"
        assert req.url.params["symbol"] == "BTCUSDT"
        return httpx.Response(200, json={"symbol": "BTCUSDT", "price": "100.0"})

    out = make_client(handler).price("btcusdt")
    assert out["price"] == "100.0"
    assert "api/v3/ticker/price" in out["source"]
    assert out["retrieved_at"]


def test_binance_error_is_raised():
    client = make_client(lambda req: httpx.Response(400, json={"code": -1121, "msg": "Invalid symbol."}))
    with pytest.raises(BinanceAPIError, match="Invalid symbol"):
        client.price("FOOBAR")


def test_klines_summary_uses_numeric_comparison():
    rows = [
        [0, "9.0", "9.5", "8.0", "9.2", "1", 1, "0", 0, "0", "0", "0"],
        [1, "9.2", "10.5", "9.1", "10.0", "1", 2, "0", 0, "0", "0", "0"],
    ]
    out = make_client(lambda req: httpx.Response(200, json=rows)).klines("BTCUSDT", "1d", 2)
    assert out["summary"]["period_high"] == "10.5"  # comparação textual erraria ("9.5" > "10.5")
    assert out["summary"]["period_low"] == "8.0"
    assert out["summary"]["period_change_percent"] == pytest.approx(11.11, abs=0.01)


def test_account_requires_read_only_key(monkeypatch):
    monkeypatch.setenv("BINANCE_API_KEY", "k")
    monkeypatch.setenv("BINANCE_API_SECRET", "s")

    def handler(req: httpx.Request):
        assert req.headers["X-MBX-APIKEY"] == "k"
        assert "signature=" in str(req.url)
        if req.url.path == "/sapi/v1/account/apiRestrictions":
            return httpx.Response(200, json={"enableReading": True, "enableSpotAndMarginTrading": True})
        raise AssertionError("não deveria consultar a conta com chave que pode negociar")

    with pytest.raises(BinanceAPIError, match="SOMENTE LEITURA"):
        make_client(handler).account_balances()


def test_account_missing_credentials(monkeypatch):
    monkeypatch.delenv("BINANCE_API_KEY", raising=False)
    monkeypatch.delenv("BINANCE_API_SECRET", raising=False)
    with pytest.raises(BinanceAPIError, match="não configuradas"):
        make_client(lambda req: httpx.Response(200, json={})).account_balances()


# ------------------------------------------------------- assinatura HMAC
def test_hmac_signature_matches_the_query_that_was_sent(monkeypatch):
    """A assinatura precisa ser HMAC-SHA256 do exato query string enviado à Binance."""
    monkeypatch.setenv("BINANCE_API_KEY", "k")
    monkeypatch.setenv("BINANCE_API_SECRET", "s3cret")
    seen: dict = {}

    def handler(req: httpx.Request):
        if req.url.path == "/api/v3/time":
            return httpx.Response(200, json={"serverTime": 1700000000000})
        seen["path"] = req.url.path
        seen["query"] = req.url.query.decode()
        seen["apikey"] = req.headers.get("X-MBX-APIKEY")
        return httpx.Response(200, json={"enableReading": True})

    make_client(handler).assert_read_only_key()

    payload, _, signature = seen["query"].partition("&signature=")
    assert seen["path"] == "/sapi/v1/account/apiRestrictions"
    assert seen["apikey"] == "k"  # header X-MBX-APIKEY
    assert "recvWindow=5000" in payload
    # timestamp = hora local + offset do servidor (/api/v3/time) → igual a serverTime do mock
    assert f"timestamp={1700000000000}" in payload
    expected = hmac.new(b"s3cret", payload.encode(), hashlib.sha256).hexdigest()
    assert signature == expected


def test_signed_request_retries_once_when_timestamp_is_out_of_window(monkeypatch):
    """Erro -1021 dispara ressincronização de tempo e uma nova tentativa."""
    monkeypatch.setenv("BINANCE_API_KEY", "k")
    monkeypatch.setenv("BINANCE_API_SECRET", "s")
    counts = {"time": 0, "signed": 0}

    def handler(req: httpx.Request):
        if req.url.path == "/api/v3/time":
            counts["time"] += 1
            return httpx.Response(200, json={"serverTime": int(time.time() * 1000)})
        counts["signed"] += 1
        if counts["signed"] == 1:
            return httpx.Response(
                400,
                json={"code": -1021, "msg": "Timestamp for this request is outside of the recvWindow."},
            )
        return httpx.Response(200, json={"enableReading": True})

    out = make_client(handler).assert_read_only_key()
    assert out["enableReading"] is True
    assert counts["signed"] == 2  # tentativa inicial + retry
    assert counts["time"] == 2    # sincronização inicial + ressincronização


def test_signed_endpoints_are_read_only_and_normalized(monkeypatch):
    monkeypatch.setenv("BINANCE_API_KEY", "k")
    monkeypatch.setenv("BINANCE_API_SECRET", "s")

    order = {
        "orderId": 42, "clientOrderId": "abc", "symbol": "BTCUSDT", "side": "BUY",
        "type": "LIMIT", "status": "NEW", "price": "100.00", "origQty": "0.5",
        "executedQty": "0.1", "cummulativeQuoteQty": "10.00",
        "time": 1700000000000, "updateTime": 1700000001000,
    }
    trade = {
        "id": 7, "orderId": 42, "symbol": "BTCUSDT", "price": "100.00", "qty": "0.1",
        "quoteQty": "10.00", "commission": "0.001", "commissionAsset": "BTC",
        "time": 1700000000000, "isBuyer": True, "isMaker": False,
    }
    seen: list = []

    def handler(req: httpx.Request):
        seen.append((req.url.path, dict(req.url.params)))
        if req.url.path == "/api/v3/time":
            return httpx.Response(200, json={"serverTime": int(time.time() * 1000)})
        if req.url.path == "/sapi/v1/account/apiRestrictions":
            return httpx.Response(200, json={"enableReading": True})
        if req.url.path == "/api/v3/openOrders":
            return httpx.Response(200, json=[order])
        if req.url.path == "/api/v3/myTrades":
            return httpx.Response(200, json=[trade])
        if req.url.path == "/api/v3/allOrders":
            return httpx.Response(200, json=[order])
        raise AssertionError(f"rota inesperada: {req.url.path}")

    client = make_client(handler)

    opened = client.open_orders()
    assert opened["count"] == 1
    row = opened["orders"][0]
    assert row["order_id"] == 42 and row["side"] == "BUY" and row["status"] == "NEW"
    assert row["orig_qty"] == "0.5" and row["executed_qty"] == "0.1"
    assert row["time"].startswith("2023-11-14")  # ms → ISO UTC
    assert "somente leitura" in opened["source"] and opened["retrieved_at"]

    trades = client.trade_history("btc/usdt", 5)
    assert trades["symbol"] == "BTCUSDT"
    t = trades["trades"][0]
    assert t["side"] == "BUY" and t["maker"] is False
    assert t["commission"] == "0.001" and t["commission_asset"] == "BTC"

    orders = client.order_history("BTCUSDT")
    assert orders["count"] == 1 and orders["orders"][0]["order_id"] == 42

    # Só GET, com assinatura, e os filtros corretos em cada rota
    mytrades = [p for path, p in seen if path == "/api/v3/myTrades"][0]
    assert mytrades["symbol"] == "BTCUSDT" and mytrades["limit"] == "5"
    assert "signature" in mytrades
    assert all(path.startswith("/") for path, _ in seen)


def test_account_overview_reports_permissions_and_nonzero_balances(monkeypatch):
    monkeypatch.setenv("BINANCE_API_KEY", "k")
    monkeypatch.setenv("BINANCE_API_SECRET", "s")

    def handler(req: httpx.Request):
        if req.url.path == "/api/v3/time":
            return httpx.Response(200, json={"serverTime": int(time.time() * 1000)})
        if req.url.path == "/sapi/v1/account/apiRestrictions":
            return httpx.Response(200, json={"enableReading": True, "enableSpotAndMarginTrading": False})
        if req.url.path == "/api/v3/account":
            return httpx.Response(
                200,
                json={
                    "accountType": "SPOT", "canTrade": True, "canWithdraw": False,
                    "canDeposit": True, "permissions": ["SPOT"],
                    "balances": [
                        {"asset": "BTC", "free": "1.0", "locked": "0.0"},
                        {"asset": "BNB", "free": "0", "locked": "0"},  # zerado: sai
                    ],
                },
            )
        raise AssertionError(f"rota inesperada: {req.url.path}")

    out = make_client(handler).account_overview()
    assert out["account_type"] == "SPOT"
    assert out["can_trade"] is True and out["can_withdraw"] is False
    assert out["key_restrictions"]["enableReading"] is True
    assert out["balances"] == [{"asset": "BTC", "free": "1.0", "locked": "0.0"}]
    assert "somente leitura" in out["source"]


def test_settings_repr_never_exposes_binance_secrets(monkeypatch):
    monkeypatch.setenv("BINANCE_API_KEY", "supersecret-key")
    monkeypatch.setenv("BINANCE_API_SECRET", "supersecret-secret")
    get_settings.cache_clear()
    try:
        settings = get_settings()
        assert "supersecret-key" not in repr(settings)
        assert "supersecret-secret" not in repr(settings)
        assert settings.binance_api_key == "supersecret-key"
        assert settings.binance_recv_window == 5000
        assert settings.binance_account_base_url == "https://api.binance.com"
    finally:
        get_settings.cache_clear()
