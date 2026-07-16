from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from app.api import ingest, chat, auth, admin, user, notebooks, exams, assistant
from app.core.postgres import engine, Base, AsyncSessionLocal
from sqlalchemy.future import select
from app.models.user import User, UserRole
from app.core.security import get_password_hash
from app.core.config import settings, insecure_default_settings
from app.core.redis_client import redis_ping
from app.core.rate_limit import limiter
import logging
import logging.config
import os
from pathlib import Path
from app.middleware.custom import CustomMiddleware

# ---------------------------------------------------------------------------
# Logging configuration
# All app loggers (verifier, generator, etc.) use INFO level and write to
# both the console (uvicorn's stream) and a rotating file in LOG_DIR.
# ---------------------------------------------------------------------------
LOGGING_CONFIG = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "default": {
            "format": "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
            "datefmt": "%Y-%m-%d %H:%M:%S",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "default",
            "stream": "ext://sys.stdout",
        },
        "file": {
            "class": "logging.handlers.RotatingFileHandler",
            "formatter": "default",
            "filename": str(settings.LOG_DIR / "app.log"),
            "maxBytes": 10 * 1024 * 1024,  # 10 MB
            "backupCount": 5,
            "encoding": "utf-8",
        },
    },
    "loggers": {
        # Root logger — catches everything not matched below
        "": {
            "handlers": ["console", "file"],
            "level": "WARNING",
            "propagate": False,
        },
        # Our application loggers
        "app": {
            "handlers": ["console", "file"],
            "level": "INFO",
            "propagate": False,
        },
        # uvicorn access/error logs
        "uvicorn": {
            "handlers": ["console", "file"],
            "level": "INFO",
            "propagate": False,
        },
        "uvicorn.access": {
            "handlers": ["console", "file"],
            "level": "INFO",
            "propagate": False,
        },
    },
}

logging.config.dictConfig(LOGGING_CONFIG)
logger = logging.getLogger(__name__)

# Error tracking — no-op unless SENTRY_DSN is set (see .env.example).
if settings.SENTRY_DSN:
    import sentry_sdk
    sentry_sdk.init(
        dsn=settings.SENTRY_DSN,
        environment=settings.SENTRY_ENVIRONMENT,
        traces_sample_rate=settings.SENTRY_TRACES_SAMPLE_RATE,
        send_default_pii=False,  # don't attach request bodies/cookies/user IPs — student data
    )
    logger.info(f"Sentry error tracking enabled (environment={settings.SENTRY_ENVIRONMENT})")

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Re-apply logging config on startup (needed when uvicorn --reload overrides it)
    logging.config.dictConfig(LOGGING_CONFIG)

    # Refuse to boot in production with placeholder secrets; warn loudly in dev.
    insecure = insecure_default_settings()
    if insecure:
        msg = (f"Insecure placeholder value(s) still set for: {', '.join(insecure)}. "
               f"Set real values via environment before deploying.")
        if settings.ENVIRONMENT == "production":
            raise RuntimeError(f"Refusing to start in production. {msg}")
        logger.warning(f"SECURITY: {msg}")

    if not settings.DATA_DIR.exists():
        logger.warning(f"Dataset directory not found: {settings.DATA_DIR}")
    else:
        logger.info(f"Using dataset directory: {settings.DATA_DIR}")

    # ChromaDB client is otherwise lazily created on first use (get_db()) —
    # a typo'd CHROMA_HOST/CHROMA_PORT would then only surface as a confusing
    # generic "Internal server error" on the first request that touches it
    # (e.g. the first book upload), long after boot. Fail loudly here instead.
    if settings.CHROMA_HOST:
        import asyncio as _asyncio
        from app.core.database import get_db as _get_chroma_client
        try:
            await _asyncio.to_thread(_get_chroma_client().heartbeat)
            logger.info(f"Connected to Chroma server at {settings.CHROMA_HOST}:{settings.CHROMA_PORT}")
        except Exception as e:
            raise RuntimeError(
                f"Cannot reach Chroma server at {settings.CHROMA_HOST}:{settings.CHROMA_PORT} — {e}"
            ) from e

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(User).filter(User.role == UserRole.super_admin))
        super_admin = result.scalars().first()
        if not super_admin:
            logger.info("Creating default super admin account...")
            hashed_pw = get_password_hash(settings.SUPER_ADMIN_PASSWORD)
            super_admin_user = User(
                name=settings.SUPER_ADMIN_NAME,
                email=settings.SUPER_ADMIN_EMAIL,
                hashed_password=hashed_pw,
                role=UserRole.super_admin,
                is_verified=True,
            )
            db.add(super_admin_user)
            await db.commit()
    yield


# Interactive API docs leak the full route/schema surface (including
# admin/ingest endpoints) to anyone who can reach the server — fine in dev,
# not something to expose publicly in production.
_docs_kwargs = (
    {"docs_url": None, "redoc_url": None, "openapi_url": None}
    if settings.ENVIRONMENT == "production"
    else {}
)

app = FastAPI(
    title="Academic Helper",
    description="Academic Helper — AI-powered board-book Q&A and exam assistant",
    version="2.0.0",
    lifespan=lifespan,
    **_docs_kwargs,
)

app.add_middleware(CustomMiddleware)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    # Never let a raw exception (stack trace, internal message, library
    # error text) reach the client — log it in full server-side and return
    # a generic message instead.
    logger.error(f"Unhandled exception on {request.method} {request.url.path}", exc_info=exc)
    return JSONResponse(status_code=500, content={"detail": "Internal server error."})

# CORS — allow only the configured frontend origin, with credentials (cookies).
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.FRONTEND_URL],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Rate limiting (SlowAPI + Redis). Attach limiter + 429 handler + the
# middleware that actually enforces @limiter.limit(...) on each request
# (without it, decorated routes 500 with "no attribute view_rate_limit").
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(SlowAPIMiddleware)

app.include_router(auth.router, prefix="/api/v1/auth", tags=["auth"])
app.include_router(user.router, prefix="/api/v1/users", tags=["users"])
app.include_router(ingest.router, prefix="/api/v1", tags=["books"])
app.include_router(chat.router, prefix="/api/v1", tags=["chat"])
app.include_router(admin.router, prefix="/api/v1/admin", tags=["admin"])
app.include_router(notebooks.router, prefix="/api/v1", tags=["notebooks"])
app.include_router(exams.router, prefix="/api/v1", tags=["exams"])
app.include_router(assistant.router, prefix="/api/v1", tags=["assistant"])

# Prometheus metrics at GET /metrics (request counts/latencies/status codes
# per route, standard process/GC metrics). Not auth-gated by design — same
# tradeoff as most Prometheus setups; put it behind network-level access
# control (VPC/firewall/reverse-proxy rule) in production, don't expose it
# publicly on the open internet.
from prometheus_fastapi_instrumentator import Instrumentator
Instrumentator().instrument(app).expose(app, endpoint="/metrics", include_in_schema=False)

@app.get("/api/v1/health")
def health_check():
    return {"status": "ok", "message": "Academic Helper API is running."}


@app.get("/api/v1/health/ready")
async def readiness_check():
    """Deep readiness probe: verifies dependencies (Postgres + Redis) are reachable."""
    checks = {"redis": await redis_ping(), "postgres": False}
    try:
        async with AsyncSessionLocal() as db:
            await db.execute(select(User).limit(1))
            checks["postgres"] = True
    except Exception as e:  # noqa: BLE001
        logger.warning(f"Readiness: postgres check failed: {e}")
    ready = all(checks.values())
    return {"ready": ready, "checks": checks}
