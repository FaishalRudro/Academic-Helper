from starlette.middleware.base import BaseHTTPMiddleware
from fastapi import Request

from app.core.config import settings


class CustomMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        # slowapi's @limiter.limit(...) decorator reads request.state.view_rate_limit
        # after its own check, but if the check's Redis call fails outright (not just
        # "over limit" — e.g. Redis is down), swallow_errors=True swallows the error
        # *before* that attribute ever gets set, and slowapi crashes with an
        # AttributeError instead of failing open. Pre-seeding it here means a Redis
        # outage degrades to "no rate limiting", not "500 on every limited endpoint".
        request.state.view_rate_limit = None
        response = await call_next(request)
        response.headers["X-Custom-Header"] = "Bangladesh-Educational-Advisor-V2"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Content-Security-Policy"] = "default-src 'self'"
        if settings.ENVIRONMENT == "production":
            response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
        return response
