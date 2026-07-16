"""
Durable job queue (RQ, backed by the same Redis instance already used for
rate limiting/OTP/cache) — for background work that must survive a server
restart, unlike FastAPI's in-process BackgroundTasks.

RQ jobs run in a completely separate `rq worker` process (see
`backend/worker.py`), not the web process's event loop or thread pool — so
this is safe to use for slow, blocking work (embeddings, LLM calls) without
any asyncio.to_thread gymnastics; the job function is plain sync code
running in its own process.

Uses a plain SYNC redis-py connection (not app.core.redis_client's asyncio
client) because RQ itself is a sync library.
"""
import redis
from rq import Queue
from app.core.config import settings

_redis_conn = redis.from_url(settings.REDIS_URL)

# One queue for now — book ingestion. Split into multiple named queues
# (e.g. "ingestion", "grading") later if different priorities are needed.
ingestion_queue = Queue("ingestion", connection=_redis_conn)


def enqueue_ingestion(book_dict: dict, chapters: list[str] | None = None) -> str:
    """Enqueue process_ingestion for the RQ worker to pick up. Returns the
    job id (useful for logging/troubleshooting, not currently surfaced to
    the client — ingestion status is still polled via GET /books)."""
    from app.api.ingest import process_ingestion  # local import: avoids a circular import at module load time
    job = ingestion_queue.enqueue(
        process_ingestion, book_dict, chapters,
        job_timeout="30m",  # a large book's embedding pass can take a while
        result_ttl=3600,
        failure_ttl=86400,  # keep failed-job info around for a day for debugging
    )
    return job.id
