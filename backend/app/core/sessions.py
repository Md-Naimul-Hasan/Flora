import hashlib
import hmac
import re
import secrets
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

MAX_TOKEN_LENGTH = 256
MAX_LABEL_LENGTH = 60
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")


def hash_session_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def sanitize_device_label(label: str | None) -> str:
    cleaned = _CONTROL_CHARS.sub("", (label or "")).strip()
    if not cleaned:
        return "Paired device"
    return cleaned[:MAX_LABEL_LENGTH]


@dataclass(frozen=True)
class SessionRecord:
    session_id: str
    token_hash: str
    device_label: str
    expires_at: datetime
    expires_mono: float


@dataclass(frozen=True)
class IssuedSession:
    access_token: str
    session_id: str
    device_label: str
    expires_at: datetime
    expires_in: int


class SessionStore:
    """Thread-safe, bounded in-memory store holding only SHA-256 token hashes."""

    def __init__(self, default_ttl_seconds: int = 21600, max_sessions: int = 25) -> None:
        self._default_ttl = max(60, int(default_ttl_seconds))
        self._max_sessions = max(1, int(max_sessions))
        self._sessions: dict[str, SessionRecord] = {}
        self._lock = threading.Lock()

    def _prune_expired_locked(self, now_mono: float) -> None:
        expired_keys = [
            key
            for key, record in self._sessions.items()
            if record.expires_mono <= now_mono
        ]
        for key in expired_keys:
            del self._sessions[key]

    def _issue_locked(self, device_label: str, ttl_seconds: int | None) -> IssuedSession:
        now_mono = time.monotonic()
        self._prune_expired_locked(now_mono)

        while len(self._sessions) >= self._max_sessions:
            soonest_key = min(
                self._sessions, key=lambda key: self._sessions[key].expires_mono
            )
            del self._sessions[soonest_key]

        ttl = self._default_ttl if ttl_seconds is None else max(1, int(ttl_seconds))
        raw_token = secrets.token_urlsafe(32)
        digest = hash_session_token(raw_token)
        session_id = secrets.token_urlsafe(9)
        label = sanitize_device_label(device_label)
        expires_at = datetime.now(UTC) + timedelta(seconds=ttl)

        self._sessions[digest] = SessionRecord(
            session_id=session_id,
            token_hash=digest,
            device_label=label,
            expires_at=expires_at,
            expires_mono=now_mono + ttl,
        )
        return IssuedSession(
            access_token=raw_token,
            session_id=session_id,
            device_label=label,
            expires_at=expires_at,
            expires_in=ttl,
        )

    def issue(
        self, device_label: str = "Paired device", ttl_seconds: int | None = None
    ) -> IssuedSession:
        with self._lock:
            return self._issue_locked(device_label, ttl_seconds)

    def verify(self, raw_token: str) -> SessionRecord | None:
        if not raw_token or len(raw_token) > MAX_TOKEN_LENGTH:
            return None
        digest = hash_session_token(raw_token)
        now_mono = time.monotonic()
        with self._lock:
            self._prune_expired_locked(now_mono)
            record = self._sessions.get(digest)
            if record is None:
                return None
            if not hmac.compare_digest(record.token_hash, digest):
                return None
            if record.expires_mono <= now_mono:
                del self._sessions[digest]
                return None
            return record

    def rotate(
        self, raw_token: str, ttl_seconds: int | None = None
    ) -> IssuedSession | None:
        if not raw_token or len(raw_token) > MAX_TOKEN_LENGTH:
            return None
        digest = hash_session_token(raw_token)
        now_mono = time.monotonic()
        with self._lock:
            self._prune_expired_locked(now_mono)
            existing = self._sessions.pop(digest, None)
            if existing is None or existing.expires_mono <= now_mono:
                return None
            return self._issue_locked(existing.device_label, ttl_seconds)

    def revoke(self, raw_token: str) -> bool:
        if not raw_token or len(raw_token) > MAX_TOKEN_LENGTH:
            return False
        digest = hash_session_token(raw_token)
        with self._lock:
            return self._sessions.pop(digest, None) is not None

    def revoke_all(self) -> int:
        with self._lock:
            count = len(self._sessions)
            self._sessions.clear()
            return count

    def active_count(self) -> int:
        with self._lock:
            self._prune_expired_locked(time.monotonic())
            return len(self._sessions)
