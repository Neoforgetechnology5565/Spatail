"""Project 1 scenario suite + robustness / regression tests (synthetic geometry with exact ground truth)."""
import json

import numpy as np
import pytest

from neoforge.modules import validation as V
from neoforge.modules.room import export as rx
from neoforge.modules.room.pipeline import run_room_pipeline
from neoforge.suites.room_suite import SCENARIOS, run_scenario
from neoforge.synthetic import RECT_ROOM, synth_scene


@pytest.mark.parametrize("sc", SCENARIOS, ids=[s["id"] for s in SCENARIOS])
def test_scenario(sc, tmp_path):
    res = run_scenario(sc, str(tmp_path))
    failed = [f"{c['name']}: {c['detail']}" for c in res["checks"] if not c["passed"]]
    assert res["status"] == "passed", failed


def _cloud(tmp_path, name="t.xyz", **kw):
    kw.setdefault("yaw_deg", 9)
    pts, truth = synth_scene(RECT_ROOM, height=2.6, seed=5, **kw)
    p = tmp_path / name
    np.savetxt(p, pts, fmt="%.4f")
    return p, truth, pts


def test_missing_floor_is_estimated_not_measured_and_user_reference_makes_it_measured(tmp_path):
    p, truth, pts = _cloud(tmp_path, floor=False, offset=(3, -2, 0.5))
    r, _ = run_room_pipeline(p, {})
    assert r["elevations"]["floor"]["source"] == "wall_bottom" and r["elevations"]["height"]["measured"] is False
    assert any(a["code"] == "floor_estimated" for a in r["reliability"]["anomalies"])
    assert r["elevations"]["height"]["uncertainty_mm"] >= 15
    # user-defined floor elevation (scan Z of the floor = 0.5 m) -> measured reference, near-exact height
    r2, _ = run_room_pipeline(p, {"floor_elevation": 0.5})
    assert r2["elevations"]["floor"]["source"] == "user" and r2["elevations"]["height"]["measured"] is True
    assert r2["ceiling_height"] == pytest.approx(2.6, abs=0.01)
    # user-defined room height
    r3, _ = run_room_pipeline(p, {"ceiling_height_user": 2.6})
    assert r3["elevations"]["floor"]["source"] == "user_height" and r3["ceiling_height"] == pytest.approx(2.6, abs=1e-6)
    # relative measurement always available: ceiling elevation in the scan frame
    assert r["elevations"]["ceiling"]["elevation_scan_m"] == pytest.approx(0.5 + 2.6, abs=0.02)


def test_furniture_planes_are_rejected_and_listed(tmp_path):
    p, truth, _ = _cloud(tmp_path, furniture=[(2.6, 1.9, 1.2, 1.0, 0.8), (1.0, 3.2, 1.4, 0.7, 1.2), (4.5, 2.5, 0.5, 1.5, 2.0)], scanner=[(1.5, 1.0, 1.2), (3.5, 3.0, 1.2)])
    r, _ = run_room_pipeline(p, {})
    assert len(r["rooms"][0]["walls"]) == 4 and r["stats"]["objects_rejected"] >= 3
    assert all(x["reason"] for x in r["rejected_planes"])
    assert r["summary"]["area"] == pytest.approx(19.76, abs=0.1)


def test_true_wall_orientation_is_preserved_not_snapped(tmp_path):
    poly = [(0, 0), (6, 0), (6.0 + 0.7, 3.0), (0, 3.0)]  # one wall tilted ~ 8.1 deg from the grid
    pts, truth = synth_scene(poly, height=2.6, seed=5, yaw_deg=0)
    p = tmp_path / "tilted.xyz"
    np.savetxt(p, pts, fmt="%.4f")
    r, _ = run_room_pipeline(p, {})
    ang = sorted(((w["orientation_deg"] + 45) % 90) - 45 for w in r["rooms"][0]["walls"])  # signed deviation from grid
    assert max(abs(a) for a in ang) > 7.5, "oblique wall must keep its real orientation"
    assert sorted(round(w["length"], 2) for w in r["rooms"][0]["walls"]) == sorted(round(x, 2) for x in truth["edge_lengths"])


