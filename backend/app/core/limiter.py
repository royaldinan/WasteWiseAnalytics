"""
Shared rate limiter instance.

Split out from main.py specifically so route files can apply per-route
limits (e.g. simulator.py's tighter RATE_LIMIT_SIMULATOR) via
`from app.core.limiter import limiter` without creating a circular import
— main.py imports the route modules to mount their routers, so the route
modules cannot import the limiter back from main.py.
"""
from __future__ import annotations

from slowapi import Limiter
from slowapi.util import get_remote_address

from app.core.config import get_settings

settings = get_settings()

limiter = Limiter(key_func=get_remote_address, default_limits=[settings.RATE_LIMIT_DEFAULT])
