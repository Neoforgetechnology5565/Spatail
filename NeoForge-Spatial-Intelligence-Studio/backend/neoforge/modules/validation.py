"""Validation of algorithm outputs against physical reference measurements. Never invents numbers."""
from __future__ import annotations

import csv
import io
import math

import numpy as np
from scipy.optimize import linear_sum_assignment

from ..errors import InputError
from ..units import TO_METRES


# ------------------------------------------------------------------------------------------- reference parsing
def parse_reference_csv(text: str) -> list[dict]:
    """CSV columns: scalar rows -> name,value,unit ; point rows -> id,x,y,z,unit (blank cells allowed)."""
    rdr = csv.DictReader(io.StringIO(text.strip()))
    if not rdr.fieldnames:
        raise InputError("Reference CSV is empty.")
    cols = {c.strip().lower(): c for c in rdr.fieldnames}
    rows = []
    for i, r in enumerate(rdr, 2):
        g = lambda k: (r.get(cols[k]) or "").strip() if k in cols else ""  # noqa: E731
        unit = g("unit") or "m"
        if unit not in TO_METRES:
            raise InputError(f"Row {i}: unknown unit '{unit}'.")
        if "name" in cols or "quantity" in cols:
            name = g("name") or g("quantity")
            val = g("value") or g("reference")
            try:
                rows.append({"kind": "scalar", "name": name, "value": float(val), "unit": unit})
            except ValueError as exc:
                raise InputError(f"Row {i}: value '{val}' is not numeric.") from exc
        elif "x" in cols or "y" in cols or "z" in cols:
            def f(k):
                v = g(k)
                return float(v) if v else None
            try:
                rows.append({"kind": "point", "id": g("id") or f"R{i - 1}", "x": f("x"), "y": f("y"), "z": f("z"), "unit": unit})
            except ValueError as exc:
                raise InputError(f"Row {i}: non-numeric coordinate.") from exc
        else:
            raise InputError("CSV needs columns 'name,value[,unit]' (scalar) or 'id,x,y,z[,unit]' (points).")
    if not rows:
        raise InputError("Reference CSV contains no data rows.")
    return rows


# ------------------------------------------------------------------------------------------- detected quantities
def room_uncertainties(result: dict) -> dict[str, dict]:
    """Per-quantity statistical uncertainty (mm, 1 sigma) and provenance, keyed like room_quantities()."""
    u = {"ceiling_height": {"uncertainty_mm": result["elevations"]["height"]["uncertainty_mm"], "measured": result["elevations"]["height"]["measured"],
                            "basis": result["elevations"]["height"]["basis"]}}
    for w in result["rooms"][0]["walls"]:
        u[f"wall_{w['id']}_length"] = {"uncertainty_mm": w["uncertainty_mm"], "measured": w["status"] == "measured", "basis": f"wall status: {w['status']}, observed {w['observed_fraction'] * 100:.0f}%"}
    return u


def room_quantities(result: dict) -> dict[str, float]:
    q: dict[str, float] = {}
    s = result["summary"]
    q.update({"room_length": s["length"], "room_width": s["width"], "ceiling_height": s["ceiling_height"],
              "area": s["area"], "perimeter": s["perimeter"]})
    for room in result["rooms"][:1]:
        for e in room["walls"]:
            q[f"wall_{e['id']}_length"] = e["length"]
        for c in room["corners"]:
            q[f"corner_{c['id']}_x"] = c["x"]
            q[f"corner_{c['id']}_y"] = c["y"]
    return q


def point_sets(module: str, result: dict) -> list[dict]:
    if module == "room":
        return [{"id": f"C{c['id']}", "pts": np.array([[c["x"], c["y"], 0.0]])} for c in result["rooms"][0]["corners"]]
    if module == "joints":
        out = []
        for j in result.get("joints", []):
            if j.get("coordinate_valid"):
                pts = np.array([s[2:5] for s in j.get("samples_3d", [])]) if j.get("samples_3d") else np.array([[j["spatial_x"], j["spatial_y"], j["spatial_z"]]])
                out.append({"id": j["id"], "pts": pts})
        return out
    if module == "screws":
        return [{"id": d["id"], "pts": np.array([[d["spatial_x"], d["spatial_y"], d["spatial_z"]]])}
                for d in result.get("detections", []) if d.get("coordinate_valid")]
    return []


