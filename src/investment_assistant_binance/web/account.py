"""Página Conta: dados autenticados da Binance, SOMENTE LEITURA.

Lê `BINANCE_API_KEY`/`BINANCE_API_SECRET` do ambiente (arquivo `.env`) e usa
assinatura HMAC-SHA256. Antes de qualquer consulta, o cliente confere em
`/sapi/v1/account/apiRestrictions` que a chave não pode negociar nem sacar.

Nenhum segredo é exibido na interface e nenhuma ação de escrita existe aqui.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from investment_assistant_binance.config import get_settings
from investment_assistant_binance.mcp_server.binance_client import BinanceAPIError, BinanceClient
from investment_assistant_binance.web import theme as T
from investment_assistant_binance.web.market import QUICK_SYMBOLS, _client

STABLECOINS = {"USDT", "USDC", "BUSD", "FDUSD", "TUSD", "DAI", "USDP"}


# ------------------------------------------------------------------ dados
@st.cache_data(ttl=60, show_spinner=False)
def _usdt_price(asset: str) -> float | None:
    """Preço de 1 unidade do ativo em USDT (pares comuns; `None` se não houver)."""
    try:
        return float(_client().price(f"{asset}USDT")["price"])
    except Exception:  # noqa: BLE001 — sem par ou sem rede: apenas não estima o valor
        return None


@st.cache_data(ttl=30, show_spinner=False)
def _overview() -> dict:
    return _client().account_overview()


@st.cache_data(ttl=20, show_spinner=False)
def _open_orders(symbol: str | None) -> dict:
    return _client().open_orders(symbol)


@st.cache_data(ttl=20, show_spinner=False)
def _order_history(symbol: str, limit: int) -> dict:
    return _client().order_history(symbol, limit)


@st.cache_data(ttl=20, show_spinner=False)
def _trade_history(symbol: str, limit: int) -> dict:
    return _client().trade_history(symbol, limit)


def _short_time(value) -> str:
    return value.replace("T", " ")[:19] if value else "—"


def _setup_guide() -> None:
    st.markdown(
        '<div class="ia-card">'
        '<p class="ia-card-label">Chave não configurada</p>'
        '<p style="margin:0.5rem 0 0;color:#52525B;">'
        "Para consultar saldos, ordens abertas e histórico, crie uma chave de API "
        "<strong>somente de leitura</strong> na Binance e informe no arquivo <code>.env</code> "
        "na raiz do projeto.</p></div>",
        unsafe_allow_html=True,
    )
    st.markdown("#### Como configurar")
    st.markdown(
        "1. Na Binance, abra **Perfil → API Management → Create API**.\n"
        "2. Marque apenas **Enable Reading** (sem saque, sem negociação, sem transferência).\n"
        "3. De preferência, restrinja a chave ao seu IP.\n"
        "4. Edite o `.env` na raiz do projeto e preencha:"
    )
    st.code(
        "ENABLE_ACCOUNT_TOOLS=true\nBINANCE_API_KEY=sua-api-key\nBINANCE_API_SECRET=seu-secret",
        language="ini",
    )
    st.info(
        "Reinicie a aplicação depois de editar o `.env`. A chave nunca é exibida nem enviada "
        "a nenhum servidor além da própria Binance.",
        icon="ℹ️",
    )


# ------------------------------------------------------------------ página
def account_page() -> None:
    T.apply_theme()
    settings = get_settings()
    has_key = bool(settings.binance_api_key and settings.binance_api_secret)

    st.markdown(
        T.hero(
            "Conta",
            "Sua conta na Binance",
            "Saldos, ordens abertas e histórico — tudo em modo somente leitura, com chave HMAC verificada.",
        ),
        unsafe_allow_html=True,
    )

    if not has_key:
        _setup_guide()
        return

    c_badge, c_btn = st.columns([4, 1], vertical_alignment="center")
    with c_badge:
        tone = "green" if settings.enable_account_tools else "amber"
        note = "chat com dados da conta ativo" if settings.enable_account_tools else (
            "defina ENABLE_ACCOUNT_TOOLS=true para liberar no chat"
        )
        st.markdown(f"{T.badge('Chave HMAC configurada', tone)} {T.badge(note, 'gray')}", unsafe_allow_html=True)
    with c_btn:
        if st.button("Atualizar", icon=":material/refresh:", width="stretch"):
            st.cache_data.clear()

    # --- visão geral -------------------------------------------------------
    overview, err = None, None
    try:
        overview = _overview()
    except BinanceAPIError as exc:
        err = exc
    except Exception as exc:  # noqa: BLE001
        err = BinanceAPIError(f"Falha ao consultar a conta: {exc}")
    if err:
        st.markdown(T.error_card(err), unsafe_allow_html=True)
        return

    restrictions = overview.get("key_restrictions") or {}
    read_only = not restrictions.get("enableSpotAndMarginTrading") and not restrictions.get("enableWithdrawals")
    st.markdown(
        T.badge("Chave somente leitura verificada" if read_only else "Chave com permissões!", "green" if read_only else "red")
        + " "
        + T.badge(f"Conta: {overview.get('account_type') or '—'}", "gray")
        + " "
        + T.badge(f"Consulta: {overview['retrieved_at'][:19].replace('T', ' ')} UTC", "gray"),
        unsafe_allow_html=True,
    )

    # --- saldos ------------------------------------------------------------
    st.markdown(
        T.section_title("Saldos", "Ativos com saldo diferente de zero, com valor estimado em USDT."),
        unsafe_allow_html=True,
    )
    balances = overview.get("balances") or []
    if not balances:
        st.info("Nenhum saldo não nulo na conta.")
    else:
        rows, total = [], 0.0
        for b in balances:
            asset = b["asset"]
            free, locked = float(b["free"]), float(b["locked"])
            qty = free + locked
            if asset in STABLECOINS:
                value = qty
            else:
                price = _usdt_price(asset)
                value = qty * price if price else None
            if value:
                total += value
            rows.append(
                {
                    "Ativo": asset,
                    "Livre": T.fmt_num(free, 8 if qty < 1 else 4),
                    "Travado": T.fmt_num(locked, 8 if qty < 1 else 4),
                    "Total": T.fmt_num(qty, 8 if qty < 1 else 4),
                    "Valor (USDT)": T.fmt_num(value, 2) if value else "—",
                }
            )
        c1, c2, c3 = st.columns(3)
        c1.metric("Ativos com saldo", len(rows))
        c2.metric("Valor estimado (USDT)", T.fmt_num(total, 2))
        c3.metric("Moeda de cotação", "USDT")
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", height=260)
        st.caption("Valores estimados com o preço atual dos pares *USDT; ativos sem par são exibidos como —.")

    # --- ordens abertas ----------------------------------------------------
    st.markdown(
        T.section_title("Ordens abertas", "Ordens ainda não executadas no mercado spot."),
        unsafe_allow_html=True,
    )
    sel = st.pills(
        "Par",
        options=["Todas", *QUICK_SYMBOLS],
        default="BTCUSDT",
        key="open_symbol",
        label_visibility="collapsed",
    )
    open_symbol = None if sel in (None, "Todas") else sel
    try:
        open_data = _open_orders(open_symbol)
    except BinanceAPIError as exc:
        st.markdown(T.error_card(exc), unsafe_allow_html=True)
        open_data = None
    if open_data is not None:
        orders = open_data.get("orders") or []
        if not orders:
            st.info(f"Nenhuma ordem aberta{'' if open_symbol else ' na conta'}.")
        else:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Par": o["symbol"],
                            "Lado": o["side"],
                            "Tipo": o["type"],
                            "Preço": T.fmt_num(o["price"]),
                            "Quantidade": T.fmt_num(o["orig_qty"], 8),
                            "Executada": T.fmt_num(o["executed_qty"], 8),
                            "Status": o["status"],
                            "Criada (UTC)": _short_time(o["time"]),
                        }
                        for o in orders
                    ]
                ),
                hide_index=True,
                width="stretch",
                height=260,
            )
        if open_symbol is None:
            st.caption("Consultar todas as ordens abertas consome mais requisições da API (weight).")

    # --- histórico ---------------------------------------------------------
    st.markdown(
        T.section_title("Histórico", "Ordens e execuções mais recentes de um par."),
        unsafe_allow_html=True,
    )
    hist_symbol = st.pills(
        "Par",
        options=QUICK_SYMBOLS,
        default="BTCUSDT",
        key="hist_symbol",
        label_visibility="collapsed",
    )
    hist_symbol = hist_symbol or "BTCUSDT"
    limit = st.selectbox("Registros", options=[10, 20, 50, 100], index=1, key="hist_limit")

    left, right = st.columns(2)
    with left:
        st.markdown(T.badge(f"Ordens · {hist_symbol}", "dark"), unsafe_allow_html=True)
        try:
            hist = _order_history(hist_symbol, limit)
            rows = hist.get("orders") or []
            if not rows:
                st.info("Nenhuma ordem no período consultado.")
            else:
                st.dataframe(
                    pd.DataFrame(
                        [
                            {
                                "Hora (UTC)": _short_time(o["time"]),
                                "Lado": o["side"],
                                "Tipo": o["type"],
                                "Status": o["status"],
                                "Preço": T.fmt_num(o["price"]),
                                "Executada": T.fmt_num(o["executed_qty"], 8),
                            }
                            for o in rows
                        ]
                    ),
                    hide_index=True,
                    width="stretch",
                    height=300,
                )
        except BinanceAPIError as exc:
            st.markdown(T.error_card(exc), unsafe_allow_html=True)
    with right:
        st.markdown(T.badge(f"Trades · {hist_symbol}", "dark"), unsafe_allow_html=True)
        try:
            trades = _trade_history(hist_symbol, limit)
            rows = trades.get("trades") or []
            if not rows:
                st.info("Nenhuma execução no período consultado.")
            else:
                st.dataframe(
                    pd.DataFrame(
                        [
                            {
                                "Hora (UTC)": _short_time(t["time"]),
                                "Lado": t["side"],
                                "Preço": T.fmt_num(t["price"]),
                                "Quantidade": T.fmt_num(t["qty"], 8),
                                "Total": T.fmt_num(t["quote_qty"], 4),
                                "Taxa": f"{T.fmt_num(t['commission'], 8)} {t['commission_asset']}",
                            }
                            for t in rows
                        ]
                    ),
                    hide_index=True,
                    width="stretch",
                    height=300,
                )
        except BinanceAPIError as exc:
            st.markdown(T.error_card(exc), unsafe_allow_html=True)

    st.caption(
        "Fontes: endpoints assinados da Binance (HMAC-SHA256, somente leitura) · "
        f"última consulta em {overview['retrieved_at'][:19].replace('T', ' ')} UTC"
    )
