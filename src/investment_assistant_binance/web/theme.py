"""Tokens de design, CSS e helpers visuais da interface.

Paleta e formas extraídas do site de referência (Figma):
fundo branco, superfícies #F5F5F7, texto #0A0A0B, texto secundário #717182,
botão primário #030213, acento verde #22C55E, bordas finas e raio de 8–12 px.

Uso:
    from investment_assistant_binance.web.theme import apply_theme, hero
    apply_theme()
    st.markdown(hero("Assistente", "Título", "Subtítulo"), unsafe_allow_html=True)
"""

from __future__ import annotations

import html

# ------------------------------------------------------------------ tokens
INK = "#0A0A0B"
MUTED = "#717182"
PRIMARY = "#030213"
GREEN = "#22C55E"
GREEN_TEXT = "#15803D"
AMBER_TEXT = "#B45309"
RED = "#DC2626"
SURFACE = "#F5F5F7"
BORDER = "#E7E7EA"

_STYLE = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

/* ---------------------------------------------------------- estrutura */
.stApp { font-family: 'Inter', ui-sans-serif, system-ui, sans-serif; }
.stApp *:not([data-testid^="stIcon"]):not([data-testid="stAlertDynamicIcon"]) {
    font-family: 'Inter', ui-sans-serif, system-ui, sans-serif;
}
/* ícones Material do Streamlit: devolvem a fonte de glifos */
[data-testid^="stIcon"] {
    font-family: 'Material Symbols Rounded' !important;
    font-weight: 400;
    font-style: normal;
    letter-spacing: normal;
    text-transform: none;
    line-height: 1;
    font-feature-settings: 'liga';
    -webkit-font-smoothing: antialiased;
}
main.stMain .block-container,
.main .block-container {
    max-width: 1180px;
    padding-top: 1.6rem;
    padding-bottom: 4rem;
}
[data-testid="stSidebar"] {
    background: #FAFAFB !important;
    border-right: 1px solid #E7E7EA !important;
}
[data-testid="stSidebar"] > div { padding-top: 1.2rem; }
footer { visibility: hidden; }

