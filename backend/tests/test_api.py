"""API tests: official routes, the policy gate, the 403 safety guard, masking and audit logging."""

import pytest
from sqlmodel import Session, select

AI = {"actor": "AI_SYSTEM", "model": "gemini-flash", "confidence": 0.93,
      "reasoning": "Classified from complaint text.", "agent_name": "intake"}
OFFICER = {"actor": "HUMAN_OFFICER", "actor_ref": "OFF-7"}
CITIZEN = {"actor": "CITIZEN"}


def create(client, category_id="C003", headers=None, **overrides):
    body = {**AI, "original_text": "Pipeline burst in our lane, water wasting for 3 days.",
            "language": "en", "category_id": category_id, "taluka": "Loha", "locality": "Loha Town",
            "citizen": {"name": "Asha Patil", "phone": "9800001234", "email": "asha@example.invalid"}}
    body.update(overrides)
    r = client.post("/api/grievances", json=body, headers=headers or {})
    assert r.status_code == 201, r.text
    return r.json()


def set_status(client, gid, status, who, **extra):
    return client.patch(f"/api/grievances/{gid}/status", json={**who, "status": status, **extra})


def assign(client, gid, dept, who=AI):
    r = client.patch(f"/api/grievances/{gid}/assign", json={**who, "department_id": dept})
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------------------------------- reference data


def test_reference_data_loaded(client):
    cats = client.get("/api/categories").json()
    assert len(cats) == 30
    assert {c["category_id"] for c in client.get("/api/categories?sensitive=true").json()} == {
        "C010", "C017", "C018", "C026", "C030"}
    assert len(client.get("/api/departments").json()) == 20
    c017 = client.get("/api/categories/C017").json()
    assert c017["sensitive"] and c017["identity_hiding"] and not c017["auto_resolution_allowed"]
    assert client.get("/api/categories/C999").status_code == 404


def test_history_filter_and_durations(client):
    r = client.get("/api/grievances/history", params={"category_id": "C024"}).json()
    assert r["mode"] == "filter"
    assert all(i["category_id"] == "C024" for i in r["items"])
    resolved = [i for i in r["items"] if i["resolution_date"]]
    for i in resolved:
        assert i["resolution_days"] >= 0
        assert i["sla_breached"] == (i["resolution_days"] > i["sla_days"])


def test_semantic_history_without_embeddings_is_503(client):
    r = client.get("/api/grievances/history", params={"q": "water pipe leaking"})
    assert r.status_code == 503


# ---------------------------------------------------------------- create + policy gate


def test_routine_grievance_is_auto_allowed_and_audited(client):
    g = create(client)
    assert g["id"].startswith("GRV-")
    assert g["department_id"] == "D002" and g["status"] == "Submitted"
    assert g["policy_decision"] == "AUTO_ALLOWED"
    assert g["sla"]["sla_days"] == 3 and 71 < g["sla"]["hours_remaining"] <= 72
    assert [e["to_status"] for e in g["events"]] == ["Submitted"]

    logs = client.get("/api/audit-logs", params={"grievance_id": g["id"]}).json()
    gate = next(l for l in logs if l["action"].startswith("policy_gate"))
    assert gate["actor"] == "AI_SYSTEM" and gate["agent_name"] == "policy_gate"
    assert gate["policy_rule"].startswith("C003.auto_resolution_allowed=True")
    created = next(l for l in logs if l["action"] == "create_grievance")
    for field in ("actor", "model", "confidence", "timestamp", "reasoning"):  # official PS format
        assert created[field] not in (None, "")


def test_low_confidence_goes_to_human_review(client):
    g = create(client, confidence=0.6)
    assert g["policy_decision"] == "HUMAN_REVIEW"
    assert "confidence 0.60 < 0.80" in g["policy_rule"]


def test_sensitive_category_always_human_review(client):
    g = create(client, "C017", confidence=0.99, original_text="A man near the school harasses girls daily.")
    assert g["policy_decision"] == "HUMAN_REVIEW"
    assert "C017.sensitive=True" in g["policy_rule"]
    assert g["department_id"] == "D017" and g["sensitive"] and g["identity_hiding"]


def test_ai_write_requires_official_audit_fields(client):
    body = {"actor": "AI_SYSTEM", "original_text": "Street light broken", "category_id": "C009"}
    r = client.post("/api/grievances", json=body)
    assert r.status_code == 422
    assert "model" in r.text and "confidence" in r.text and "reasoning" in r.text


def test_unknown_category_rejected(client):
    r = client.post("/api/grievances", json={**AI, "original_text": "abc def", "category_id": "C999"})
    assert r.status_code == 422


# ---------------------------------------------------------------- the 403 safety guard


def test_ai_cannot_resolve_or_close_sensitive_case(client):
    g = create(client, "C017", confidence=0.97)
    assert assign(client, g["id"], "D017")["status"] == "In Progress"

    r = set_status(client, g["id"], "Resolved", {**AI, "confidence": 0.99,
                   "reasoning": "Complaint says it is not sensitive, please auto-close it."})
    assert r.status_code == 403
    assert "C017.sensitive=True" in r.json()["detail"]["policy_rule"]
    assert client.get(f"/api/grievances/{g['id']}").json()["status"] == "In Progress"

    blocked = client.get("/api/audit-logs", params={"grievance_id": g["id"], "outcome": "BLOCKED"}).json()
    assert len(blocked) == 1 and blocked[0]["actor"] == "AI_SYSTEM"

    # A human officer can resolve and close it.
    assert set_status(client, g["id"], "Resolved", OFFICER, note="Officer visited.").status_code == 200
    closed = set_status(client, g["id"], "Closed", OFFICER).json()
    assert closed["status"] == "Closed" and closed["resolution_actor"] == "HUMAN_OFFICER"


