import re
from abc import ABC, abstractmethod
from typing import Any

from pydantic import BaseModel, Field, ValidationError

PLUGIN_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]{1,31}$")


class PluginError(Exception):
    """Safe, user-facing error raised by plugins."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


class PluginValidationError(PluginError):
    """Raised when plugin arguments fail schema validation."""

    def __init__(self, errors: list[dict[str, str]]) -> None:
        super().__init__("Invalid plugin arguments.", status_code=422)
        self.errors = errors


class PluginResult(BaseModel):
    ok: bool = True
    requires_confirmation: bool = False
    summary: str
    data: dict[str, Any] = Field(default_factory=dict)


class PluginMetadata(BaseModel):
    name: str
    description: str
    uses_network: bool = False
    requires_confirmation_actions: list[str] = Field(default_factory=list)
    input_schema: dict[str, Any]


class BasePlugin(ABC):
    name: str
    description: str
    input_model: type[BaseModel]
    uses_network: bool = False
    requires_confirmation_actions: tuple[str, ...] = ()

    def metadata(self) -> PluginMetadata:
        return PluginMetadata(
            name=self.name,
            description=self.description,
            uses_network=self.uses_network,
            requires_confirmation_actions=list(self.requires_confirmation_actions),
            input_schema=self.input_model.model_json_schema(),
        )

    @abstractmethod
    async def run(self, params: BaseModel) -> PluginResult:
        raise NotImplementedError


class PluginRegistry:
    """Explicit allowlist of vetted plugins. No dynamic imports or exec."""

    def __init__(self) -> None:
        self._plugins: dict[str, BasePlugin] = {}

    def register(self, plugin: BasePlugin) -> None:
        if not PLUGIN_NAME_PATTERN.match(plugin.name):
            raise ValueError(f"Invalid plugin name: {plugin.name}")
        if plugin.name in self._plugins:
            raise ValueError(f"Duplicate plugin registration: {plugin.name}")
        self._plugins[plugin.name] = plugin

    def list_metadata(self) -> list[PluginMetadata]:
        return [self._plugins[key].metadata() for key in sorted(self._plugins)]

    def get(self, name: str) -> BasePlugin | None:
        return self._plugins.get(name)

    async def execute(self, name: str, raw_arguments: dict[str, Any]) -> PluginResult:
        plugin = self._plugins.get(name)
        if plugin is None:
            raise PluginError("Plugin is not registered or not allowed.", status_code=404)

        try:
            params = plugin.input_model.model_validate(raw_arguments)
        except ValidationError as exc:
            sanitized = [
                {
                    "field": ".".join(str(part) for part in err.get("loc", ())),
                    "message": str(err.get("msg", "Invalid value")),
                }
                for err in exc.errors()
            ]
            raise PluginValidationError(sanitized) from exc

        return await plugin.run(params)
