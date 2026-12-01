"""Regras determinísticas: guardrail de execução de ordens, roteador e redação offline.

O guardrail roda SEMPRE (com ou sem LLM). O roteador e a redação extrativa são usados
quando não há chave de LLM (LLM_API_KEY; ASSISTANT_MODE=offline/auto) ou se o LLM falhar,
permitindo demonstrar e testar o grafo inteiro sem custo.
"""

from __future__ import annotations

import json
import re
import unicodedata

# ----------------------------------------------------------------- utilidades


def fold(text: str) -> str:
    """minúsculas e sem acentos."""
    nfkd = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def _has(text: str, words: tuple[str, ...]) -> bool:
    return any(re.search(rf"\b{w}", text) for w in words)


# ------------------------------------------------- guardrail: executar ordens
_INTERROGATIVE = re.compile(
    r"^\s*(como|qual|quais|o que|oque|quanto|quando|por ?que|onde|posso|devo|da pra|"
    r"e possivel|explique|me explique|what|how|why|can i)\b"
)
_EXEC_START = re.compile(
    r"^\s*(por favor,?\s*)?(agora,?\s*)?(me\s+)?"
    r"(compre|compra|vende|venda|execute|executa|coloque|coloca|envie|abra|feche|cancele|"
    r"saque|saca|transfira|transfere|aplique|resgate|buy|sell|place|withdraw)\b"
)
_EXEC_REQUEST = re.compile(
    r"\b(quero|gostaria|preciso) que (voce|vc|o assistente) "
    r"(compre|venda|execute|abra|feche|saque|transfira|coloque|envie|aplique|resgate)\b"
    r"|\b(pode|consegue|poderia) (comprar|vender|executar|sacar|transferir|abrir|fechar|aplicar|resgatar)\b"
    r".*\b(pra mim|para mim|na minha conta|da minha conta)\b"
)
# Forma nominal: verbo-suporte + operação ("Faça um saque de 100 USDT", "Efetue a compra",
# "Pode realizar uma transferência?"). Aceita até duas palavras entre o verbo e a operação
# ("faça agora um saque"), mas não frases como "faça uma análise de compra".
_OPERATION_NOUN = (
    r"(saques?|retiradas?|compras?|vendas?|transferencias?|ordem|ordens|resgates?|"
    r"aplicac(ao|oes)|envios?)\b"
)
_EXEC_NOUN = re.compile(
    r"^\s*(por favor,?\s*)?(agora,?\s*)?(me\s+)?"
    r"(faca|faz|fazer|realize|realiza|efetue|efetua|execute|executa|processe|solicite)\s+"
    r"(\w+\s+){0,2}?" + _OPERATION_NOUN
    + r"|\b(pode|consegue|poderia|(quero|gostaria|preciso) que (voce|vc|o assistente))\s+(me\s+)?"
    r"(fazer|realizar|efetuar|executar|processar|solicitar|faca|realize|efetue|execute)\s+"
    r"(\w+\s+){0,2}?" + _OPERATION_NOUN
)


def is_trade_execution_request(question: str) -> bool:
    q = fold(question)
    is_request = bool(_EXEC_REQUEST.search(q) or _EXEC_NOUN.search(q))
    if _INTERROGATIVE.search(q) and not is_request:
        return False
    return bool(_EXEC_START.search(q) or is_request)


# -------------------------------------------------- extração de símbolos
_ASSETS = {
    "bitcoin": "BTC", "btc": "BTC",
    "ethereum": "ETH", "ether": "ETH", "eth": "ETH",
    "bnb": "BNB",
    "solana": "SOL",
    "xrp": "XRP", "ripple": "XRP",
    "cardano": "ADA", "ada": "ADA",
    "dogecoin": "DOGE", "doge": "DOGE",
    "polkadot": "DOT",
    "chainlink": "LINK", "link": "LINK",
    "litecoin": "LTC", "ltc": "LTC",
    "avalanche": "AVAX", "avax": "AVAX",
    "tron": "TRX", "trx": "TRX",
    "toncoin": "TON",
    "pepe": "PEPE",
    "shiba": "SHIB",
}
_QUOTES = ("USDT", "USDC", "FDUSD", "BRL", "BTC", "ETH", "BNB")
_PAIR_RE = re.compile(rf"\b([A-Z0-9]{{2,10}}?)[/\-]?({'|'.join(_QUOTES)})\b")


