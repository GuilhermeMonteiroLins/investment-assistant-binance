"""Interface web (Streamlit) do Assistente de Investimentos — Binance.

    investment-assistant-binance-web

Duas páginas:
- Chat: conversa com o assistente (mesmo grafo LangGraph, RAG e servidor MCP do CLI);
- Documentos: envio de arquivos .md/.txt/.pdf para data/docs, remoção e reindexação.
"""

from __future__ import annotations

import threading
import uuid
import warnings

warnings.filterwarnings("ignore", category=DeprecationWarning)

import streamlit as st  # noqa: E402

from investment_assistant_binance.config import PROJECT_ROOT, get_settings  # noqa: E402
from investment_assistant_binance.graph.llm import resolve_model, resolve_provider  # noqa: E402
from investment_assistant_binance.rag.ingest import SUPPORTED_SUFFIXES, build_index  # noqa: E402
from investment_assistant_binance.rag.retriever import get_knowledge_base, read_manifest  # noqa: E402
from investment_assistant_binance.web import theme as T  # noqa: E402
from investment_assistant_binance.web.account import account_page  # noqa: E402
from investment_assistant_binance.web.documents import (  # noqa: E402
    INDEXED,
    REMOVED,
    UNSUPPORTED,
    DocumentError,
    delete_document,
    index_is_stale,
    save_upload,
    scan_documents,
)
from investment_assistant_binance.web.runner import AssistantRunner  # noqa: E402
from investment_assistant_binance.web.market import market_page  # noqa: E402

EXAMPLES = [
    "O que é staking e qual a diferença entre APR e APY?",
    "Qual o preço do Bitcoin agora e quanto variou nas últimas 24h?",
    "Quanto pago de taxa comprando 500 USDT de ETH no spot, e qual a cotação atual?",
    "Quais documentos estão indexados na base?",
]

# ------------------------------------------------------------------ recursos


@st.cache_resource(show_spinner="Iniciando o servidor MCP e o grafo…")
def get_runner(use_llm: bool) -> AssistantRunner:
    return AssistantRunner(use_llm)


@st.cache_resource
def _ingest_lock() -> threading.Lock:
    return threading.Lock()


def _state() -> st.session_state:
    ss = st.session_state
    ss.setdefault("thread_id", str(uuid.uuid4()))
    ss.setdefault("messages", [])
    ss.setdefault("force_offline", False)
    return ss


def _md(text: str) -> str:
    """Texto do assistente → Markdown do Streamlit: `$` não vira fórmula e quebras de linha são mantidas."""
    return text.replace("$", r"\$").replace("\n", "  \n")


def _use_llm() -> bool:
    return get_settings().use_llm and not _state().force_offline


# ------------------------------------------------------------------ barra lateral


def sidebar() -> None:
    ss = _state()
    settings = get_settings()
    spec = resolve_provider()
    with st.sidebar:
        st.markdown(
            '<div style="display:flex;align-items:center;gap:.6rem;margin-bottom:.4rem;">'
            '<svg width="30" height="30" viewBox="0 0 24 24" fill="none" aria-hidden="true">'
            '<rect x="3" y="10" width="4" height="10" rx="1.2" fill="#030213"/>'
            '<rect x="10" y="5" width="4" height="15" rx="1.2" fill="#22C55E"/>'
            '<rect x="17" y="12" width="4" height="8" rx="1.2" fill="#030213"/>'
            "</svg>"
            '<div><div style="font-weight:700;letter-spacing:-.02em;font-size:1.02rem;'
            'color:#0A0A0B;line-height:1.1;">Assistente Binance</div>'
            '<div style="font-size:.74rem;color:#717182;font-weight:600;letter-spacing:.06em;'
            'text-transform:uppercase;">Investimentos</div></div></div>',
            unsafe_allow_html=True,
        )

        st.markdown("#### Modo")
        if settings.use_llm:
            st.toggle("Forçar modo offline (sem LLM)", key="force_offline")
        if _use_llm():
            st.success(f"LLM: {spec.label}  \n`{resolve_model(spec)}`")
        else:
            reason = "forçado" if settings.use_llm else "LLM_API_KEY não definida"
            st.info(f"Offline ({reason}): roteador por palavras-chave e resposta extrativa.")

        st.markdown("#### Base de documentos")
        manifest = read_manifest()
        if manifest:
            st.caption(
                f"{manifest['total_documents']} documento(s), {manifest['total_chunks']} chunks  \n"
                f"indexado em {manifest['built_at'].replace('T', ' ')[:16]} UTC"
            )
        else:
            st.warning("Índice ainda não gerado. Vá em **Documentos** e clique em **Reindexar**.")

        st.markdown("#### Conta Binance")
        if settings.binance_api_key and settings.binance_api_secret:
            st.caption(
                f"{T.badge('Chave HMAC', 'green')} {T.badge('somente leitura', 'gray')}",
                unsafe_allow_html=True,
            )
        else:
            st.caption("Sem chave: a página **Conta** mostra como configurar.")

        st.divider()
        if st.button("Nova conversa", icon=":material/add_comment:", width="stretch", key="new_chat"):
            ss.messages = []
            ss.thread_id = str(uuid.uuid4())
            st.rerun()


