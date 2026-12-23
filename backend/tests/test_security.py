"""Security: officer sign-in, locked routes, rate limits, audit attribution, public views."""

import base64
import json
import time

import pytest
from sqlmodel import Session, select

from tests.test_api import CITIZEN, OFFICER, assign, create, set_status

OFFICER_ONLY = [
    ("GET", "/api/grievances"),
    ("POST", "/api/grievances"),
    ("GET", "/api/audit-logs"),
    ("GET", "/api/work-orders"),
    ("POST", "/api/work-orders"),
    ("POST", "/api/notifications"),
    ("GET", "/api/alerts"),
    ("GET", "/api/insights"),
    ("GET", "/api/incidents"),
    ("POST", "/api/sla/scan"),
    ("GET", "/api/mock-departments/deliveries"),
    ("GET", "/api/auth/me"),
]


@pytest.fixture(autouse=True)
def _reset_limits():
    from app import auth
    auth._FAILED.clear()
    auth._CHAT_HITS.clear()
    yield
    auth._FAILED.clear()
    auth._CHAT_HITS.clear()


@pytest.mark.parametrize("method,path", OFFICER_ONLY)
def test_officer_routes_need_sign_in(anon, method, path):
    r = anon.request(method, path, json={})
    assert r.status_code == 401, (path, r.status_code, r.text)
    assert r.headers.get("www-authenticate") == "Bearer"


def test_per_grievance_officer_routes_need_sign_in(client, anon):
    gid = create(client)["id"]
    for method, path in [("GET", f"/api/grievances/{gid}/trace"), ("PATCH", f"/api/grievances/{gid}/assign"),
                         ("POST", f"/api/grievances/{gid}/link-incident")]:
        assert anon.request(method, path, json={**OFFICER, "department_id": "D002", "other_id": gid}).status_code == 401


def test_placeholder_role_header_is_ignored(client, anon):
    gid = create(client, "C017")["id"]
    assert anon.get("/api/grievances", headers={"X-Role": "officer"}).status_code == 401
    assert anon.get(f"/api/grievances/{gid}", headers={"X-Role": "officer"}).json()["ai_details"] is None


def test_login_and_token(anon):
    assert anon.post("/api/auth/login", json={"username": "officer", "password": "wrong"}).status_code == 401
    assert anon.post("/api/auth/login", json={"username": "nobody", "password": "officer-demo"}).status_code == 401
    r = anon.post("/api/auth/login", json={"username": "second", "password": "second-pass"})
    assert r.status_code == 200
    token = r.json()["token"]
    me = anon.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).json()
    assert me["username"] == "second" and me["demo_account"] is False
    assert anon.get("/api/grievances", headers={"Authorization": f"Bearer {token}"}).status_code == 200


def test_tampered_and_expired_tokens_are_rejected(anon):
    from app import auth
    token = anon.post("/api/auth/login", json={"username": "officer", "password": "officer-demo"}).json()["token"]
    payload, sig = token.split(".")
    forged = base64.urlsafe_b64encode(json.dumps({"sub": "officer", "exp": int(time.time()) + 10**6}).encode()).rstrip(b"=").decode()
    for bad in (f"{forged}.{sig}", f"{payload}.{sig[:-2]}xx", "garbage", ""):
        assert anon.get("/api/auth/me", headers={"Authorization": f"Bearer {bad}"}).status_code == 401
    # Expired: sign a token whose expiry is in the past with the real key.
    import hashlib
    import hmac
    old = auth._b64(json.dumps({"sub": "officer", "exp": int(time.time()) - 5}, separators=(",", ":")).encode())
    sig_old = auth._b64(hmac.new(auth._key(), old.encode(), hashlib.sha256).digest())
    assert anon.get("/api/auth/me", headers={"Authorization": f"Bearer {old}.{sig_old}"}).status_code == 401


def test_failed_sign_ins_are_rate_limited(anon):
    for _ in range(5):
        assert anon.post("/api/auth/login", json={"username": "officer", "password": "x"}).status_code == 401
    r = anon.post("/api/auth/login", json={"username": "officer", "password": "officer-demo"})
    assert r.status_code == 429  # even the right password waits once the limit is hit


def test_citizen_can_confirm_or_dispute_without_sign_in(client, anon):
    g = create(client)
    assign(client, g["id"], "D002")
    assert set_status(client, g["id"], "Resolved", OFFICER, note="Fixed").status_code == 200
    r = set_status(anon, g["id"], "Reopened", CITIZEN, note="Still leaking")
    assert r.status_code == 200 and r.json()["status"] == "Reopened"


def test_only_citizen_actor_is_allowed_without_sign_in(client, anon):
    gid = create(client)["id"]
    for who in (OFFICER, {"actor": "AI_SYSTEM", "model": "m", "confidence": 0.99, "reasoning": "r"}, {"actor": "SYSTEM"}):
        r = set_status(anon, gid, "In Progress", who)
        assert r.status_code == 401, (who, r.text)


def test_audit_records_the_signed_in_officer(client, engine):
    from app.models import AuditLog
    gid = create(client)["id"]
    assign(client, gid, "D002", who={**OFFICER, "actor_ref": "SOMEONE-ELSE"})
    with Session(engine) as s:
        rows = s.exec(select(AuditLog).where(AuditLog.target_id == gid, AuditLog.actor == "HUMAN_OFFICER")).all()
    # The assignment and the work order it sent are both recorded under the signed-in account.
    assert {r.action for r in rows} == {"assign_department", "create_work_order"}
    assert {r.actor_ref for r in rows} == {"officer:officer"}


def test_chat_is_rate_limited(anon, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "chat_rate_per_minute", 3)
    codes = [anon.post("/api/chat", json={"message": "pipeline leaking in Loha"}).status_code for _ in range(4)]
    assert 429 not in codes[:3] and codes[3] == 429


def test_public_views_hide_personal_and_ai_details(client, anon):
    g = create(client)  # routine case with name, phone, email
    pub = anon.get(f"/api/grievances/{g['id']}").json()
    assert pub["ai_details"] is None
    blob = json.dumps(pub)
    assert "9800001234" not in blob and "asha@example.invalid" not in blob and "Asha Patil" not in blob
    notes = json.dumps(anon.get("/api/notifications", params={"grievance_id": g["id"]}).json())
    assert "9800001234" not in notes and "asha@example.invalid" not in notes


def test_health_reports_demo_sign_in_state(anon):
    assert anon.get("/api/health").json()["officer_sign_in"] == "configured"  # tests set their own accounts
