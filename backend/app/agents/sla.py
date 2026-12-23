"""⑦ SLA / predictive agent: warn before a deadline is missed, and spot recurring problems.

Runs on a timer (SLA_SCAN_MINUTES) and on demand (POST /api/sla/scan). No LLM: the
numbers come from the Mock Grievance History, so every alert can be explained.

Breach risk, for an open case of category C that has been open for t days:

    risk = P(duration > SLA | duration >= t)

estimated from past resolved cases of the same category (and taluka, when there are
enough), with +1/+2 smoothing, plus a small queue-load adjustment for departments
with many open cases. Conditioning on t is what makes it predictive: a case that is
already old is compared only with past cases that were also still open at that age.

Alerts (one per case and kind, never repeated; linked reports of one incident share
one alert and one escalation; alerts close by themselves when their case is resolved):
- AT_RISK   elapsed >= 50% of the SLA and risk >= 0.6, or elapsed >= 70% of the SLA
            -> ESCALATION work order to the department, before the deadline
- BREACHED  past the due date -> escalation and priority raised one level
- RECURRENCE 3+ reports of the same problem at the same place in 30 days, or a
            location with 3+ past cases of it in the history (chronic issue)

The SLA values are the demo values from the Category Master.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func
from sqlmodel import Session, select

from app import audit
from app.agents import triage
from app.db import utcnow
from app.models import Category, Grievance, HistoryCase, SlaAlert
from app.schemas import ActorFields
from app.services import observability, work_orders

log = logging.getLogger(__name__)

MODEL = "stats:sla_survival_v1"
OPEN = ("Submitted", "In Progress", "Reopened")
RISK_ALERT = 0.6
WARN_FRACTION = 0.5      # with risk >= 0.6
DEADLINE_FRACTION = 0.7  # regardless of risk
MIN_LOCAL_SAMPLES = 8    # use taluka-level history only with at least this many cases
RECURRENCE_WINDOW = timedelta(days=30)
RECURRENCE_COUNT = 3


@dataclass
class History:
    by_category: dict[str, list[int]]
    by_category_taluka: dict[tuple[str, str], list[int]]
    chronic: dict[tuple[str, str, str], int]  # (subcategory, taluka, locality) -> past cases


def load_history(session: Session) -> History:
    by_cat: dict[str, list[int]] = defaultdict(list)
    by_cat_tal: dict[tuple[str, str], list[int]] = defaultdict(list)
    chronic: dict[tuple[str, str, str], int] = defaultdict(int)
    for h in session.exec(select(HistoryCase)).all():
        chronic[(h.subcategory, h.broad_location_taluka, h.broad_location_locality.lower())] += 1
        if h.resolution_date:
            d = (h.resolution_date - h.submission_date).days
            by_cat[h.category_id].append(d)
            by_cat_tal[(h.category_id, h.broad_location_taluka)].append(d)
    return History(by_cat, by_cat_tal, chronic)


def breach_risk(durations: list[int], sla_days: int, elapsed_days: float) -> tuple[float, int]:
    """P(duration > SLA | duration >= elapsed), smoothed. Returns (risk, cases compared)."""
    if elapsed_days > sla_days:
        return 1.0, len(durations)
    still_open = [d for d in durations if d >= elapsed_days]
    breached = sum(1 for d in still_open if d > sla_days)
    return round((breached + 1) / (len(still_open) + 2), 3), len(still_open)


def assess(session: Session, hist: History, g: Grievance, cat: Category, now: datetime, dept_load: int) -> dict:
    elapsed_days = (now - g.submitted_at).total_seconds() / 86400
    local = hist.by_category_taluka.get((g.category_id, g.taluka or ""), [])
    durations, basis = (local, f"{g.category_id} in {g.taluka}") if len(local) >= MIN_LOCAL_SAMPLES \
        else (hist.by_category.get(g.category_id, []), f"all {g.category_id} cases")
    risk, compared = breach_risk(durations, cat.sla_days, elapsed_days)
    load_adj = round(min(0.15, 0.03 * max(0, dept_load - 3)), 3)
    risk = round(min(1.0, risk + load_adj), 3)
    return {
        "risk": risk, "elapsed_days": round(elapsed_days, 2), "sla_days": cat.sla_days,
        "elapsed_fraction": round(elapsed_days / cat.sla_days, 2) if cat.sla_days else 1.0,
        "hours_left": round((g.due_at - now).total_seconds() / 3600, 1),
        "basis": basis, "compared_cases": compared, "department_open_cases": dept_load, "load_adjustment": load_adj,
    }


def _actor(reasoning: str, confidence: float) -> ActorFields:
    return ActorFields(actor="AI_SYSTEM", model=MODEL, confidence=confidence, reasoning=reasoning, agent_name="sla_predictor")


def _raise(session: Session, key: str, kind: str, g: Grievance, risk: float | None, message: str,
           details: dict, simulated: bool, escalate: bool) -> SlaAlert | None:
    if session.exec(select(SlaAlert.id).where(SlaAlert.key == key)).first():
        return None
    who = _actor(message, risk if risk is not None else 1.0)
    alert = SlaAlert(key=key, kind=kind, grievance_id=g.id, department_id=g.department_id, risk=risk,
                     message=message, details=details, simulated=simulated)
    if escalate and g.status != "Closed":
        wo = work_orders.create(session, g, who, kind="ESCALATION", instructions=f"Pre-emptive escalation: {message}")
        alert.escalation_work_order_id = wo.id
    session.add(alert)
    audit.record(session, who, f"sla_alert:{kind}", g.id, policy_rule="SLA_SIMULATED" if simulated else None)
    return alert


def _recurrence(session: Session, hist: History, g: Grievance, cat: Category, now: datetime, simulated: bool) -> SlaAlert | None:
    if not g.taluka:
        return None
    loc = (g.locality or "").strip().lower()
    q = select(Grievance).where(Grievance.category_id == g.category_id, Grievance.taluka == g.taluka,
                                Grievance.submitted_at >= now - RECURRENCE_WINDOW)
    if loc:
        q = q.where(func.lower(Grievance.locality) == loc)
    recent = session.exec(q.order_by(Grievance.submitted_at)).all()
    past = hist.chronic.get((cat.subcategory, g.taluka, loc), 0) if loc else 0
    if len(recent) < RECURRENCE_COUNT and past < RECURRENCE_COUNT:
        return None
    where = f"{g.locality}, {g.taluka}" if loc else g.taluka
    parts = []
    if len(recent) >= RECURRENCE_COUNT:
        parts.append(f"{len(recent)} reports in the last 30 days")
    if past >= RECURRENCE_COUNT:
        parts.append(f"{past} past cases at this location in the history")
    message = f"Recurring problem: {cat.subcategory} at {where} ({'; '.join(parts)}). Needs a lasting fix, not another patch."
    key = f"RECURRENCE:{g.category_id}:{g.taluka}:{loc or '*'}"
    return _raise(session, key, "RECURRENCE", g, None, message,
                  {"grievances": [x.id for x in recent], "history_cases_here": past, "window_days": 30},
                  simulated, escalate=False)


@observability.observe(name="agent.sla_predictor", as_type="agent", record=lambda r: r)
def scan(session: Session, hours_ahead: float = 0.0) -> dict:
    """Check every open grievance. `hours_ahead` > 0 evaluates as if that much time had passed (demo)."""
    now = utcnow() + timedelta(hours=hours_ahead)
    simulated = hours_ahead > 0
    hist = load_history(session)
    open_cases = session.exec(select(Grievance).where(Grievance.status.in_(OPEN))).all()
    load: dict[str, int] = defaultdict(int)
    for g in open_cases:
        load[g.department_id] += 1

    # Alerts whose case is no longer open close by themselves.
    for stale in session.exec(select(SlaAlert).join(Grievance, Grievance.id == SlaAlert.grievance_id)
                              .where(SlaAlert.status != "RESOLVED", Grievance.status.not_in(OPEN))).all():
        stale.status = "RESOLVED"
        session.add(stale)

    raised: list[dict] = []
    for g in open_cases:
        cat = session.get(Category, g.category_id)
        a = assess(session, hist, g, cat, now, load[g.department_id])
        if not simulated:
            g.breach_risk, g.risk_checked_at = a["risk"], utcnow()
            session.add(g)
        alert = None
        subject = g.incident_group_id or g.id  # one alert/escalation per incident, not per report
        if now > g.due_at:
            before = g.priority
            late = -a["hours_left"]
            alert = _raise(session, f"BREACHED:{subject}", "BREACHED", g, 1.0,
                           f"{subject} missed its {cat.sla_days}-day SLA "
                           f"({f'{late:.0f} h overdue' if late >= 1 else 'deadline just passed'}, {g.department_id}).",
                           a, simulated, escalate=True)
            if alert:
                g.priority = triage.raise_level(g.priority)
                alert.details = {**a, "priority": f"{before} -> {g.priority}"}
                session.add(g)
        elif (a["elapsed_fraction"] >= WARN_FRACTION and a["risk"] >= RISK_ALERT) or a["elapsed_fraction"] >= DEADLINE_FRACTION:
            why = (f"{a['risk']:.0%} of comparable past cases ({a['basis']}, still open at this age) breached"
                   if a["risk"] >= RISK_ALERT else f"{a['elapsed_fraction']:.0%} of the SLA already used")
            alert = _raise(session, f"AT_RISK:{subject}", "AT_RISK", g, a["risk"],
                           f"{subject} is likely to miss its {cat.sla_days}-day SLA: {a['hours_left']:.0f} h left; {why}.",
                           a, simulated, escalate=True)
        rec = _recurrence(session, hist, g, cat, now, simulated)
        for x in (alert, rec):
            if x:
                raised.append({"kind": x.kind, "grievance_id": x.grievance_id, "risk": x.risk})
    # Failed department webhooks get their automatic retry here (real scans only).
    retried = [] if simulated else work_orders.retry_failed(session)
    session.commit()
    result = {"checked": len(open_cases), "raised": raised, "retried": retried,
              "as_of": now.isoformat(), "simulated": simulated}
    log.info("SLA scan: %s open, %s new alerts%s", len(open_cases), len(raised), " (simulated)" if simulated else "")
    return result


def bottlenecks(session: Session) -> dict:
    """Supervisor view: where cases pile up and which locations keep coming back."""
    from app.models import Department  # local import keeps module load light

    hist = load_history(session)
    now = utcnow()
    open_cases = session.exec(select(Grievance).where(Grievance.status.in_(OPEN))).all()
    alerts = session.exec(select(SlaAlert).join(Grievance, Grievance.id == SlaAlert.grievance_id)
                          .where(SlaAlert.status == "OPEN", Grievance.status.in_(OPEN))).all()
    by_dept: dict[str, dict] = {}
    for d in session.exec(select(Department)).all():
        by_dept[d.department_id] = {"department_id": d.department_id, "department_name": d.department_name,
                                    "open": 0, "overdue": 0, "at_risk": 0, "open_alerts": 0,
                                    "history_cases": 0, "history_breach_rate": None, "history_median_days": None}
    for g in open_cases:
        row = by_dept[g.department_id]
        row["open"] += 1
        row["overdue"] += int(now > g.due_at)
        row["at_risk"] += int((g.breach_risk or 0) >= RISK_ALERT)
    for a in alerts:
        by_dept[a.department_id]["open_alerts"] += 1
    rows = session.exec(select(HistoryCase)).all()
    per: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for h in rows:
        if h.resolution_date:
            per[h.department_id].append(((h.resolution_date - h.submission_date).days, h.sla_days))
    for dept_id, vals in per.items():
        if dept_id in by_dept:
            ds = sorted(v[0] for v in vals)
            by_dept[dept_id].update(history_cases=len(vals),
                                    history_breach_rate=round(sum(d > s for d, s in vals) / len(vals), 2),
                                    history_median_days=ds[len(ds) // 2])
    chronic = sorted(((n, k) for k, n in hist.chronic.items() if n >= RECURRENCE_COUNT), reverse=True)[:12]
    return {
        "departments": sorted(by_dept.values(), key=lambda r: (-r["open_alerts"], -r["overdue"], -r["open"],
                                                               -(r["history_breach_rate"] or 0))),
        "chronic_locations": [{"subcategory": k[0], "taluka": k[1], "locality": k[2].title(), "past_cases": n}
                              for n, k in chronic],
        "note": "SLA values and history are synthetic demo data.",
    }
