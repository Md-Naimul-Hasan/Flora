import hmac
from dataclasses import dataclass
from typing import Literal

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

from app.core.config import Settings
from app.core.rate_limit import get_request_settings
from app.core.sessions import MAX_TOKEN_LENGTH, SessionRecord, SessionStore

MIN_TOKEN_LENGTH = 16
bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthContext:
    auth_type: Literal["session", "master"]
    session: SessionRecord | None = None


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, is_production: bool = False) -> None:
        super().__init__(app)
        self._is_production = is_production

    async def dispatch(self, request: Request, call_next) -> Response:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "microphone=()"
        response.headers["Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"
        if self._is_production:
            response.headers["Strict-Transport-Security"] = (
                "max-age=31536000; includeSubDomains"
            )
        return response


PLACEHOLDER_TOKEN_PREFIXES = (
    "replace-with",
    "replace_with",
    "change-me",
    "change_me",
    "changeme",
    "change-this",
    "your-",
    "your_",
    "example-",
)


def is_auth_configured(settings: Settings) -> bool:
    token = settings.flora_auth_token.strip()
    if len(token) < MIN_TOKEN_LENGTH:
        return False
    lower = token.lower()
    if "placeholder" in lower or lower.startswith(PLACEHOLDER_TOKEN_PREFIXES):
        return False
    return True


def get_session_store(request: Request) -> SessionStore:
    return request.app.state.session_store


def extract_bearer_token(credentials: HTTPAuthorizationCredentials | None) -> str:
    if (
        credentials is None
        or credentials.scheme.lower() != "bearer"
        or not credentials.credentials
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = credentials.credentials.strip()
    if not token or len(token) > MAX_TOKEN_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return token


def _matches_master_token(token: str, settings: Settings) -> bool:
    expected = settings.flora_auth_token.strip()
    if len(expected) < MIN_TOKEN_LENGTH:
        return False
    return hmac.compare_digest(token.encode("utf-8"), expected.encode("utf-8"))


def verify_master_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    settings: Settings = Depends(get_request_settings),
) -> AuthContext:
    if not is_auth_configured(settings):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Server authentication token is not configured.",
        )
    token = extract_bearer_token(credentials)
    if not _matches_master_token(token, settings):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid pairing token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return AuthContext(auth_type="master")


def get_auth_context(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    settings: Settings = Depends(get_request_settings),
    store: SessionStore = Depends(get_session_store),
) -> AuthContext:
    if not is_auth_configured(settings):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Server authentication token is not configured.",
        )
    token = extract_bearer_token(credentials)
    session = store.verify(token)
    if session is not None:
        return AuthContext(auth_type="session", session=session)
    if settings.allow_static_token_auth and _matches_master_token(token, settings):
        return AuthContext(auth_type="master")
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired authentication token.",
        headers={"WWW-Authenticate": "Bearer"},
    )


def verify_bearer_token(
    auth: AuthContext = Depends(get_auth_context),
) -> str:
    if auth.session is not None:
        return auth.session.session_id
    return "master"
