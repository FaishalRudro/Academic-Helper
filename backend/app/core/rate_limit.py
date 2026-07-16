"""
Rate limiting via SlowAPI, backed by Redis so limits are shared across workers.

`swallow_errors=True` means that if Redis is briefly unavailable the request is
allowed through (fail-open) instead of erroring — resilient in dev (no Redis) and
during prod blips. Per-endpoint limits are applied with the `@limiter.limit(...)`
decorator using the values in settings (RATE_LIMIT_AUTH / _CHAT / _EXAM).
"""
from slowapi import Limiter
from slowapi.util import get_remote_address

from app.core.config import settings

limiter = Limiter(
    key_func=get_remote_address,
    storage_uri=settings.REDIS_URL,
    swallow_errors=True,
    headers_enabled=True,
)
