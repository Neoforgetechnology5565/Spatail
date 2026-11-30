"""Project 1 automated scenario suite (SYNTHETIC simulations with exact geometric ground truth).

Every scenario generates a point cloud with a known room, runs the real pipeline and checks wall detection, corners, ceiling,
wall lengths, DXF export, JSON export and the reliability assessment.  These are simulation tests of geometric correctness;
they are NOT evidence of real-world accuracy (which needs physical reference measurements).
"""
from __future__ import annotations

import math
import os
import tempfile
import time

import numpy as np

from ..modules.room import export as rx
from ..modules.room.pipeline import run_room_pipeline
from ..synthetic import ACUTE_ROOM, DIAG_ROOM, IRREGULAR_ROOM, L_ROOM, RECT_ROOM, synth_scene

KIND = "synthetic_simulation"
RECT_FURN = [(1.5, 3.2, 1.6, 0.9, 0.75), (4.2, 1.0, 1.0, 1.0, 0.5), (0.4, 1.6, 0.6, 2.2, 2.1), (3.0, 2.0, 0.8, 0.8, 0.8)]


def _s(id_, title, poly, desc, tol_mm=20.0, expect=None, **kw):
    return {"id": id_, "title": title, "poly": poly, "description": desc, "tol_mm": tol_mm, "expect": expect or {}, "kw": kw}


SCENARIOS = [
    _s("empty_rect", "Empty rectangular room", RECT_ROOM, "5.2 x 3.8 m, no furniture, door opening, yawed 13 deg."),
    _s("furnished_rect", "Furnished rectangular room", RECT_ROOM, "Table, bed, sofa and a 2.1 m wardrobe against a wall; single scanner viewpoint (occlusion simulated).",
       furniture=RECT_FURN, scanner=(2.6, 1.9, 1.2)),
    _s("diagonal_walls", "Room with a diagonal (45 deg) wall", DIAG_ROOM, "Pentagon with one 2.83 m diagonal wall; orientation must be preserved.", expect={"diagonal": 1}),
    _s("internal_corners", "L-shaped room with internal partition", [(0, 0), (7, 0), (7, 4), (3.5, 4), (3.5, 6.5), (0, 6.5)],
       "Concave L outline (reflex corner) plus a full-height interior partition; two scanner stations.",
       partitions=[((2.0, 0), (2.0, 2.5))], scanner=[(1.0, 4.0, 1.2), (5.0, 1.0, 1.2), (3.0, 1.0, 1.2)], expect={"reflex": 1, "interior_walls": 1}),
    _s("missing_floor", "Missing floor returns", RECT_ROOM, "No floor points at all and furniture in the room: floor level must be ESTIMATED and flagged; ceiling height within its reported uncertainty.",
       floor=False, furniture=[(1.5, 3.0, 1.4, 0.8, 0.75)], expect={"height_estimated": True}),
    _s("occluded_walls", "Partially occluded walls", RECT_ROOM, "Two 2.2 m cabinets hide most of two walls from the scanner; hidden stretches must be marked inferred.",
       furniture=[(2.6, 0.35, 3.0, 0.5, 2.2), (0.35, 2.0, 0.5, 1.8, 2.2)], scanner=(2.6, 2.4, 1.2), expect={"inferred_walls": 1}),
    _s("incomplete_ceiling", "Incomplete ceiling returns", RECT_ROOM, "Half of the ceiling has no returns.", ceiling_drop=[(0, 0, 5.2, 2.0)], expect={"ceiling_coverage_lt": 0.8}),
    _s("noisy_cloud", "Noisy point cloud (12 mm sigma)", RECT_ROOM, "Sensor noise 12 mm; tolerance relaxed to 30 mm.", noise=0.012, tol_mm=30.0, outliers=600),
    _s("sparse_cloud", "Sparse point cloud", RECT_ROOM, "Only 120 points/m2.", density=120, tol_mm=30.0),
    _s("irregular_room", "Non-rectangular room (no right angles)", IRREGULAR_ROOM, "Hexagon with oblique walls (no right angles).", expect={"no_right_angles": True}),
    _s("acute_corner", "Acute and obtuse corners", ACUTE_ROOM, "Trapezoid with a 53 deg acute corner.", expect={"acute": 1}),
]