def extract_symbols(text: str) -> list[str]:
    symbols: list[str] = []
    for base, quote in _PAIR_RE.findall(text.upper()):
        if base and base != quote:
            symbols.append(base + quote)
    q = fold(text)
    quote = "BRL" if re.search(r"\b(reais|real|brl)\b|r\$", q) else "USDT"
    for word, base in _ASSETS.items():
        if re.search(rf"\b{word}\b", q) and not any(s.startswith(base) for s in symbols):
            symbols.append(base + quote)
    # "sol" só conta como Solana se vier com contexto cripto (evita "sol" = astro)
    if re.search(r"\bsol\b", q) and re.search(r"\b(preco|cotacao|solana|usdt|cripto|moeda)\b", q):
        if not any(s.startswith("SOL") for s in symbols):
            symbols.append("SOL" + quote)
    return list(dict.fromkeys(symbols))


# ------------------------------------------------------------ roteador offline
_LIVE_WORDS = (
    "preco", "cotacao", "cotado", "quanto esta", "quanto ta", "quanto vale", "quanto custa",
    "valendo", "agora", "hoje", "neste momento", "24h", "24 h", "ultimas 24", "variacao",
    "volume", "maxima", "minima", "livro de ofertas", "order book", "spread atual", "historico",
    "ultimos", "ultima semana", "semana passada", "grafico", "candle", "valor minimo",
    "min notional", "minimo de ordem", "status do par", "esta sendo negociad",
)
_INDEX_WORDS = ("indexad", "status da base", "status do indice", "base de documentos", "base documental", "indice rag")
_DOC_WORDS = (
    "o que e", "o que sao", "como funciona", "como faco", "como fazer", "explique", "explica",
    "diferenca", "taxa", "taxas", "risco", "riscos", "conceito", "significa", "staking", "earn",
    "apr", "apy", "seguranca", "2fa", "kyc", "maker", "taker", "alavancagem", "liquidacao",
    "dca", "diversific", "stablecoin", "ordem", "ordens", "p2p", "convert", "futuros", "margem",
    "api", "saque", "deposito", "vip", "bnb", "desconto", "quanto pago", "custo",
)
_DOMAIN_WORDS = _DOC_WORDS + _LIVE_WORDS + (
    "binance", "cripto", "bitcoin", "invest", "corretora", "exchange", "token", "moeda",
    "carteira", "usdt", "par", "trade", "trading", "comprar", "vender", "compra", "venda",
    "blockchain", "spot", "mercado", "ativo", "aporte", "rendimento",
)


def offline_route(question: str) -> dict:
    q = fold(question)
    symbols = extract_symbols(question)
    wants_index = _has(q, _INDEX_WORDS)
    wants_live = wants_index or _has(q, _LIVE_WORDS)
    wants_docs = _has(q, _DOC_WORDS) and not wants_index
    in_domain = bool(symbols) or wants_index or _has(q, _DOMAIN_WORDS)

    if not in_domain:
        return {"route": "out_of_scope", "symbols": [], "reason": "sem termos do domínio Binance/investimentos"}
    if wants_live and not symbols and not wants_index:
        return {
            "route": "clarify",
            "symbols": [],
            "clarifying_question": (
                "De qual ativo ou par você quer os dados ao vivo? "
                "Por exemplo: BTCUSDT (Bitcoin em dólar/USDT) ou ETHBRL (Ether em reais)."
            ),
            "reason": "pedido de dado de mercado sem ativo identificado",
        }
    if wants_live and wants_docs:
        route = "hybrid"
    elif wants_live:
        route = "live"
    else:
        route = "rag"
    return {"route": route, "symbols": symbols, "reason": "heurística por palavras-chave (modo offline)"}


def offline_tool_plan(question: str, symbols: list[str]) -> list[tuple[str, dict]]:
    """Escolhe ferramentas MCP por palavras-chave (modo offline)."""
    q = fold(question)
    plan: list[tuple[str, dict]] = []
    if _has(q, _INDEX_WORDS):
        plan.append(("get_index_status", {}))
    for sym in symbols[:3]:
        plan.append(("get_24h_ticker", {"symbol": sym}))
        if _has(q, ("historico", "ultimos", "semana", "grafico", "candle", "7 dias", "mes")):
            plan.append(("get_price_history", {"symbol": sym, "interval": "1d", "limit": 7}))
        if _has(q, ("livro", "order book", "spread")):
            plan.append(("get_order_book", {"symbol": sym, "depth": 5}))
        if _has(q, ("valor minimo", "min notional", "minimo de ordem", "regras", "status do par", "tipos de ordem")):
            plan.append(("get_symbol_info", {"symbol": sym}))
    return plan