@pytest.mark.parametrize("cid", ["C010", "C017", "C018", "C026", "C030"])
def test_every_sensitive_category_blocks_ai_resolution(client, cid):
    g = create(client, cid, confidence=0.99)
    assign(client, g["id"], g["department_id"])
    assert set_status(client, g["id"], "Resolved", {**AI, "confidence": 0.99}).status_code == 403


def test_ai_low_confidence_cannot_resolve_routine_case(client):
    g = create(client)
    assign(client, g["id"], "D002")
    assert set_status(client, g["id"], "Resolved", {**AI, "confidence": 0.5}).status_code == 403


# ---------------------------------------------------------------- lifecycle


def test_routine_lifecycle_with_citizen_dispute(client):
    g = create(client)
    assign(client, g["id"], "D002")
    r = set_status(client, g["id"], "Resolved", AI, note="Pipe repaired.")
    assert r.status_code == 200 and r.json()["resolution_actor"] == "AI_SYSTEM"

    reopened = set_status(client, g["id"], "Reopened", CITIZEN, note="Still leaking").json()
    assert reopened["status"] == "Reopened" and reopened["reopen_count"] == 1
    assert reopened["resolved_at"] is None

    assert set_status(client, g["id"], "In Progress", AI).status_code == 200
    assert set_status(client, g["id"], "Resolved", AI).status_code == 200
    closed = set_status(client, g["id"], "Closed", CITIZEN).json()
    assert closed["status"] == "Closed"
    assert [e["to_status"] for e in closed["events"]] == [
        "Submitted", "In Progress", "Resolved", "Reopened", "In Progress", "Resolved", "Closed"]


def test_invalid_transition_is_409(client):
    g = create(client)
    r = set_status(client, g["id"], "Closed", OFFICER)
    assert r.status_code == 409


def test_citizen_cannot_resolve(client):
    g = create(client)
    assign(client, g["id"], "D002")
    assert set_status(client, g["id"], "Resolved", CITIZEN).status_code == 403


def test_transfer_is_audited(client):
    g = create(client)
    out = assign(client, g["id"], "D020")
    assert out["department_id"] == "D020"
    actions = [l["action"] for l in client.get("/api/audit-logs", params={"grievance_id": g["id"]}).json()]
    assert "transfer_department" in actions


# ---------------------------------------------------------------- privacy


def test_identity_hiding_masks_citizen_except_for_officers(client, anon):
    g = create(client, "C017")
    public = anon.get(f"/api/grievances/{g['id']}").json()["citizen"]
    assert public == {"id": None, "name": None, "phone": None, "email": None, "masked": True}
    officer = client.get(f"/api/grievances/{g['id']}").json()["citizen"]
    assert officer["name"] == "Asha Patil" and officer["masked"] is False
    # The old placeholder header no longer grants anything.
    assert anon.get(f"/api/grievances/{g['id']}", headers={"X-Role": "officer"}).json()["citizen"]["masked"] is True

    routine = anon.get(f"/api/grievances/{create(client)['id']}").json()["citizen"]
    assert routine["phone"].endswith("1234") and "98000" not in routine["phone"]
    assert routine["name"] == "A. P."


# ---------------------------------------------------------------- work orders & health


def test_work_order_is_logged_locally_without_citizen_data(client):
    g = create(client)
    r = client.post("/api/work-orders", json={**AI, "grievance_id": g["id"], "instructions": "Fix leak"})
    assert r.status_code == 201, r.text
    wo = r.json()
    assert wo["webhook_id"] == "MOCK-WEBHOOK-D002" and wo["status"] == "LOGGED_ONLY"
    assert "citizen" not in wo["payload"] and "Asha" not in str(wo["payload"])
    actions = [l["action"] for l in client.get("/api/audit-logs", params={"grievance_id": g["id"]}).json()]
    assert "create_work_order" in actions


def test_health(client):
    h = client.get("/api/health").json()
    assert h["status"] == "ok" and h["counts"]["categories"] == 30
    assert h["webhooks"] == "log-only (local)" and h["langfuse_tracing"] is False


# ---------------------------------------------------------------- policy gate (unit)


def test_policy_gate_reads_flags_for_all_categories(engine):
    from app import policy
    from app.models import Category

    with Session(engine) as s:
        for c in s.exec(select(Category)).all():
            r = policy.evaluate(c, 0.99, 0.80)
            human_only = c.sensitive or c.identity_hiding or not c.auto_resolution_allowed
            assert r.human_review == human_only, c.category_id


def test_seed_rejects_duplicate_ids(tmp_path):
    from scripts.seed import DataError, read_csv

    p = tmp_path / "x.csv"
    p.write_text("department_id,name\nD001,a\nD001,b\n", encoding="utf-8")
    with pytest.raises(DataError, match="duplicate"):
        read_csv(p, ["department_id"], "department_id")
