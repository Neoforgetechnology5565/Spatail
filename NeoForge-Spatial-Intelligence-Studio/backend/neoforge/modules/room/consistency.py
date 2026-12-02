"""Internal consistency check for autonomous use: structural validity + multi-run stability, with an explicit accept / reject decision.

A reconstruction is ACCEPTED only if (a) the geometry passes structural checks and (b) re-running the pipeline with different
random seeds gives the same layout (same wall count; wall lengths, perimeter, area and ceiling height within tolerance).
Nothing is silently corrected: a rejected result carries the reasons, and the best (median) run is still returned for inspection.
"""
from __future__ import annotations

import dataclasses

import numpy as np
from shapely.geometry import Polygon


def structural_checks(result: dict) -> list[dict]:
    out = []

    def chk(name, ok, detail=""):
        out.append({"name": name, "passed": bool(ok), "detail": detail})

    rooms = result["rooms"]
    for r in rooms:
        poly = Polygon(r["polygon"])
        chk(f"room {r['id']}: outline is a valid simple polygon", poly.is_valid and poly.area > 0.5, "self-intersecting or degenerate outline" if not poly.is_valid else "")
        chk(f"room {r['id']}: area matches outline", abs(poly.area - r["area"]) < 0.01 * max(poly.area, 1e-6))
        perim = sum(e["length"] for e in r["walls"])
        chk(f"room {r['id']}: perimeter equals the sum of wall lengths", abs(perim - r["perimeter"]) < 1e-6)
        unsup = [e for e in r["walls"] if e["status"] == "inferred"]
        chk(f"room {r['id']}: every wall is supported by a fitted plane", not unsup, f"{len(unsup)} wall(s) have no plane support (W{', W'.join(str(e['id']) for e in unsup)})" if unsup else "")
        weak = [e for e in r["walls"] if e["observed_fraction"] < 0.5 and e["status"] != "inferred"]
        chk(f"room {r['id']}: every wall is mostly observed (≥ 50 %)", not weak, f"{len(weak)} wall(s) are mostly extrapolated" if weak else "")
        short = [e for e in r["walls"] if e["length"] < 0.5]
        chk(f"room {r['id']}: no wall shorter than 0.5 m", not short, f"{len(short)} very short wall(s)" if short else "")
        ang = [c["interior_angle_deg"] for c in r["corners"]]
        chk(f"room {r['id']}: interior angles sum correctly", abs(sum(ang) - 180 * (len(ang) - 2)) < 1.0, f"sum {sum(ang):.1f}° vs {180 * (len(ang) - 2)}°")
    h = result["ceiling_height"]
    chk("ceiling height is plausible (1.8-8 m)", 1.8 <= h <= 8.0, f"{h:.2f} m")
    return out


def _signature(r: dict) -> dict:
    ws = r["rooms"][0]["walls"]
    return {"walls": len(ws), "lengths": sorted(w["length"] for w in ws), "perimeter": r["summary"]["perimeter"], "area": r["summary"]["area"], "height": r["ceiling_height"]}


def run_consistent(path, params: dict | None = None, runs: int = 5, tol_mm: float = 30.0):
    """Run the reconstruction `runs` times with different seeds, compare, and return (accepted_result, arrays, report)."""
    from .engine import run
    from .pipeline import RoomParams

    base = RoomParams.from_dict(params)
    results = []
    for k in range(max(2, int(runs))):
        p = dataclasses.replace(base, seed=base.seed + k)
        r, arr = run(path, dataclasses.asdict(p))
        results.append((r, arr))
    sigs = [_signature(r) for r, _ in results]
    counts = [s["walls"] for s in sigs]
    reasons: list[str] = []
    if len(set(counts)) > 1:
        reasons.append(f"wall count differs between runs: {counts}")
    perim = np.array([s["perimeter"] for s in sigs]) * 1000
    area = np.array([s["area"] for s in sigs])
    height = np.array([s["height"] for s in sigs]) * 1000
    same = len(set(counts)) == 1
    if same:
        L = np.array([s["lengths"] for s in sigs]) * 1000
        spread_len = float((L.max(0) - L.min(0)).max())
        if spread_len > tol_mm:
            reasons.append(f"wall lengths vary by up to {spread_len:.0f} mm between runs (tolerance {tol_mm:.0f} mm)")
    else:
        spread_len = None
    if perim.max() - perim.min() > tol_mm:
        reasons.append(f"perimeter varies by {perim.max() - perim.min():.0f} mm (tolerance {tol_mm:.0f} mm)")
    if (area.max() - area.min()) / max(area.mean(), 1e-9) > 0.01:
        reasons.append(f"area varies by {(area.max() - area.min()) / area.mean() * 100:.1f} % (tolerance 1 %)")
    if height.max() - height.min() > tol_mm:
        reasons.append(f"ceiling height varies by {height.max() - height.min():.0f} mm")
    # accepted result = the run whose perimeter is the median (deterministic choice)
    order = np.argsort(perim, kind="stable")
    r, arr = results[int(order[len(order) // 2])]
    checks = structural_checks(r)
    failed = [c for c in checks if not c["passed"]]
    reasons += [f"structural check failed: {c['name']} ({c['detail']})" for c in failed]
    report = {
        "runs": len(results), "stable": not any("varies" in x or "differs" in x for x in reasons), "accepted": not reasons, "reasons": reasons,
        "tolerance_mm": tol_mm, "wall_counts": counts, "perimeter_spread_mm": float(perim.max() - perim.min()), "wall_length_spread_mm": spread_len,
        "area_spread_pct": float((area.max() - area.min()) / max(area.mean(), 1e-9) * 100), "height_spread_mm": float(height.max() - height.min()),
        "per_run": [{"seed": base.seed + i, "walls": s["walls"], "perimeter_mm": round(s["perimeter"] * 1000, 1), "area_m2": round(s["area"], 3)} for i, s in enumerate(sigs)],
        "structural_checks": checks,
        "decision": "ACCEPTED" if not reasons else "REJECTED - do not use for autonomous operation without review",
    }
    r["consistency"] = report
    return r, arr, report
