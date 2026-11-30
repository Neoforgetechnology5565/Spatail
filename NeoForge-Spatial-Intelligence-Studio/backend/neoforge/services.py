"""Job orchestration: runs the three processing modules and persists results + artifacts."""
from __future__ import annotations

import time
import traceback
from pathlib import Path

import cv2
import numpy as np

from . import store
from .camera import Camera, check_alignment, depth_to_metres, load_depth_raw, load_image_bgr
from .config import paths
from .errors import InputError, ProcessingError
from .modules.joints import detector as jd
from .modules.room.pipeline import run_room_pipeline
from .modules.screws import detector as sd
from .modules.screws import ml
from .settings import deep_merge, get_settings
from .utils import jsonable

CLOUD_POINTS = 60_000


def _run(pid: str, module: str, params: dict, dataset_ids: list[str], fn) -> dict:
    jid = store.new_job(pid, module, params, dataset_ids)
    t0 = time.time()
    try:
        result, summary = fn(jid, paths.job_dir(pid, jid))
        store.finish_job(jid, "succeeded", jsonable(result), jsonable(summary), None, time.time() - t0)
    except (InputError, ProcessingError) as exc:
        store.finish_job(jid, "failed", {}, {}, str(exc), time.time() - t0)
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc()
        store.finish_job(jid, "failed", {}, {}, f"Unexpected error: {exc}", time.time() - t0)
    store.touch_project(pid)
    return store.get_job(jid)


# ------------------------------------------------------------------------------------------ room
def run_room(pid: str, dataset_id: str, params: dict | None) -> dict:
    ds = store.get_dataset(dataset_id)
    if ds["kind"] != "pointcloud":
        raise InputError("Selected dataset is not a point cloud.")
    cfg = deep_merge(get_settings()["room"], params or {})

    def go(jid, jdir: Path):
        result, arrays = run_room_pipeline(ds["path"], cfg)
        np.savez_compressed(jdir / "cloud.npz", **{k: v for k, v in arrays.items() if v is not None})
        result["dataset"] = {"id": ds["id"], "name": ds["name"]}
        sm = result["summary"]
        return result, {"headline": f"{sm['room_count']} room(s), {sm['area']:.2f} m², ceiling {sm['ceiling_height']:.2f} m",
                        "area": sm["area"], "ceiling_height": sm["ceiling_height"], "points": result["stats"]["points_raw"]}

    return _run(pid, "room", cfg, [dataset_id], go)


# ------------------------------------------------------------------------------------------ images
def _load_pair(rgb_ds: dict, depth_ds: dict | None, cam_cfg: dict):
    warnings: list[str] = []
    bgr = load_image_bgr(rgb_ds["path"])
    H, W = bgr.shape[:2]
    depth_m, align, dinfo = None, None, None
    if depth_ds is not None:
        raw, w = load_depth_raw(depth_ds["path"])
        warnings += w
        if raw.shape != (H, W):
            ratio_ok = abs(raw.shape[1] / raw.shape[0] - W / H) < 0.02
            if not ratio_ok:
                raise InputError(f"RGB ({W}x{H}) and depth ({raw.shape[1]}x{raw.shape[0]}) have different aspect ratios; they must be registered/aligned images.")
            warnings.append(f"Depth map ({raw.shape[1]}x{raw.shape[0]}) was resized to the RGB resolution ({W}x{H}) with nearest-neighbour sampling.")
            raw = cv2.resize(raw, (W, H), interpolation=cv2.INTER_NEAREST)
        depth_m = depth_to_metres(raw, cam_cfg["depth_scale"], cam_cfg["min_depth"], cam_cfg["max_depth"])
        vf = float((depth_m > 0).mean())
        dinfo = {"valid_fraction": round(vf, 4), "scale_m_per_unit": cam_cfg["depth_scale"],
                 "range_m": [float(depth_m[depth_m > 0].min()), float(depth_m[depth_m > 0].max())] if vf > 0 else None}
        if vf < 0.05:
            raise InputError("Fewer than 5% of depth pixels are valid. Check the depth scale (e.g. 0.001 for millimetre PNGs) and depth range.")
        if vf < 0.5:
            warnings.append(f"Only {vf * 100:.0f}% of depth pixels are valid; some coordinates will be unavailable.")
        align = check_alignment(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY), depth_m)
        if align["status"] == "possible_misalignment":
            warnings.append(f"RGB and depth may be misaligned (estimated shift {align['estimated_shift_px']} px). 3D coordinates assume registered images.")
    else:
        warnings.append("No depth image supplied: detections are 2D only (no spatial coordinates).")
    cam = Camera.from_settings(cam_cfg, W, H)
    if cam.assumed and depth_ds is not None:
        warnings.append(f"Camera intrinsics are assumed (horizontal FOV {cam_cfg['hfov_deg']}°). Enter calibrated fx, fy, cx, cy in Settings for metric accuracy.")
    return bgr, depth_m, cam, align, dinfo, warnings


def _save_cloud(jdir: Path, bgr, depth_m, cam: Camera):
    if depth_m is None:
        return
    H, W = depth_m.shape
    step = max(1, int(np.sqrt(H * W / CLOUD_POINTS)))
    vv, uu = np.mgrid[0:H:step, 0:W:step]
    z = depth_m[vv, uu]
    ok = z > 0
    P = cam.to_world(cam.backproject(uu[ok], vv[ok], z[ok])).astype(np.float32)
    col = bgr[vv, uu][ok][:, ::-1].astype(np.uint8)
    np.savez_compressed(jdir / "depth_cloud.npz", pts=P, colors=col)


def _save_pngs(jdir: Path, **imgs):
    for k, v in imgs.items():
        cv2.imwrite(str(jdir / f"{k}.png"), v)


