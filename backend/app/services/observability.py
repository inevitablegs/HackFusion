"""Langfuse tracing, wired in but off by default.

Tracing turns on only when LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY are set.
Without keys, `observe` is a no-op and nothing leaves the machine.
"""

import logging
import os
from collections.abc import Callable

from app.config import get_settings

log = logging.getLogger(__name__)

try:  # The SDK is optional at runtime.
    from langfuse import get_client as _get_client
    from langfuse import observe as _observe
except Exception:  # pragma: no cover
    _observe = None
    _get_client = None


def enabled() -> bool:
    s = get_settings()
    return bool(_observe and s.langfuse_public_key and s.langfuse_secret_key)


def _export_env() -> None:
    s = get_settings()
    os.environ.setdefault("LANGFUSE_PUBLIC_KEY", s.langfuse_public_key or "")
    os.environ.setdefault("LANGFUSE_SECRET_KEY", s.langfuse_secret_key or "")
    os.environ.setdefault("LANGFUSE_HOST", s.langfuse_host)


if enabled():
    _export_env()
    log.info("Langfuse tracing enabled (%s)", get_settings().langfuse_host)


def observe(name: str | None = None, **kwargs) -> Callable:
    """Decorator: a Langfuse span when tracing is on, otherwise returns the function unchanged."""

    def deco(fn: Callable) -> Callable:
        if not enabled():
            return fn
        return _observe(name=name or fn.__name__, **kwargs)(fn)

    return deco


def current_trace_id() -> str | None:
    if not enabled():
        return None
    try:
        return _get_client().get_current_trace_id()
    except Exception:  # pragma: no cover - SDK version differences
        return None


def flush() -> None:
    if enabled():
        try:
            _get_client().flush()
        except Exception:  # pragma: no cover
            log.warning("Langfuse flush failed", exc_info=True)
