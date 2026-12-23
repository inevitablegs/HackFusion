"""Mock department webhooks.

With WEBHOOK_BASE_URL unset, work orders are stored and marked LOGGED_ONLY: no
network call is made. With it set, the payload is POSTed to
{WEBHOOK_BASE_URL}/webhook/{MOCK-WEBHOOK-Dxxx}: either the built-in local receiver
(http://127.0.0.1:8010/api/mock-departments) or an n8n instance. A value containing
{webhook_id} is used as a template instead, so one fixed n8n webhook can serve every
department (the ID is in the payload too).
"""

import httpx

from app.config import get_settings


def url_for(base: str, webhook_id: str) -> str:
    if "{webhook_id}" in base:
        return base.replace("{webhook_id}", webhook_id)
    return f"{base.rstrip('/')}/webhook/{webhook_id}"


def dispatch(webhook_id: str, payload: dict) -> tuple[str, str | None]:
    base = get_settings().webhook_base_url
    if not base:
        return "LOGGED_ONLY", None
    try:
        r = httpx.post(url_for(base, webhook_id), json=payload, timeout=5.0)
        status = "DISPATCHED" if r.is_success else "DISPATCH_FAILED"
        return status, f"HTTP {r.status_code}"
    except httpx.HTTPError as e:
        return "DISPATCH_FAILED", type(e).__name__
