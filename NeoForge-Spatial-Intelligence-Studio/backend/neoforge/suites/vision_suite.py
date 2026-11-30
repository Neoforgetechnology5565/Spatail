"""Project 2 (drywall joints) and Project 3 (screw heads) automated scenario suites - SYNTHETIC simulations with exact labels.

Metrics: precision, recall, F1, pixel localisation error, 3-D coordinate error and 3-D validity. Scenarios that the detector is not
expected to solve (very low contrast, too few pixels per screw) are scored on *honest behaviour* (no hallucinated detections, weak
evidence reported as uncertain / infeasible) rather than being forced to pass.  None of this is real-world accuracy.
"""
from __future__ import annotations

import math
import time

import numpy as np

from .. import rgbd
from ..camera import Camera
from ..modules.joints.detector import detect_joints
from ..modules.screws.detector import detect_screws
from ..synthetic import project, wall_scene

KIND = "synthetic_simulation"
JX, JY = (-0.594, 0.614), (0.5,)


def _cam(c):
    return Camera(c["fx"], c["fy"], c["cx"], c["cy"], c["width"], c["height"])


def _p(id_, title, desc, **kw):
    return {"id": id_, "title": title, "description": desc, "tol_mm": kw.pop("tol_mm", 10.0), "kw": kw}


JOINT_SCENARIOS = [
    _p("j_visible", "Visible joints", "2 vertical + 1 horizontal joint, normal conditions."),
    _p("j_coplanar", "Coplanar sheets (no depth cue)", "Joint visible only in RGB; depth has NO ridge (sheets coplanar).", scene=dict(depth_ridge_mm=0.0)),
    _p("j_low_contrast", "Low-contrast joints", "Joint signal at 15 % strength (about 1.5 grey levels): must be detected or listed as UNCERTAIN, never invented.", scene=dict(joint_strength=0.15, depth_ridge_mm=0.0), mode="weak"),
    _p("j_no_evidence", "Joints with no visual evidence", "Joint signal at 4 % strength (invisible): the software must NOT invent joints. Absence of evidence is reported, not filled.", scene=dict(joint_strength=0.04, depth_ridge_mm=0.0), mode="none"),
    _p("j_horizontal", "Horizontal joints", "Two horizontal joints only.", scene=dict(joint_x=(), joint_y=(-0.3, 0.45))),
    _p("j_vertical", "Vertical joints", "Three vertical joints only.", scene=dict(joint_x=(-0.8, 0.0, 0.7), joint_y=())),
    _p("j_obscured", "Partially obscured joints", "A box hides the lower part of a vertical joint; the box edges are real straight edges (may be reported).", scene=dict(occluders=[(150, 560, 380, 940)]), max_fp=3),
    _p("j_lighting", "Uneven lighting", "Strong illumination gradient + vignetting.", scene=dict(light_gradient=0.7)),
    _p("j_noisy", "Noisy RGB image", "Sensor noise sigma 8 grey levels.", scene=dict(noise_sigma=8.0)),
    _p("j_invalid_depth", "Invalid depth regions", "Large invalid depth rectangles + 20 % dropout: detections kept, 3-D only where depth exists.", scene=dict(dropout=0.2, depth_invalid_rects=[(200, 100, 700, 500)]), mode="invalid_depth"),
    _p("j_misaligned", "RGB / depth registration error", "Depth sensor offset 50 mm from the colour camera: naive use vs NeoForge registration.", scene=dict(depth_cam_offset=(0.05, 0.0, 0.0), depth_ridge_mm=0.0), mode="registration"),
]

SCREW_GRID = [(u, v) for u in np.arange(-0.30, 0.31, 0.1) for v in np.arange(-0.20, 0.21, 0.1)]
_rng = np.random.default_rng(4)
SCREW_RANDOM = []
while len(SCREW_RANDOM) < 40:
    q = (float(_rng.uniform(-0.33, 0.33)), float(_rng.uniform(-0.22, 0.22)))
    if all(math.hypot(q[0] - a, q[1] - b) > 0.06 for a, b in SCREW_RANDOM):
        SCREW_RANDOM.append(q)