def _dist(ref: dict, pts: np.ndarray) -> tuple[float, np.ndarray]:
    """Distance restricted to the axes supplied in the reference; returns (distance_m, deltas at nearest sample)."""
    axes = [i for i, k in enumerate("xyz") if ref.get(k) is not None]
    if not axes:
        return math.inf, np.zeros(3)
    r = np.array([(ref[k] * TO_METRES[ref["unit"]]) if ref.get(k) is not None else 0.0 for k in "xyz"])
    diff = (pts - r)[:, axes]
    d = np.linalg.norm(diff, axis=1)
    k = int(d.argmin())
    delta = np.zeros(3)
    delta[axes] = diff[k]
    return float(d[k]), delta


# ------------------------------------------------------------------------------------------- main
def validate(module: str, result: dict, refs: list[dict], max_match_m: float = 0.25, tolerance_m: float = 0.020) -> dict:
    report: dict = {"module": module, "scalars": [], "points": [], "summary": {}, "notes": [], "tolerance_m": tolerance_m}
    scal = [r for r in refs if r["kind"] == "scalar"]
    pts_ref = [r for r in refs if r["kind"] == "point"]

    if scal:
        if module != "room":
            report["notes"].append("Scalar references are only supported for the room module; they were ignored.")
        else:
            q = room_quantities(result)
            unc = room_uncertainties(result)
            for r in scal:
                ref_m = r["value"] * TO_METRES[r["unit"]]
                key = r["name"].strip().lower().replace(" ", "_")
                if key not in q:
                    report["scalars"].append({"name": r["name"], "reference_m": ref_m, "detected_m": None, "status": "no matching detected quantity",
                                              "abs_error_m": None, "pct_error": None})
                    continue
                det = q[key]
                is_area = key == "area"
                if is_area:
                    ref_m = r["value"] * TO_METRES[r["unit"]] ** 2
                err = det - ref_m
                u = unc.get(key, {})
                report["scalars"].append({"name": r["name"], "reference_m": ref_m, "detected_m": det, "signed_error_m": err,
                                          "abs_error_m": abs(err), "pct_error": (abs(err) / abs(ref_m) * 100) if ref_m else None,
                                          "status": "compared", "is_area": is_area, "within_tolerance": (abs(err) <= tolerance_m) if not is_area and key in unc else None,
                                          "reconstruction_uncertainty_mm": u.get("uncertainty_mm"), "measured_basis": u.get("measured"), "basis": u.get("basis")})
            comp = [s for s in report["scalars"] if s["status"] == "compared"]
            if comp:
                ae = np.array([s["abs_error_m"] for s in comp if not s.get("is_area")] or [0.0])
                pe = np.array([s["pct_error"] for s in comp if s["pct_error"] is not None] or [0.0])
                report["summary"].update({
                    "scalar_count": len(comp), "mean_abs_error_m": float(ae.mean()), "rmse_m": float(np.sqrt((ae ** 2).mean())),
                    "max_abs_error_m": float(ae.max()), "mean_pct_error": float(pe.mean()),
                })
                tol_rows = [c for c in comp if c.get("within_tolerance") is not None]
                if tol_rows:
                    nin = sum(c["within_tolerance"] for c in tol_rows)
                    report["summary"].update({"tolerance_mm": tolerance_m * 1000, "tolerance_checked": len(tol_rows), "within_tolerance": nin, "outside_tolerance": len(tol_rows) - nin,
                                              "target_status": "within_target_on_this_scan" if nin == len(tol_rows) else "target_not_met"})
                    report["notes"].append(
                        (f"All {nin} compared wall/ceiling measurements are within ±{tolerance_m * 1000:.0f} mm on THIS scan. This is evidence for this dataset only; it does not establish general ±{tolerance_m * 1000:.0f} mm accuracy - repeat on more rooms / scan conditions."
                         if nin == len(tol_rows) else
                         f"{len(tol_rows) - nin} of {len(tol_rows)} compared measurements are OUTSIDE the ±{tolerance_m * 1000:.0f} mm target. The target is NOT met on this scan."))
                    report["recommendations"] = tuning_recommendations(report, result, tolerance_m)
    if pts_ref:
        sets = point_sets(module, result)
        if not sets:
            report["notes"].append("No detected points with valid 3D coordinates to compare against.")
        else:
            cost = np.full((len(pts_ref), len(sets)), 1e6)
            deltas = {}
            for i, r in enumerate(pts_ref):
                for j, s in enumerate(sets):
                    d, dl = _dist(r, s["pts"])
                    if d <= max_match_m:
                        cost[i, j] = d
                    deltas[(i, j)] = (d, dl)
            ri, cj = linear_sum_assignment(cost)
            matched = {}
            for i, j in zip(ri, cj):
                if cost[i, j] < 1e6:
                    matched[i] = j
            used = set(matched.values())
            for i, r in enumerate(pts_ref):
                if i in matched:
                    d, dl = deltas[(i, matched[i])]
                    report["points"].append({"reference_id": r["id"], "detected_id": sets[matched[i]]["id"], "distance_m": d,
                                             "dx_m": float(dl[0]), "dy_m": float(dl[1]), "dz_m": float(dl[2]), "status": "matched"})
                else:
                    report["points"].append({"reference_id": r["id"], "detected_id": None, "distance_m": None, "dx_m": None,
                                             "dy_m": None, "dz_m": None, "status": f"missed (no detection within {max_match_m:g} m)"})
            extra = [s["id"] for j, s in enumerate(sets) if j not in used]
            tp = len(matched)
            fn = len(pts_ref) - tp
            fp = len(extra)
            d = np.array([p["distance_m"] for p in report["points"] if p["status"] == "matched"] or [0.0])
            report["summary"].update({
                "reference_points": len(pts_ref), "detected_points": len(sets), "matched": tp, "missed": fn, "unmatched_detections": fp,
                "recall": tp / len(pts_ref) if pts_ref else None,
                "precision": tp / (tp + fp) if (tp + fp) else None,
                "mean_error_m": float(d.mean()) if tp else None, "median_error_m": float(np.median(d)) if tp else None,
                "rmse_m": float(np.sqrt((d ** 2).mean())) if tp else None, "max_error_m": float(d.max()) if tp else None,
            })
            p_, r_ = report["summary"]["precision"], report["summary"]["recall"]
            report["summary"]["f1"] = (2 * p_ * r_ / (p_ + r_)) if (p_ and r_) else (0.0 if p_ is not None and r_ is not None else None)
            report["unmatched_detection_ids"] = extra
            if module in ("joints", "screws"):
                report["notes"].append("Precision / F1 are only meaningful if the reference list is exhaustive for the imaged area; "
                                       "unmatched detections may be real items missing from the reference.")
    if not report["scalars"] and not report["points"]:
        report["notes"].append("Nothing was compared - check reference names/columns.")
    return report