/* ---------------------------------------------------------- tipografia */
h1, h2, h3, h4 { letter-spacing: -0.015em; color: #0A0A0B; }
h1 { font-weight: 700; }
h2, h3 { font-weight: 600; }
p { color: #52525B; }

/* ---------------------------------------------------------- hero */
.ia-hero { padding: 0.4rem 0 0.2rem; }
.ia-hero .ia-eyebrow {
    font-size: 0.72rem;
    font-weight: 700;
    letter-spacing: 0.16em;
    text-transform: uppercase;
    color: #717182;
    margin: 0 0 0.45rem;
}
.ia-hero h1 {
    font-size: 2.05rem;
    font-weight: 700;
    letter-spacing: -0.03em;
    line-height: 1.15;
    margin: 0 0 0.4rem;
    color: #0A0A0B;
}
.ia-hero p {
    color: #717182;
    font-size: 0.98rem;
    line-height: 1.55;
    margin: 0;
    max-width: 76ch;
}

/* ---------------------------------------------------------- cartões */
.ia-card {
    background: #FFFFFF;
    border: 1px solid #E7E7EA;
    border-radius: 12px;
    padding: 0.9rem 1.05rem;
    box-shadow: 0 1px 2px rgba(3, 2, 19, 0.04);
    min-height: 92px;
}
.ia-card-label {
    font-size: 0.72rem;
    font-weight: 700;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: #717182;
    margin: 0;
    word-break: keep-all !important;
    overflow-wrap: normal !important;
}
.ia-card-value {
    font-size: 1.3rem;
    font-weight: 700;
    letter-spacing: -0.02em;
    color: #0A0A0B;
    margin: 0.3rem 0 0;
    line-height: 1.2;
    white-space: nowrap;
}
.ia-card-delta { font-size: 0.85rem; font-weight: 600; margin-top: 0.25rem; }
.ia-card-sub { font-size: 0.8rem; color: #717182; margin-top: 0.25rem; }
.ia-pos { color: #15803D; }
.ia-neg { color: #DC2626; }
.ia-neu { color: #717182; }

/* ---------------------------------------------------------- badges */
.ia-badge {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    border-radius: 999px;
    padding: 0.22rem 0.65rem;
    font-size: 0.75rem;
    font-weight: 600;
    border: 1px solid transparent;
    white-space: nowrap;
}
.ia-badge-green { background: #DCFCE7; color: #15803D; border-color: #BBF7D0; }
.ia-badge-gray  { background: #F5F5F7; color: #52525B; border-color: #E7E7EA; }
.ia-badge-amber { background: #FEF3C7; color: #B45309; border-color: #FDE68A; }
.ia-badge-red   { background: #FEE2E2; color: #B91C1C; border-color: #FECACA; }
.ia-badge-dark  { background: #030213; color: #FFFFFF; border-color: #030213; }

/* ---------------------------------------------------------- seções */
.ia-section { margin-top: 1.6rem; }
.ia-section h2 { font-size: 1.15rem; font-weight: 700; margin: 0 0 0.15rem; }
.ia-section p { font-size: 0.9rem; color: #717182; margin: 0; }

/* ---------------------------------------------------------- botões */
[data-testid="stButton"] > button {
    border-radius: 0.5rem;
    font-weight: 600;
    border: 1px solid #E7E7EA;
    transition: all 0.15s ease;
}
[data-testid="stButton"] > button:hover {
    border-color: #030213;
    color: #030213;
}
[data-testid="stButton"] > button[kind="primary"] {
    background: #030213;
    border-color: #030213;
    color: #FFFFFF;
}
[data-testid="stButton"] > button[kind="primary"]:hover {
    background: #1C1B33;
    border-color: #1C1B33;
    color: #FFFFFF;
}
/* cards de sugestão no chat */
[data-testid="stButton"][data-st-key^="ex"] > button,
[data-testid="stButton"][data-st-key^="quick"] > button {
    text-align: left;
    min-height: 3.2rem;
    background: #FFFFFF;
    border: 1px solid #E7E7EA;
    font-weight: 500;
    color: #0A0A0B;
}
[data-testid="stButton"][data-st-key^="ex"] > button:hover,
[data-testid="stButton"][data-st-key^="quick"] > button:hover {
    background: #FAFAFB;
    border-color: #030213;
}

/* ---------------------------------------------------------- métricas */
[data-testid="stMetric"] {
    border: 1px solid #E7E7EA;
    border-radius: 12px;
    padding: 0.8rem 1rem;
    background: #FFFFFF;
}
[data-testid="stMetricLabel"] {
    font-size: 0.72rem;
    font-weight: 700;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    color: #717182;
}
[data-testid="stMetricLabel"],
[data-testid="stMetricLabel"] * {
    white-space: normal !important;
    overflow: visible !important;
    text-overflow: clip !important;
}
[data-testid="stMetricValue"] {
    font-weight: 700;
    letter-spacing: -0.02em;
    font-size: 1.35rem;
}
[data-testid="stMetricValue"],
[data-testid="stMetricValue"] * {
    white-space: normal !important;
    overflow: visible !important;
    text-overflow: clip !important;
}

/* ---------------------------------------------------------- chat */
[data-testid="stChatMessage"] {
    background: #FFFFFF;
    border: 1px solid #E7E7EA;
    border-radius: 12px;
    padding: 0.75rem 1rem;
    margin: 0.5rem 0;
}
[data-testid="stChatInput"] {
    border: 1px solid #E7E7EA;
    border-radius: 14px;
    background: #FFFFFF;
}

/* ---------------------------------------------------------- expander / trace */
[data-testid="stExpander"] details {
    border: 1px solid #E7E7EA;
    border-radius: 12px;
    background: #FAFAFB;
}
[data-testid="stExpander"] summary { font-weight: 600; color: #0A0A0B; }

/* ---------------------------------------------------------- tabelas */
[data-testid="stDataFrame"],
[data-testid="stArrowTable"] {
    border: 1px solid #E7E7EA;
    border-radius: 12px;
    overflow: hidden;
}

/* ---------------------------------------------------------- formulários */
[data-testid="stTextInput"] input,
[data-testid="stNumberInput"] input,
[data-testid="stSelectbox"] [data-baseweb="select"] {
    border-radius: 0.5rem;
    border-color: #E7E7EA;
}

/* ---------------------------------------------------------- avisos */
[data-testid="stAlert"] { border-radius: 12px; border: 1px solid #E7E7EA; }
[data-testid="stStatus"] { border-radius: 12px; }
</style>
"""


def apply_theme() -> None:
    """Injeta o CSS do design (chamar no início de cada página)."""
    import streamlit as st

    st.markdown(_STYLE, unsafe_allow_html=True)


# ------------------------------------------------------------- formatação
def fmt_num(value, decimals: int | None = None) -> str:
    """Número no padrão brasileiro (1.234,56)."""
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


def fmt_pct(value, decimals: int = 2) -> str:
    try:
        x = float(value)
    except (TypeError, ValueError):
        return str(value)
    sign = "+" if x >= 0 else ""
    return f"{sign}{fmt_num(x, decimals)}%"


def fmt_big(value) -> str:
    """Número compacto para espaços pequenos (1,32 bi / 4,5 mi / 12,3 mil)."""
    try:
        x = float(value)
    except (TypeError, ValueError):
        return str(value)
    for limit, suffix in ((1e9, " bi"), (1e6, " mi"), (1e3, " mil")):
        if abs(x) >= limit:
            return f"{fmt_num(x / limit, 2)}{suffix}"
    return fmt_num(x, 0)


def pct_class(value) -> str:
    try:
        x = float(value)
    except (TypeError, ValueError):
        return "ia-neu"
    if x > 0:
        return "ia-pos"
    if x < 0:
        return "ia-neg"
    return "ia-neu"


def _esc(value) -> str:
    return html.escape(str(value if value is not None else "—"))


# ------------------------------------------------------------- componentes
def hero(eyebrow: str, title: str, subtitle: str) -> str:
    """Cabeçalho de página no estilo do site de referência."""
    return (
        '<div class="ia-hero">'
        f'<p class="ia-eyebrow">{_esc(eyebrow)}</p>'
        f"<h1>{_esc(title)}</h1>"
        f"<p>{_esc(subtitle)}</p>"
        "</div>"
    )


def section_title(title: str, subtitle: str = "") -> str:
    sub = f"<p>{_esc(subtitle)}</p>" if subtitle else ""
    return f'<div class="ia-section"><h2>{_esc(title)}</h2>{sub}</div>'


def badge(text: str, tone: str = "gray") -> str:
    tones = {"green", "gray", "amber", "red", "dark"}
    tone = tone if tone in tones else "gray"
    return f'<span class="ia-badge ia-badge-{tone}">{_esc(text)}</span>'


def stat_card(label: str, value: str, delta: str = "", delta_class: str = "ia-neu", sub: str = "") -> str:
    """Cartão de indicador (preço, variação, saldos etc.)."""
    delta_html = f'<div class="ia-card-delta {delta_class}">{_esc(delta)}</div>' if delta else ""
    sub_html = f'<div class="ia-card-sub">{_esc(sub)}</div>' if sub else ""
    return (
        '<div class="ia-card">'
        f'<p class="ia-card-label">{_esc(label)}</p>'
        f'<p class="ia-card-value">{_esc(value)}</p>'
        f"{delta_html}{sub_html}"
        "</div>"
    )


def error_card(message: str) -> str:
    """Erro da Binance em linguagem amigável, com dica de correção."""
    text = str(message)
    hint = ""
    if "451" in text:
        hint = " Use BINANCE_BASE_URL=https://data-api.binance.vision para dados públicos."
    elif "429" in text or "418" in text:
        hint = " Agarde alguns segundos antes de atualizar."
    elif "SOMENTE LEITURA" in text:
        hint = " Crie uma chave apenas com 'Enable Reading' no painel da Binance."
    elif "não configuradas" in text:
        hint = " Preencha BINANCE_API_KEY e BINANCE_API_SECRET no arquivo .env."
    elif "-2015" in text:
        hint = " Verifique a chave, o IP autorizado e as permissões da chave."
    return (
        '<div class="ia-card" style="border-color:#FECACA;background:#FEF2F2;">'
        '<p class="ia-card-label" style="color:#B91C1C;">Falha na consulta à Binance</p>'
        f'<p style="margin:0.4rem 0 0;color:#7F1D1D;">{_esc(text)}{_esc(hint)}</p>'
        "</div>"
    )
