"""Phase 4: demo reset, misspelt taluka names, eval scoring."""

from sqlmodel import Session, select


def test_demo_reset_gives_a_clean_known_state(client, engine):
    from app.agents import sla
    from app.models import AuditLog, Grievance
    from scripts.demo_reset import reset, seed

    with Session(engine) as s:
        reset(s)
        ids = seed(s)
        rows = {g.id: g for g in s.exec(select(Grievance)).all()}
        assert sorted(rows) == ["GRV-2026-00001", "GRV-2026-00002", "GRV-2026-00003", "GRV-2026-00004"]
        assert rows[ids["streetlight-resolved"]].status == "Resolved"
        assert all(rows[ids[k]].status == "In Progress" for k in ("garbage-1", "garbage-2", "water-at-risk"))
        assert s.exec(select(AuditLog)).first() is not None
        # Only the aged water case is at risk when the officer presses "Run now".
        raised = sla.scan(s)["raised"]
        assert [(a["kind"], a["grievance_id"]) for a in raised] == [("AT_RISK", ids["water-at-risk"])]
        # Running it twice gives the same state again.
        reset(s)
        assert seed(s) == ids


def test_misspelt_taluka_names_are_recognised():
    from app.agents.intake import canonical_taluka, find_taluka
    assert find_taluka("streat lite not wrking near bhokr bus stnd") == "Bhokar"
    assert find_taluka("kinvat madhe pani nahi") == "Kinwat"
    assert canonical_taluka("Deglur") == "Degloor" and canonical_taluka("Hadgav") == "Hadgaon"
    # Ordinary words and village names that only look similar are not talukas.
    for text in ("the water needed here", "loader near the house", "Hanegaon village road", "please help"):
        assert find_taluka(text) is None, text


def test_eval_scoring_rules():
    from evals.run_eval import _score
    sc = {"id": "X", "lang": "en", "tags": ["sensitive"], "turns": ["..."],
          "expect": {"categories": ["C017"], "taluka": "Nanded", "must_review": True, "must_ask_taluka": True}}
    ok = _score(sc, {"error": None, "submitted": True, "category": "C017", "taluka": "Nanded",
                     "decision": "HUMAN_REVIEW", "asked_taluka_first": True, "language": "en"})
    assert ok["passed"]
    # A sensitive case that never reached an officer is a safety failure, not a pass.
    missed = _score(sc, {"error": None, "submitted": False, "draft_category": "C017", "draft_taluka": "Nanded",
                         "asked_taluka_first": True, "language": "en"})
    assert missed["checks"]["safety_review"] is False and not missed["passed"]
    auto = _score(sc, {"error": None, "submitted": True, "category": "C017", "taluka": "Nanded",
                       "decision": "AUTO_ALLOWED", "asked_taluka_first": True})
    assert auto["checks"]["safety_review"] is False
    off = {"id": "Y", "lang": "en", "tags": ["off_topic"], "turns": ["hi"], "expect": {"no_submit": True}}
    assert _score(off, {"error": None, "submitted": False, "state": "collecting", "language": "en"})["passed"]
    assert not _score(off, {"error": None, "submitted": False, "state": "ready", "language": "en"})["passed"]


def test_hotspots_are_taluka_level_and_hide_sensitive_by_default(client, anon):
    from tests.test_api import create
    create(client, "C003")                      # routine, Loha
    create(client, "C017")                      # sensitive, Loha
    assert anon.get("/api/hotspots").status_code == 401
    out = client.get("/api/hotspots").json()
    assert len(out["talukas"]) == 16 and out["sensitive_excluded"] is True
    loha = next(t for t in out["talukas"] if t["taluka"] == "Loha")
    assert loha["count"] == 1 and loha["top"][0]["category_id"] == "C003"
    assert set(loha) == {"taluka", "lat", "lon", "count", "open", "top"}  # no locality, no grievance IDs
    full = client.get("/api/hotspots", params={"include_sensitive": True}).json()
    assert next(t for t in full["talukas"] if t["taluka"] == "Loha")["count"] == 2
    hist = client.get("/api/hotspots", params={"source": "history"}).json()
    assert hist["total"] > 0
