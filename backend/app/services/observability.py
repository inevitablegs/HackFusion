"""Langfuse tracing, wired in but off by default.

Tracing turns on only when LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY are set.
Without keys, every helper here is a no-op and nothing leaves the machine.

Privacy: spans never capture raw function arguments (they include DB sessions and
citizen details). Each agent records a small structured output instead (decision,
rule, confidence, retrieved case IDs, tool results), with phone numbers and e-mail
addresses removed. One citizen grievance = one trace, made public so judges can
open the link.
"""

import contextlib
import functools
import logging
import os
import re
from collections.abc import Callable
from typing import Any

from app.config import get_settings

log = logging.getLogger(__name__)

try:  # The SDK is optional at runtime.
    from langfuse import get_client as _get_client
    from langfuse import observe as _observe
    from langfuse import propagate_attributes as _propagate
except Exception:  # pragma: no cover
    _observe = _get_client = _propagate = None


def enabled() -> bool:
    s = get_settings()
    return bool(_observe and s.langfuse_public_key and s.langfuse_secret_key)


def _export_env() -> None:
    s = get_settings()
    os.environ.setdefault("LANGFUSE_PUBLIC_KEY", s.langfuse_public_key or "")
    os.environ.setdefault("LANGFUSE_SECRET_KEY", s.langfuse_secret_key or "")
    os.environ.setdefault("LANGFUSE_HOST", s.langfuse_host)
    os.environ.setdefault("LANGFUSE_BASE_URL", s.langfuse_host)


if enabled():
    _export_env()
    log.info("Langfuse tracing enabled (%s)", get_settings().langfuse_host)

_PHONE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{9}(?!\d)")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")


def scrub(value: Any) -> Any:
    """Remove phone numbers and e-mail addresses from strings inside a structure."""
    if isinstance(value, str):
        return _EMAIL.sub("[email]", _PHONE.sub("[phone]", value))
    if isinstance(value, dict):
        return {k: scrub(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [scrub(v) for v in value]
    return value


def observe(name: str | None = None, *, as_type: str | None = None,
            record: Callable[[Any], Any] | None = None) -> Callable:
    """Decorator: a Langfuse observation when tracing is on, otherwise the function unchanged.

    `record(result)` returns what to store as the observation's output.
    """

    def deco(fn: Callable) -> Callable:
        if not enabled():
            return fn
        kwargs = {"name": name or fn.__name__, "capture_input": False, "capture_output": False}
        if as_type:
            kwargs["as_type"] = as_type

        @functools.wraps(fn)
        def wrapper(*args, **kw):
            result = fn(*args, **kw)
            if record is not None:
                try:
                    update(output=record(result))
                except Exception:  # pragma: no cover - tracing must never break the app
                    log.debug("trace record failed", exc_info=True)
            return result

        return _observe(**kwargs)(wrapper)

    return deco


def update(*, input: Any = None, output: Any = None, metadata: Any = None) -> None:
    """Attach structured, scrubbed data to the current observation."""
    if not enabled():
        return
    try:
        c = _get_client()
        values = {k: scrub(v) for k, v in (("input", input), ("output", output), ("metadata", metadata)) if v is not None}
        c.update_current_span(**values)
    except Exception:  # pragma: no cover
        log.debug("trace update failed", exc_info=True)


def trace_attributes(*, name: str, session_id: str | None = None, tags: list[str] | None = None,
                     metadata: dict | None = None):
    """Context manager naming the trace and grouping a citizen's turns into one session."""
    if not enabled() or _propagate is None:
        return contextlib.nullcontext()
    return _propagate(trace_name=name, session_id=session_id, tags=tags,
                      metadata={k: str(v) for k, v in (metadata or {}).items()})


def publish_current_trace() -> str | None:
    """Make the current trace public and return its URL (for judges), or None."""
    if not enabled():
        return None
    try:
        c = _get_client()
        c.set_current_trace_as_public()
        return c.get_trace_url()
    except Exception:  # pragma: no cover
        log.warning("Langfuse trace publish failed", exc_info=True)
        return None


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