def run_joints(pid: str, rgb_id: str, depth_id: str | None, params: dict | None, calib: dict | None) -> dict:
    s = get_settings()
    cfg = deep_merge(s["joints"], params or {})
    cam_cfg = deep_merge(s["camera"], calib or {})
    rgb, depth = store.get_dataset(rgb_id), (store.get_dataset(depth_id) if depth_id else None)

    def go(jid, jdir: Path):
        bgr, dm, cam, align, dinfo, warnings = _load_pair(rgb, depth, cam_cfg)
        out = jd.detect_joints(bgr, dm, cam, cfg)
        joints = out["joints"]
        _save_pngs(jdir, rgb=bgr, overlay=jd.render_overlay(bgr, joints), processed=jd.render_processed(out["maps"], bgr.shape[:2]))
        if dm is not None:
            _save_pngs(jdir, depth=jd.colorize_depth(dm))
        _save_cloud(jdir, bgr, dm, cam)
        valid = [j for j in joints if j["coordinate_valid"]]
        if not joints:
            warnings.append("No joints passed the confidence threshold. Lower 'min_confidence' or 'edge_sensitivity', or check lighting/contrast.")
        summary = {
            "joints": len(joints), "vertical": sum(j["orientation"] == "vertical" for j in joints),
            "horizontal": sum(j["orientation"] == "horizontal" for j in joints), "with_valid_3d": len(valid),
            "mean_quality_score": round(float(np.mean([j["confidence"] for j in joints])), 3) if joints else None,
        }
        result = {"inputs": {"rgb": rgb["name"], "depth": depth["name"] if depth else None}, "image": {"width": bgr.shape[1], "height": bgr.shape[0]},
                  "camera": cam.describe(), "alignment": align, "depth": dinfo, "joints": joints, "summary": summary,
                  "params": out["params"], "warnings": warnings, "images": ["rgb", "overlay", "processed"] + (["depth"] if dm is not None else [])}
        return result, {**summary, "headline": f"{len(joints)} joint(s) detected ({summary['vertical']}V / {summary['horizontal']}H)"}

    ids = [rgb_id] + ([depth_id] if depth_id else [])
    return _run(pid, "joints", {**cfg, "_calibration": cam_cfg}, ids, go)


def run_screws(pid: str, rgb_id: str, depth_id: str | None, params: dict | None, calib: dict | None) -> dict:
    s = get_settings()
    cfg = deep_merge(s["screws"], params or {})
    cam_cfg = deep_merge(s["camera"], calib or {})
    rgb, depth = store.get_dataset(rgb_id), (store.get_dataset(depth_id) if depth_id else None)

    def go(jid, jdir: Path):
        bgr, dm, cam, align, dinfo, warnings = _load_pair(rgb, depth, cam_cfg)
        out = sd.detect_screws(bgr, dm, cam, cfg)
        det, cand = out["detections"], out["candidates"]
        np.savez_compressed(jdir / "features.npz", X=out["features"])
        _save_pngs(jdir, rgb=bgr, overlay=sd.render_overlay(bgr, det, cand[:300]), processed=sd.render_processed(bgr, out["params"]))
        if dm is not None:
            _save_pngs(jdir, depth=jd.colorize_depth(dm))
        _save_cloud(jdir, bgr, dm, cam)
        if cfg.get("use_ml") and not out["ml_used"]:
            warnings.append("ML scoring was requested but no trained model exists yet; using heuristic scores. Review detections and train a model first.")
        if not det:
            warnings.append("No screw heads passed the thresholds. Adjust the radius range, polarity or confidence threshold.")
        invalid = sum(not d["coordinate_valid"] for d in det)
        if invalid:
            warnings.append(f"{invalid} detection(s) have no valid depth and therefore no 3D coordinates.")
        valid = [d for d in det if d["coordinate_valid"]]
        summary = {"screws": len(det), "candidates_rejected": len(cand), "with_valid_3d": len(valid),
                   "mean_confidence": round(float(np.mean([d["confidence"] for d in det])), 3) if det else None, "ml_used": out["ml_used"]}
        result = {"inputs": {"rgb": rgb["name"], "depth": depth["name"] if depth else None}, "image": {"width": bgr.shape[1], "height": bgr.shape[0]},
                  "camera": cam.describe(), "alignment": align, "depth": dinfo, "detections": det, "candidates": cand[:500], "summary": summary,
                  "params": out["params"], "warnings": warnings, "images": ["rgb", "overlay", "processed"] + (["depth"] if dm is not None else [])}
        return result, {**summary, "headline": f"{len(det)} screw head(s), {len(valid)} with 3D coordinates"}

    ids = [rgb_id] + ([depth_id] if depth_id else [])
    return _run(pid, "screws", {**cfg, "_calibration": cam_cfg}, ids, go)


def train_screw_model(job_id: str, labels: dict[str, bool]) -> dict:
    j = store.get_job(job_id)
    if j["module"] != "screws" or j["status"] != "succeeded":
        raise InputError("Training requires a completed screw-detection job.")
    items = {d["id"]: d for d in j["result"]["detections"] + j["result"]["candidates"]}
    feats = np.load(paths.project_dir(j["project_id"]) / "results" / job_id / "features.npz")["X"]
    X, y = [], []
    for cid, lab in labels.items():
        if cid in items and items[cid].get("_row", -1) < len(feats):
            X.append(feats[items[cid]["_row"]])
            y.append(1 if lab else 0)
    if len(X) < 4:
        raise InputError("Mark more detections/candidates as correct or incorrect before training.")
    return ml.add_samples(np.array(X, np.float32), np.array(y, np.int64), job_id)