def tuning_recommendations(report: dict, result: dict, tol: float) -> list[str]:
    """Rule-based hints for algorithm / acquisition adjustments derived from the pattern of reference errors."""
    rows = [r for r in report["scalars"] if r["status"] == "compared" and not r.get("is_area")]
    out: list[str] = []
    bad = [r for r in rows if r["abs_error_m"] > tol]
    if not rows:
        return out
    errs = np.array([r["signed_error_m"] for r in rows])
    if len(errs) >= 3 and abs(errs.mean()) > 0.5 * tol and np.all(np.sign(errs) == np.sign(errs.mean())):
        out.append(f"All errors share the same sign (mean {errs.mean() * 1000:+.1f} mm): suspect a systematic scale / unit / range-calibration offset in the scan. Check the input unit and the scanner calibration before tuning the algorithm.")
    for r in bad:
        if r["name"].lower().startswith("ceiling") and result["elevations"]["height"]["measured"] is False:
            out.append("Ceiling-height error occurs while the floor or ceiling is ESTIMATED: scan the floor or enter a measured floor elevation / room height to remove the estimated datum.")
        elif r["measured_basis"] is False:
            out.append(f"{r['name']} is outside tolerance and relies on partially inferred wall stretches: add scan positions covering this wall.")
        elif r["reconstruction_uncertainty_mm"] is not None and r["abs_error_m"] * 1000 > 3 * r["reconstruction_uncertainty_mm"]:
            out.append(f"{r['name']}: actual error ({r['abs_error_m'] * 1000:.0f} mm) is much larger than the statistical uncertainty (±{r['reconstruction_uncertainty_mm']:.0f} mm): the error is systematic (registration drift, wall not planar, reference measured to a different point such as a baseboard). Verify where the physical reference was taken.")
    noise = result["reliability"]["metrics"]["noise"]["wall_rms_mm_median"]
    if bad and noise is not None and noise > 8:
        out.append(f"Wall residuals are high ({noise:.1f} mm RMS): increase RANSAC distance only if walls are genuinely rough; otherwise rescan / re-register to reduce noise.")
    if bad and result["params"]["voxel_size"] > 0.03:
        out.append("Reduce the voxel size (e.g. 0.02 m) so fewer points are discarded before plane fitting.")
    if not bad:
        out.append("No algorithm adjustment is indicated by these reference measurements. Collect references on additional rooms before drawing general conclusions.")
    seen, uniq = set(), []
    for o in out:
        if o not in seen:
            seen.add(o)
            uniq.append(o)
    return uniq
