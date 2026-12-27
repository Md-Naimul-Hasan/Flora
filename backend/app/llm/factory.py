from app.core.config import Settings
from app.llm.base import BaseLLMProvider, LLMProviderError
from app.llm.providers import (
    GeminiRestProvider,
    MockLLMProvider,
    OllamaProvider,
    OpenAICompatibleProvider,
)


def create_llm_provider(settings: Settings) -> BaseLLMProvider:
    if settings.llm_provider == "mock":
        return MockLLMProvider()
    if settings.llm_provider == "gemini":
        return GeminiRestProvider(
            api_key=settings.llm_api_key,
            model=settings.llm_model,
            timeout_seconds=settings.llm_timeout_seconds,
        )
    if settings.llm_provider == "openai_compatible":
        return OpenAICompatibleProvider(
            api_key=settings.llm_api_key,
            model=settings.llm_model,
            base_url=settings.llm_base_url,
            timeout_seconds=settings.llm_timeout_seconds,
        )
    if settings.llm_provider == "ollama":
        return OllamaProvider(
            model=settings.llm_model,
            base_url=settings.llm_base_url,
            timeout_seconds=settings.llm_timeout_seconds,
        )
    raise LLMProviderError("Unsupported LLM_PROVIDER configured.")
