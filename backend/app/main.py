from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.auth_routes import PairRateLimiter, auth_router
from app.api.plugin_routes import plugin_router
from app.api.routes import router
from app.api.voice_routes import voice_router
from app.core.config import Settings, get_settings
from app.core.rate_limit import SlidingWindowRateLimiter
from app.core.security import SecurityHeadersMiddleware, is_auth_configured
from app.core.sessions import SessionStore
from app.plugins.registry import build_default_registry


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    is_prod = cfg.app_env == "production"

    if is_prod and not is_auth_configured(cfg):
        raise RuntimeError(
            "FLORA_AUTH_TOKEN must be set to a strong secret (min 16 chars) in production."
        )

    app = FastAPI(
        title=f"{cfg.app_name} API",
        version="0.1.0-dev",
        docs_url=None if is_prod else "/docs",
        redoc_url=None if is_prod else "/redoc",
        openapi_url=None if is_prod else "/openapi.json",
    )

    app.state.settings = cfg
    app.state.rate_limiter = SlidingWindowRateLimiter(max_keys=1000)
    app.state.pair_rate_limiter = PairRateLimiter(max_keys=1000)
    app.state.session_store = SessionStore(
        default_ttl_seconds=cfg.session_ttl_minutes * 60,
        max_sessions=cfg.session_max_active,
    )
    app.state.plugin_registry = build_default_registry()

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
        expose_headers=[
            "X-Flora-Voice",
            "X-Flora-Language",
            "X-Flora-Voice-Provider",
            "Retry-After",
        ],
    )
    app.add_middleware(SecurityHeadersMiddleware, is_production=is_prod)

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error."},
        )

    app.include_router(auth_router)
    app.include_router(router)
    app.include_router(voice_router)
    app.include_router(plugin_router)
    return app


app = create_app()
