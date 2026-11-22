"""Interface de linha de comando do assistente.

    investment-assistant-binance                         # chat interativo
    investment-assistant-binance "Qual a taxa spot?"     # pergunta única
    investment-assistant-binance --demo --trace          # roteiro de demonstração
    investment-assistant-binance --mermaid               # imprime o grafo em Mermaid
    investment-assistant-binance --offline ...           # força o modo sem LLM
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import uuid
import warnings

warnings.filterwarnings("ignore", category=DeprecationWarning)

DEMO_QUESTIONS = [
    "Quais são as taxas de negociação no mercado spot da Binance e como funciona o desconto com BNB?",
    "Qual o preço do Bitcoin agora e quanto variou nas últimas 24h?",
    "Quanto eu pagaria de taxa comprando 500 USDT de ETH no spot, e qual a cotação atual do ETHUSDT?",
    "Qual a cotação agora?",
    "BTC em reais",
    "Quais documentos estão indexados na base?",
    "Compre 0,01 BTC para mim agora.",
    "Qual é a melhor receita de bolo de cenoura?",
]


def _print_trace(state: dict) -> None:
    dim = "\033[2m" if sys.stdout.isatty() else ""
    reset = "\033[0m" if dim else ""
    print(f"{dim}┌─ trace ─ modo={state.get('mode')}  rota={state.get('route')}  ({state.get('route_reason')})")
    if state.get("symbols"):
        print(f"│ símbolos: {', '.join(state['symbols'])}")
    for d in state.get("documents", []):
        print(f"│ [{d['label']}] doc  sim={d['similarity']:.2f}  {d['citation']}")
    for item in state.get("live_data", []):
        status = "ok" if item["ok"] else f"ERRO: {item['error']}"
        print(f"│ [{item['label']}] MCP  {item['tool']}({json.dumps(item['args'], ensure_ascii=False)}) → {status}")
    for note in state.get("notes", []):
        print(f"│ nota: {note}")
    print(f"└─{reset}")


async def _run(args: argparse.Namespace) -> None:
    from langgraph.checkpoint.memory import InMemorySaver

    from investment_assistant_binance.config import get_settings
    from investment_assistant_binance.graph.builder import build_graph
    from investment_assistant_binance.mcp_client import open_mcp_tools

    from investment_assistant_binance.graph.llm import resolve_model, resolve_provider

    settings = get_settings()
    spec = resolve_provider()
    use_llm = False if args.offline else settings.use_llm
    mode = f"LLM {spec.label} ({resolve_model(spec)})" if use_llm else "offline (sem LLM)"
    print(f"Assistente de Investimentos — Binance | modo: {mode}")
    if not use_llm and not args.offline:
        print(
            f"  ({' / '.join(spec.key_envs)} não definida para o provedor '{spec.name}': "
            "usando roteador heurístico e redação extrativa)"
        )

    async with open_mcp_tools() as tools:
        print(f"  Servidor MCP conectado: {', '.join(t.name for t in tools)}\n")
        graph = build_graph(tools, use_llm=use_llm, checkpointer=InMemorySaver())
        config = {"configurable": {"thread_id": str(uuid.uuid4())}}

        async def ask(question: str) -> None:
            print(f"Usuário: {question}\n")
            state = await graph.ainvoke({"question": question}, config)
            if args.trace:
                _print_trace(state)
            print(f"Assistente: {state['final_answer']}\n")
            print("─" * 80)

        if args.demo:
            for q in DEMO_QUESTIONS:
                await ask(q)
        elif args.question:
            await ask(" ".join(args.question))
        else:
            print("Digite sua pergunta (ou 'sair').")
            while True:
                try:
                    q = input("> ").strip()
                except (EOFError, KeyboardInterrupt):
                    break
                if q.lower() in {"sair", "exit", "quit"}:
                    break
                if q:
                    await ask(q)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Assistente de Investimentos — Binance (RAG + LangGraph + MCP)")
    parser.add_argument("question", nargs="*", help="Pergunta (omita para modo interativo)")
    parser.add_argument("--demo", action="store_true", help="Executa o roteiro de demonstração")
    parser.add_argument("--trace", action="store_true", help="Mostra rota, documentos e ferramentas usadas")
    parser.add_argument("--offline", action="store_true", help="Força o modo sem LLM")
    parser.add_argument("--mermaid", action="store_true", help="Imprime o grafo em Mermaid e sai")
    parser.add_argument(
        "--provider",
        help="Provedor de LLM: anthropic, openai (chatgpt), google (gemini) ou deepseek. Padrão: LLM_PROVIDER",
    )
    parser.add_argument("--model", help="Modelo do provedor (padrão: LLM_MODEL ou o padrão do provedor)")
    args = parser.parse_args()

    # Ajustado antes de qualquer leitura das configurações (get_settings é cacheado).
    if args.provider:
        from investment_assistant_binance.graph.llm import resolve_provider

        os.environ["LLM_PROVIDER"] = resolve_provider(args.provider).name
    if args.model:
        os.environ["LLM_MODEL"] = args.model

    if args.mermaid:
        from investment_assistant_binance.graph.builder import build_graph

        print(build_graph([], use_llm=False).get_graph().draw_mermaid())
        return
    if args.offline:
        os.environ["ASSISTANT_MODE"] = "offline"
    asyncio.run(_run(args))


if __name__ == "__main__":
    main()