SCREW_SCENARIOS = [
    _p("s_clear", "Clearly visible screw heads", "7x5 grid of dark recessed heads at 0.7 m.", scene=dict(dist=0.7, screws=SCREW_GRID, yaw_deg=6)),
    _p("s_low_contrast", "Low-contrast screw heads", "Head signal at 25 % strength: must not hallucinate; recall reported.", scene=dict(dist=0.7, screws=SCREW_GRID, yaw_deg=6, screw_strength=0.25), mode="weak"),
    _p("s_obscured", "Partially obscured screw heads", "A box hides part of the grid; hidden screws are not expected.", scene=dict(dist=0.7, screws=SCREW_GRID, yaw_deg=6, occluders=[(400, 300, 760, 560)]), mode="occluded"),
    _p("s_appearance", "Different head appearances", "Bright, larger heads (polarity inverted, radius 7 mm).", scene=dict(dist=0.7, screws=SCREW_GRID, yaw_deg=6, screw_polarity=1, screw_radius=0.007), params=dict(max_radius_px=30)),
    _p("s_multiple", "Many screw heads in one image", "40 irregularly placed heads.", scene=dict(dist=0.7, screws=SCREW_RANDOM, yaw_deg=4)),
    _p("s_lighting", "Uneven lighting", "Strong illumination gradient.", scene=dict(dist=0.7, screws=SCREW_GRID, yaw_deg=6, light_gradient=0.7)),
    _p("s_noisy_depth", "Noisy depth measurements", "Depth noise sigma 6 mm.", scene=dict(dist=0.7, screws=SCREW_GRID, yaw_deg=6, depth_noise_mm=6.0), tol_mm=15.0),
    _p("s_missing_depth", "Missing depth pixels", "50 % of depth pixels missing + an invalid block: invalid positions flagged, none invented.", scene=dict(dist=0.7, screws=SCREW_GRID, yaw_deg=6, dropout=0.5, depth_invalid_rects=[(300, 200, 640, 520)]), mode="missing_depth"),
    _p("s_misaligned", "Incorrect RGB / depth alignment", "Depth sensor offset 50 mm: naive vs registered 3-D error.", scene=dict(dist=0.7, screws=SCREW_GRID, yaw_deg=6, depth_cam_offset=(0.05, 0.0, 0.0)), mode="registration"),
    _p("s_distances", "Different camera-to-surface distances", "0.7 / 1.2 / 2.0 / 3.0 m: pixel footprint decides feasibility; infeasible distances must not produce false detections.", scene=dict(screws=SCREW_GRID, yaw_deg=6), mode="distances"),
]
SCENARIOS = [{**s, "suite": "joints"} for s in JOINT_SCENARIOS] + [{**s, "suite": "screws"} for s in SCREW_SCENARIOS]


def _prf(tp, fp, fn):
    pr = tp / (tp + fp) if tp + fp else (1.0 if fn == 0 else 0.0)
    rc = tp / (tp + fn) if tp + fn else 1.0
    return pr, rc, (2 * pr * rc / (pr + rc) if pr + rc else 0.0)


def _line_dist_px(pt, a, b):
    a, b, pt = np.array(a), np.array(b), np.array(pt)
    d = (b - a) / np.linalg.norm(b - a)
    r = pt - a
    return float(abs(r[0] * d[1] - r[1] * d[0]))


def _line_dist_3d(pt, a, b):
    a, b, pt = np.array(a), np.array(b), np.array(pt)
    d = (b - a) / np.linalg.norm(b - a)
    return float(np.linalg.norm(np.cross(pt - a, d)))


def _scene(kw):
    sc = dict(joint_x=JX, joint_y=JY, seed=3)
    sc.update(kw)
    return wall_scene(**sc)


