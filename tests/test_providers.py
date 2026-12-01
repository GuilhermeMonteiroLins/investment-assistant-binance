import pytest

from investment_assistant_binance.config import get_settings
from investment_assistant_binance.graph import llm as L
from investment_assistant_binance.mcp_client import _server_env

NATIVE_KEYS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "OPENAI_API_KEY", "GOOGLE_API_KEY", "GEMINI_API_KEY", "DEEPSEEK_API_KEY")
LLM_VARS = ("LLM_PROVIDER", "LLM_MODEL", "LLM_API_KEY")


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for k in (*NATIVE_KEYS, *LLM_VARS, "ASSISTANT_MODE"):
        monkeypatch.delenv(k, raising=False)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _secret(model) -> str:
    for attr in ("anthropic_api_key", "openai_api_key", "google_api_key", "api_key"):
        value = getattr(model, attr, None)
        if value is not None:
            return value.get_secret_value() if hasattr(value, "get_secret_value") else value
    raise AssertionError("chave não encontrada no modelo")


@pytest.mark.parametrize(
    "name, expected",
    [("anthropic", "anthropic"), ("claude", "anthropic"), ("ChatGPT", "openai"), ("gemini", "google"), ("deepseek", "deepseek")],
)
def test_resolve_provider_aliases(name, expected):
    assert L.resolve_provider(name).name == expected


def test_invalid_provider():
    with pytest.raises(ValueError, match="LLM_PROVIDER inválido"):
        L.resolve_provider("llama")


@pytest.mark.parametrize(
    "provider, cls",
    [
        ("anthropic", "ChatAnthropic"),
        ("openai", "ChatOpenAI"),
        ("google", "ChatGoogleGenerativeAI"),
        ("deepseek", "ChatDeepSeek"),
    ],
)
def test_provider_selection_with_generic_key(monkeypatch, provider, cls):
    monkeypatch.setenv("LLM_PROVIDER", provider)
    get_settings.cache_clear()
    assert get_settings().use_llm is False  # sem LLM_API_KEY → modo offline
    monkeypatch.setenv("LLM_API_KEY", "chave-falsa")
    get_settings.cache_clear()
    assert get_settings().use_llm is True
    model = L.make_chat_model()
    assert type(model).__name__ == cls
    assert _secret(model) == "chave-falsa"


def test_native_provider_keys_are_ignored(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "chave-nativa")
    get_settings.cache_clear()
    assert get_settings().use_llm is False
    with pytest.raises(RuntimeError, match="LLM_API_KEY"):
        L.make_chat_model()


def test_llm_model_override(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_MODEL", "meu-modelo")
    get_settings.cache_clear()
    assert L.resolve_model(L.resolve_provider()) == "meu-modelo"


def test_default_model_when_llm_model_empty(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "claude")
    get_settings.cache_clear()
    assert L.resolve_model(L.resolve_provider()) == "claude-opus-5-5"


def test_api_key_not_in_settings_repr(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "segredo-123")
    get_settings.cache_clear()
    assert "segredo-123" not in repr(get_settings())


def test_llm_keys_not_forwarded_to_mcp_server(monkeypatch):
    for k in (*NATIVE_KEYS, *LLM_VARS):
        monkeypatch.setenv(k, "segredo")
    env = _server_env()
    assert not any(k in env for k in (*NATIVE_KEYS, *LLM_VARS))
