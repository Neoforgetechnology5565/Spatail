"""Projects, jobs (history), settings, stats, system and sample datasets."""
from __future__ import annotations

import json
import os
import platform
import shutil
import sys
from pathlib import Path

from fastapi import APIRouter, Body, HTTPException

from .. import store
from ..config import APP_NAME, APP_VENDOR, APP_VERSION, paths, read_bootstrap, write_bootstrap
from ..db import db
from ..errors import InputError
from ..settings import DEFAULTS, get_settings, reset_settings, save_settings
from ..utils import jsonable

router = APIRouter(prefix="/api")


def _nf(fn, *a, **k):
    try:
        return fn(*a, **k)
    except KeyError as exc:
        raise HTTPException(404, f"{exc.args[0].capitalize()} not found") from None
    except InputError as exc:
        raise HTTPException(422, str(exc)) from None


# ---------------------------------------------------------------- health / system / settings
@router.get("/health")
def health():
    return {"status": "ok", "app": APP_NAME, "version": APP_VERSION}


@router.get("/system")
def system():
    import cv2
    import numpy
    import scipy
    import sklearn

    try:
        import open3d

        o3 = open3d.__version__
    except Exception as exc:  # noqa: BLE001
        o3 = f"unavailable ({str(exc)[:60]}) - numpy fallback in use"
    return {
        "app": APP_NAME, "vendor": APP_VENDOR, "version": APP_VERSION, "python": sys.version.split()[0], "platform": platform.platform(),
        "libs": {"numpy": numpy.__version__, "scipy": scipy.__version__, "opencv": cv2.__version__, "open3d": o3, "scikit-learn": sklearn.__version__},
        "storage_dir": str(paths.root), "storage_dir_configured": read_bootstrap().get("storage_dir"),
        "api_key_required": bool(os.environ.get("NEOFORGE_API_KEY")), "cpu_count": os.cpu_count(),
    }


@router.get("/settings")
def settings_get():
    return {"settings": get_settings(), "defaults": DEFAULTS}


@router.put("/settings")
def settings_put(patch: dict = Body(...)):
    patch = dict(patch)
    sd = patch.pop("storage_dir", None)
    if sd is not None:
        p = Path(sd).expanduser()
        try:
            p.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise HTTPException(422, f"Cannot use storage directory: {exc}") from None
        boot = read_bootstrap()
        boot["storage_dir"] = str(p)
        write_bootstrap(boot)
    if patch.get("units") not in (None, "m", "cm", "mm"):
        raise HTTPException(422, "units must be m, cm or mm")
    return {"settings": save_settings(patch), "restart_required": sd is not None}


@router.post("/settings/reset")
def settings_reset():
    return {"settings": reset_settings()}


# ---------------------------------------------------------------- projects
@router.get("/projects")
def projects_list():
    return jsonable(store.list_projects())


@router.post("/projects")
def projects_create(body: dict = Body(...)):
    return jsonable(_nf(store.create_project, body.get("name", ""), body.get("module", "general"), body.get("description", "")))


@router.get("/projects/{pid}")
def project_get(pid: str):
    p = _nf(store.get_project, pid)
    p["datasets"] = db.query("SELECT * FROM datasets WHERE project_id=? ORDER BY created_at DESC", [pid])
    p["jobs"] = db.query("SELECT id,project_id,module,status,summary,error,created_at,duration_s,dataset_ids FROM jobs WHERE project_id=? ORDER BY created_at DESC", [pid])
    p["exports"] = db.query("SELECT * FROM exports WHERE project_id=? ORDER BY created_at DESC", [pid])
    return jsonable(p)


@router.patch("/projects/{pid}")
def project_update(pid: str, body: dict = Body(...)):
    p = _nf(store.get_project, pid)
    upd = {k: body[k] for k in ("name", "description", "module") if k in body}
    if "name" in upd and not str(upd["name"]).strip():
        raise HTTPException(422, "Project name is required.")
    if "config" in body:
        upd["config"] = {**p["config"], **body["config"]}
    if upd:
        db.update("projects", pid, upd)
    store.touch_project(pid)
    return jsonable(store.get_project(pid))


@router.delete("/projects/{pid}")
def project_delete(pid: str):
    _nf(store.delete_project, pid)
    return {"ok": True}


# ---------------------------------------------------------------- jobs / history
@router.get("/jobs")
def jobs_list(module: str = "", project_id: str = "", limit: int = 200):
    q, a = "SELECT j.id,j.project_id,j.module,j.status,j.summary,j.error,j.created_at,j.duration_s,j.dataset_ids,p.name AS project_name FROM jobs j LEFT JOIN projects p ON p.id=j.project_id WHERE 1=1", []
    if module:
        q += " AND j.module=?"
        a.append(module)
    if project_id:
        q += " AND j.project_id=?"
        a.append(project_id)
    q += " ORDER BY j.created_at DESC LIMIT ?"
    a.append(min(limit, 1000))
    return jsonable(db.query(q, a))


@router.get("/jobs/{jid}")
def job_get(jid: str):
    return jsonable(_nf(store.get_job, jid))


@router.delete("/jobs/{jid}")
def job_delete(jid: str):
    _nf(store.delete_job, jid)
    return {"ok": True}