def _angles(poly):
    """Interior angles (0-360, reflex > 180) of a simple polygon."""
    p = np.asarray(poly, float)
    if 0.5 * np.sum(p[:, 0] * np.roll(p[:, 1], -1) - p[:, 1] * np.roll(p[:, 0], -1)) < 0:
        p = p[::-1]
    n = len(p)
    out = []
    for i in range(n):
        a, b = p[i - 1] - p[i], p[(i + 1) % n] - p[i]
        ang = math.degrees(math.acos(np.clip(a @ b / (np.linalg.norm(a) * np.linalg.norm(b)), -1, 1)))
        cross = (p[i] - p[i - 1])[0] * b[1] - (p[i] - p[i - 1])[1] * b[0]
        out.append(ang if cross > 0 else 360 - ang)
    return out


def run_scenario(sc: dict, workdir: str | None = None) -> dict:
    t0 = time.time()
    wd = workdir or tempfile.mkdtemp(prefix="nf_suite_")
    kw = dict(sc["kw"])
    pts, truth = synth_scene(sc["poly"], height=2.6, yaw_deg=13, seed=5, **kw)
    path = os.path.join(wd, f"{sc['id']}.xyz")
    np.savetxt(path, pts, fmt="%.4f")
    out = {"id": sc["id"], "title": sc["title"], "description": sc["description"], "kind": KIND, "dataset": f"synthetic: {sc['id']} ({len(pts):,} pts)",
           "expected": {"walls": truth["n_walls"], "corners": truth["n_walls"], "ceiling_height_m": truth["height"], "tolerance_mm": sc["tol_mm"]}, "checks": [], "limitations": []}

    def check(name, ok, detail=""):
        out["checks"].append({"name": name, "passed": bool(ok), "detail": detail})

    try:
        r, _ = run_room_pipeline(path, {})
    except Exception as exc:  # noqa: BLE001
        check("pipeline runs", False, f"{type(exc).__name__}: {exc}")
        out.update({"status": "failed", "duration_s": time.time() - t0})
        return out
    room = r["rooms"][0]
    walls = room["walls"]
    tol = sc["tol_mm"] / 1000.0
    exp_len = sorted(truth["edge_lengths"])
    got_len = sorted(w["length"] for w in walls)
    check("wall detection: count", len(walls) == truth["n_walls"], f"{len(walls)} detected / {truth['n_walls']} expected")
    check("corner detection: count", len(room["corners"]) == truth["n_walls"], f"{len(room['corners'])} detected / {truth['n_walls']} expected")
    errs = [abs(a - b) for a, b in zip(got_len, exp_len)] if len(got_len) == len(exp_len) else [9.99]
    out["localization_error_mm"] = float(max(errs) * 1000)
    out["wall_length_errors_mm"] = [round(e * 1000, 1) for e in errs]
    check(f"wall lengths within ±{sc['tol_mm']:.0f} mm", max(errs) <= tol, f"max error {max(errs) * 1000:.1f} mm")
    ga, ea = sorted(c["interior_angle_deg"] for c in room["corners"]), sorted(_angles(sc["poly"]))
    check("corner angles within 1.5 deg", len(ga) == len(ea) and max(abs(a - b) for a, b in zip(ga, ea)) <= 1.5, f"max {max(abs(a - b) for a, b in zip(ga, ea)):.2f} deg" if len(ga) == len(ea) else "count mismatch")
    check("room area within 1 %", abs(room["area"] - truth["area"]) / truth["area"] < 0.01, f"{room['area']:.2f} vs {truth['area']:.2f} m2")
    h_err = abs(r["ceiling_height"] - truth["height"])
    unc = r["elevations"]["height"]["uncertainty_mm"] / 1000
    if sc["expect"].get("height_estimated"):
        check("ceiling height flagged ESTIMATED", not r["elevations"]["height"]["measured"])
        check("height error within 2x reported uncertainty", h_err <= max(2 * unc, 0.02), f"error {h_err * 1000:.1f} mm vs ±{unc * 1000:.0f} mm")
    else:
        check("ceiling detected", r["ceiling"]["detected"])
        check(f"ceiling height within ±{sc['tol_mm']:.0f} mm", h_err <= tol, f"error {h_err * 1000:.1f} mm")
    e = sc["expect"]
    if "diagonal" in e:
        check("diagonal wall preserved (not forced to 90 deg)", sum(w["diagonal"] for w in walls) == e["diagonal"])
    if "reflex" in e:
        check("internal (reflex) corner detected", sum(c["type"] == "reflex" for c in room["corners"]) == e["reflex"])
    if "interior_walls" in e:
        check("interior wall detected", len(room["interior_walls"]) == e["interior_walls"], f"{len(room['interior_walls'])} found")
        check("internal junction corner computed", len(room["junction_corners"]) >= 1)
    if "acute" in e:
        check("acute corner classified", sum(c["angle_class"] == "acute" for c in room["corners"]) == e["acute"])
    if e.get("no_right_angles"):
        check("no corner forced to 90 deg", all(abs(c["interior_angle_deg"] - 90) > 5 for c in room["corners"]))
    if "inferred_walls" in e:
        check("occluded stretch marked inferred (not silently filled)", sum(w["status"] != "measured" for w in walls) >= e["inferred_walls"])
        check("anomaly raised for the gap", any(a["code"] in ("large_gap", "disconnected_segments") for a in r["reliability"]["anomalies"]))
    if "ceiling_coverage_lt" in e:
        check("incomplete ceiling reported", (r["ceiling"]["coverage_fraction"] or 1) < e["ceiling_coverage_lt"], f"coverage {(r['ceiling']['coverage_fraction'] or 0) * 100:.0f} %")
    if sc["id"] == "missing_floor":
        check("floor-estimated anomaly raised", any(a["code"] == "floor_estimated" for a in r["reliability"]["anomalies"]))
    # exports + reliability
    try:
        import ezdxf

        dxf = os.path.join(wd, f"{sc['id']}.dxf")
        rx.to_dxf(r, "mm", dxf)
        d = ezdxf.readfile(dxf)
        check("DXF export valid (audit clean, dimensions present)", not d.audit().errors and len([x for x in d.modelspace() if x.dxftype() == "DIMENSION"]) == len(walls))
    except Exception as exc:  # noqa: BLE001
        check("DXF export valid", False, str(exc))
    doc = rx.to_json_v2(r, {"name": "suite"}, {"id": sc["id"]}, "mm")
    probs = rx.validate_json_v2(doc)
    check("JSON export valid and complete", not probs, "; ".join(probs[:2]))
    rel = r["reliability"]
    check("reliability assessment produced", rel["level"] in ("high", "moderate", "low") and "anomalies" in rel and "metrics" in rel)
    out["detected"] = {"walls": len(walls), "corners": len(room["corners"]), "interior_walls": len(room["interior_walls"]), "ceiling_height_m": r["ceiling_height"]}
    out["reliability"] = {"level": rel["level"], "score": rel["score"], "anomalies": [a["code"] for a in rel["anomalies"]]}
    out["limitations"] = [a["message"] for a in rel["anomalies"] if a["severity"] != "info"][:3]
    ok = all(c["passed"] for c in out["checks"])
    out.update({"status": "passed" if ok else "failed", "duration_s": time.time() - t0})
    return out


def run_all(ids: list[str] | None = None) -> list[dict]:
    wd = tempfile.mkdtemp(prefix="nf_suite_")
    return [run_scenario(s, wd) for s in SCENARIOS if not ids or s["id"] in ids]
