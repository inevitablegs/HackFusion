"""Workflow automation: every route / resolve / escalate reaches the department by webhook."""

import json
from pathlib import Path

import httpx
import pytest
from sqlmodel import Session, select

from app.config import get_settings
from app.models import AuditLog
from app.services import webhooks
from tests.fakes import ROUTINE_ACTIONS
from tests.test_agents import file_via_chat, use_llm  # noqa: F401  (fixture)
from tests.test_api import CITIZEN, OFFICER, assign, create, set_status

N8N_FILE = Path(__file__).resolve().parents[2] / "n8n" / "department-workflow.json"


def work_orders(client, gid):
    return client.get("/api/work-orders", params={"grievance_id": gid}).json()  # newest first


def kinds(client, gid):
    return [w["kind"] for w in reversed(work_orders(client, gid))]  # oldest first


@pytest.fixture
def receiver(client, monkeypatch):
    """Send webhooks to the built-in receiver; `receiver.fail = True` makes sends fail."""
    class State:
        fail = False

    def post(url, json, timeout):
        if State.fail:
            raise httpx.ConnectError("department system down")
        return client.post(url.replace("http://testserver", ""), json=json)

    monkeypatch.setattr(get_settings(), "webhook_base_url", "http://testserver/api/mock-departments")
    monkeypatch.setattr(webhooks.httpx, "post", post)
    return State


# ---------------------------------------------------------------- routed


def test_officer_routing_sends_the_work_order(client):
    g = create(client, "C003")
    assign(client, g["id"], "D002", who=OFFICER)
    (wo,) = work_orders(client, g["id"])
    assert wo["kind"] == "WORK_ORDER" and wo["department_id"] == "D002"
    assert wo["payload"]["webhook_id"] == wo["webhook_id"] and "citizen" not in wo["payload"]
    assign(client, g["id"], "D002", who=OFFICER)  # same department again: nothing new
    assert len(work_orders(client, g["id"])) == 1


def test_critical_case_is_routed_as_an_escalation(client):
    g = create(client, "C010", priority="CRITICAL")
    assign(client, g["id"], "D009", who=OFFICER)
    assert kinds(client, g["id"]) == ["ESCALATION"]


def test_transfer_sends_a_work_order_to_the_new_department(client):
    g = create(client, "C003")
    assign(client, g["id"], "D002", who=OFFICER)
    assign(client, g["id"], "D001", who=OFFICER)
    assert [w["department_id"] for w in reversed(work_orders(client, g["id"]))] == ["D002", "D001"]


def test_action_agent_routing_sends_exactly_one_work_order(client, use_llm):  # noqa: F811
    out, _ = file_via_chat(client, use_llm, action=list(ROUTINE_ACTIONS))
    assert kinds(client, out["grievance"]["id"]) == ["WORK_ORDER"]


# ---------------------------------------------------------------- resolved / closed


def test_officer_resolve_and_close_notify_the_department(client):
    g = create(client, "C003")
    assign(client, g["id"], "D002", who=OFFICER)
    assert set_status(client, g["id"], "Resolved", OFFICER, note="Pipe replaced.").status_code == 200
    assert set_status(client, g["id"], "Closed", OFFICER, note="Verified.").status_code == 200
    assert kinds(client, g["id"]) == ["WORK_ORDER", "RESOLUTION_NOTICE", "RESOLUTION_NOTICE"]
    closed, resolved = [w for w in work_orders(client, g["id"]) if w["kind"] == "RESOLUTION_NOTICE"]
    assert resolved["payload"]["grievance_status"] == "Resolved" and resolved["payload"]["resolution_note"] == "Pipe replaced."
    assert closed["payload"]["grievance_status"] == "Closed" and closed["payload"]["finished_by"] == "HUMAN_OFFICER"
    # A notice is not work: it cannot be "completed".
    assert client.post(f"/api/work-orders/{closed['id']}/complete", json={}).status_code == 422


def test_department_completion_sends_no_notice_but_citizen_close_does(client, use_llm):  # noqa: F811
    out, _ = file_via_chat(client, use_llm, action=list(ROUTINE_ACTIONS))
    gid = out["grievance"]["id"]
    (wo,) = work_orders(client, gid)
    client.post(f"/api/work-orders/{wo['id']}/complete", json={"note": "Fixed."})
    assert kinds(client, gid) == ["WORK_ORDER"]  # the department reported it: nothing to tell it
    set_status(client, gid, "Closed", CITIZEN)
    notice = work_orders(client, gid)[0]
    assert notice["kind"] == "RESOLUTION_NOTICE" and notice["payload"]["finished_by"] == "CITIZEN"


# ---------------------------------------------------------------- escalated


def test_dispute_escalates_and_rerouting_does_not_double_send(client, use_llm):  # noqa: F811
    out, _ = file_via_chat(client, use_llm, action=list(ROUTINE_ACTIONS))
    gid = out["grievance"]["id"]
    client.post(f"/api/work-orders/{work_orders(client, gid)[0]['id']}/complete", json={"note": "Fixed."})
    set_status(client, gid, "Reopened", CITIZEN, note="Still leaking")
    assert kinds(client, gid) == ["WORK_ORDER", "ESCALATION"]
    assign(client, gid, out["grievance"]["department_id"], who=OFFICER)  # back to In Progress
    assert kinds(client, gid) == ["WORK_ORDER", "ESCALATION"]


