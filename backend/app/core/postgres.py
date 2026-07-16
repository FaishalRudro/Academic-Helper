from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import declarative_base, sessionmaker
from app.core.config import settings

# Convert synchronous URL to async URL
_base_url = settings.DATABASE_URL.replace("postgresql://", "postgresql+asyncpg://")
ASYNC_DATABASE_URL = _base_url.split("?")[0]

_connect_args = {"ssl": True} if "neon.tech" in ASYNC_DATABASE_URL or "supabase" in ASYNC_DATABASE_URL else {}

engine = create_async_engine(
    ASYNC_DATABASE_URL,
    echo=False,
    connect_args=_connect_args,
    pool_pre_ping=True,
    pool_size=5,
    max_overflow=10,
)
# expire_on_commit=False: keep ORM attributes usable after commit() without a
# lazy re-load — required for async SQLAlchemy (a post-commit attribute access
# would otherwise trigger sync IO and raise MissingGreenlet).
AsyncSessionLocal = async_sessionmaker(autocommit=False, autoflush=False, expire_on_commit=False, bind=engine, class_=AsyncSession)

Base = declarative_base()

async def get_pg_db():
    async with AsyncSessionLocal() as session:
        yield session


# Sync engine/session — for the handful of call sites that run in a plain
# background thread (FastAPI BackgroundTasks with a sync callable, e.g. book
# ingestion cleanup), where reusing the request's AsyncSession would be
# unsafe (it's closed once the request completes) and switching that whole
# code path to async would pull blocking embedding/Chroma calls onto the
# event loop. Bound to the plain psycopg2 URL, not the asyncpg one above.
_sync_engine = create_engine(settings.DATABASE_URL)
SyncSessionLocal = sessionmaker(bind=_sync_engine)
