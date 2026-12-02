"""Processing + result retrieval endpoints for the three modules."""
from __future__ import annotations

import numpy as np
from fastapi import APIRouter, Body, HTTPException
from fastapi.responses import FileResponse

from .. import services, store
from ..config import paths
from ..errors import InputError
from ..modules.screws import ml
from ..utils import b64, jsonable

router = APIRouter(prefix="/api")


def _guard(fn, *a, **k):
    try:
        return fn(*a, **k)
    except KeyError as exc:
        raise HTTPException(404, f"{exc.args[0].capitalize()} not found") from None
    except InputError as exc:
        raise HTTPException(422, str(exc)) from None


def _pid(body: dict) -> str:
    return body.get("project_id") or store.default_project()["id"]


@router.post("/room/process")
def room_process(body: dict = Body(...)):
    if not body.get("dataset_id"):
        raise HTTPException(422, "dataset_id is required")
    ds = _guard(store.get_dataset, body["dataset_id"])
    return jsonable(_guard(services.run_room, ds["project_id"], body["dataset_id"], body.get("params")))


@router.post("/joints/process")
def joints_process(body: dict = Body(...)):
    if not body.get("rgb_id"):
        raise HTTPException(422, "rgb_id is required")
    ds = _guard(store.get_dataset, body["rgb_id"])
    return jsonable(_guard(services.run_joints, ds["project_id"], body["rgb_id"], body.get("depth_id") or None, body.get("params"), body.get("calibration")))


@router.post("/screws/process")
def screws_process(body: dict = Body(...)):
    if not body.get("rgb_id"):
        raise HTTPException(422, "rgb_id is required")
    ds = _guard(store.get_dataset, body["rgb_id"])
    return jsonable(_guard(services.run_screws, ds["project_id"], body["rgb_id"], body.get("depth_id") or None, body.get("params"), body.get("calibration")))


@router.get("/jobs/{jid}/artifact/{name}")
def artifact(jid: str, name: str):
    j = _guard(store.get_job, jid, False)
    if name not in ("rgb", "depth", "overlay", "processed"):
        raise HTTPException(404, "Unknown artifact")
    f = paths.project_dir(j["project_id"]) / "results" / jid / f"{name}.png"
    if not f.exists():
        raise HTTPException(404, "Artifact not available for this job")
    return FileResponse(f, media_type="image/png")


@router.get("/jobs/{jid}/cloud")
def cloud(jid: str, view: str = "cleaned"):
    """view: original | cleaned (room, labelled) | depth (joint/screw back-projected RGB-D cloud)."""
    j = _guard(store.get_job, jid, False)
    f = paths.project_dir(j["project_id"]) / "results" / jid / ("depth_cloud.npz" if view == "depth" else "cloud.npz")
    if not f.exists():
        raise HTTPException(404, "Point cloud not available for this job")
    d = np.load(f)
    if view == "depth":
        return {"count": int(len(d["pts"])), "positions": b64(d["pts"].astype(np.float32)), "colors": b64(d["colors"])}
    if view == "original":
        out = {"count": int(len(d["original_pts"])), "positions": b64(d["original_pts"].astype(np.float32))}
        if "original_colors" in d.files:
            out["colors"] = b64((d["original_colors"] * 255).astype(np.uint8))
        return out
    return {"count": int(len(d["cleaned_pts"])), "positions": b64(d["cleaned_pts"].astype(np.float32)), "labels": b64(d["cleaned_labels"].astype(np.uint8))}


# ------------------------------------------------------------------ optional ML for screws
@router.get("/screws/model")
def model_status():
    return ml.status()


@router.post("/screws/train")
def model_train(body: dict = Body(...)):
    """body: {job_id, labels: {"S001": true, "C004": false, ...}}"""
    labels = {k: bool(v) for k, v in (body.get("labels") or {}).items()}
    return jsonable(_guard(services.train_screw_model, body.get("job_id", ""), labels))


@router.delete("/screws/model")
def model_reset():
    ml.reset()
    return ml.status()