def test_uncertainty_is_calibrated_on_noise(tmp_path):
    """Reported 1-sigma uncertainty must be of the same order as the actual error (not wildly optimistic)."""
    errs, sig = [], []
    for seed in range(4):
        pts, truth = synth_scene(RECT_ROOM, height=2.6, seed=seed, noise=0.010, yaw_deg=5)
        p = tmp_path / f"n{seed}.xyz"
        np.savetxt(p, pts, fmt="%.4f")
        r, _ = run_room_pipeline(p, {})
        w = sorted(r["rooms"][0]["walls"], key=lambda x: x["length"])
        errs += [abs(a["length"] - b) * 1000 for a, b in zip(w, sorted(truth["edge_lengths"]))]
        sig += [a["uncertainty_mm"] for a in w]
    assert max(errs) < 3 * max(sig) + 5  # errors stay within ~3 sigma
    assert max(errs) < 20  # and within the buyer's target on this clean simulated data


def test_json_v2_schema_and_pdf(tmp_path):
    p, truth, _ = _cloud(tmp_path, furniture=[(2.6, 1.9, 1.2, 1.0, 0.8)])
    r, _ = run_room_pipeline(p, {})
    doc = rx.to_json_v2(r, {"name": "T", "id": "p1"}, {"id": "j1"}, "mm")
    assert rx.validate_json_v2(doc) == []
    txt = json.dumps(doc, allow_nan=False)
    back = json.loads(txt)
    assert back["schema_version"] == "2.0" and back["accuracy_target"]["status"] == "not_validated"
    assert {"id", "start_m", "end_m", "length_m", "uncertainty_mm_1sigma", "status", "confidence"} <= set(back["walls"][0])
    assert {"x_m", "y_m", "interior_angle_deg", "uncertainty_mm_1sigma"} <= set(back["corners"][0])
    assert {"score", "level", "metrics", "anomalies"} <= set(back["reliability"])
    assert back["technical_assessment"]["recommendations"] and back["technical_assessment"]["conclusions"]
    pdf = tmp_path / "r.pdf"
    rx.to_pdf(r, "mm", str(pdf), "T", "j1")
    assert pdf.read_bytes()[:5] == b"%PDF-" and pdf.stat().st_size > 20_000


def test_stage2_validation_tolerance_and_recommendations(tmp_path):
    p, truth, _ = _cloud(tmp_path)
    r, _ = run_room_pipeline(p, {})
    refs = [{"kind": "scalar", "name": "wall_1_length", "value": r["rooms"][0]["walls"][0]["length"] * 1000 + 5, "unit": "mm"},       # +5 mm -> inside
            {"kind": "scalar", "name": "wall_2_length", "value": r["rooms"][0]["walls"][1]["length"] * 1000 + 45, "unit": "mm"},     # 45 mm off -> outside
            {"kind": "scalar", "name": "ceiling_height", "value": 2.6, "unit": "m"}]
    rep = V.validate("room", r, refs, tolerance_m=0.020)
    rows = {x["name"]: x for x in rep["scalars"]}
    assert rows["wall_1_length"]["within_tolerance"] is True and rows["wall_2_length"]["within_tolerance"] is False
    assert rep["summary"]["target_status"] == "target_not_met" and rep["summary"]["outside_tolerance"] == 1
    assert any("NOT met" in n for n in rep["notes"]) and rep["recommendations"]
    # all inside -> carefully worded, never a general claim
    refs_ok = [{"kind": "scalar", "name": "wall_1_length", "value": r["rooms"][0]["walls"][0]["length"] * 1000 + 3, "unit": "mm"}]
    ok = V.validate("room", r, refs_ok, tolerance_m=0.020)
    assert ok["summary"]["target_status"] == "within_target_on_this_scan"
    assert any("does not establish general" in n for n in ok["notes"])


def test_corner_reference_points_use_plan_frame(tmp_path):
    p, truth, _ = _cloud(tmp_path)
    r, _ = run_room_pipeline(p, {})
    corners = [{"kind": "point", "id": f"K{i}", "x": c["x"] + 0.004, "y": c["y"] - 0.003, "z": None, "unit": "m"} for i, c in enumerate(r["rooms"][0]["corners"])]
    rep = V.validate("room", r, corners, max_match_m=0.05)
    assert rep["summary"]["matched"] == 4 and rep["summary"]["max_error_m"] < 0.006


