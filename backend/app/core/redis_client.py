"""
Async Redis client — shared infra for: JWT logout blacklist, OTP / invite /
reset-token stores, semantic response cache, and rate-limit counters.

`redis.asyncio.from_url` creates a lazy connection pool (no connect at import),
so importing this is safe even when Redis is down. Callers should degrade
gracefully (see helpers) rather than 500 if Redis is briefly unavailable.
"""
import logging
import redis.asyncio as redis
from app.core.config import settings

logger = logging.getLogger("app.redis")

# decode_responses=True → we work with str keys/values everywhere.
redis_client = redis.from_url(settings.REDIS_URL, decode_responses=True)


async def redis_ping() -> bool:
    try:
        return bool(await redis_client.ping())
    except Exception as e:  # noqa: BLE001
        logger.warning(f"Redis unavailable: {e}")
        return False


async def safe_get(key: str):
    try:
        return await redis_client.get(key)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"Redis get({key}) failed: {e}")
        return None


async def safe_setex(key: str, ttl_seconds: int, value: str) -> bool:
    try:
        await redis_client.setex(key, ttl_seconds, value)
        return True
    except Exception as e:  # noqa: BLE001
        logger.warning(f"Redis setex({key}) failed: {e}")
        return False


async def safe_delete(*keys: str) -> None:
    try:
        if keys:
            await redis_client.delete(*keys)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"Redis delete failed: {e}")


async def safe_exists(key: str) -> bool:
    try:
        return bool(await redis_client.exists(key))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"Redis exists({key}) failed: {e}")
        return False
