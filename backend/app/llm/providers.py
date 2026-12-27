import re

import httpx

from app.llm.base import BaseLLMProvider, LLMMessage, LLMProviderError, LLMResponse

MODEL_ID_PATTERN = re.compile(r"^[a-zA-Z0-9._:/-]+$")


def _validate_model_id(model: str) -> str:
    cleaned = model.strip()
    if not cleaned or not MODEL_ID_PATTERN.match(cleaned):
        raise LLMProviderError("LLM_MODEL is missing or contains invalid characters.")
    return cleaned


def _validate_base_url(base_url: str) -> str:
    cleaned = base_url.strip().rstrip("/")
    if not (cleaned.startswith("https://") or cleaned.startswith("http://")):
        raise LLMProviderError("LLM_BASE_URL must start with https:// or http://.")
    return cleaned


class MockLLMProvider(BaseLLMProvider):
    provider_name = "mock"

    async def generate(
        self, system_prompt: str, messages: list[LLMMessage]
    ) -> LLMResponse:
        last_text = messages[-1].content.strip() if messages else ""
        if any("\u0980" <= ch <= "\u09ff" for ch in last_text):
            reply = (
                "হাই! আমি ফ্লোরা, লোকাল মক মোডে সঠিকভাবে কাজ করছি। "
                "এখন আপনার যেকোনো প্রশ্ন বা কমান্ড সেটআপ করতে পারেন।"
            )
        else:
            reply = (
                "Hi! I am Flora running in local mock mode. "
                "Auth, rate limit, and persona routing are working cleanly. "
                f"You said: {last_text}"
            )
        return LLMResponse(text=reply, provider=self.provider_name, model="local-mock")


class GeminiRestProvider(BaseLLMProvider):
    provider_name = "gemini"

    def __init__(self, api_key: str, model: str, timeout_seconds: float) -> None:
        if not api_key.strip():
            raise LLMProviderError("LLM_API_KEY is required when LLM_PROVIDER=gemini.")
        self._api_key = api_key.strip()
        self._model = _validate_model_id(model)
        self._timeout = timeout_seconds

    async def generate(
        self, system_prompt: str, messages: list[LLMMessage]
    ) -> LLMResponse:
        # API key is passed via header (never URL query string) to avoid log leaks.
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self._model}:generateContent"
        )
        headers = {
            "x-goog-api-key": self._api_key,
            "Content-Type": "application/json",
        }
        contents = [
            {
                "role": "model" if msg.role == "assistant" else "user",
                "parts": [{"text": msg.content}],
            }
            for msg in messages
        ]
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": contents,
            "generationConfig": {"temperature": 0.7, "maxOutputTokens": 600},
        }
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout, follow_redirects=False
            ) as client:
                response = await client.post(url, headers=headers, json=payload)
            if response.status_code >= 400:
                raise LLMProviderError(
                    f"Gemini API returned HTTP {response.status_code}. Check model ID and API key."
                )
            data = response.json()
            candidates = data.get("candidates") or []
            parts = candidates[0]["content"]["parts"]
            text = "".join(part.get("text", "") for part in parts).strip()
            if not text:
                raise LLMProviderError("Gemini API returned an empty response.")
            return LLMResponse(text=text, provider=self.provider_name, model=self._model)
        except LLMProviderError:
            raise
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
            raise LLMProviderError("Failed to get a response from Gemini API.") from exc


class OpenAICompatibleProvider(BaseLLMProvider):
    provider_name = "openai_compatible"

    def __init__(
        self, api_key: str, model: str, base_url: str, timeout_seconds: float
    ) -> None:
        if not api_key.strip():
            raise LLMProviderError(
                "LLM_API_KEY is required when LLM_PROVIDER=openai_compatible."
            )
        self._api_key = api_key.strip()
        self._model = _validate_model_id(model)
        self._base_url = _validate_base_url(base_url)
        self._timeout = timeout_seconds

    async def generate(
        self, system_prompt: str, messages: list[LLMMessage]
    ) -> LLMResponse:
        url = f"{self._base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        chat_messages = [{"role": "system", "content": system_prompt}] + [
            {"role": msg.role, "content": msg.content} for msg in messages
        ]
        payload = {
            "model": self._model,
            "messages": chat_messages,
            "temperature": 0.7,
            "max_tokens": 600,
        }
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout, follow_redirects=False
            ) as client:
                response = await client.post(url, headers=headers, json=payload)
            if response.status_code >= 400:
                raise LLMProviderError(
                    f"LLM provider returned HTTP {response.status_code}. Check base URL, model, and key."
                )
            data = response.json()
            text = data["choices"][0]["message"]["content"].strip()
            if not text:
                raise LLMProviderError("LLM provider returned an empty response.")
            return LLMResponse(text=text, provider=self.provider_name, model=self._model)
        except LLMProviderError:
            raise
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
            raise LLMProviderError("Failed to get a response from LLM provider.") from exc


class OllamaProvider(BaseLLMProvider):
    provider_name = "ollama"

    def __init__(self, model: str, base_url: str, timeout_seconds: float) -> None:
        self._model = _validate_model_id(model)
        self._base_url = _validate_base_url(base_url or "http://127.0.0.1:11434")
        self._timeout = timeout_seconds

    async def generate(
        self, system_prompt: str, messages: list[LLMMessage]
    ) -> LLMResponse:
        url = f"{self._base_url}/api/chat"
        chat_messages = [{"role": "system", "content": system_prompt}] + [
            {"role": msg.role, "content": msg.content} for msg in messages
        ]
        payload = {
            "model": self._model,
            "messages": chat_messages,
            "stream": False,
        }
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout, follow_redirects=False
            ) as client:
                response = await client.post(url, json=payload)
            if response.status_code >= 400:
                raise LLMProviderError(
                    f"Ollama returned HTTP {response.status_code}. Verify Ollama is running and model is pulled."
                )
            data = response.json()
            text = data["message"]["content"].strip()
            if not text:
                raise LLMProviderError("Ollama returned an empty response.")
            return LLMResponse(text=text, provider=self.provider_name, model=self._model)
        except LLMProviderError:
            raise
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            raise LLMProviderError("Failed to reach local Ollama server.") from exc
