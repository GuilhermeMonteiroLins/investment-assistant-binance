"""Fábrica de modelos de linguagem com suporte a vários provedores.

Provedores (LLM_PROVIDER):
    anthropic  → Claude          (langchain-anthropic,    ANTHROPIC_API_KEY)
    openai     → ChatGPT/GPT     (langchain-openai,       OPENAI_API_KEY)
    google     → Gemini          (langchain-google-genai, GOOGLE_API_KEY ou GEMINI_API_KEY)
    deepseek   → DeepSeek        (langchain-deepseek,     DEEPSEEK_API_KEY)

Todas as classes são `BaseChatModel` do LangChain, então o grafo usa a mesma interface
(`ainvoke`, `bind_tools`, `with_structured_output`) independentemente do provedor.
As chaves vêm sempre de variáveis de ambiente; nada é embutido no código.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage

from investment_assistant_binance.config import get_settings


@dataclass(frozen=True)
class ProviderSpec:
    name: str
    label: str
    package: str
    default_model: str
    key_envs: tuple[str, ...]
    # Método de saída estruturada mais confiável para o roteador neste provedor.
    structured_method: str


PROVIDERS: dict[str, ProviderSpec] = {
    "anthropic": ProviderSpec(
        "anthropic", "Anthropic Claude", "langchain-anthropic", "claude-opus-5-5",
        ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"), "json_schema",
    ),
    "openai": ProviderSpec(
        "openai", "OpenAI ChatGPT", "langchain-openai", "gpt-5-mini",
        ("OPENAI_API_KEY",), "json_schema",
    ),
    "google": ProviderSpec(
        "google", "Google Gemini", "langchain-google-genai", "gemini-2.5-flash",
        ("GOOGLE_API_KEY", "GEMINI_API_KEY"), "json_schema",
    ),
    "deepseek": ProviderSpec(
        # A API da DeepSeek não aceita JSON Schema estrito; usa chamada de função.
        "deepseek", "DeepSeek", "langchain-deepseek", "deepseek-chat",
        ("DEEPSEEK_API_KEY",), "function_calling",
    ),
}

ALIASES = {"claude": "anthropic", "chatgpt": "openai", "gpt": "openai", "gemini": "google"}

# Modelos Claude que aceitam o fallback de recusa no servidor (beta server-side-fallback).
_ANTHROPIC_FALLBACK_MODELS = {
    "claude-opus-5-5", "claude-opus-5", "claude-fable-5-2", "claude-fable-5-1", "claude-sonnet-5-5",
}

# Variáveis com chaves de LLM: nunca são repassadas ao subprocesso do servidor MCP.
LLM_SECRET_ENVS = tuple(sorted({env for p in PROVIDERS.values() for env in p.key_envs}))


class ProviderNotInstalledError(RuntimeError):
    pass


def resolve_provider(name: str | None = None) -> ProviderSpec:
    key = (name or get_settings().llm_provider).strip().lower()
    key = ALIASES.get(key, key)
    if key not in PROVIDERS:
        raise ValueError(f"LLM_PROVIDER inválido: {name!r}. Opções: {', '.join(PROVIDERS)}")
    return PROVIDERS[key]


def provider_api_key(spec: ProviderSpec) -> str | None:
    return next((os.environ[e] for e in spec.key_envs if os.getenv(e)), None)


def resolve_model(spec: ProviderSpec) -> str:
    s = get_settings()
    if s.llm_model:
        return s.llm_model
    if spec.name == "anthropic" and s.anthropic_model:
        return s.anthropic_model  # compatibilidade com a configuração anterior
    return spec.default_model


def make_chat_model(effort: str | None = None, max_tokens: int = 16000) -> BaseChatModel:
    """Cria o chat model do provedor configurado em LLM_PROVIDER."""
    s = get_settings()
    spec = resolve_provider()
    model = resolve_model(spec)
    api_key = provider_api_key(spec)
    try:
        if spec.name == "anthropic":
            from langchain_anthropic import ChatAnthropic

            kwargs: dict = {
                "model": model,
                "max_tokens": max_tokens,
                "reasoning_effort": effort or s.anthropic_effort,
                "max_retries": 2,
                "default_request_timeout": 120,
            }
            if s.anthropic_fallbacks == "default" and model in _ANTHROPIC_FALLBACK_MODELS:
                # Se o classificador de segurança recusar a requisição, a API refaz a
                # chamada em um modelo de fallback escolhido pelo servidor.
                kwargs["betas"] = ["server-side-fallback-2026-07-01"]
                kwargs["model_kwargs"] = {"fallbacks": "default"}
            return ChatAnthropic(**kwargs)

        if spec.name == "openai":
            from langchain_openai import ChatOpenAI

            return ChatOpenAI(model=model, max_tokens=max_tokens, max_retries=2, timeout=120, api_key=api_key)

        if spec.name == "google":
            from langchain_google_genai import ChatGoogleGenerativeAI

            return ChatGoogleGenerativeAI(
                model=model, max_output_tokens=max_tokens, max_retries=2, timeout=120, google_api_key=api_key
            )

        if spec.name == "deepseek":
            from langchain_deepseek import ChatDeepSeek

            # A API da DeepSeek limita a saída a 8K tokens no modelo de chat.
            return ChatDeepSeek(model=model, max_tokens=min(max_tokens, 8000), max_retries=2, timeout=120, api_key=api_key)
    except ImportError as exc:
        raise ProviderNotInstalledError(
            f"O provedor '{spec.name}' requer o pacote {spec.package}. Instale com: pip install {spec.package}"
        ) from exc
    raise AssertionError(spec.name)


def structured_output_method() -> str:
    return resolve_provider().structured_method


def message_text(msg: BaseMessage) -> str:
    """Extrai só o texto de uma resposta (ignora blocos de raciocínio/tool_use)."""
    text = getattr(msg, "text", "")
    if callable(text):  # compatibilidade com langchain-core < 1.0
        text = text()
    return (text or "").strip()


def is_refusal(msg: BaseMessage) -> bool:
    """Detecta recusas/bloqueios de segurança nos formatos dos diferentes provedores."""
    meta = getattr(msg, "response_metadata", {}) or {}
    extra = getattr(msg, "additional_kwargs", {}) or {}
    return (
        meta.get("stop_reason") == "refusal"  # Anthropic
        or meta.get("finish_reason") in {"content_filter", "SAFETY", "PROHIBITED_CONTENT"}  # OpenAI/Gemini/DeepSeek
        or bool(extra.get("refusal"))  # OpenAI structured refusal
    )
