"""Validate the three provided CSVs and load them into Postgres (idempotent).

    python -m scripts.seed            # from backend/

Follows step 1 of the dataset guide: validate required columns, data types and
unique IDs, and keep the IDs unchanged so the tables join consistently.
Existing history embeddings are kept when re-seeding.
"""

import csv
import sys
from datetime import date
from pathlib import Path

from sqlmodel import Session

from app.config import get_settings
from app.db import engine, init_db
from app.models import Category, Department, HistoryCase

DEPARTMENT_COLS = ["department_id", "department_name", "service_scope", "jurisdiction_type",
                   "jurisdiction_mapping", "contact_email_demo", "contact_channel", "mock_webhook_id",
                   "is_real_contact", "notes"]
CATEGORY_COLS = ["category_id", "category", "subcategory", "responsible_department_id",
                 "responsible_department", "default_assignee", "sla_days", "sensitive", "identity_hiding",
                 "default_priority", "auto_resolution_allowed", "policy_note"]
HISTORY_COLS = ["grievance_id", "complaint_text", "category_id", "category", "subcategory", "department_id",
                "broad_location_taluka", "broad_location_locality", "submission_date", "resolution_date",
                "status", "resolution_text", "citizen_feedback", "priority", "sla_days", "sensitive",
                "identity_hiding", "resolution_actor", "ai_auto_closed", "data_origin"]


class DataError(ValueError):
    pass


def _bool(v: str, where: str) -> bool:
    s = v.strip().lower()
    if s in ("true", "1", "yes"):
        return True
    if s in ("false", "0", "no"):
        return False
    raise DataError(f"{where}: expected True/False, got {v!r}")


def _int(v: str, where: str) -> int:
    try:
        return int(v)
    except ValueError as e:
        raise DataError(f"{where}: expected an integer, got {v!r}") from e


def _date(v: str, where: str, optional: bool = False) -> date | None:
    if optional and not v.strip():
        return None
    try:
        return date.fromisoformat(v.strip())
    except ValueError as e:
        raise DataError(f"{where}: expected YYYY-MM-DD, got {v!r}") from e


def read_csv(path: Path, required: list[str], key: str) -> list[dict]:
    if not path.exists():
        raise DataError(f"Missing file: {path}")
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        missing = [c for c in required if c not in (reader.fieldnames or [])]
        if missing:
            raise DataError(f"{path.name}: missing columns {missing}")
        rows = list(reader)
    seen = set()
    for i, r in enumerate(rows, start=2):
        rid = r[key].strip()
        if not rid:
            raise DataError(f"{path.name} line {i}: empty {key}")
        if rid in seen:
            raise DataError(f"{path.name} line {i}: duplicate {key} {rid}")
        seen.add(rid)
    return rows


def load(data_dir: Path, session: Session, history_limit: int | None = None) -> dict[str, int]:
    deps = read_csv(data_dir / "department_directory.csv", DEPARTMENT_COLS, "department_id")
    cats = read_csv(data_dir / "grievance_category_master.csv", CATEGORY_COLS, "category_id")
    hist = read_csv(data_dir / "mock_grievance_history.csv", HISTORY_COLS, "grievance_id")
    if history_limit:
        hist = hist[:history_limit]

    dep_ids = {r["department_id"] for r in deps}
    cat_ids = {r["category_id"] for r in cats}

    for r in deps:
        w = f"department {r['department_id']}"
        session.merge(Department(**{c: r[c] for c in DEPARTMENT_COLS if c != "is_real_contact"},
                                 is_real_contact=_bool(r["is_real_contact"], w)))

    for r in cats:
        w = f"category {r['category_id']}"
        if r["responsible_department_id"] not in dep_ids:
            raise DataError(f"{w}: unknown responsible_department_id {r['responsible_department_id']}")
        sensitive = _bool(r["sensitive"], w)
        auto = _bool(r["auto_resolution_allowed"], w)
        if sensitive and auto:
            raise DataError(f"{w}: sensitive categories must have auto_resolution_allowed=False")
        session.merge(Category(
            category_id=r["category_id"], category=r["category"], subcategory=r["subcategory"],
            responsible_department_id=r["responsible_department_id"],
            responsible_department=r["responsible_department"], default_assignee=r["default_assignee"],
            sla_days=_int(r["sla_days"], w), sensitive=sensitive,
            identity_hiding=_bool(r["identity_hiding"], w), default_priority=r["default_priority"],
            auto_resolution_allowed=auto, policy_note=r["policy_note"],
        ))
    session.flush()

    for r in hist:
        w = f"history {r['grievance_id']}"
        if r["category_id"] not in cat_ids:
            raise DataError(f"{w}: unknown category_id {r['category_id']}")
        if r["department_id"] not in dep_ids:
            raise DataError(f"{w}: unknown department_id {r['department_id']}")
        values = dict(
            complaint_text=r["complaint_text"], category_id=r["category_id"], category=r["category"],
            subcategory=r["subcategory"], department_id=r["department_id"],
            broad_location_taluka=r["broad_location_taluka"], broad_location_locality=r["broad_location_locality"],
            submission_date=_date(r["submission_date"], w), resolution_date=_date(r["resolution_date"], w, True),
            status=r["status"], resolution_text=r["resolution_text"], citizen_feedback=r["citizen_feedback"],
            priority=r["priority"], sla_days=_int(r["sla_days"], w), sensitive=_bool(r["sensitive"], w),
            identity_hiding=_bool(r["identity_hiding"], w), resolution_actor=r["resolution_actor"],
            ai_auto_closed=_bool(r["ai_auto_closed"], w), data_origin=r["data_origin"],
        )
        existing = session.get(HistoryCase, r["grievance_id"])
        if existing:  # keep the stored embedding
            for k, v in values.items():
                setattr(existing, k, v)
        else:
            session.add(HistoryCase(grievance_id=r["grievance_id"], **values))

    session.commit()
    return {"departments": len(deps), "categories": len(cats), "history_cases": len(hist)}


def main() -> int:
    data_dir = get_settings().data_dir
    print(f"Data folder: {data_dir}")
    init_db()
    try:
        with Session(engine) as session:
            counts = load(data_dir, session)
    except DataError as e:
        print(f"DATA ERROR: {e}", file=sys.stderr)
        return 1
    for k, v in counts.items():
        print(f"  {k:<14} {v}")
    print("Seed complete. Next: python -m scripts.embed_history")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
