"""Projects, datasets, jobs: filesystem + database operations."""
from __future__ import annotations

import shutil
from pathlib import Path

from .config import paths
from .db import db, new_id, now
from .errors import InputError
from .utils import safe_name

MODULES = ("room", "joints", "screws", "general")


def create_project(name: str, module: str = "general", description: str = "") -> dict:
    name = (name or "").strip()
    if not name:
        raise InputError("Project name is required.")
    if module not in MODULES:
        raise InputError(f"module must be one of {MODULES}")
    pid = new_id("prj")
    t = now()
    db.insert("projects", {"id": pid, "name": name[:120], "module": module, "description": description[:2000],
                           "config": {"saved_configs": []}, "created_at": t, "updated_at": t})
    paths.project_dir(pid)
    return get_project(pid)


def get_project(pid: str) -> dict:
    p = db.one("SELECT * FROM projects WHERE id=?", [pid])
    if not p:
        raise KeyError("project")
    return p


def default_project(module: str = "general") -> dict:
    row = db.one("SELECT * FROM projects WHERE name='Quick Session' ORDER BY created_at LIMIT 1")
    return row or create_project("Quick Session", module, "Automatically created for ad-hoc work.")


def list_projects() -> list[dict]:
    rows = db.query("SELECT * FROM projects ORDER BY updated_at DESC")
    for r in rows:
        r["dataset_count"] = db.one("SELECT COUNT(*) c FROM datasets WHERE project_id=?", [r["id"]])["c"]
        r["job_count"] = db.one("SELECT COUNT(*) c FROM jobs WHERE project_id=?", [r["id"]])["c"]
    return rows


def touch_project(pid: str) -> None:
    db.execute("UPDATE projects SET updated_at=? WHERE id=?", [now(), pid])


def delete_project(pid: str) -> None:
    get_project(pid)
    for t in ("datasets", "jobs", "exports"):
        db.execute(f"DELETE FROM {t} WHERE project_id=?", [pid])
    db.execute("DELETE FROM validations WHERE project_id=?", [pid])
    db.execute("DELETE FROM projects WHERE id=?", [pid])
    d = paths.projects / pid
    if d.exists():
        shutil.rmtree(d, ignore_errors=True)


def add_dataset(pid: str, src: Path, original_name: str, kind: str, meta: dict, move: bool = True) -> dict:
    get_project(pid)
    did = new_id("ds")
    dest_dir = paths.project_dir(pid) / "datasets"
    dest = dest_dir / f"{did}_{safe_name(original_name)}"
    (shutil.move if move else shutil.copy)(str(src), str(dest))
    db.insert("datasets", {"id": did, "project_id": pid, "name": original_name, "kind": kind, "filename": dest.name,
                           "path": str(dest), "size": dest.stat().st_size, "meta": meta, "created_at": now()})
    touch_project(pid)
    return db.one("SELECT * FROM datasets WHERE id=?", [did])


def get_dataset(did: str) -> dict:
    d = db.one("SELECT * FROM datasets WHERE id=?", [did])
    if not d:
        raise KeyError("dataset")
    return d


def delete_dataset(did: str) -> None:
    d = get_dataset(did)
    try:
        Path(d["path"]).unlink(missing_ok=True)
    except OSError:
        pass
    db.execute("DELETE FROM datasets WHERE id=?", [did])


def new_job(pid: str, module: str, params: dict, dataset_ids: list[str]) -> str:
    jid = new_id("job")
    db.insert("jobs", {"id": jid, "project_id": pid, "module": module, "status": "running", "params": params,
                       "dataset_ids": dataset_ids, "review": {}, "created_at": now(), "duration_s": 0})
    paths.job_dir(pid, jid)
    return jid


def finish_job(jid: str, status: str, result: dict | None, summary: dict | None, error: str | None, duration: float) -> None:
    db.update("jobs", jid, {"status": status, "result": result or {}, "summary": summary or {}, "error": error, "duration_s": duration})


def get_job(jid: str, with_result: bool = True) -> dict:
    j = db.one("SELECT * FROM jobs WHERE id=?", [jid])
    if not j:
        raise KeyError("job")
    if not with_result:
        j.pop("result", None)
    return j


def delete_job(jid: str) -> None:
    j = get_job(jid, False)
    db.execute("DELETE FROM jobs WHERE id=?", [jid])
    db.execute("DELETE FROM validations WHERE job_id=?", [jid])
    db.execute("DELETE FROM exports WHERE job_id=?", [jid])
    shutil.rmtree(paths.project_dir(j["project_id"]) / "results" / jid, ignore_errors=True)
    shutil.rmtree(paths.project_dir(j["project_id"]) / "exports" / jid, ignore_errors=True)
