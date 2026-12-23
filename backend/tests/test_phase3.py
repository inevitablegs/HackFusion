"""Phase 3: SLA prediction and alerts, recurrence, insights, incident groups, webhooks, e-mail, traces."""

from datetime import timedelta

from sqlmodel import Session, select

from app.agents import sla
from app.config import get_settings
from app.db import utcnow
from app.llm import get_llm
from app.models import AuditLog, Grievance, HistoryCase
from tests.fakes import ROUTINE_ACTIONS, FakeLLM, intake_reply

AI = {"actor": "AI_SYSTEM", "model": "gemini-flash", "confidence": 0.93, "reasoning": "Classified.", "agent_name": "intake"}
OFFICER = {"actor": "HUMAN_OFFICER", "actor_ref": "OFF-7"}


def create(client, category_id="C003", taluka="Loha", locality="Ward 4", citizen=None, **extra):
    body = {**AI, "original_text": "Problem in our area for several days.", "language": "en",
            "category_id": category_id, "taluka": taluka, "locality": locality, **extra}
    if citizen:
        body["citizen"] = citizen
    r = client.post("/api/grievances", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def age(engine, gid, days):
    """Move a grievance's submission (and due date) back in time."""
    with Session(engine) as s:
        g = s.get(Grievance, gid)
        g.submitted_at -= timedelta(days=days)
        g.due_at -= timedelta(days=days)
        s.add(g)
        s.commit()


def alerts(client, **params):
    return client.get("/api/alerts", params={"status": "", **params}).json()


# ---------------------------------------------------------------- ⑦ prediction


def test_breach_risk_is_conditional_on_age():
    durations = [1, 2, 3, 4, 10]
    assert sla.breach_risk(durations, 3, 0) == (round(3 / 7, 3), 5)      # 2 of 5 breached, smoothed
    assert sla.breach_risk(durations, 3, 2.5) == (0.6, 3)                # only 3, 4 and 10 were still open
    assert sla.breach_risk(durations, 3, 4)[0] == 1.0                    # already past the SLA


def test_fresh_case_gets_a_risk_score_but_no_alert(client):
    g = create(client, "C016")
    r = client.post("/api/sla/scan").json()
    assert r["checked"] == 1 and r["raised"] == [] and not r["simulated"]
    risk = client.get(f"/api/grievances/{g['id']}").json()["breach_risk"]
    assert 0 < risk < 1


def test_at_risk_alert_escalates_before_the_deadline_once(client, engine):
    g = create(client, "C003")  # SLA 3 days
    client.patch(f"/api/grievances/{g['id']}/assign", json={**OFFICER, "department_id": "D002"})
    r = client.post("/api/sla/scan", params={"hours_ahead": 0.75 * 72}).json()
    assert [x["kind"] for x in r["raised"]] == ["AT_RISK"] and r["simulated"]
    (a,) = alerts(client, grievance_id=g["id"])
    assert a["simulated"] and a["details"]["hours_left"] > 0 and a["escalation_work_order_id"]
    wos = client.get("/api/work-orders", params={"grievance_id": g["id"]}).json()
    # Newest first: the routing work order, then the pre-emptive escalation on top.
    assert [w["kind"] for w in wos] == ["ESCALATION", "WORK_ORDER"] and "Pre-emptive" in wos[0]["payload"]["instructions"]
    with Session(engine) as s:
        row = s.exec(select(AuditLog).where(AuditLog.action == "sla_alert:AT_RISK")).one()
        assert row.actor == "AI_SYSTEM" and row.model == sla.MODEL and row.policy_rule == "SLA_SIMULATED"
    assert client.post("/api/sla/scan", params={"hours_ahead": 0.8 * 72}).json()["raised"] == []


def test_breached_case_is_escalated_and_priority_raised(client, engine):
    g = create(client, "C016")  # LOW priority, SLA 7 days
    age(engine, g["id"], 8)
    r = client.post("/api/sla/scan").json()
    assert {x["kind"] for x in r["raised"]} == {"BREACHED"}
    after = client.get(f"/api/grievances/{g['id']}").json()
    assert after["priority"] == "MEDIUM" and after["breach_risk"] == 1.0
    (a,) = alerts(client, kind="BREACHED")
    assert a["details"]["priority"] == "LOW -> MEDIUM" and a["escalation_work_order_id"]


def test_finished_cases_are_not_alerted(client, engine):
    g = create(client, "C003")
    client.patch(f"/api/grievances/{g['id']}/assign", json={**OFFICER, "department_id": "D002"})
    client.patch(f"/api/grievances/{g['id']}/status", json={**OFFICER, "status": "Resolved", "note": "Fixed"})
    age(engine, g["id"], 10)
    r = client.post("/api/sla/scan").json()
    assert r["checked"] == 0 and r["raised"] == [] and alerts(client) == []


def test_recurring_problem_at_one_place_raises_one_alert(client):
    ids = [create(client, "C006", taluka="Kinwat", locality="Gokunda")["id"] for _ in range(3)]
    create(client, "C006", taluka="Kinwat", locality="Elsewhere")
    raised = client.post("/api/sla/scan").json()["raised"]
    rec = [x for x in raised if x["kind"] == "RECURRENCE"]
    assert len(rec) == 1
    (a,) = alerts(client, kind="RECURRENCE")
    assert sorted(a["details"]["grievances"]) == sorted(ids) and "Gokunda" in a["message"]


def test_chronic_location_from_history(client, engine):
    """One new report at a place with 3 past cases of the same problem is already a recurrence."""
    with Session(engine) as s:
        template = s.exec(select(HistoryCase).where(HistoryCase.category_id == "C007")).first()
        extra = [HistoryCase(**{**template.model_dump(exclude={"embedding"}), "grievance_id": f"TEST-H{i}",
                                "broad_location_taluka": "Umri", "broad_location_locality": "Takli"}) for i in range(3)]
        s.add_all(extra)
        s.commit()
    try:
        create(client, "C007", taluka="Umri", locality="takli")
        raised = client.post("/api/sla/scan").json()["raised"]
        assert [x["kind"] for x in raised] == ["RECURRENCE"]
        (a,) = alerts(client)
        assert a["details"]["history_cases_here"] >= 3 and "past cases at this location" in a["message"]
    finally:
        with Session(engine) as s:
            for h in s.exec(select(HistoryCase).where(HistoryCase.grievance_id.startswith("TEST-H"))).all():
                s.delete(h)
            s.commit()


def test_officer_acknowledges_alert(client, engine):
    g = create(client, "C016")
    age(engine, g["id"], 8)
    client.post("/api/sla/scan")
    (a,) = client.get("/api/alerts").json()
    r = client.patch(f"/api/alerts/{a['id']}/ack", json={**OFFICER, "note": "Field team informed."})
    assert r.status_code == 200 and r.json()["status"] == "ACKNOWLEDGED" and r.json()["acknowledged_by"] == "officer:officer"  # the signed-in account, not the claimed ref
    assert client.patch(f"/api/alerts/{a['id']}/ack", json=OFFICER).status_code == 409
    assert client.patch(f"/api/alerts/{a['id']}/ack", json={**AI}).status_code == 422
    assert client.get("/api/alerts").json() == []


def test_insights(client, engine):
    g = create(client, "C016")
    age(engine, g["id"], 8)
    client.post("/api/sla/scan")
    ins = client.get("/api/insights").json()
    assert len(ins["departments"]) == 20
    top = ins["departments"][0]
    assert top["department_id"] == g["department_id"] and top["overdue"] == 1 and top["open_alerts"] == 1
    assert all(0 <= (d["history_breach_rate"] or 0) <= 1 for d in ins["departments"])


# ---------------------------------------------------------------- ④ incident groups


def test_incident_groups_merge_notify_and_resolve_together(client):
    cit = {"name": "R K", "phone": "9800000002"}
    a, b, c, d = (create(client, "C003", citizen=cit)["id"] for _ in range(4))
    link = lambda x, y: client.post(f"/api/grievances/{x}/link-incident", json={**OFFICER, "other_id": y})  # noqa: E731
    assert link(b, a).status_code == 200
    assert link(d, c).status_code == 200
    assert link(c, a).status_code == 200  # merges c's group (with d) into a's
    inc = client.get("/api/incidents").json()
    (group,) = inc["groups"]
    assert group["size"] == 4 and {m["id"] for m in group["members"]} == {a, b, c, d}
    for gid in (a, b, c, d):
        msgs = [n["message"] for n in client.get("/api/notifications", params={"grievance_id": gid}).json()]
        assert any(group["incident_group_id"] in m and gid in m for m in msgs)  # citizen language: mr

    r = client.post(f"/api/incidents/{group['incident_group_id']}/resolve", json={**OFFICER, "note": "Main line repaired."})
    assert r.status_code == 200 and {m["result"] for m in r.json()["members"]} == {"Resolved"}
    for gid in (a, b, c, d):
        g = client.get(f"/api/grievances/{gid}").json()
        assert g["status"] == "Resolved" and g["id"] == gid
        assert "Main line repaired." in client.get("/api/notifications", params={"grievance_id": gid}).json()[-1]["message"]


# ---------------------------------------------------------------- ⑥ channels


def test_webhook_reaches_builtin_receiver(client, monkeypatch):
    import app.services.webhooks as webhooks

    monkeypatch.setattr(get_settings(), "webhook_base_url", "http://testserver/api/mock-departments")
    monkeypatch.setattr(webhooks.httpx, "post",
                        lambda url, json, timeout: client.post(url.replace("http://testserver", ""), json=json))
    g = create(client, "C003")
    wo = client.post("/api/work-orders", json={**OFFICER, "grievance_id": g["id"]}).json()
    assert wo["status"] == "DISPATCHED" and wo["dispatch_response"] == "HTTP 200"
    (d,) = client.get("/api/mock-departments/deliveries", params={"work_order_id": wo["id"]}).json()
    assert d["webhook_id"] == "MOCK-WEBHOOK-D002" and "citizen" not in d["payload"]
    assert client.post("/api/mock-departments/webhook/NOPE", json={}).status_code == 404


def test_email_copy_and_simulated_whatsapp(client, monkeypatch):
    import app.services.notifications as notifications

    sent = []

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            assert (host, port) == ("mailpit.test", 1025)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def send_message(self, msg):
            sent.append(msg)

    monkeypatch.setattr(get_settings(), "smtp_host", "mailpit.test")
    monkeypatch.setattr(notifications.smtplib, "SMTP", FakeSMTP)
    g = create(client, "C003", citizen={"name": "Asha", "phone": "9800001234", "email": "asha@example.invalid"})
    client.patch(f"/api/grievances/{g['id']}/assign", json={**OFFICER, "department_id": "D002"})
    (n,) = client.get("/api/notifications", params={"grievance_id": g["id"]}).json()
    assert n["channel"] == "in_app,email,whatsapp(simulated)" and n["status"] == "SENT"
    assert sent[0]["To"] == "asha@example.invalid" and g["id"] in sent[0]["Subject"]


# ---------------------------------------------------------------- observability


def test_trace_shows_agent_handoffs(client):
    from app.main import app

    app.dependency_overrides[get_llm] = lambda: FakeLLM(intake=[intake_reply()], action=list(ROUTINE_ACTIONS))
    try:
        chat = client.post("/api/chat", json={"message": "Pipeline burst in Loha"}).json()
        gid = client.post(f"/api/chat/{chat['session_id']}/confirm", json={}).json()["grievance"]["id"]
    finally:
        app.dependency_overrides.pop(get_llm, None)
    t = client.get(f"/api/grievances/{gid}/trace").json()
    actions = [s["action"] for s in t["steps"]]
    assert actions[0] == "intake_turn" and t["steps"][0]["target"] == chat["session_id"]
    for a in ("create_grievance", "policy_gate:AUTO_ALLOWED", "set_priority", "assign_department",
              "create_work_order", "notify_citizen"):
        assert a in actions
    assert t["trace_url"] is None  # Langfuse is off in tests
    assert all(s["at"] for s in t["steps"]) and utcnow()


def test_alerts_close_when_case_is_resolved(client, engine):
    g = create(client, "C016")
    age(engine, g["id"], 8)
    client.post("/api/sla/scan")
    assert len(client.get("/api/alerts").json()) == 1
    client.patch(f"/api/grievances/{g['id']}/assign", json={**OFFICER, "department_id": g["department_id"]})
    client.patch(f"/api/grievances/{g['id']}/status", json={**OFFICER, "status": "Resolved", "note": "Done"})
    client.post("/api/sla/scan")
    assert client.get("/api/alerts").json() == []
    assert [a["status"] for a in alerts(client)] == ["RESOLVED"]


def test_linked_reports_share_one_escalation(client, engine):
    a, b = (create(client, "C016", locality=f"L{i}")["id"] for i in range(2))
    client.post(f"/api/grievances/{b}/link-incident", json={**OFFICER, "other_id": a})
    for gid in (a, b):
        age(engine, gid, 8)
    raised = client.post("/api/sla/scan").json()["raised"]
    assert [x["kind"] for x in raised] == ["BREACHED"]
    (al,) = alerts(client)
    assert al["message"].startswith("INC-")
