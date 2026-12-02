"""Página Mercado: dados públicos ao vivo da Binance (sem chave de API).

Usa os mesmos endpoints públicos do cliente (`BinanceClient`): ticker 24h,
klines, livro de ofertas e regras do par. As consultas ficam em cache por poucos
segundos para não estourar os limites de requisição da Binance.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from investment_assistant_binance.mcp_server.binance_client import BinanceAPIError, BinanceClient
from investment_assistant_binance.web import theme as T

QUICK_SYMBOLS = ["BTCUSDT", "ETHUSDT", "BNBUSDT", "SOLUSDT", "XRPUSDT"]
INTERVALS = ["15m", "1h", "4h", "1d", "1w"]


# ------------------------------------------------------------------ dados
@st.cache_resource
def _client() -> BinanceClient:
    return BinanceClient()


@st.cache_data(ttl=20, show_spinner=False)
def _ticker(symbol: str) -> dict:
    return _client().ticker_24h(symbol)


@st.cache_data(ttl=30, show_spinner=False)
def _klines(symbol: str, interval: str, limit: int) -> dict:
    return _client().klines(symbol, interval, limit)


@st.cache_data(ttl=20, show_spinner=False)
def _book(symbol: str, depth: int) -> dict:
    return _client().order_book(symbol, depth)


@st.cache_data(ttl=120, show_spinner=False)
def _info(symbol: str) -> dict:
    return _client().symbol_info(symbol)


def _fetch(label: str, fn, *args):
    """Executa uma consulta e devolve (resultado, erro) sem derrubar a página."""
    try:
        return fn(*args), None
    except BinanceAPIError as exc:
        return None, exc
    except Exception as exc:  # noqa: BLE001 — rede inesperada não pode quebrar a UI
        return None, BinanceAPIError(f"Falha ao consultar {label}: {exc}")


# ------------------------------------------------------------------ página
def market_page() -> None:
    T.apply_theme()

    st.markdown(
        T.hero(
            "Mercado",
            "Dados ao vivo da Binance",
            "Cotações, gráfico, livro de ofertas e regras do par — endpoints públicos, sem chave de API.",
        ),
        unsafe_allow_html=True,
    )

    # --- seletor de par + atualização ------------------------------------
    c_sel, c_btn = st.columns([4, 1], vertical_alignment="bottom")
    with c_sel:
        symbol = st.pills(
            "Par",
            options=QUICK_SYMBOLS,
            default="BTCUSDT",
            key="quick_symbol",
            label_visibility="collapsed",
        )
    with c_btn:
        if st.button("Atualizar", icon=":material/refresh:", width="stretch"):
            st.cache_data.clear()
    symbol = symbol or "BTCUSDT"

    ticker, ticker_err = _fetch("o ticker", _ticker, symbol)
    if ticker_err:
        st.markdown(T.error_card(ticker_err), unsafe_allow_html=True)
        return

    # --- cartões de indicadores ------------------------------------------
    cols = st.columns([1.5, 1, 1, 1, 1.4])
    price = float(ticker["last_price"])
    pct = float(ticker["price_change_percent"])
    with cols[0]:
        st.markdown(
            T.stat_card(
                "Preço",
                f"US$ {T.fmt_num(price)}",
                f"{T.fmt_pct(pct)} em 24h",
                T.pct_class(pct),
                f"janela: {ticker['window_start'][:16].replace('T', ' ')} UTC",
            ),
            unsafe_allow_html=True,
        )
    with cols[1]:
        st.markdown(T.stat_card("Máx. 24h", T.fmt_num(ticker["high_price"])), unsafe_allow_html=True)
    with cols[2]:
        st.markdown(T.stat_card("Mín. 24h", T.fmt_num(ticker["low_price"])), unsafe_allow_html=True)
    with cols[3]:
        st.markdown(
            T.stat_card("Abertura", T.fmt_num(ticker["open_price"])), unsafe_allow_html=True
        )
    with cols[4]:
        st.markdown(
            T.stat_card(
                "Volume 24h",
                T.fmt_big(ticker["volume_quote"]),
                f"{T.fmt_num(ticker['trades'], 0)} negócios",
                "ia-neu",
                "na moeda de cotação",
            ),
            unsafe_allow_html=True,
        )

    # --- gráfico -----------------------------------------------------------
    st.markdown(
        T.section_title("Histórico de preço", "Candles fechados no intervalo escolhido."),
        unsafe_allow_html=True,
    )
    interval = st.pills(
        "Intervalo",
        options=INTERVALS,
        default="1d",
        key="kline_interval",
        label_visibility="collapsed",
    )
    interval = interval or "1d"
    history, hist_err = _fetch("o histórico", _klines, symbol, interval, 60)
    if hist_err:
        st.markdown(T.error_card(hist_err), unsafe_allow_html=True)
    else:
        df = pd.DataFrame(history["candles"])
        df["open_time"] = pd.to_datetime(df["open_time"], utc=True)
        for col in ("open", "high", "low", "close", "volume_base"):
            df[col] = df[col].astype(float)
        summary = history.get("summary") or {}
        if summary:
            delta = summary.get("period_change_percent")
            st.markdown(
                T.badge(
                    f"{len(df)} candles · {interval} · variação do período: {T.fmt_pct(delta)}",
                    "green" if (delta or 0) >= 0 else "red",
                ),
                unsafe_allow_html=True,
            )
        st.line_chart(df, x="open_time", y="close", height=300, x_label="Horário (UTC)", y_label="Preço")
        st.bar_chart(df, x="open_time", y="volume_base", height=160, x_label="Horário (UTC)", y_label="Volume")

    # --- livro de ofertas --------------------------------------------------
    st.markdown(
        T.section_title("Livro de ofertas", "Melhores ofertas de compra e venda e spread atual."),
        unsafe_allow_html=True,
    )
    book, book_err = _fetch("o livro de ofertas", _book, symbol, 10)
    if book_err:
        st.markdown(T.error_card(book_err), unsafe_allow_html=True)
    else:
        spread_cls = "ia-neg" if (book.get("spread_percent") or 0) > 0.05 else "ia-pos"
        st.markdown(
            T.stat_card(
                "Spread",
                T.fmt_num(book.get("spread")),
                f"{T.fmt_pct(book.get('spread_percent'), 4)}",
                spread_cls,
                f"melhor compra {T.fmt_num(book.get('best_bid'))} · melhor venda {T.fmt_num(book.get('best_ask'))}",
            ),
            unsafe_allow_html=True,
        )
        left, right = st.columns(2)
        with left:
            st.markdown(T.badge("Compras (bid)", "green"), unsafe_allow_html=True)
            bids = pd.DataFrame(
                [[T.fmt_num(r[0]), T.fmt_num(r[1], 8)] for r in book["bids"][:10]],
                columns=["Preço", "Quantidade"],
            )
            st.dataframe(bids, hide_index=True, height=330, width="stretch")
        with right:
            st.markdown(T.badge("Vendas (ask)", "red"), unsafe_allow_html=True)
            asks = pd.DataFrame(
                [[T.fmt_num(r[0]), T.fmt_num(r[1], 8)] for r in book["asks"][:10]],
                columns=["Preço", "Quantidade"],
            )
            st.dataframe(asks, hide_index=True, height=330, width="stretch")

    # --- regras do par -----------------------------------------------------
    st.markdown(
        T.section_title("Regras do par", "Filtros de negociação informados pela Binance."),
        unsafe_allow_html=True,
    )
    info, info_err = _fetch("as regras do par", _info, symbol)
    if info_err:
        st.markdown(T.error_card(info_err), unsafe_allow_html=True)
    else:
        status_tone = "green" if info.get("status") == "TRADING" else "amber"
        st.markdown(T.badge(f"Status: {info.get('status')}", status_tone), unsafe_allow_html=True)

        def _num(value) -> str:
            """'0.00001000' → '0,00001' (sem zeros supérfluos; inteiros intactos)."""
            s = str(value)
            if "." in s:
                s = s.rstrip("0").rstrip(".")
            return s.replace(".", ",")

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Mín. por ordem", _num(info.get("min_notional") or "—"))
        c2.metric("Passo preço", _num(info.get("tick_size")))
        c3.metric("Passo qtd.", _num(info.get("step_size")))
        c4.metric("Qtd. mínima", _num(info.get("min_qty")))
        st.caption(
            f"Par {info['symbol']} · {info['base_asset']}/{info['quote_asset']} · "
            f"tipos de ordem: {', '.join(info.get('order_types') or [])}"
        )
        st.caption(f"Fonte: {info['source']} · consultado em {info['retrieved_at']} UTC")