# ------------------------------------------------------------------ chat


def _render_trace(state: dict) -> None:
    with st.expander("Como cheguei nesta resposta"):
        st.markdown(f"**Rota:** `{state.get('route')}` — {state.get('route_reason') or '—'}  \n"
                    f"**Modo:** {state.get('mode')}")
        if state.get("symbols"):
            st.markdown(f"**Símbolos:** {', '.join(state['symbols'])}")
        if state.get("documents"):
            st.markdown("**Trechos da base**")
            st.dataframe(
                [{"rótulo": d["label"], "fonte": d["citation"], "similaridade": round(d["similarity"], 2)}
                 for d in state["documents"]],
                hide_index=True, width="stretch",
            )
        if state.get("live_data"):
            st.markdown("**Ferramentas MCP**")
            st.dataframe(
                [{"rótulo": i["label"], "ferramenta": i["tool"], "argumentos": str(i["args"]),
                  "resultado": "ok" if i["ok"] else f"erro: {i['error']}"} for i in state["live_data"]],
                hide_index=True, width="stretch",
            )
        for note in state.get("notes", []):
            st.caption(f"nota: {note}")


def _trace_view(state: dict) -> dict:
    keys = ("route", "route_reason", "mode", "symbols", "documents", "live_data", "notes")
    return {k: state.get(k) for k in keys}


def chat_page() -> None:
    ss = _state()
    T.apply_theme()
    st.markdown(
        T.hero(
            "Assistente",
            "Assistente de Investimentos — Binance",
            "Responde pela base de documentos (RAG) e por dados ao vivo da Binance (MCP). Não executa operações.",
        ),
        unsafe_allow_html=True,
    )

    try:
        runner = get_runner(_use_llm())
    except Exception as exc:  # noqa: BLE001
        st.error(f"Não foi possível iniciar o assistente: {exc}")
        st.stop()

    for msg in ss.messages:
        with st.chat_message(msg["role"]):
            st.markdown(_md(msg["content"]))
            if msg.get("trace"):
                _render_trace(msg["trace"])

    question = st.chat_input("Pergunte sobre a Binance, taxas, riscos, cotações…")
    if not ss.messages and not question:
        st.markdown(T.section_title("Comece por aqui", "Exemplos de perguntas que o assistente responde."), unsafe_allow_html=True)
        cols = st.columns(2)
        for i, example in enumerate(EXAMPLES):
            if cols[i % 2].button(example, key=f"ex{i}", width="stretch", icon=":material/auto_awesome:"):
                question = example
    if not question:
        return

    ss.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(_md(question))
    with st.chat_message("assistant"):
        with st.spinner("Consultando a base e a Binance…"):
            try:
                state = runner.ask(question, ss.thread_id)
            except Exception as exc:  # noqa: BLE001
                ss.messages.pop()
                st.error(f"Falha ao responder: {exc}")
                return
        st.markdown(_md(state["final_answer"]))
        trace = _trace_view(state)
        _render_trace(trace)
    ss.messages.append({"role": "assistant", "content": state["final_answer"], "trace": trace})
    if len(ss.messages) == 2:
        st.rerun()  # remove os botões de exemplo


# ------------------------------------------------------------------ documentos


def _reindex() -> None:
    with st.status("Reindexando a base…", expanded=True) as status:
        st.write("Lendo documentos e gerando embeddings. Na primeira vez, o modelo (~220 MB) é baixado.")
        try:
            with _ingest_lock():
                manifest = build_index()
        except Exception as exc:  # noqa: BLE001
            status.update(label="Falha na reindexação", state="error")
            st.error(str(exc))
            return
        get_knowledge_base.cache_clear()  # o grafo passa a usar o índice novo
        status.update(
            label=f"Índice atualizado: {manifest['total_documents']} documento(s), {manifest['total_chunks']} chunks",
            state="complete", expanded=bool(manifest["skipped"]),
        )
        for s in manifest["skipped"]:
            st.warning(f"{s['source']} ignorado: {s['reason']}")


def _human_size(n: int | None) -> str:
    if n is None:
        return "—"
    for unit in ("B", "KB", "MB"):
        if n < 1024 or unit == "MB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return ""