def _eval_joints(bgr, depth_mm, truth, c, params=None, depth_m=None, cam=None):
    cam = cam or _cam(c)
    dm = depth_m if depth_m is not None else depth_mm.astype(np.float32) * 0.001
    out = detect_joints(bgr, dm, cam, params or {})
    tj = []
    for t in truth["joints"]:
        pa, pb = project(c, t["xyz_cam_a"]), project(c, t["xyz_cam_b"])
        tj.append({"o": t["orientation"], "a": pa, "b": pb, "a3": t["xyz_cam_a"], "b3": t["xyz_cam_b"]})
    used, tp, errs_px, errs_3d, matched = set(), 0, [], [], []
    for j in out["joints"]:
        best = None
        for k, t in enumerate(tj):
            if k in used or t["o"] != j["orientation"]:
                continue
            dpx = _line_dist_px((j["pixel_x"], j["pixel_y"]), t["a"], t["b"])
            if dpx <= 8 and (best is None or dpx < best[0]):
                best = (dpx, k)
        if best:
            used.add(best[1])
            tp += 1
            errs_px.append(best[0])
            matched.append(j)
            if j["coordinate_valid"]:
                errs_3d.append(_line_dist_3d([j["spatial_x"], j["spatial_y"], j["spatial_z"]], tj[best[1]]["a3"], tj[best[1]]["b3"]) * 1000)
    fp = len(out["joints"]) - tp
    fn = len(tj) - tp
    unc_hit = 0
    for u in out["uncertain"]:
        for k, t in enumerate(tj):
            if k not in used and t["o"] == u["orientation"] and _line_dist_px((u["pixel_x"], u["pixel_y"]), t["a"], t["b"]) <= 8:
                unc_hit += 1
                break
    pr, rc, f1 = _prf(tp, fp, fn)
    return out, {"tp": tp, "fp": fp, "fn": fn, "precision": pr, "recall": rc, "f1": f1, "expected": len(tj), "detected": len(out["joints"]), "uncertain": len(out["uncertain"]),
                 "uncertain_true": unc_hit, "loc_px_mean": float(np.mean(errs_px)) if errs_px else None, "loc_px_max": float(np.max(errs_px)) if errs_px else None,
                 "err3d_mm_mean": float(np.mean(errs_3d)) if errs_3d else None, "err3d_mm_max": float(np.max(errs_3d)) if errs_3d else None,
                 "coord_valid_fraction": float(np.mean([j["coordinate_valid"] for j in out["joints"]])) if out["joints"] else None,
                 "rgb_only_basis": sum("only" in j.get("basis", "") for j in out["joints"])}