def test_officer_reopen_then_route_sends_new_work(client):
    g = create(client, "C003")
    assign(client, g["id"], "D002", who=OFFICER)
    set_status(client, g["id"], "Resolved", OFFICER, note="Done.")
    set_status(client, g["id"], "Reopened", OFFICER, note="Inspection found it is not fixed.")
    assign(client, g["id"], "D002", who=OFFICER)
    assert kinds(client, g["id"]) == ["WORK_ORDER", "RESOLUTION_NOTICE", "WORK_ORDER"]


# ---------------------------------------------------------------- delivery & retry


def test_every_event_reaches_the_receiver(client, receiver):
    g = create(client, "C003")
    assign(client, g["id"], "D002", who=OFFICER)
    set_status(client, g["id"], "Resolved", OFFICER, note="Done.")
    deliveries = client.get("/api/mock-departments/deliveries", params={"webhook_id": "MOCK-WEBHOOK-D002"}).json()
    assert sorted(d["payload"]["kind"] for d in deliveries) == ["RESOLUTION_NOTICE", "WORK_ORDER"]
    assert all(w["status"] == "DISPATCHED" for w in work_orders(client, g["id"]))


def test_failed_send_is_retried_by_officer(client, anon, receiver):
    receiver.fail = True
    g = create(client, "C003")
    assign(client, g["id"], "D002", who=OFFICER)
    (wo,) = work_orders(client, g["id"])
    assert wo["status"] == "DISPATCH_FAILED" and wo["attempts"] == 1
    assert anon.post(f"/api/work-orders/{wo['id']}/retry").status_code == 401
    receiver.fail = False
    r = client.post(f"/api/work-orders/{wo['id']}/retry")
    assert r.status_code == 200 and r.json()["status"] == "DISPATCHED" and r.json()["attempts"] == 2
    assert client.post(f"/api/work-orders/{wo['id']}/retry").status_code == 409  # already delivered
    audit = client.get("/api/audit-logs", params={"grievance_id": g["id"], "action": "retry_dispatch"}).json()
    assert audit and "DISPATCHED" in audit[0]["reasoning"]


def test_scan_retries_a_failed_send_once(client, receiver):
    receiver.fail = True
    g = create(client, "C003")
    assign(client, g["id"], "D002", who=OFFICER)
    first = client.post("/api/sla/scan").json()["retried"]
    assert [x["attempts"] for x in first] == [2] and first[0]["status"] == "DISPATCH_FAILED"
    assert client.post("/api/sla/scan").json()["retried"] == []  # one automatic retry only
    assert client.post("/api/sla/scan", params={"hours_ahead": 1}).json()["retried"] == []
    assert client.get("/api/health").json()["failed_webhooks"] == 1


def test_url_template_puts_the_webhook_id_where_asked():
    assert webhooks.url_for("http://x/api/mock-departments", "MOCK-WEBHOOK-D002") == \
        "http://x/api/mock-departments/webhook/MOCK-WEBHOOK-D002"
    assert webhooks.url_for("http://n8n:5678/webhook/hackfusion-departments?dept={webhook_id}", "MOCK-WEBHOOK-D002") == \
        "http://n8n:5678/webhook/hackfusion-departments?dept=MOCK-WEBHOOK-D002"


# ---------------------------------------------------------------- department callback (n8n)


def test_department_key_reports_work_done(client, anon, engine, monkeypatch):
    g = create(client, "C003")
    assign(client, g["id"], "D002", who=OFFICER)
    (wo,) = work_orders(client, g["id"])
    url = f"/api/work-orders/{wo['id']}/complete"
    assert anon.post(url, json={}).status_code == 401  # no key configured: officers only
    monkeypatch.setattr(get_settings(), "department_callback_key", "dept-secret")
    assert anon.post(url, json={}, headers={"X-Department-Key": "wrong"}).status_code == 401
    r = anon.post(url, json={"note": "Joint replaced (n8n)."}, headers={"X-Department-Key": "dept-secret"})
    assert r.status_code == 200 and "Resolved" in r.json()["outcome"]
    with Session(engine) as s:
        row = s.exec(select(AuditLog).where(AuditLog.target_id == g["id"],
                                            AuditLog.action == "work_order_completed")).one()
    assert row.actor == "SYSTEM" and row.actor_ref == "D002"


# ---------------------------------------------------------------- n8n workflow file


def test_n8n_workflow_file_is_consistent():
    wf = json.loads(N8N_FILE.read_text(encoding="utf-8"))
    nodes = {n["name"]: n for n in wf["nodes"]}
    hook = next(n for n in wf["nodes"] if n["type"] == "n8n-nodes-base.webhook")
    assert hook["parameters"]["path"] == "hackfusion-departments" and hook["parameters"]["httpMethod"] == "POST"
    assert hook["parameters"]["responseMode"] == "responseNode"
    assert any(n["type"] == "n8n-nodes-base.respondToWebhook" for n in wf["nodes"])
    for src, out in wf["connections"].items():  # every connection names a real node
        assert src in nodes
        for branch in out["main"]:
            assert all(link["node"] in nodes for link in branch)
    callback = next(n for n in wf["nodes"] if n["type"] == "n8n-nodes-base.httpRequest")
    assert callback.get("disabled") is True  # automatic completion is opt-in
    assert "/api/work-orders/" in callback["parameters"]["url"]
    assert not wf.get("active")
