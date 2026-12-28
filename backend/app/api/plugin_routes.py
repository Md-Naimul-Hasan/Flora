from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field

from app.core.rate_limit import enforce_rate_limit
from app.core.security import verify_bearer_token
from app.plugins.base import (
    PLUGIN_NAME_PATTERN,
    PluginError,
    PluginMetadata,
    PluginRegistry,
    PluginValidationError,
)

plugin_router = APIRouter(
    prefix="/api/v1/plugins",
    tags=["plugins"],
    dependencies=[Depends(enforce_rate_limit), Depends(verify_bearer_token)],
)


class PluginListResponse(BaseModel):
    plugins: list[PluginMetadata]


class PluginExecuteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    arguments: dict[str, Any] = Field(default_factory=dict)


class PluginExecuteResponse(BaseModel):
    plugin: str
    ok: bool
    requires_confirmation: bool
    summary: str
    data: dict[str, Any]


def get_plugin_registry(request: Request) -> PluginRegistry:
    return request.app.state.plugin_registry


@plugin_router.get("", response_model=PluginListResponse)
async def list_plugins(
    registry: PluginRegistry = Depends(get_plugin_registry),
) -> PluginListResponse:
    return PluginListResponse(plugins=registry.list_metadata())


@plugin_router.post("/{plugin_name}/execute", response_model=PluginExecuteResponse)
async def execute_plugin(
    plugin_name: str,
    payload: PluginExecuteRequest,
    registry: PluginRegistry = Depends(get_plugin_registry),
) -> PluginExecuteResponse:
    if not PLUGIN_NAME_PATTERN.match(plugin_name):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Plugin is not registered or not allowed.",
        )

    try:
        result = await registry.execute(plugin_name, payload.arguments)
    except PluginValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"message": str(exc), "errors": exc.errors},
        ) from exc
    except PluginError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    return PluginExecuteResponse(
        plugin=plugin_name,
        ok=result.ok,
        requires_confirmation=result.requires_confirmation,
        summary=result.summary,
        data=result.data,
    )
