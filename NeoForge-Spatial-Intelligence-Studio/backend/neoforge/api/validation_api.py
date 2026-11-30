"""Accuracy & validation center."""
from __future__ import annotations

import csv
import io
import json

from fastapi import APIRouter, Body, HTTPException
from fastapi.responses import PlainTextResponse, Response

from .. import store
from ..db import db, new_id, now
from ..errors import InputError
from ..modules import validation as V
from ..reports import build_report, kv, table
from ..utils import jsonable

router = APIRouter(prefix="/api")


@router.get("/jobs/{jid}/quantities")
def quantities(jid: str):
    try:
        j = store.get_job(jid)
    except KeyError:
        raise HTTPException(404, "Job not found") from None
    if j["status"] != "succeeded":
        raise HTTPException(422, "Job did not succeed")
    if j["module"] == "room":
        return {"scalars": V.room_quantities(j["result"]), "uncertainty": V.room_uncertainties(j["result"]), "points": [{"id": s["id"], "x": float(s["pts"][0][0]), "y": float(s["pts"][0][1])} for s in V.point_sets("room", j["result"])]}
    return {"scalars": {}, "points": [{"id": s["id"], "x": float(s["pts"][:, 0].mean()), "y": float(s["pts"][:, 1].mean()), "z": float(s["pts"][:, 2].mean())} for s in V.point_sets(j["module"], j["result"])]}


@router.post("/validation")
def create(body: dict = Body(...)):
    try:
        job = store.get_job(body.get("job_id", ""))
    except KeyError:
        raise HTTPException(404, "Job not found") from None
    if job["status"] != "succeeded":
        raise HTTPException(422, "Only successful jobs can be validated.")
    try:
        refs = []
        for r in body.get("references") or []:
            if "value" in r and "name" in r:
                refs.append({"kind": "scalar", "name": str(r["name"]), "value": float(r["value"]), "unit": r.get("unit", "m")})
            else:
                refs.append({"kind": "point", "id": str(r.get("id", f"R{len(refs) + 1}")), "unit": r.get("unit", "m"),
                             **{k: (float(r[k]) if r.get(k) not in (None, "") else None) for k in "xyz"}})
        if body.get("csv"):
            refs += V.parse_reference_csv(body["csv"])
        if not refs:
            raise InputError("Provide reference measurements (manual rows or CSV).")
        tol_mm = float(body.get("tolerance_mm") or (job["result"].get("params", {}) or {}).get("accuracy_target_mm", 20.0))
        rep = V.validate(job["module"], job["result"], refs, float(body.get("max_match_m", 0.25)), tol_mm / 1000.0)
    except (InputError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from None
    rec = {"id": new_id("val"), "job_id": job["id"], "project_id": job["project_id"], "module": job["module"],
           "report": {**rep, "references": refs}, "created_at": now()}
    db.insert("validations", rec)
    return jsonable(rec)


@router.get("/validation")
def list_validations(job_id: str = ""):
    rows = db.query("SELECT v.*, p.name AS project_name FROM validations v LEFT JOIN projects p ON p.id=v.project_id" + (" WHERE v.job_id=?" if job_id else "") + " ORDER BY v.created_at DESC", [job_id] if job_id else [])
    return jsonable(rows)


@router.delete("/validation/{vid}")
def delete(vid: str):
    db.execute("DELETE FROM validations WHERE id=?", [vid])
    return {"ok": True}


@router.get("/validation-template")
def template(module: str = "room"):
    if module == "room":
        txt = "name,value,unit\nroom_length,5.20,m\nroom_width,3.80,m\nceiling_height,2.60,m\nwall_1_length,3.80,m\n"
        txt2 = "\n# Corner reference points can be supplied in a second file with columns: id,x,y,z,unit\n"
        return PlainTextResponse(txt + txt2, headers={"Content-Disposition": "attachment; filename=room_reference_template.csv"})
    txt = "id,x,y,z,unit\nR1,-0.594,0.000,1.684,m\nR2,0.614,0.000,1.514,m\n"
    return PlainTextResponse(txt, headers={"Content-Disposition": f"attachment; filename={module}_reference_template.csv"})


@router.get("/validation/{vid}/report")
def report(vid: str, format: str = "html"):
    v = db.one("SELECT * FROM validations WHERE id=?", [vid])
    if not v:
        raise HTTPException(404, "Validation not found")
    rep = v["report"]
    if format == "json":
        return Response(json.dumps(jsonable(rep), indent=2), media_type="application/json", headers={"Content-Disposition": f"attachment; filename=validation_{vid}.json"})
    if format == "csv":
        b = io.StringIO()
        w = csv.writer(b)
        w.writerow(["type", "name_or_reference", "detected", "reference_m", "detected_m", "dx_m", "dy_m", "dz_m", "abs_error_m", "pct_error", "status", "within_tolerance", "tolerance_mm"])
        for s in rep["scalars"]:
            w.writerow(["scalar", s["name"], "", s["reference_m"], s["detected_m"], "", "", "", s["abs_error_m"], s["pct_error"], s["status"], s.get("within_tolerance"), (rep.get("tolerance_m") or 0) * 1000])
        for p in rep["points"]:
            w.writerow(["point", p["reference_id"], p["detected_id"], "", "", p["dx_m"], p["dy_m"], p["dz_m"], p["distance_m"], "", p["status"]])
        return Response(b.getvalue(), media_type="text/csv", headers={"Content-Disposition": f"attachment; filename=validation_{vid}.csv"})
    secs = [("Summary", kv(list(rep["summary"].items())) if rep["summary"] else "<p>No comparisons were possible.</p>")]
    if rep["scalars"]:
        secs.append(("Dimension comparison (metres)", table(["Quantity", "Reference", "Detected", "Signed error", "Abs. error", "% error", f"Within ±{(rep.get('tolerance_m') or 0.02) * 1000:.0f} mm", "Status"],
                     [[s["name"], s["reference_m"], s["detected_m"], s.get("signed_error_m"), s["abs_error_m"], s["pct_error"], {True: "YES", False: "NO", None: "-"}[s.get("within_tolerance")], s["status"]] for s in rep["scalars"]])))
    if rep.get("recommendations"):
        secs.append(("Recommended algorithm / acquisition adjustments", "<ul>" + "".join(f"<li>{x}</li>" for x in rep["recommendations"]) + "</ul>"))
    if rep["points"]:
        secs.append(("Coordinate comparison (metres)", table(["Reference", "Detected", "dx", "dy", "dz", "Distance", "Status"],
                     [[p["reference_id"], p["detected_id"], p["dx_m"], p["dy_m"], p["dz_m"], p["distance_m"], p["status"]] for p in rep["points"]])))
    html = build_report(f"Validation Report - {v['module']}", f"Job {v['job_id']}", secs, rep.get("notes"))
    return Response(html, media_type="text/html", headers={"Content-Disposition": f"attachment; filename=validation_{vid}.html"})
