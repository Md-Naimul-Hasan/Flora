from fastapi import APIRouter, Depends, HTTPException, status

from app.api.schemas import ChatRequest, ChatResponse, HealthResponse
from app.core.config import Settings
from app.core.persona import build_system_prompt
from app.core.rate_limit import enforce_rate_limit, get_request_settings
from app.core.security import is_auth_configured, verify_bearer_token
from app.llm.base import LLMMessage, LLMProviderError
from app.llm.factory import create_llm_provider

router = APIRouter()


def _detect_language_hint(text: str) -> str:
    if any("\u0980" <= ch <= "\u09ff" for ch in text):
        return "bn"
    return "en-or-banglish"


@router.get("/health", response_model=HealthResponse, tags=["system"])
async def health_check(
    settings: Settings = Depends(get_request_settings),
) -> HealthResponse:
    return HealthResponse(
        status="ok",
        app=settings.app_name,
        env=settings.app_env,
        provider=settings.llm_provider,
        auth_configured=is_auth_configured(settings),
    )


@router.post(
    "/api/v1/chat",
    response_model=ChatResponse,
    dependencies=[Depends(enforce_rate_limit), Depends(verify_bearer_token)],
    tags=["flora"],
)
async def chat_with_flora(
    payload: ChatRequest,
    settings: Settings = Depends(get_request_settings),
) -> ChatResponse:
    system_prompt = build_system_prompt(user_name=payload.user_name)
    messages = [
        LLMMessage(role=item.role, content=item.content) for item in payload.history
    ]
    messages.append(LLMMessage(role="user", content=payload.message))

    try:
        provider = create_llm_provider(settings)
        result = await provider.generate(
            system_prompt=system_prompt, messages=messages
        )
    except LLMProviderError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc

    return ChatResponse(
        reply=result.text,
        provider=result.provider,
        model=result.model,
        language_hint=_detect_language_hint(payload.message),
    )