@router.put("/jobs/{jid}/review")
def job_review(jid: str, body: dict = Body(...)):
    j = _nf(store.get_job, jid, False)
    rev = {**(j.get("review") or {}), **{k: v for k, v in body.items() if v in ("accept", "reject", None)}}
    rev = {k: v for k, v in rev.items() if v}
    db.update("jobs", jid, {"review": rev})
    return {"review": rev}


@router.get("/compare")
def compare(ids: str):
    out = []
    for jid in [i for i in ids.split(",") if i][:6]:
        j = _nf(store.get_job, jid)
        out.append({"id": j["id"], "module": j["module"], "created_at": j["created_at"], "params": j["params"], "summary": j["summary"],
                    "result": {k: v for k, v in (j["result"] or {}).items() if k in ("summary", "stats", "ceiling_height", "warnings")}})
    return jsonable(out)


# ---------------------------------------------------------------- stats (dashboard)
@router.get("/stats")
def stats():
    one = lambda q, a=(): db.one(q, a)["c"]  # noqa: E731
    jobs = db.query("SELECT module,status,created_at,duration_s,summary FROM jobs ORDER BY created_at DESC")
    ok = [j for j in jobs if j["status"] == "succeeded"]
    images = sum((2 if (j["module"] in ("joints", "screws")) else 0) for j in ok)
    vals = db.query("SELECT module,report,created_at FROM validations ORDER BY created_at DESC")
    acc = []
    for v in vals:
        s = v["report"].get("summary", {})
        if v["module"] == "room" and s.get("mean_pct_error") is not None:
            acc.append({"module": "room", "metric": "mean % error", "value": round(s["mean_pct_error"], 3), "n": s.get("scalar_count")})
        elif s.get("f1") is not None:
            acc.append({"module": v["module"], "metric": "F1 vs reference", "value": round(s["f1"], 3), "n": s.get("reference_points")})
    per_day = {}
    for j in jobs:
        import datetime as dt

        d = dt.datetime.fromtimestamp(j["created_at"]).strftime("%Y-%m-%d")
        per_day.setdefault(d, {"date": d, "room": 0, "joints": 0, "screws": 0})[j["module"]] += 1
    return jsonable({
        "projects": one("SELECT COUNT(*) c FROM projects"),
        "point_clouds": sum(1 for j in ok if j["module"] == "room"),
        "images_processed": images,
        "jobs_total": len(jobs), "jobs_succeeded": len(ok), "jobs_failed": len(jobs) - len(ok),
        "by_module": {m: sum(1 for j in ok if j["module"] == m) for m in ("room", "joints", "screws")},
        "validated_runs": len(vals), "accuracy": acc,
        "activity": sorted(per_day.values(), key=lambda r: r["date"])[-30:],
        "recent_jobs": db.query("SELECT j.id,j.module,j.status,j.summary,j.created_at,j.project_id,p.name AS project_name FROM jobs j LEFT JOIN projects p ON p.id=j.project_id ORDER BY j.created_at DESC LIMIT 8"),
        "recent_projects": store.list_projects()[:5],
    })


# ---------------------------------------------------------------- bundled sample datasets
def samples_dir() -> Path:
    env = os.environ.get("NEOFORGE_SAMPLES")
    if env:
        return Path(env)
    here = Path(__file__).resolve()
    for cand in (here.parents[3] / "samples", here.parents[2] / "samples"):
        if (cand / "manifest.json").exists():
            return cand
    return here.parents[3] / "samples"


@router.get("/samples")
def samples_list():
    f = samples_dir() / "manifest.json"
    return json.loads(f.read_text()) if f.exists() else []


@router.post("/samples/{name}/load")
def samples_load(name: str, body: dict = Body(default={})):
    from .datasets_api import inspect_image
    from ..modules.room.pointcloud_io import describe, load_point_cloud

    man = {s["name"]: s for s in samples_list()}
    if name not in man:
        raise HTTPException(404, "Sample not found")
    s = man[name]
    pid = body.get("project_id") or store.default_project()["id"]
    out = {"project_id": pid, "datasets": {}, "sample": s}
    for role, rel in s["files"].items():
        src = samples_dir() / rel
        kind = {"pointcloud": "pointcloud", "rgb": "rgb", "depth": "depth", "reference": "reference"}[role]
        meta = {}
        if kind == "pointcloud":
            meta = describe(load_point_cloud(src), src.name)
        elif kind in ("rgb", "depth"):
            meta = inspect_image(src)
        out["datasets"][role] = store.add_dataset(pid, src, src.name, kind, meta, move=False)
    return jsonable(out)


@router.get("/samples/file/{rel:path}")
def sample_file(rel: str):
    from fastapi.responses import FileResponse

    f = (samples_dir() / rel).resolve()
    if not str(f).startswith(str(samples_dir().resolve())) or not f.is_file():
        raise HTTPException(404, "Not found")
    return FileResponse(f)


# ---------------------------------------------------------------- camera profiles / feasibility
@router.get("/camera/profiles")
def camera_profiles():
    from .. import rgbd

    return {"profiles": rgbd.PROFILES, "sdk_note": rgbd.ORBBEC_SDK_NOTE}


@router.get("/camera/feasibility")
def camera_feasibility(fx: float, distances: str = "2.743,3.0,3.658", screw_mm: float = 9.0, joint_mm: float = 4.0):
    from .. import rgbd

    if fx <= 0:
        raise HTTPException(422, "fx must be > 0")
    d = [float(x) for x in distances.split(",") if x][:10]
    return rgbd.feasibility(fx, d, {"screw_head": screw_mm, "joint_width": joint_mm})
