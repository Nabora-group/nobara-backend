"""Application-wide rate limiting.

Limits are enforced by SlowAPI. The default storage is in-process memory,
which is appropriate for the current single-instance Render deployment. Set
``RATE_LIMIT_STORAGE_URI`` to a Redis URL (and install Redis support) before
running multiple instances.
"""

from fastapi import Request
from fastapi.responses import JSONResponse
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded

from nabora_crm.core.config import settings

# Endpoint policies shared by the routers and the feature documentation.
LOGIN_LIMIT = "10/minute;100/hour"
REFRESH_LIMIT = "60/minute"
FORGOT_PASSWORD_LIMIT = "10/hour"
RESET_PASSWORD_LIMIT = "10/hour"
OTP_REQUEST_LIMIT = "5/minute;20/hour"
OTP_LOGIN_LIMIT = "10/minute;50/hour"
CONTACT_MESSAGE_LIMIT = "5/minute;20/hour"
INVITATION_ACCEPT_LIMIT = "10/hour"
PUBLIC_POSTS_LIMIT = "120/minute"
UPLOAD_LIMIT = "20/minute"

RATE_LIMIT_EXCEEDED_DETAIL = "Too many requests. Please try again later."


def get_client_ip(request: Request) -> str:
    """Return the client IP, using the first forwarded hop when configured."""
    if settings.RATE_LIMIT_TRUST_X_FORWARDED_FOR:
        forwarded_for = request.headers.get("x-forwarded-for")
        if forwarded_for:
            first_hop = forwarded_for.split(",", 1)[0].strip()
            if first_hop:
                return first_hop
    if request.client is not None:
        return request.client.host
    return "unknown"


limiter = Limiter(
    key_func=get_client_ip,
    storage_uri=settings.RATE_LIMIT_STORAGE_URI,
    headers_enabled=True,
    enabled=settings.RATE_LIMIT_ENABLED,
)


def rate_limit_exceeded_handler(
    request: Request,
    _exc: RateLimitExceeded,
) -> JSONResponse:
    """Return a consistent 429 response with rate-limit headers."""
    response = JSONResponse(
        status_code=429,
        content={"detail": RATE_LIMIT_EXCEEDED_DETAIL},
    )
    return request.app.state.limiter._inject_headers(
        response,
        request.state.view_rate_limit,
    )