def test_partial_vertical_coverage_upward_sensor_keeps_walls(tmp_path):
    """Upward-facing LiDAR sees only the upper part of the room: cut the cloud below z=1.0 and give the true height as a reference."""
    pts, truth = synth_scene(RECT_ROOM, height=2.6, floor=False, seed=5, yaw_deg=9, offset=(0, 0, 0), furniture=())
    pts = pts[pts[:, 2] > 1.0]
    p = tmp_path / "up.xyz"
    np.savetxt(p, pts, fmt="%.4f")
    r, _ = run_room_pipeline(p, {"ceiling_height_user": 2.6})
    assert len(r["rooms"][0]["walls"]) == 4 and r["summary"]["perimeter"] == pytest.approx(18.0, abs=0.05)
    assert r["elevations"]["floor"]["source"] == "user_height" and r["stats"]["objects_rejected"] == 0


def test_range_correction_is_explicit_and_reported(tmp_path):
    pts, _ = synth_scene(RECT_ROOM, height=2.6, seed=5, offset=(-2.6, -1.9, -1.3), outliers=0)  # sensor at the origin
    p = tmp_path / "s.xyz"
    np.savetxt(p, pts * 1.0, fmt="%.4f")
    r0, _ = run_room_pipeline(p, {})
    r1, _ = run_room_pipeline(p, {"range_correction_mm": 100.0})
    assert r1["summary"]["perimeter"] < r0["summary"]["perimeter"] - 0.2
    assert any("range correction" in w for w in r1["warnings"]) and not any("range correction" in w for w in r0["warnings"])


def _thick_wall_cloud(tmp_path, seed=3):
    """Walls that are several cm thick (range-noise-like bands) - the situation that made RANSAC seed-dependent on real LiDAR data."""
    pts, truth = synth_scene(RECT_ROOM, height=2.6, seed=seed, noise=0.02, yaw_deg=11)
    p = tmp_path / f"thick{seed}.xyz"
    np.savetxt(p, pts, fmt="%.4f")
    return p, truth


def test_pipeline_is_bit_for_bit_deterministic(tmp_path):
    p, _ = _thick_wall_cloud(tmp_path)
    a, _ = run_room_pipeline(p, {})
    b, _ = run_room_pipeline(p, {})
    assert a["rooms"][0]["polygon"] == b["rooms"][0]["polygon"] and a["ceiling_height"] == b["ceiling_height"]
    assert [w["length"] for w in a["rooms"][0]["walls"]] == [w["length"] for w in b["rooms"][0]["walls"]]


def test_layout_is_stable_across_seeds_on_thick_walls(tmp_path):
    p, truth = _thick_wall_cloud(tmp_path)
    runs = [run_room_pipeline(p, {"seed": s})[0] for s in range(1, 7)]
    assert {len(r["rooms"][0]["walls"]) for r in runs} == {4}
    per = [r["summary"]["perimeter"] for r in runs]
    assert max(per) - min(per) < 0.02  # < 20 mm between seeds
    assert abs(np.mean(per) - 18.0) < 0.05


def test_consistency_check_accepts_stable_and_rejects_unstable(tmp_path):
    from neoforge.modules.room.consistency import run_consistent, structural_checks

    p, _ = _thick_wall_cloud(tmp_path)
    r, _, rep = run_consistent(p, {}, runs=3)
    assert rep["accepted"] and rep["stable"] and rep["wall_counts"] == [4, 4, 4] and all(c["passed"] for c in rep["structural_checks"])
    assert r["consistency"]["decision"] == "ACCEPTED"
    # genuinely unstable behaviour (simulated: odd seeds return a layout with an extra wall / larger perimeter) must be REJECTED with reasons
    import copy

    from neoforge.modules.room import engine

    real = engine.run

    def flaky(path, params=None):
        res, arr = real(path, params)
        if (params or {}).get("seed", 7) % 2 == 0:
            res = copy.deepcopy(res)
            res["rooms"][0]["walls"].append({**res["rooms"][0]["walls"][0], "id": 99})
            res["summary"]["perimeter"] += 0.3
        return res, arr

    engine.run = flaky
    try:
        r2, _, rep2 = run_consistent(p, {}, runs=3)
    finally:
        engine.run = real
    assert not rep2["accepted"] and any("wall count differs" in x for x in rep2["reasons"]) and "REJECTED" in rep2["decision"] and r2["rooms"]
    # structural check catches an inferred (unsupported) wall
    bad = {**r, "rooms": [{**r["rooms"][0], "walls": [{**r["rooms"][0]["walls"][0], "status": "inferred"}] + r["rooms"][0]["walls"][1:]}]}
    assert any(not c["passed"] and "supported" in c["name"] for c in structural_checks(bad))