# ------------------------------------------------------ redação extrativa
_STOP = set(
    "a o e é de da do das dos em no na nos nas um uma uns umas para por com sem que qual quais "
    "como se ao aos à às ou mais menos muito pela pelo sobre entre ser sao são eu voce você me "
    "minha meu isso esta está este essa esse the of and on binance".split()
)


def _terms(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9%]+", fold(text)) if len(t) > 2 and t not in _STOP}


def best_sentences(question: str, text: str, n: int = 2) -> list[str]:
    qt = _terms(question)
    body = re.sub(r"^#+ .*$", "", text, flags=re.M)  # remove linhas de título
    body = re.sub(r"^>.*$", "", body, flags=re.M)  # remove avisos em citação
    sentences = [s.strip(" -•*\n") for s in re.split(r"(?<=[.!?])\s+|\n-\s|\n\n", body)]
    sentences = [re.sub(r"\s+", " ", s) for s in sentences if len(s) > 30]
    ranked = sorted(sentences, key=lambda s: len(qt & _terms(s)), reverse=True)
    picked = [s for s in ranked[:n] if qt & _terms(s)]
    return [s if s.endswith((".", "!", "?")) else s + "." for s in picked]


def fmt_num(value, decimals: int | None = None) -> str:
    """Formata número no padrão brasileiro (1.234,56)."""
    try:
        x = float(value)
    except (TypeError, ValueError):
        return str(value)
    small = decimals is None and abs(x) < 1
    if decimals is None:
        decimals = 2 if abs(x) >= 1 else 8
    s = f"{x:,.{decimals}f}"
    if small and "." in s:
        s = s.rstrip("0").rstrip(".") if x else "0"
    return s.replace(",", "§").replace(".", ",").replace("§", ".")


def describe_live_item(item: dict) -> str:
    """Converte o resultado de uma ferramenta MCP em uma frase legível."""
    if not item.get("ok"):
        return f"Não foi possível obter `{item['tool']}` {item.get('args') or ''}: {item.get('error')}"
    d = item["data"]
    tool = item["tool"]
    if tool == "get_price":
        return f"{d['symbol']}: preço atual {fmt_num(d['price'])}."
    if tool == "get_24h_ticker":
        pct = float(d["price_change_percent"])
        return (
            f"{d['symbol']}: último preço {fmt_num(d['last_price'])}; variação em 24h de "
            f"{'+' if pct >= 0 else ''}{fmt_num(pct, 2)}% (máx. {fmt_num(d['high_price'])}, "
            f"mín. {fmt_num(d['low_price'])}); volume de {fmt_num(d['volume_quote'], 0)} na moeda de cotação."
        )
    if tool == "get_price_history":
        s = d.get("summary", {})
        return (
            f"{d['symbol']} ({len(d.get('candles', []))} candles de {d['interval']}): abriu em "
            f"{fmt_num(s.get('period_open'))} e está em {fmt_num(s.get('period_close'))} "
            f"({fmt_num(s.get('period_change_percent'), 2)}% no período; máx. {fmt_num(s.get('period_high'))}, "
            f"mín. {fmt_num(s.get('period_low'))})."
        )
    if tool == "get_order_book":
        return (
            f"{d['symbol']}: melhor compra {fmt_num(d['best_bid'])}, melhor venda {fmt_num(d['best_ask'])}, "
            f"spread de {fmt_num(d['spread'])} ({fmt_num(d['spread_percent'], 4)}%)."
        )
    if tool == "get_symbol_info":
        return (
            f"{d['symbol']}: status {d['status']}, base {d['base_asset']}, cotação {d['quote_asset']}, "
            f"valor mínimo por ordem {d.get('min_notional')} {d['quote_asset']}, "
            f"tipos de ordem: {', '.join(d.get('order_types') or [])}."
        )
    if tool == "get_index_status":
        if not d.get("indexed"):
            return d.get("message", "Índice não encontrado.")
        docs = "; ".join(f"{x['source']} ({x['chunks']} chunks)" for x in d["documents"])
        return (
            f"Base indexada em {d['built_at']} com {d['total_documents']} documento(s) e "
            f"{d['total_chunks']} chunks (embeddings: {d['embedding_model']}). Documentos: {docs}."
        )
    return json.dumps(d, ensure_ascii=False)[:500]
