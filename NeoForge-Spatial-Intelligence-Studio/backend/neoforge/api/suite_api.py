"""Testing dashboard API: runs the automated scenario suites on demand and reports honest categories."""
from __future__ import annotations

from fastapi import APIRouter, Body, HTTPException

from ..db import db, new_id, now
from ..suites import joints_suite, room_suite, screws_suite
from ..utils import jsonable

router = APIRouter(prefix="/api/tests")

CATEGORIES = {
    "software_functionality": "Software functionality test (automated checks of exports, schemas, workflows)",
    "synthetic_simulation": "Synthetic simulation test (geometry with exact ground truth - NOT proof of real-world accuracy)",
    "real_world_dataset": "Real-world dataset test (data captured with a real sensor)",
    "physical_validation": "Physical reference validation (compared with measured physical dimensions / coordinates)",
}
SUITES = {"room": room_suite, "joints": joints_suite, "screws": screws_suite}


@router.get("/catalog")
def catalog():
    items = []
    for key, mod in SUITES.items():
        for s in mod.SCENARIOS:
            items.append({"suite": key, "id": s["id"], "title": s["title"], "description": s["description"], "category": mod.KIND, "tolerance_mm": s["tol_mm"]})
    return {"categories": CATEGORIES, "scenarios": items}


@router.post("/run")
def run(body: dict = Body(default={})):
    suite = body.get("suite", "room")
    if suite not in SUITES:
        raise HTTPException(422, f"Unknown suite '{suite}'. Available: {sorted(SUITES)}")
    res = SUITES[suite].run_all(body.get("ids") or None)
    rec = {"id": new_id("run"), "suite": suite, "results": res, "created_at": now()}
    db.insert("test_runs", rec)
    return jsonable(rec)


@router.get("/runs")
def runs(limit: int = 5):
    return jsonable(db.query("SELECT * FROM test_runs ORDER BY created_at DESC LIMIT ?", [limit]))


@router.get("/summary")
def summary():
    """Counts per category. Real-world and physical categories are computed from user data only - never fabricated."""
    syn, per_suite = [], {}
    for st in SUITES:
        last = db.query("SELECT * FROM test_runs WHERE suite=? ORDER BY created_at DESC LIMIT 1", [st])
        res = last[0]["results"] if last else []
        per_suite[st] = {"run": len(res), "passed": sum(r["status"] == "passed" for r in res)}
        syn += res
    vals = db.query("SELECT module, report FROM validations")
    phys = []
    for v in vals:
        s = v["report"].get("summary", {})
        if s.get("target_status"):
            phys.append({"module": v["module"], "status": s["target_status"], "within": s.get("within_tolerance"), "checked": s.get("tolerance_checked")})
    return jsonable({"synthetic_simulation": {"run": len(syn), "passed": sum(r["status"] == "passed" for r in syn), "by_suite": per_suite},
                     "real_world_dataset": {"run": 0, "note": "No real-world dataset has been supplied yet; none is claimed."},
                     "physical_validation": {"runs": len(phys), "details": phys},
                     "software_functionality": {"note": "Automated pytest suite (run `pytest` in backend/): exports, schemas, API workflows."}})
