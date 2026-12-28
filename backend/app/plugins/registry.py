from pathlib import Path

import httpx

from app.core.config import ROOT_DIR
from app.plugins.base import PluginRegistry
from app.plugins.calculator_plugin import CalculatorPlugin
from app.plugins.notes_plugin import NotesPlugin, NoteStore
from app.plugins.time_plugin import TimePlugin
from app.plugins.weather_plugin import WeatherPlugin


def build_default_registry(
    notes_path: Path | None = None,
    weather_transport: httpx.AsyncBaseTransport | None = None,
) -> PluginRegistry:
    registry = PluginRegistry()
    resolved_notes_path = notes_path or (ROOT_DIR / "data" / "notes.json")
    registry.register(TimePlugin())
    registry.register(CalculatorPlugin())
    registry.register(WeatherPlugin(transport=weather_transport))
    registry.register(NotesPlugin(NoteStore(path=resolved_notes_path)))
    return registry