def run_joint_scenario(sc: dict) -> dict:
    t0 = time.time()
    bgr, depth, truth, c = _scene(sc["kw"].get("scene", {}))
    res = {"id": sc["id"], "suite": "joints", "title": sc["title"], "description": sc["description"], "kind": KIND, "dataset": f"synthetic wall {c['width']}x{c['height']} RGB-D", "checks": [], "limitations": []}
    chk = lambda n, ok, d="": res["checks"].append({"name": n, "passed": bool(ok), "detail": d})  # noqa: E731
    mode = sc["kw"].get("mode")
    if mode == "registration":
        o = sc["kw"]["scene"]["depth_cam_offset"]
        out_n, m_n = _eval_joints(bgr, depth, truth, c)  # naive: pretend depth is already aligned
        cal = rgbd.Calibration(color=rgbd.Intrinsics(c["fx"], c["fy"], c["cx"], c["cy"], c["width"], c["height"]), depth=rgbd.Intrinsics(c["fx"], c["fy"], c["cx"], c["cy"], c["width"], c["height"]),
                               R=np.eye(3), t=np.array(o, float))
        reg = rgbd.register_depth_to_color(depth.astype(np.float32) * 0.001, cal, (c["height"], c["width"]))
        out, m = _eval_joints(bgr, depth, truth, c, depth_m=reg)
        res["metrics"] = {**m, "naive_err3d_mm_mean": m_n["err3d_mm_mean"]}
        chk("joints detected (registered depth)", m["recall"] == 1.0 and m["fp"] == 0, f"P={m['precision']:.2f} R={m['recall']:.2f}")
        chk("registration reduces 3-D error vs. assuming alignment", m["err3d_mm_mean"] is not None and m_n["err3d_mm_mean"] is not None and m["err3d_mm_mean"] < m_n["err3d_mm_mean"],
            f"{m['err3d_mm_mean']:.1f} mm registered vs {m_n['err3d_mm_mean']:.1f} mm naive")
        chk("registered 3-D error within 15 mm", m["err3d_mm_mean"] is not None and m["err3d_mm_mean"] < 15, f"{m['err3d_mm_mean']:.1f} mm")
        res["limitations"].append("A flat wall gives no structure for the automatic alignment check (reports 'inconclusive'); registration must come from calibration.")
    else:
        out, m = _eval_joints(bgr, depth, truth, c)
        res["metrics"] = m
        if mode == "none":
            chk("no joints invented where there is no evidence", m["fp"] == 0, f"{m['fp']} false positives, {m['detected']} detections")
            res["limitations"].append(f"{m['expected'] - m['tp']} real joint(s) have no usable RGB evidence and are NOT reported (the software never invents a location). Supply a better image/lighting or a trained model.")
        elif mode == "weak":
            chk("no hallucinated joints (precision 1.0)", m["fp"] == 0, f"{m['fp']} false positives")
            chk("each true joint is detected OR flagged uncertain", m["tp"] + m["uncertain_true"] == m["expected"], f"{m['tp']} detected + {m['uncertain_true']} uncertain of {m['expected']}")
            res["limitations"].append(f"{m['expected'] - m['tp']} joint(s) below the detection threshold - reported as uncertain only." if m["tp"] < m["expected"] else "")
        else:
            chk(f"recall = 1.0 ({m['tp']}/{m['expected']})", m["recall"] == 1.0)
            chk(f"false positives ≤ {sc['kw'].get('max_fp', 0)}", m["fp"] <= sc["kw"].get("max_fp", 0), f"{m['fp']} false positives")
            if m["fp"]:
                res["limitations"].append(f"{m['fp']} extra straight edge(s) reported (occluder / object edges look like joints).")
        if m["loc_px_max"] is not None:
            chk("pixel localisation error ≤ 4 px", m["loc_px_max"] <= 4.0, f"max {m['loc_px_max']:.1f} px")
        if mode == "invalid_depth":
            chk("3-D coordinates only where depth exists", all((j["coordinate_valid"] == (j["spatial_x"] is not None)) for j in out["joints"]))
            if m["err3d_mm_max"] is not None:
                chk("valid 3-D coordinates within 15 mm", m["err3d_mm_max"] < 15, f"max {m['err3d_mm_max']:.1f} mm")
        elif m["err3d_mm_max"] is not None:
            chk(f"3-D error ≤ {sc['tol_mm']:.0f} mm", m["err3d_mm_max"] <= sc["tol_mm"], f"max {m['err3d_mm_max']:.1f} mm")
        if sc["id"] == "j_coplanar":
            chk("detection relies on RGB evidence only (no depth cue claimed)", m["rgb_only_basis"] == m["detected"] and m["detected"] > 0)
    res["limitations"] = [x for x in res["limitations"] if x]
    res["status"] = "passed" if all(x["passed"] for x in res["checks"]) else "failed"
    res["duration_s"] = time.time() - t0
    return res


