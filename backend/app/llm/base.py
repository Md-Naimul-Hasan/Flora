from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Literal


class LLMProviderError(Exception):
    """Safe, user-facing error raised by LLM adapters (never includes secrets)."""


@dataclass(frozen=True)
class LLMMessage:
    role: Literal["user", "assistant"]
    content: str


@dataclass(frozen=True)
class LLMResponse:
    text: str
    provider: str
    model: str


class BaseLLMProvider(ABC):
    provider_name: str

    @abstractmethod
    async def generate(
        self, system_prompt: str, messages: list[LLMMessage]
    ) -> LLMResponse:
        raise NotImplementedError
