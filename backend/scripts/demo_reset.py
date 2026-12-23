"""Reset the demo database to a clean, known starting state for the walkthrough video.

    python -m scripts.demo_reset --yes

Clears every live record (grievances, chats, work orders, alerts, notifications, audit logs) in the
configured DATABASE_URL, keeps the reference data and the embedded history, then seeds:

- 2 earlier reports of missed garbage collection in Gokunda, Kinwat (In Progress): the third one,
  filed live in the video, is suggested as a duplicate.
- 1 irregular-water-supply case in Ardhapur that has used 75% of its SLA: "Run now" on the officer
  console raises an AT_RISK alert and sends an escalation.
- 1 streetlight case in Bhokar already Resolved by an officer: the citizen can confirm or dispute it.

All seeded data is synthetic. The demo script itself is in DEMO.md at the project root.
"""

from __future__ import annotations

import argparse
from datetime import timedelta

from sqlalchemy import text
from sqlmodel import Session, select

from app.db import SEQUENCES, engine, init_db, utcnow
from app.models import Grievance, GrievanceEvent
from app.routers.grievances import assign_grievance, change_status, create_grievance
from app.schemas import AssignIn, CitizenIn, GrievanceCreate, StatusIn

AI = {"actor": "AI_SYSTEM", "model": "demo:seed", "agent_name": "intake",
      "reasoning": "Seeded for the demo walkthrough (synthetic)."}
OFFICER = {"actor": "HUMAN_OFFICER", "actor_ref": "OFF-DEMO"}

SEED = [
    dict(key="garbage-1", days_ago=0.4, category_id="C006", taluka="Kinwat", locality="Gokunda", language="mr",
         original_text="गोकुंदा येथे आठवडाभर कचरा उचलला गेला नाही, संपूर्ण गल्लीत दुर्गंधी आहे.",
         description_en="Garbage has not been collected for a week in Gokunda, Kinwat; the whole lane smells.",
         urgency="medium", sentiment="frustrated", confidence=0.91, citizen=("Demo Citizen A", "9800000101")),
    dict(key="garbage-2", days_ago=0.2, category_id="C006", taluka="Kinwat", locality="Gokunda", language="hi",
         original_text="गोकुंदा, किनवट में एक हफ्ते से कचरा नहीं उठाया गया, बदबू फैल रही है।",
         description_en="Garbage not collected for a week in Gokunda, Kinwat; bad smell spreading.",
         urgency="medium", sentiment="frustrated", confidence=0.9, citizen=("Demo Citizen B", "9800000102")),
    dict(key="water-at-risk", sla_fraction=0.75, category_id="C004", taluka="Ardhapur", locality="Malegaon",
         language="mr", original_text="मालेगाव येथे आठ दिवसांतून एकदाच पाणी येते.",
         description_en="Water supply comes only once in eight days in Malegaon, Ardhapur.",
         urgency="high", sentiment="frustrated", confidence=0.88, citizen=("Demo Citizen C", "9800000103")),
    dict(key="streetlight-resolved", days_ago=3.0, category_id="C009", taluka="Bhokar", locality="Bhokar Town",
         language="en", original_text="Streetlights on the Bhokar bus stand road have been off for two weeks.",
         description_en="Streetlights on the Bhokar bus stand road have been off for two weeks.",
         urgency="medium", sentiment="calm", confidence=0.93, citizen=("Demo Citizen D", "9800000104"),
         resolve="Lights repaired and tested by the electricity team (demo)."),
]

OPERATIONAL = ("audit_logs, grievance_events, work_orders, notifications, chat_sessions, sla_alerts, "
               "webhook_deliveries, grievances, citizens")


def reset(session: Session) -> None:
    session.exec(text(f"TRUNCATE {OPERATIONAL} RESTART IDENTITY CASCADE"))
    # Fresh, readable IDs for the video (GRV-2026-00001 ...).
    for seq in SEQUENCES:
        session.exec(text(f"ALTER SEQUENCE IF EXISTS {seq} RESTART WITH 1"))
    session.commit()


def _backdate(session: Session, gid: str, when) -> None:
    g = session.get(Grievance, gid)
    sla = g.due_at - g.submitted_at
    g.submitted_at, g.due_at = when, when + sla
    session.add(g)
    for ev in session.exec(select(GrievanceEvent).where(GrievanceEvent.grievance_id == gid)).all():
        ev.created_at = when
        session.add(ev)
    session.commit()


def seed(session: Session) -> dict[str, str]:
    ids = {}
    for s in SEED:
        name, phone = s["citizen"]
        g = create_grievance(GrievanceCreate(
            **AI, confidence=s["confidence"], original_text=s["original_text"], language=s["language"],
            description_en=s["description_en"], category_id=s["category_id"], taluka=s["taluka"],
            locality=s["locality"], urgency=s["urgency"], sentiment=s["sentiment"],
            citizen=CitizenIn(name=name, phone=phone, preferred_language=s["language"]),
        ), x_role="officer", session=session)
        gid = ids[s["key"]] = g.id
        row = session.get(Grievance, gid)
        if "sla_fraction" in s:
            when = utcnow() - (row.due_at - row.submitted_at) * s["sla_fraction"]
        else:
            when = utcnow() - timedelta(days=s["days_ago"])
        _backdate(session, gid, when)
        assign_grievance(gid, AssignIn(**OFFICER, department_id=row.department_id,
                                       reasoning="Demo seed: routed to the responsible department."),
                         x_role="officer", session=session)
        if s.get("resolve"):
            change_status(gid, StatusIn(**OFFICER, status="Resolved", note=s["resolve"]), x_role="officer",
                          session=session)
    return ids


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--yes", action="store_true", help="really delete all live records in DATABASE_URL")
    args = ap.parse_args()
    from app.config import get_settings
    url = get_settings().database_url
    if not args.yes:
        print(f"This deletes every grievance, chat, alert and audit log in {url.split('@')[-1]}.")
        print("Run again with --yes to continue.")
        return 2
    init_db(engine)
    with Session(engine) as session:
        reset(session)
        ids = seed(session)
    print("Demo database ready:")
    for k, v in ids.items():
        print(f"  {v}  {k}")
    print("Next: follow DEMO.md (officer sign-in: see OFFICER_ACCOUNTS).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