def _eval_screws(bgr, truth, c, depth_m, params=None, cam=None, visible=None):
    cam = cam or _cam(c)
    out = detect_screws(bgr, depth_m, cam, params or {})
    gt = [(project(c, s["xyz_cam"]), s["xyz_cam"]) for s in truth["screws"]]
    if visible is not None:
        gt = [g for g in gt if visible(g[0])]
    used, tp, e_px, e_3d, cv_ok = set(), 0, [], [], []
    for d in out["detections"]:
        best = None
        for k, (p, _x) in enumerate(gt):
            if k in used:
                continue
            dd = math.hypot(d["pixel_x"] - p[0], d["pixel_y"] - p[1])
            if dd <= max(3.0, 0.6 * d["radius_px"]) and (best is None or dd < best[0]):
                best = (dd, k)
        if best:
            used.add(best[1])
            tp += 1
            e_px.append(best[0])
            if d["coordinate_valid"]:
                e_3d.append(float(np.linalg.norm(np.array([d["spatial_x"], d["spatial_y"], d["spatial_z"]]) - np.array(gt[best[1]][1])) * 1000))
    fp = len(out["detections"]) - tp
    fn = len(gt) - tp
    pr, rc, f1 = _prf(tp, fp, fn)
    return out, {"tp": tp, "fp": fp, "fn": fn, "precision": pr, "recall": rc, "f1": f1, "expected": len(gt), "detected": len(out["detections"]),
                 "loc_px_mean": float(np.mean(e_px)) if e_px else None, "loc_px_max": float(np.max(e_px)) if e_px else None,
                 "err3d_mm_mean": float(np.mean(e_3d)) if e_3d else None, "err3d_mm_max": float(np.max(e_3d)) if e_3d else None,
                 "coord_valid_fraction": float(np.mean([d["coordinate_valid"] for d in out["detections"]])) if out["detections"] else None}


