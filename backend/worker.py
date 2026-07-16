"""
RQ worker entrypoint — runs book-ingestion jobs enqueued by the web process
(app/core/queue.py). Run as a SEPARATE process from the web server:

    python worker.py

or in Docker/docker-compose (see the `worker` service), so ingestion keeps
its own process lifecycle — a web server restart/deploy doesn't lose an
in-flight ingestion job, and a slow/misbehaving ingestion can't starve
request-handling workers.
"""
import logging
from rq import Worker
from app.core.queue import ingestion_queue, _redis_conn
from app.core.config import settings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("app.worker")

if __name__ == "__main__":
    logger.info(f"Starting RQ worker for queue 'ingestion' on {settings.REDIS_URL}")
    worker = Worker([ingestion_queue], connection=_redis_conn)
    worker.work(with_scheduler=False)
