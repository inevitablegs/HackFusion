"""Officer sign-in: signed bearer tokens (stdlib HMAC), no extra dependencies.

- Officer accounts come from OFFICER_ACCOUNTS ("name:password,name2:password2").
  The default demo account is reported by /api/health so it is never mistaken for a real setup.
- Tokens are "<base64 payload>.<base64 HMAC-SHA256>", payload = {"sub", "exp"}. The key is
  SECRET_KEY, or a random per-process key when unset (tokens then end when the API restarts).
- Citizens never sign in: they use unguessable chat session IDs and grievance IDs, and the
  citizen endpoints only allow confirm/dispute.
- Failed sign-ins are rate limited per client address.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from collections import defaultdict, deque
from contextvars import ContextVar
from typing import Literal

from fastapi import Depends, Header, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import get_settings

Role = Literal["public", "officer"]

DEMO_ACCOUNTS = "officer:officer-demo"
_RUNTIME_KEY = secrets.token_bytes(32)
_FAILED: dict[str, deque[float]] = defaultdict(deque)
# The officer signed in for the current request: the audit log records this name, not whatever
# actor_ref the client sent. Set by an async dependency, so it is visible in the sync endpoint.
signed_in: ContextVar[str | None] = ContextVar("signed_in", default=None)
FAIL_LIMIT, FAIL_WINDOW = 5, 300.0


def _key() -> bytes:
    s = get_settings().secret_key
    return s.encode() if s else _RUNTIME_KEY


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def accounts() -> dict[str, str]:
    raw = get_settings().officer_accounts or ""
    out = {}
    for item in raw.split(","):
        name, sep, pw = item.strip().partition(":")
        if sep and name and pw:
            out[name.strip()] = pw.strip()
    return out


def using_demo_accounts() -> bool:
    return (get_settings().officer_accounts or "") == DEMO_ACCOUNTS


def issue_token(username: str) -> tuple[str, int]:
    exp = int(time.time() + get_settings().token_hours * 3600)
    payload = _b64(json.dumps({"sub": username, "exp": exp}, separators=(",", ":")).encode())
    sig = _b64(hmac.new(_key(), payload.encode(), hashlib.sha256).digest())
    return f"{payload}.{sig}", exp


def verify_token(token: str) -> str | None:
    try:
        payload, sig = token.split(".", 1)
        good = _b64(hmac.new(_key(), payload.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, good):
            return None
        data = json.loads(_unb64(payload))
        if data.get("exp", 0) < time.time() or data.get("sub") not in accounts():
            return None
        return data["sub"]
    except (ValueError, json.JSONDecodeError, UnicodeDecodeError):
        return None


def check_login(client: str, username: str, password: str) -> bool:
    """Constant-time password check with a per-client limit on failures (429 when exceeded)."""
    now = time.time()
    fails = _FAILED[client]
    while fails and now - fails[0] > FAIL_WINDOW:
        fails.popleft()
    if len(fails) >= FAIL_LIMIT:
        raise HTTPException(429, "Too many failed sign-ins. Try again in a few minutes.")
    expected = accounts().get(username)
    ok = expected is not None and hmac.compare_digest(password.encode(), expected.encode())
    if not ok:
        fails.append(now)
    return ok


# Shows an "Authorize" button in /docs; a missing or malformed header simply means "not signed in".
_bearer = HTTPBearer(auto_error=False, description="Officer token from POST /api/auth/login")


async def current_officer(cred: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> str | None:
    name = verify_token(cred.credentials) if cred and cred.credentials else None
    signed_in.set(name)
    return name


def current_role(officer: str | None = Depends(current_officer)) -> Role:
    return "officer" if officer else "public"


def require_officer(officer: str | None = Depends(current_officer)) -> str:
    if not officer:
        raise HTTPException(401, "Officer sign-in required.", headers={"WWW-Authenticate": "Bearer"})
    return officer


def officer_or_department(
    officer: str | None = Depends(current_officer),
    x_department_key: str | None = Header(default=None, description="Department system key (DEPARTMENT_CALLBACK_KEY)"),
) -> str:
    """Officers, or a department system (n8n) holding DEPARTMENT_CALLBACK_KEY."""
    if officer:
        return f"officer:{officer}"
    key = get_settings().department_callback_key
    if key and x_department_key and hmac.compare_digest(key.encode(), x_department_key.encode()):
        return "department"
    raise HTTPException(401, "Officer sign-in or a department key required.", headers={"WWW-Authenticate": "Bearer"})


def client_address(request: Request) -> str:
    return request.client.host if request.client else "unknown"


_CHAT_HITS: dict[str, deque[float]] = defaultdict(deque)


def chat_rate_limit(request: Request) -> None:
    """Citizen chat: at most CHAT_RATE_PER_MINUTE messages per client address per minute."""
    limit = get_settings().chat_rate_per_minute
    if limit <= 0:
        return
    now, hits = time.time(), _CHAT_HITS[client_address(request)]
    while hits and now - hits[0] > 60:
        hits.popleft()
    if len(hits) >= limit:
        raise HTTPException(429, "Too many messages. Please wait a minute and try again.",
                            headers={"Retry-After": "60"})
    hits.append(now)
