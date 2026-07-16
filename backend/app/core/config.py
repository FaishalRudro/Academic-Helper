import os
from pydantic_settings import BaseSettings, SettingsConfigDict
from pathlib import Path

class Settings(BaseSettings):
    GEMINI_API_KEY: str = "dummy_api_key"

    # Models
    # Local sentence-transformers model (runs on-device, GPU if available) —
    # not a Gemini API call, so ingestion isn't subject to Gemini rate limits.
    EMBEDDING_MODEL: str = "BAAI/bge-m3"
    EMBEDDING_DIMENSIONS: int = 1024
    # Lite model for cheap auxiliary calls (language detect, translation,
    # query expansion, classification, heading classification).
    GENERATION_MODEL: str = "gemini-2.5-flash-lite"
    # Model for the actual answer generation. Override with a stronger model
    # (e.g. gemini-2.5-flash / -pro) in .env if answer reasoning quality matters.
    ANSWER_MODEL: str = "gemini-2.5-flash-lite"

    # Vector DB
    # Local-disk mode (default, single-process only): chromadb.PersistentClient
    # writes directly to CHROMA_DB_PATH's SQLite file. Fine for one worker.
    #
    # Server mode (required for multi-worker/multi-instance deployments): set
    # CHROMA_HOST (e.g. "chroma" in docker-compose, or a managed Chroma
    # server's host) and the app connects via chromadb.HttpClient instead —
    # every worker/instance talks to the same server process, which
    # serializes writes correctly. Running multiple workers against the SAME
    # local chroma_db directory in PersistentClient mode is NOT safe (SQLite
    # write contention/corruption) — see docker-compose.yml's `chroma` service.
    CHROMA_DB_PATH: str = "./chroma_db"
    CHROMA_HOST: str = ""
    CHROMA_PORT: int = 8001
    CHROMA_COLLECTION: str = "board_books_chunks"
    BOOK_REGISTRY_COLLECTION: str = "board_books_registry"

    # Chunking
    CHUNK_WORDS: int = 350
    OVERLAP_WORDS: int = 80

    # Local embedding batch size (GPU memory permitting — lower if you hit OOM).
    EMBEDDING_BATCH_SIZE: int = 32

    # RAG
    TOP_K_RESULTS: int = 15
    MIN_SCORE_THRESHOLD: float = 0.40

    # App
    APP_HOST: str = "0.0.0.0"
    APP_PORT: int = 8000
    DATA_DIR: Path = Path("./Data")
    LOG_DIR: Path = Path("./logs")

    # Database
    POSTGRES_USER: str = "postgres"
    POSTGRES_PASSWORD: str = "postgres"
    POSTGRES_DB: str = "board_books_chatbot"
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5432

    # Redis (token blacklist/logout, OTP & token stores, semantic cache, rate limiting)
    REDIS_URL: str = "redis://localhost:6379/0"

    # Error tracking (optional — leave unset to disable). Get a DSN from
    # sentry.io (free tier available) for a project of type "FastAPI".
    SENTRY_DSN: str = ""
    SENTRY_TRACES_SAMPLE_RATE: float = 0.1
    SENTRY_ENVIRONMENT: str = "development"

    # Uploads (handwritten exam-answer images, etc.) — served only via auth'd route
    UPLOAD_DIR: Path = Path("./uploads")

    # Security
    SECRET_KEY: str = "supersecretkeychangeinproduction"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30
    COOKIE_SECURE: bool = False  # set True in production (HTTPS)
    OTP_EXPIRE_SECONDS: int = 300
    OTP_MAX_ATTEMPTS: int = 5           # lock an OTP after this many wrong tries
    INVITE_TOKEN_EXPIRE_HOURS: int = 72  # teacher-invite link validity
    FRONTEND_URL: str = "http://localhost:3000"
    # "development" | "production". In production the app refuses to boot with
    # the placeholder SECRET_KEY / admin password (see main.py startup guard).
    ENVIRONMENT: str = "development"

    # Rate limiting (slowapi syntax)
    RATE_LIMIT_AUTH: str = "5/minute"
    RATE_LIMIT_CHAT: str = "20/minute"
    RATE_LIMIT_EXAM: str = "10/minute"

    # Semantic response cache
    SEMANTIC_CACHE_ENABLED: bool = True
    SEMANTIC_CACHE_TTL_SECONDS: int = 86400
    SEMANTIC_CACHE_THRESHOLD: float = 0.95
    SUPER_ADMIN_NAME: str = "Super Admin"
    SUPER_ADMIN_EMAIL: str = "admin@example.com"
    SUPER_ADMIN_PASSWORD: str = "AdminPassword123!"

    # SMTP (Brevo)
    SMTP_HOST: str = "smtp-relay.brevo.com"
    SMTP_PORT: int = 587
    SMTP_USER: str = "dummy_user"
    SMTP_PASSWORD: str = "dummy_pass"
    FROM_EMAIL: str = "no-reply@example.com"

    @property
    def DATABASE_URL(self) -> str:
        return f"postgresql://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

settings = Settings()

# Placeholder values that MUST be overridden before a real deployment.
_INSECURE_DEFAULTS = {
    "SECRET_KEY": "supersecretkeychangeinproduction",
    "SUPER_ADMIN_PASSWORD": "AdminPassword123!",
    "GEMINI_API_KEY": "dummy_api_key",
    "POSTGRES_PASSWORD": "postgres",
}


def insecure_default_settings() -> list[str]:
    """Return the names of security-sensitive settings still at their placeholder."""
    issues = [name for name, placeholder in _INSECURE_DEFAULTS.items()
              if getattr(settings, name, None) == placeholder]
    # COOKIE_SECURE=False in production would ship the auth cookie over plain
    # HTTP — flag it the same way as a placeholder secret so the production
    # boot guard in main.py refuses to start rather than silently shipping it.
    if settings.ENVIRONMENT == "production" and not settings.COOKIE_SECURE:
        issues.append("COOKIE_SECURE")
    return issues

# Ensure directories exist
os.makedirs(settings.DATA_DIR, exist_ok=True)
os.makedirs(settings.LOG_DIR, exist_ok=True)
os.makedirs(settings.CHROMA_DB_PATH, exist_ok=True)
os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
