"""Rate limiting (SPEC §9) using slowapi, keyed by client IP.

The limit string comes from settings (LOGIN_RATE_LIMIT, e.g. "10/minute"), read on
every request so tests can change it.
"""

from slowapi import Limiter
from slowapi.util import get_remote_address

from app.core.config import get_settings

limiter = Limiter(key_func=get_remote_address)


def login_limit() -> str:
    return get_settings().login_rate_limit
