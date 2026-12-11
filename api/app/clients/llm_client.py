# api/app/clients/llm_client.py

import os

from langchain_openrouter import ChatOpenRouter

DEFAULT_LLM_MODEL = "google/gemini-2.5-flash-lite"
# ChatOpenRouter expects the timeout in milliseconds.
OPENROUTER_TIMEOUT_MS = 30_000


def create_chat_model(
    api_key: str | None = None,
    model: str | None = None,
) -> ChatOpenRouter:
    """
    Returns a ChatOpenRouter configured for the application.

    Arguments take precedence over environment variables:
        api_key: Defaults to OPENROUTER_API_KEY.
        model: Defaults to LLM_MODEL, then DEFAULT_LLM_MODEL.

    Retries are disabled. Claude Code's ANTHROPIC_* variables are never read.
    Construction does not make a network call.

    Raises:
        RuntimeError: If no OpenRouter API key is available.
    """
    key = api_key if api_key is not None else os.getenv("OPENROUTER_API_KEY")
    if not key:
        raise RuntimeError("OPENROUTER_API_KEY must be set.")

    model_name = model or os.getenv("LLM_MODEL") or DEFAULT_LLM_MODEL

    return ChatOpenRouter(
        model=model_name,
        api_key=key,
        max_retries=0,
        timeout=OPENROUTER_TIMEOUT_MS,
    )
