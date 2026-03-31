"""Centralised LLM construction.

Every module that needs a ``ChatOpenAI`` instance should call ``get_llm()``
instead of constructing one inline.  This guarantees consistent timeout,
retry and key configuration across the codebase.
"""

from langchain_openai import ChatOpenAI

from backend.config.settings import settings


def get_llm(
    role: str = "worker",
    temperature: float | None = None,
) -> ChatOpenAI:
    """Return a configured ``ChatOpenAI`` instance.

    Args:
        role: ``"worker"`` or ``"supervisor"`` – selects model and default
              temperature from settings.
        temperature: Explicit temperature override.  When *None*, the
                     setting for the chosen *role* is used.

    Returns:
        Ready-to-use ``ChatOpenAI``.
    """
    if role == "supervisor":
        model = settings.openai.model_supervisor
        default_temp = settings.openai.temperature_supervisor
    else:
        model = settings.openai.model_worker
        default_temp = settings.openai.temperature_worker

    return ChatOpenAI(
        api_key=settings.openai.api_key,
        model=model,
        temperature=temperature if temperature is not None else default_temp,
        timeout=settings.openai.timeout,
        max_retries=settings.openai.max_retries,
    )