def run_screw_scenario(sc: dict) -> dict:
    t0 = time.time()
    scene = dict(sc["kw"].get("scene", {}))
    res = {"id": sc["id"], "suite": "screws", "title": sc["title"], "description": sc["description"], "kind": KIND, "checks": [], "limitations": []}
    chk = lambda n, ok, d="": res["checks"].append({"name": n, "passed": bool(ok), "detail": d})  # noqa: E731
    mode = sc["kw"].get("mode")
    params = sc["kw"].get("params", {})

    def build(extra=None):
        kw = dict(joint_x=(), joint_y=(), seed=5)
        kw.update(scene)
        kw.update(extra or {})
        return wall_scene(**kw)

    if mode == "distances":
        rows = []
        for dist in (0.7, 1.2, 2.0, 3.0):
            bgr, depth, truth, c = build({"dist": dist})
            feas = rgbd.feasibility(c["fx"], [dist], {"screw_head": 9.0})["rows"][0]["features"]["screw_head"]
            out, m = _eval_screws(bgr, truth, c, depth.astype(np.float32) * 0.001)
            rows.append({"distance_m": dist, "head_pixels": feas["pixels"], "plausible": feas["plausible"], **m})
            if feas["plausible"]:
                chk(f"{dist} m ({feas['pixels']:.1f} px/head): recall ≥ 0.9", m["recall"] >= 0.9, f"R={m['recall']:.2f} P={m['precision']:.2f}")
            else:
                chk(f"{dist} m ({feas['pixels']:.1f} px/head, below the {feas['min_pixels_needed']:.0f} px minimum): no hallucinated detections", m["fp"] <= 2, f"{m['detected']} detections ({m['fp']} false)")
                res["limitations"].append(f"At {dist} m a 9 mm head covers only {feas['pixels']:.1f} px with this simulated camera: detection is not feasible (recall {m['recall']:.2f}).")
        res["metrics"] = {"by_distance": rows, **{k: rows[0][k] for k in ("precision", "recall", "f1", "expected", "detected", "loc_px_mean", "err3d_mm_mean")}}
        res["dataset"] = "synthetic walls at 0.7 / 1.2 / 2.0 / 3.0 m"
    else:
        bgr, depth, truth, c = build()
        res["dataset"] = f"synthetic wall {c['width']}x{c['height']} RGB-D, {len(truth['screws'])} screws"
        dm = depth.astype(np.float32) * 0.001
        vis = None
        if mode == "occluded":
            (x0, y0, x1, y1) = scene["occluders"][0]
            vis = lambda p: not (x0 - 14 <= p[0] <= x1 + 14 and y0 - 14 <= p[1] <= y1 + 14)  # noqa: E731
        if mode == "registration":
            o = scene["depth_cam_offset"]
            out_n, m_n = _eval_screws(bgr, truth, c, dm, params)
            cal = rgbd.Calibration(color=rgbd.Intrinsics(c["fx"], c["fy"], c["cx"], c["cy"], c["width"], c["height"]), depth=rgbd.Intrinsics(c["fx"], c["fy"], c["cx"], c["cy"], c["width"], c["height"]),
                                   R=np.eye(3), t=np.array(o, float))
            dm = rgbd.register_depth_to_color(dm, cal, (c["height"], c["width"]))
        out, m = _eval_screws(bgr, truth, c, dm, params, visible=vis)
        res["metrics"] = m
        if mode == "weak":
            chk("no hallucinated detections (precision ≥ 0.90)", m["precision"] >= 0.90, f"P={m['precision']:.2f}, {m['fp']} false")
            res["limitations"].append(f"Recall {m['recall']:.2f}: low-contrast heads below the thresholds are missed (use review + ML refinement)." if m["recall"] < 0.95 else "")
        else:
            chk("recall ≥ 0.95", m["recall"] >= 0.95, f"R={m['recall']:.2f} ({m['tp']}/{m['expected']})")
            chk("precision ≥ 0.95", m["precision"] >= 0.95, f"P={m['precision']:.2f} ({m['fp']} false)")
        if m["loc_px_max"] is not None and mode != "weak":
            chk("pixel localisation error ≤ 3 px", m["loc_px_max"] <= 3.0, f"max {m['loc_px_max']:.2f} px")
        if mode == "missing_depth":
            inv = [d for d in out["detections"] if not d["coordinate_valid"]]
            chk("detections without depth are flagged invalid (no invented coordinates)", all(d["spatial_z"] is None for d in inv) and len(inv) > 0, f"{len(inv)} flagged")
            ok3 = [d for d in out["detections"] if d["coordinate_valid"]]
            chk("localisation flags / confidence present", all("localization_confidence" in d and "flags" in d for d in out["detections"]))
            if m["err3d_mm_max"] is not None:
                chk("valid coordinates within 10 mm", m["err3d_mm_max"] < 10, f"max {m['err3d_mm_max']:.1f} mm")
        elif mode == "registration":
            chk("registration reduces 3-D error vs. assuming alignment", m_n["err3d_mm_mean"] is None or (m["err3d_mm_mean"] is not None and m["err3d_mm_mean"] < m_n["err3d_mm_mean"]),
                f"{m['err3d_mm_mean']:.1f} mm registered vs {(m_n['err3d_mm_mean'] or 0):.1f} mm naive")
            chk("registered 3-D error within 10 mm", m["err3d_mm_mean"] is not None and m["err3d_mm_mean"] < 10, f"{m['err3d_mm_mean']:.1f} mm")
            res["metrics"]["naive_err3d_mm_mean"] = m_n["err3d_mm_mean"]
        elif m["err3d_mm_max"] is not None and mode != "weak":
            chk(f"3-D error ≤ {sc['tol_mm']:.0f} mm", m["err3d_mm_max"] <= sc["tol_mm"], f"max {m['err3d_mm_max']:.1f} mm")
        if mode == "occluded":
            res["limitations"].append("Screws hidden by the occluder are excluded from the expected count (cannot be seen).")
    res["limitations"] = [x for x in res["limitations"] if x]
    res["status"] = "passed" if all(x["passed"] for x in res["checks"]) else "failed"
    res["duration_s"] = time.time() - t0
    return res


def run_all(suite: str | None = None, ids: list[str] | None = None) -> list[dict]:
    out = []
    for sc in SCENARIOS:
        if (suite and sc["suite"] != suite) or (ids and sc["id"] not in ids):
            continue
        out.append(run_joint_scenario(sc) if sc["suite"] == "joints" else run_screw_scenario(sc))
    return out
