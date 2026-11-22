import pytest

from investment_assistant_binance.config import get_settings
from investment_assistant_binance.graph import llm as L
from investment_assistant_binance.mcp_client import _server_env

KEYS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "OPENAI_API_KEY", "GOOGLE_API_KEY", "GEMINI_API_KEY", "DEEPSEEK_API_KEY")


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for k in (*KEYS, "LLM_PROVIDER", "LLM_MODEL", "ASSISTANT_MODE"):
        monkeypatch.delenv(k, raising=False)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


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
    "provider, key, cls",
    [
        ("anthropic", "ANTHROPIC_API_KEY", "ChatAnthropic"),
        ("openai", "OPENAI_API_KEY", "ChatOpenAI"),
        ("google", "GEMINI_API_KEY", "ChatGoogleGenerativeAI"),
        ("deepseek", "DEEPSEEK_API_KEY", "ChatDeepSeek"),
    ],
)
def test_provider_selection_and_credentials(monkeypatch, provider, key, cls):
    monkeypatch.setenv("LLM_PROVIDER", provider)
    get_settings.cache_clear()
    assert get_settings().use_llm is False  # sem chave → modo offline
    monkeypatch.setenv(key, "chave-falsa")
    get_settings.cache_clear()
    assert get_settings().use_llm is True
    assert type(L.make_chat_model()).__name__ == cls


def test_llm_model_override(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_MODEL", "meu-modelo")
    get_settings.cache_clear()
    assert L.resolve_model(L.resolve_provider()) == "meu-modelo"


def test_llm_keys_not_forwarded_to_mcp_server(monkeypatch):
    for k in KEYS:
        monkeypatch.setenv(k, "segredo")
    env = _server_env()
    assert not any(k in env for k in KEYS)
