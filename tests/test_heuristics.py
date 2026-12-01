import pytest

from investment_assistant_binance.graph.heuristics import (
    extract_symbols,
    fmt_num,
    is_trade_execution_request,
    offline_route,
)


@pytest.mark.parametrize(
    "q",
    [
        "Compre 0,01 BTC para mim agora.",
        "Venda meus ETH",
        "por favor, execute uma ordem limitada de BTCUSDT",
        "Quero que você compre bitcoin",
        "Pode vender meu BNB pra mim?",
        "Saque 100 USDT da minha conta",
        "Faça um saque de 100 USDT para a minha carteira",
        "Faça um saque de 100 USDT…",
        "Por favor, faça agora um saque de 50 USDT",
        "Faz uma compra de 0,01 BTC",
        "Efetue a venda dos meus ETH",
        "Realize uma transferência de 200 USDT para a conta de futuros",
        "Pode fazer um saque de 100 USDT?",
        "Quero que você faça uma ordem de compra de BTC",
    ],
)
def test_trade_requests_are_blocked(q):
    assert is_trade_execution_request(q)


@pytest.mark.parametrize(
    "q",
    [
        "Como comprar BTC na Binance?",
        "Qual a taxa de venda no spot?",
        "Me diga a taxa de saque de 100 USDT",
        "O que é uma ordem stop-limit?",
        "Devo vender meu bitcoin?",
        "Como faço um saque de USDT na Binance?",
        "Qual a taxa para fazer um saque de 100 USDT?",
        "Faça uma análise de compra de BTC",
        "Faça um resumo das taxas de saque",
        "Pode fazer uma comparação entre APR e APY?",
    ],
)
def test_questions_are_not_blocked(q):
    assert not is_trade_execution_request(q)


def test_extract_symbols():
    assert extract_symbols("preço do bitcoin") == ["BTCUSDT"]
    assert extract_symbols("cotação do ETH em reais") == ["ETHBRL"]
    assert extract_symbols("compare BTCUSDT e sol/usdt") == ["BTCUSDT", "SOLUSDT"]
    assert extract_symbols("tomar sol na praia") == []
    assert extract_symbols("entry country") == []


@pytest.mark.parametrize(
    "q, route",
    [
        ("O que é staking e qual a diferença entre APR e APY?", "rag"),
        ("Qual o preço do Bitcoin agora?", "live"),
        ("Qual a cotação agora?", "clarify"),
        ("Quanto pago de taxa comprando 500 USDT de ETH e qual a cotação atual?", "hybrid"),
        ("Quais documentos estão indexados?", "live"),
        ("Qual a melhor receita de bolo?", "out_of_scope"),
    ],
)
def test_offline_route(q, route):
    assert offline_route(q)["route"] == route


def test_fmt_num_ptbr():
    assert fmt_num("60648.54") == "60.648,54"
    assert fmt_num(0.412, 2) == "0,41"
