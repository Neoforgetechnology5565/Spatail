"""Export Center: build, register, list and download export files."""
from __future__ import annotations

import io
import json
import zipfile
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Body, HTTPException
from fastapi.responses import FileResponse

from .. import store
from ..config import paths
from ..db import db, new_id, now
from ..errors import InputError
from ..modules import detection_export as dx
from ..modules.room import export as rx
from ..settings import get_settings
from ..units import TO_METRES
from ..utils import jsonable, safe_name

router = APIRouter(prefix="/api")

FORMATS = {
    "room": ["dxf", "svg", "png", "csv", "json", "assessment", "pdf", "ply", "report"],
    "joints": ["csv", "json", "png", "report"],
    "screws": ["csv", "json", "png", "report"],
}
EXT = {"report": "html", "assessment": "json"}


def build_export(job_id: str, fmt: str, unit: str | None = None) -> dict:
    job = store.get_job(job_id)
    if job["status"] != "succeeded":
        raise InputError("Only successful jobs can be exported.")
    mod = job["module"]
    if fmt not in FORMATS.get(mod, []):
        raise InputError(f"Format '{fmt}' is not available for module '{mod}'. Options: {FORMATS.get(mod)}")
    unit = unit or get_settings()["units"]
    if unit not in ("m", "cm", "mm"):
        raise InputError("unit must be m, cm or mm")
    res = job["result"]
    pid = job["project_id"]
    proj = store.get_project(pid)
    out_dir = paths.project_dir(pid) / "exports" / job_id
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    base = f"NF_{ {'room': 'FloorPlan', 'joints': 'DrywallJoints', 'screws': 'ScrewHeads'}[mod]}_{safe_name(proj['name'])}_{job_id[-6:]}_{stamp}"
    ext = EXT.get(fmt, fmt)
    target = out_dir / f"{base}.{ext}"
    jdir = paths.project_dir(pid) / "results" / job_id
    name = f"{proj['name']} / {job_id[-6:]}"

    if mod == "room":
        if fmt == "dxf":
            rx.to_dxf(res, unit, str(target))
        elif fmt == "svg":
            target.write_text(rx.to_svg(res, unit), encoding="utf-8")
        elif fmt == "png":
            rx.to_png(res, unit, str(target))
        elif fmt == "csv":
            target.write_text(rx.to_csv(res, unit), encoding="utf-8")
        elif fmt == "json":
            doc = rx.to_json_v2(jsonable(res), proj, job, unit)
            problems = rx.validate_json_v2(doc)
            if problems:
                raise InputError("Export JSON failed validation: " + "; ".join(problems[:3]))
            target.write_text(json.dumps(jsonable(doc), indent=2, allow_nan=False), encoding="utf-8")
        elif fmt == "assessment":
            target.write_text(json.dumps(jsonable({"schema_version": rx.SCHEMA_VERSION, "project": proj["name"], "job_id": job_id, "reliability": res["reliability"],
                                                   "technical_assessment": res["technical_assessment"], "elevations": res["elevations"]}), indent=2, allow_nan=False), encoding="utf-8")
        elif fmt == "pdf":
            rx.to_pdf(res, unit, str(target), proj["name"], job_id[-6:])
        elif fmt == "ply":
            import numpy as np

            d = np.load(jdir / "cloud.npz")
            rx.to_ply(d["full_cleaned_pts"], d["full_cleaned_labels"], str(target))
        elif fmt == "report":
            png = out_dir / f"{base}_tmp.png"
            rx.to_png(res, unit, str(png))
            target.write_text(rx.to_report(res, unit, str(png), name), encoding="utf-8")
            png.unlink(missing_ok=True)
    else:
        if fmt == "csv":
            target.write_text(dx.joints_csv(res, unit) if mod == "joints" else dx.screws_csv(res, unit, job.get("review")), encoding="utf-8")
        elif fmt == "json":
            target.write_text(dx.to_json({**res, "review": job.get("review")}), encoding="utf-8")
        elif fmt == "png":
            import shutil

            shutil.copy(jdir / "overlay.png", target)
        elif fmt == "report":
            target.write_text(dx.detection_report(mod, res, unit, str(jdir / "overlay.png"), name), encoding="utf-8")
    rec = {"id": new_id("exp"), "project_id": pid, "job_id": job_id, "name": target.name, "format": fmt, "path": str(target),
           "size": target.stat().st_size, "created_at": now()}
    db.insert("exports", rec)
    store.touch_project(pid)
    return rec


@router.get("/export/formats")
def formats():
    return FORMATS


@router.post("/jobs/{jid}/export")
def export_job(jid: str, body: dict = Body(...)):
    try:
        return jsonable(build_export(jid, body.get("format", ""), body.get("unit")))
    except KeyError:
        raise HTTPException(404, "Job not found") from None
    except InputError as exc:
        raise HTTPException(422, str(exc)) from None


@router.get("/exports")
def list_exports(project_id: str = ""):
    q = "SELECT e.*, p.name AS project_name, j.module AS module FROM exports e LEFT JOIN projects p ON p.id=e.project_id LEFT JOIN jobs j ON j.id=e.job_id"
    rows = db.query(q + (" WHERE e.project_id=?" if project_id else "") + " ORDER BY e.created_at DESC", [project_id] if project_id else [])
    return jsonable([r for r in rows if Path(r["path"]).exists()])


@router.get("/exports/{eid}/download")
def download(eid: str):
    r = db.one("SELECT * FROM exports WHERE id=?", [eid])
    if not r or not Path(r["path"]).exists():
        raise HTTPException(404, "Export not found")
    return FileResponse(r["path"], filename=r["name"])


@router.delete("/exports/{eid}")
def delete_export(eid: str):
    r = db.one("SELECT * FROM exports WHERE id=?", [eid])
    if r:
        Path(r["path"]).unlink(missing_ok=True)
        db.execute("DELETE FROM exports WHERE id=?", [eid])
    return {"ok": True}


@router.get("/exports-folder")
def folder():
    return {"path": str(paths.root / "projects")}


@router.post("/projects/{pid}/bundle")
def project_bundle(pid: str):
    """ZIP with the default exports (JSON + CSV + report, plus DXF for rooms) of every successful job."""
    try:
        proj = store.get_project(pid)
    except KeyError:
        raise HTTPException(404, "Project not found") from None
    jobs = [j for j in db.query("SELECT id,module,status FROM jobs WHERE project_id=?", [pid]) if j["status"] == "succeeded"]
    if not jobs:
        raise HTTPException(422, "Project has no successful jobs to export.")
    buf_path = paths.project_dir(pid) / "exports" / f"NF_Project_{safe_name(proj['name'])}_{datetime.now():%Y%m%d-%H%M%S}.zip"
    with zipfile.ZipFile(buf_path, "w", zipfile.ZIP_DEFLATED) as z:
        for j in jobs:
            for fmt in (["dxf", "csv", "json", "report"] if j["module"] == "room" else ["csv", "json", "png", "report"]):
                rec = build_export(j["id"], fmt)
                z.write(rec["path"], f"{j['module']}_{j['id'][-6:]}/{rec['name']}")
    rec = {"id": new_id("exp"), "project_id": pid, "job_id": "", "name": buf_path.name, "format": "zip", "path": str(buf_path),
           "size": buf_path.stat().st_size, "created_at": now()}
    db.insert("exports", rec)
    return jsonable(rec)
