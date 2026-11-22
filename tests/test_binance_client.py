import httpx
import pytest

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
