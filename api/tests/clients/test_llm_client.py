# api/tests/clients/test_llm_client.py

import pytest
from app.clients.llm_client import (
    DEFAULT_LLM_MODEL,
    OPENROUTER_TIMEOUT_MS,
    create_chat_model,
)
from langchain_openrouter import ChatOpenRouter

TEST_OPENROUTER_KEY = "test-openrouter-key"


@pytest.fixture(autouse=True)
def clean_llm_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Start every test without LLM variables set in the process environment."""
    for name in (
        "OPENROUTER_API_KEY",
        "LLM_MODEL",
        "ANTHROPIC_AUTH_TOKEN",
        "ANTHROPIC_MODEL",
    ):
        monkeypatch.delenv(name, raising=False)


def test_create_chat_model_uses_explicit_arguments():
    chat = create_chat_model(api_key=TEST_OPENROUTER_KEY, model="openai/gpt-test")

    assert isinstance(chat, ChatOpenRouter)
    assert chat.model_name == "openai/gpt-test"
    assert chat.openrouter_api_key is not None
    assert chat.openrouter_api_key.get_secret_value() == TEST_OPENROUTER_KEY


def test_retries_are_disabled_and_timeout_is_set():
    chat = create_chat_model(api_key=TEST_OPENROUTER_KEY)

    assert chat.max_retries == 0
    # The `timeout` constructor argument is stored as `request_timeout`.
    assert chat.request_timeout == OPENROUTER_TIMEOUT_MS


def test_model_and_key_come_from_environment(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", TEST_OPENROUTER_KEY)
    monkeypatch.setenv("LLM_MODEL", "meta-llama/test-model")

    chat = create_chat_model()

    assert chat.model_name == "meta-llama/test-model"
    assert chat.openrouter_api_key is not None
    assert chat.openrouter_api_key.get_secret_value() == TEST_OPENROUTER_KEY


def test_model_defaults_when_llm_model_is_unset(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", TEST_OPENROUTER_KEY)

    chat = create_chat_model()

    assert chat.model_name == DEFAULT_LLM_MODEL == "google/gemini-2.5-flash-lite"


def test_empty_llm_model_falls_back_to_default(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", TEST_OPENROUTER_KEY)
    monkeypatch.setenv("LLM_MODEL", "")

    assert create_chat_model().model_name == DEFAULT_LLM_MODEL


def test_claude_code_variables_are_not_used(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", TEST_OPENROUTER_KEY)
    monkeypatch.setenv("ANTHROPIC_MODEL", "claude-code-only-model")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "claude-code-only-token")

    chat = create_chat_model()

    assert chat.model_name == DEFAULT_LLM_MODEL
    assert chat.openrouter_api_key is not None
    assert chat.openrouter_api_key.get_secret_value() == TEST_OPENROUTER_KEY


def test_missing_api_key_raises_clear_error():
    with pytest.raises(RuntimeError, match="OPENROUTER_API_KEY must be set"):
        create_chat_model()


def test_empty_api_key_argument_raises_clear_error():
    with pytest.raises(RuntimeError, match="OPENROUTER_API_KEY must be set"):
        create_chat_model(api_key="")
