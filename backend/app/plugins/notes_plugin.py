import json
import os
import re
import secrets
import tempfile
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.plugins.base import BasePlugin, PluginError, PluginResult

NOTE_ID_PATTERN = re.compile(r"^[0-9a-f]{4,32}$")
CONTROL_SINGLE_LINE = re.compile(r"[\x00-\x1f\x7f]")
CONTROL_MULTILINE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _clean_text(value: str | None, allow_newlines: bool = False) -> str:
    text = (value or "").replace("\r\n", "\n").replace("\r", "\n")
    pattern = CONTROL_MULTILINE if allow_newlines else CONTROL_SINGLE_LINE
    return pattern.sub("", text).strip()


class NotesInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["add", "list", "get", "search", "delete"]
    note_id: str | None = Field(default=None, max_length=32)
    title: str | None = Field(default=None, max_length=80)
    content: str | None = Field(default=None, max_length=500)
    query: str | None = Field(default=None, max_length=80)
    confirm: bool = False


class NoteStore:
    """Thread-safe bounded JSON store with atomic writes at a fixed path."""

    def __init__(self, path: Path, max_notes: int = 100) -> None:
        self._path = path
        self._max_notes = max(1, int(max_notes))
        self._lock = threading.Lock()

    def _load_locked(self) -> list[dict[str, str]]:
        if not self._path.exists():
            return []
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise PluginError("Notes storage file is unreadable.", status_code=500) from exc
        if not isinstance(raw, list):
            raise PluginError("Notes storage format is invalid.", status_code=500)
        return raw

    def _save_locked(self, notes: list[dict[str, str]]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp_name = ""
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self._path.parent,
                suffix=".tmp",
                delete=False,
            ) as tmp:
                tmp_name = tmp.name
                json.dump(notes, tmp, ensure_ascii=False, indent=2)
            os.replace(tmp_name, self._path)
        except OSError as exc:
            if tmp_name and os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise PluginError("Failed to save notes.", status_code=500) from exc

    def add(self, title: str, content: str) -> dict[str, str]:
        with self._lock:
            notes = self._load_locked()
            if len(notes) >= self._max_notes:
                raise PluginError(
                    f"Note limit reached ({self._max_notes}). Delete a note first.",
                    status_code=400,
                )
            note = {
                "id": secrets.token_hex(4),
                "title": title or "Untitled",
                "content": content,
                "created_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            }
            notes.append(note)
            self._save_locked(notes)
            return note

    def list_notes(self) -> list[dict[str, str]]:
        with self._lock:
            return list(reversed(self._load_locked()))

    def get(self, note_id: str) -> dict[str, str] | None:
        with self._lock:
            for note in self._load_locked():
                if note.get("id") == note_id:
                    return note
            return None

    def search(self, query: str) -> list[dict[str, str]]:
        needle = query.lower()
        with self._lock:
            return [
                note
                for note in reversed(self._load_locked())
                if needle in note.get("title", "").lower()
                or needle in note.get("content", "").lower()
            ]

    def delete(self, note_id: str) -> dict[str, str] | None:
        with self._lock:
            notes = self._load_locked()
            for idx, note in enumerate(notes):
                if note.get("id") == note_id:
                    removed = notes.pop(idx)
                    self._save_locked(notes)
                    return removed
            return None


class NotesPlugin(BasePlugin):
    name = "notes"
    description = "Manage short personal notes with confirmation required before deleting."
    input_model = NotesInput
    requires_confirmation_actions = ("delete",)

    def __init__(self, store: NoteStore) -> None:
        self._store = store

    def _validate_note_id(self, note_id: str | None) -> str:
        cleaned = _clean_text(note_id).lower()
        if not NOTE_ID_PATTERN.match(cleaned):
            raise PluginError("Valid note_id is required.", status_code=400)
        return cleaned

    async def run(self, params: BaseModel) -> PluginResult:
        assert isinstance(params, NotesInput)

        if params.action == "add":
            title = _clean_text(params.title)
            content = _clean_text(params.content, allow_newlines=True)
            if not content:
                raise PluginError("Note content cannot be blank.", status_code=400)
            note = self._store.add(title=title, content=content)
            return PluginResult(
                summary=f"Saved note '{note['title']}' ({note['id']}).",
                data={"note": note},
            )

        if params.action == "list":
            notes = self._store.list_notes()
            return PluginResult(
                summary=f"You have {len(notes)} note(s).",
                data={"notes": notes, "count": len(notes)},
            )

        if params.action == "get":
            note_id = self._validate_note_id(params.note_id)
            note = self._store.get(note_id)
            if note is None:
                raise PluginError("Note not found.", status_code=404)
            return PluginResult(summary=note["title"], data={"note": note})

        if params.action == "search":
            query = _clean_text(params.query)
            if not query:
                raise PluginError("Search query cannot be blank.", status_code=400)
            matches = self._store.search(query)
            return PluginResult(
                summary=f"Found {len(matches)} matching note(s).",
                data={"notes": matches, "count": len(matches)},
            )

        note_id = self._validate_note_id(params.note_id)
        existing = self._store.get(note_id)
        if existing is None:
            raise PluginError("Note not found.", status_code=404)
        if not params.confirm:
            return PluginResult(
                ok=False,
                requires_confirmation=True,
                summary=f"Confirm deletion of note '{existing['title']}' ({note_id}) by setting confirm=true.",
                data={"note_id": note_id, "title": existing["title"]},
            )
        removed = self._store.delete(note_id)
        return PluginResult(
            summary=f"Deleted note '{removed['title']}' ({note_id}).",
            data={"deleted": removed},
        )