def documents_page() -> None:
    settings = get_settings()
    docs_dir = settings.docs_dir
    T.apply_theme()
    st.markdown(
        T.hero(
            "Documentos",
            "Base de documentos",
            "Envie, remova e reindexe os arquivos que alimentam o RAG do assistente.",
        ),
        unsafe_allow_html=True,
    )
    st.caption(f"Pasta: `{docs_dir}` · formatos aceitos: {', '.join(sorted(SUPPORTED_SUFFIXES))}")
    if docs_dir.resolve().is_relative_to(PROJECT_ROOT.resolve()):
        st.info(
            "Esta pasta é versionada no git: o que for enviado aqui vai para o repositório no próximo "
            "commit. Não envie documentos pessoais (extratos, informes de IR).", icon="ℹ️",
        )

    # --- envio
    with st.form("upload", clear_on_submit=True):
        uploads = st.file_uploader(
            "Enviar documentos", type=[s.lstrip(".") for s in sorted(SUPPORTED_SUFFIXES)], accept_multiple_files=True,
        )
        c1, c2 = st.columns(2)
        overwrite = c1.checkbox("Substituir arquivos com o mesmo nome")
        reindex_after = c2.checkbox("Reindexar após o envio", value=True)
        sent = st.form_submit_button("Enviar", type="primary")
    if sent and uploads:
        saved = 0
        for up in uploads:
            try:
                result = save_upload(docs_dir, up.name, up.getvalue(), overwrite=overwrite)
            except DocumentError as exc:
                st.error(str(exc))
                continue
            saved += 1
            extra = " (substituído)" if result.replaced else ""
            extra += " — convertido para UTF-8" if result.converted_to_utf8 else ""
            st.success(f"{result.source} salvo{extra}.")
        if saved and reindex_after:
            _reindex()

    # --- remoção
    files = scan_documents(docs_dir, read_manifest())
    on_disk = [f.source for f in files if f.status != REMOVED]
    with st.expander("Remover documentos"):
        to_delete = st.multiselect("Arquivos", on_disk, placeholder="Escolha os arquivos")
        reindex_delete = st.checkbox("Reindexar após remover", value=True, key="reindex_delete")
        if st.button("Remover selecionados", icon=":material/delete:", disabled=not to_delete):
            for source in to_delete:
                try:
                    delete_document(docs_dir, source)
                    st.success(f"{source} removido.")
                except DocumentError as exc:
                    st.error(str(exc))
            if reindex_delete:
                _reindex()

    # --- reindexação manual
    if st.button("Reindexar agora", icon=":material/sync:"):
        _reindex()

    # --- tabela (lida de novo, depois das ações acima)
    manifest = read_manifest()
    files = scan_documents(docs_dir, manifest)
    if manifest:
        c1, c2, c3 = st.columns(3)
        c1.metric("Documentos indexados", manifest["total_documents"])
        c2.metric("Chunks", manifest["total_chunks"])
        c3.metric("Última indexação (UTC)", manifest["built_at"].replace("T", " ")[:16])
    else:
        st.warning("O índice ainda não foi gerado: clique em **Reindexar agora**.")
    if manifest and index_is_stale(files):
        st.warning("Há arquivos novos, alterados ou removidos que ainda não estão no índice. Clique em **Reindexar agora**.")

    icons = {INDEXED: "✅", UNSUPPORTED: "⛔", REMOVED: "🗑️"}
    st.dataframe(
        [
            {
                "arquivo": f.source,
                "status": f"{icons.get(f.status, '⚠️')} {f.status}" + (f" — {f.detail}" if f.detail else ""),
                "chunks": f.chunks,
                "tamanho": _human_size(f.size_bytes),
                "modificado (UTC)": f.modified_at.strftime("%Y-%m-%d %H:%M") if f.modified_at else "—",
            }
            for f in files
        ],
        hide_index=True, width="stretch",
    )


# ------------------------------------------------------------------ navegação


def main() -> None:
    st.set_page_config(page_title="Assistente de Investimentos — Binance", page_icon="📈", layout="wide")
    # Barra lateral primeiro: a marca fica acima da navegação.
    sidebar()
    page = st.navigation(
        [
            st.Page(chat_page, title="Chat", icon=":material/chat_bubble:", default=True),
            st.Page(market_page, title="Mercado", icon=":material/trending_up:"),
            st.Page(account_page, title="Conta", icon=":material/account_balance_wallet:"),
            st.Page(documents_page, title="Documentos", icon=":material/folder:"),
        ]
    )
    page.run()


if __name__ == "__main__":  # `streamlit run` executa o arquivo como __main__
    main()
