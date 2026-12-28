import math
import threading
import time
from collections import deque
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, Field

from app.core.config import Settings
from app.core.rate_limit import enforce_rate_limit, get_request_settings
from app.core.security import (
    AuthContext,
    bearer_scheme,
    extract_bearer_token,
    get_auth_context,
    get_session_store,
    verify_master_token,
)
from app.core.sessions import SessionStore


class PairRateLimiter:
    """Dedicated stricter sliding-window limiter for pairing attempts."""

    def __init__(self, max_keys: int = 1000) -> None:
        self._max_keys = max(10, int(max_keys))
        self._buckets: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def check(
        self, key: str, limit: int, window_seconds: float = 60.0
    ) -> int | None:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            if key not in self._buckets and len(self._buckets) >= self._max_keys:
                stale = [
                    k for k, q in self._buckets.items() if not q or q[-1] <= cutoff
                ]
                for k in stale:
                    del self._buckets[k]
                if len(self._buckets) >= self._max_keys:
                    oldest_key = next(iter(self._buckets))
                    del self._buckets[oldest_key]

            bucket = self._buckets.setdefault(key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                retry_after = max(1, math.ceil(window_seconds - (now - bucket[0])))
                return retry_after
            bucket.append(now)
            return None


def enforce_pair_rate_limit(
    request: Request,
    settings: Settings = Depends(get_request_settings),
) -> None:
    limiter: PairRateLimiter = request.app.state.pair_rate_limiter
    client_ip = request.client.host if request.client else "unknown"
    retry_after = limiter.check(client_ip, settings.pair_rate_limit_per_minute)
    if retry_after is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many pairing attempts. Please wait before trying again.",
            headers={"Retry-After": str(retry_after)},
        )


auth_router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


class PairRequest(BaseModel):
    device_label: str = Field(default="Paired device", max_length=60)


class PairResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    session_id: str
    device_label: str
    expires_at: str
    expires_in: int


class SessionInfoResponse(BaseModel):
    auth_type: Literal["session", "master"]
    session_id: str | None = None
    device_label: str | None = None
    expires_at: str | None = None
    expires_in: int | None = None


class LogoutResponse(BaseModel):
    revoked: bool
    detail: str


class LogoutAllResponse(BaseModel):
    revoked_count: int
    detail: str


def _format_utc(dt) -> str:
    return dt.isoformat().replace("+00:00", "Z")


@auth_router.post(
    "/pair",
    response_model=PairResponse,
    dependencies=[
        Depends(enforce_rate_limit),
        Depends(enforce_pair_rate_limit),
        Depends(verify_master_token),
    ],
)
async def pair_device(
    payload: PairRequest | None = None,
    settings: Settings = Depends(get_request_settings),
    store: SessionStore = Depends(get_session_store),
) -> PairResponse:
    label = payload.device_label if payload is not None else "Paired device"
    issued = store.issue(
        device_label=label,
        ttl_seconds=settings.session_ttl_minutes * 60,
    )
    return PairResponse(
        access_token=issued.access_token,
        session_id=issued.session_id,
        device_label=issued.device_label,
        expires_at=_format_utc(issued.expires_at),
        expires_in=issued.expires_in,
    )


@auth_router.get(
    "/session",
    response_model=SessionInfoResponse,
    dependencies=[Depends(enforce_rate_limit)],
)
async def get_session_info(
    auth: AuthContext = Depends(get_auth_context),
) -> SessionInfoResponse:
    if auth.session is None:
        return SessionInfoResponse(auth_type="master")
    remaining = max(0, int(auth.session.expires_mono - time.monotonic()))
    return SessionInfoResponse(
        auth_type="session",
        session_id=auth.session.session_id,
        device_label=auth.session.device_label,
        expires_at=_format_utc(auth.session.expires_at),
        expires_in=remaining,
    )


@auth_router.post(
    "/refresh",
    response_model=PairResponse,
    dependencies=[Depends(enforce_rate_limit)],
)
async def refresh_session(
    auth: AuthContext = Depends(get_auth_context),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    settings: Settings = Depends(get_request_settings),
    store: SessionStore = Depends(get_session_store),
) -> PairResponse:
    if auth.auth_type != "session":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only active session tokens can be refreshed. Use /api/v1/auth/pair.",
        )
    raw_token = extract_bearer_token(credentials)
    issued = store.rotate(
        raw_token, ttl_seconds=settings.session_ttl_minutes * 60
    )
    if issued is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired or already rotated.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return PairResponse(
        access_token=issued.access_token,
        session_id=issued.session_id,
        device_label=issued.device_label,
        expires_at=_format_utc(issued.expires_at),
        expires_in=issued.expires_in,
    )


@auth_router.post(
    "/logout",
    response_model=LogoutResponse,
    dependencies=[Depends(enforce_rate_limit)],
)
async def logout_session(
    auth: AuthContext = Depends(get_auth_context),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    store: SessionStore = Depends(get_session_store),
) -> LogoutResponse:
    if auth.auth_type != "session":
        return LogoutResponse(
            revoked=False,
            detail="Master token cannot be revoked. Rotate FLORA_AUTH_TOKEN in .env if exposed.",
        )
    revoked = store.revoke(extract_bearer_token(credentials))
    return LogoutResponse(revoked=revoked, detail="Session revoked.")


@auth_router.post(
    "/logout-all",
    response_model=LogoutAllResponse,
    dependencies=[Depends(enforce_rate_limit), Depends(verify_master_token)],
)
async def logout_all_sessions(
    store: SessionStore = Depends(get_session_store),
) -> LogoutAllResponse:
    count = store.revoke_all()
    return LogoutAllResponse(
        revoked_count=count,
        detail=f"Revoked {count} active session(s).",
    )
