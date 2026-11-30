"""Data reliability assessment, anomaly detection and the technical assessment (conclusions + recommendations).

Everything here is derived from the measured data of the current scan. Scores are heuristic reliability *indicators*; they are
not accuracy figures. Suspicious measurements are reported, never silently corrected.
"""
from __future__ import annotations

import math
import statistics

import numpy as np

SEV = {"critical": 3, "warning": 2, "info": 1}


def _anom(code, severity, message, recommendation, elements=None):
    return {"code": code, "severity": severity, "message": message, "recommendation": recommendation, "elements": elements or []}


def assess_reliability(result: dict, p, ceil_cov: float | None) -> dict:
    rooms = result["rooms"]
    walls = [w for r in rooms for w in r["walls"]]
    corners = [c for r in rooms for c in r["corners"]]
    st = result["stats"]
    H = result["ceiling_height"]
    el = result["elevations"]
    anomalies: list[dict] = []
    det_walls = [w for w in walls if w["detected_plane"]]
    rms_mm = [w["plane_rms_mm"] for w in det_walls if w["plane_rms_mm"] is not None]
    compl = [w["surface_completeness"] for w in det_walls]
    dens = [w["density_pts_m2"] for w in det_walls]

    # -------- anomalies -----------------------------------------------------------------------------------------
    for r in rooms:
        for w in r["walls"]:
            tag = f"W{w['id']}"
            if w["length"] < 0.5:
                anomalies.append(_anom("short_wall", "warning", f"{tag} is only {w['length'] * 1000:.0f} mm long (unusually short).",
                                       "Check whether this is a real wall return, a pilaster/niche or an artefact of occlusion; rescan the area.", [tag]))
            if w["status"] == "inferred":
                anomalies.append(_anom("wall_without_plane", "critical", f"{tag} ({w['length']:.2f} m) has no fitted wall plane: its position is inferred from the room outline only.",
                                       "Scan this wall; do not rely on its length until it has been observed.", [tag]))
            elif w["status"] == "partially_inferred":
                sev = "warning" if w["observed_fraction"] >= 0.5 else "critical"
                anomalies.append(_anom("large_gap", sev, f"{tag}: {w['inferred_length']:.2f} m of {w['length']:.2f} m ({(1 - w['observed_fraction']) * 100:.0f} %) was not observed and is extrapolated from the fitted plane.",
                                       "Add a scan position with a clear view of this wall to measure the missing stretch.", [tag]))
            if w["plane_rms_mm"] is not None and w["plane_rms_mm"] > 15:
                anomalies.append(_anom("high_residual", "warning", f"{tag} plane-fit residual is {w['plane_rms_mm']:.1f} mm RMS (flatness / noise / registration issue).",
                                       "Check scan registration and whether the wall is truly planar (bowing, panels, curtains).", [tag]))
            if w["surface_completeness"] < 0.35 and w["detected_plane"]:
                anomalies.append(_anom("sparse_wall_surface", "info", f"{tag} surface is only {w['surface_completeness'] * 100:.0f} % covered by returns.",
                                       "Increase scan density / add viewpoints for this wall.", [tag]))
        if r["area"] < 2.0 or r["length"] > 40:
            anomalies.append(_anom("unreasonable_dimensions", "critical", f"Room {r['id']} area {r['area']:.1f} m², length {r['length']:.1f} m is implausible.",
                                   "Check units, up-axis and whether the file contains one room.", [f"R{r['id']}"]))
        for c in r["corners"]:
            if c["angle_class"] in ("acute",) and c["interior_angle_deg"] < 30:
                anomalies.append(_anom("extreme_corner_angle", "warning", f"C{c['id']} interior angle is {c['interior_angle_deg']:.1f}° (very acute).",
                                       "Verify this corner on site; small plane errors are strongly amplified at very acute corners.", [f"C{c['id']}"]))
            if c["uncertainty_mm"] > p.accuracy_target_mm:
                anomalies.append(_anom("corner_uncertainty", "warning", f"C{c['id']} position uncertainty ±{c['uncertainty_mm']:.0f} mm exceeds the ±{p.accuracy_target_mm:.0f} mm target (extrapolated corner).",
                                       "Scan the corner region directly.", [f"C{c['id']}"]))
        # disconnected segments: several observed ranges on one wall separated by large gaps
        for w in r["walls"]:
            gaps = [b[0] - a[1] for a, b in zip(w["observed_ranges"], w["observed_ranges"][1:])]
            if gaps and max(gaps) > 0.5:
                anomalies.append(_anom("disconnected_segments", "warning", f"W{w['id']} consists of {len(w['observed_ranges'])} separate observed segments (largest gap {max(gaps):.2f} m).",
                                       "Confirm the wall is continuous across the gap (opening, occlusion).", [f"W{w['id']}"]))
        for c in r["corners"]:
            ex = [e for e in c["extrapolation_m"] if e is not None]
            if ex and max(ex) > 0.6:
                anomalies.append(_anom("conflicting_intersection", "warning", f"C{c['id']} lies {max(ex):.2f} m beyond the nearest observed wall return (intersection of extrapolated planes).",
                                       "Treat this corner as an estimate; verify against a physical measurement.", [f"C{c['id']}"]))
    if result["ceiling"]["levels_scan_m"]:
        anomalies.append(_anom("inconsistent_ceiling", "warning", f"Multiple ceiling levels detected at {result['ceiling']['levels_scan_m']} m (bulkheads / steps). The largest surface is reported.",
                               "Inspect ceiling steps; measure each level separately if needed."))
    if not result["ceiling"]["detected"]:
        anomalies.append(_anom("no_ceiling", "critical", "No ceiling plane was detected; ceiling elevation is estimated from the top of the walls.",
                               "Scan the ceiling or enter a reference height."))
    elif (ceil_cov or 0) < 0.5:
        anomalies.append(_anom("ceiling_gaps", "warning", f"Only {(ceil_cov or 0) * 100:.0f} % of the footprint has ceiling returns.", "Scan more of the ceiling."))
    if el["floor"]["source"] == "wall_bottom":
        anomalies.append(_anom("floor_estimated", "warning", f"Floor returns missing: floor level estimated from wall bases (±{el['floor']['uncertainty_mm']:.0f} mm).",
                               "Provide a user-defined floor elevation or measured room height to obtain a measured ceiling height."))
    elif el["floor"]["source"] in ("user", "user_height"):
        anomalies.append(_anom("floor_user_reference", "info", "Floor level taken from a user-defined reference (not measured by the scan).", "Document how the reference was obtained."))
    if H < 1.8 or H > 6.0:
        anomalies.append(_anom("unreasonable_height", "critical", f"Ceiling height {H:.2f} m is outside the plausible 1.8-6 m range.", "Check units, up-axis and floor/ceiling selection."))
    frac_out = st["outliers_removed"] / max(st["points_after_voxel"], 1)
    if frac_out > 0.05:
        anomalies.append(_anom("many_outliers", "warning", f"{frac_out * 100:.1f} % of points were removed as outliers (reflections / noise / glass).", "Inspect the raw cloud for reflective surfaces."))
    if st.get("objects_rejected", 0):
        anomalies.append(_anom("objects_rejected", "info", f"{st['objects_rejected']} planar surfaces were classified as furniture / objects and excluded from the room outline.",
                               "Review the segmented view to confirm no real wall was rejected."))
    if rms_mm and statistics.median(rms_mm) > 10:
        anomalies.append(_anom("noisy_cloud", "warning", f"Median wall residual is {statistics.median(rms_mm):.1f} mm.", "Use a slower scan or filter reflective surfaces."))
    if dens and statistics.median(dens) < 100:
        anomalies.append(_anom("sparse_cloud", "warning", f"Median wall density is only {statistics.median(dens):.0f} pts/m².", "Increase scan resolution."))
    anomalies.sort(key=lambda a: -SEV[a["severity"]])

    # -------- confidence aggregates ---------------------------------------------------------------------------------
    wall_conf = float(np.mean([w["confidence"] for w in walls])) if walls else 0.0
    corner_rel = float(np.mean([c["reliability"] for c in corners])) if corners else 0.0
    ceil = result["ceiling"]
    ceil_conf = 0.0
    if ceil["detected"]:
        q = float(np.clip(1.0 - ((ceil["rms_mm"] or 0) - 5) / 25.0, 0, 1))
        ceil_conf = float(np.clip(0.5 * (ceil_cov or 0) + 0.3 * q + 0.2 * (0.5 if ceil["levels_scan_m"] else 1.0), 0, 1))
    else:
        ceil_conf = 0.15
    crit = sum(a["severity"] == "critical" for a in anomalies)
    score = float(np.clip(0.35 * wall_conf + 0.20 * corner_rel + 0.20 * ceil_conf + 0.15 * (float(np.mean(compl)) if compl else 0) + 0.10 * (1 if el["floor"]["measured"] else 0.4) - 0.1 * crit, 0, 1))
    if not el["height"]["measured"]:
        score = min(score, 0.79)  # an estimated vertical datum can never rate as high reliability
    level = "high" if score >= 0.8 and crit == 0 else "moderate" if score >= 0.5 else "low"
    return {
        "score": score, "level": level,
        "note": "Heuristic reliability indicator derived from data completeness, fit residuals and extrapolation. It is NOT a measured accuracy.",
        "metrics": {
            "point_density": {"raw_points": st["points_raw"], "cleaned_points": st["points_clean"],
                              "wall_density_pts_m2_median": float(statistics.median(dens)) if dens else None},
            "missing_data": {"wall_surface_completeness_mean": float(np.mean(compl)) if compl else None,
                             "wall_surface_completeness_min": float(np.min(compl)) if compl else None,
                             "walls_with_extrapolated_sections": sum(w["status"] != "measured" for w in walls),
                             "ceiling_coverage": ceil_cov, "floor_returns_present": result["floor"]["detected"]},
            "noise": {"wall_rms_mm_median": float(statistics.median(rms_mm)) if rms_mm else None, "wall_rms_mm_max": float(max(rms_mm)) if rms_mm else None,
                      "ceiling_rms_mm": ceil["rms_mm"], "floor_rms_mm": (result["floor"]["rms"] or 0) * 1000 if result["floor"]["detected"] else None},
            "outliers": {"removed_points": st["outliers_removed"], "fraction": frac_out},
            "plane_fit_residuals_mm": [{"wall": f"W{w['id']}", "rms_mm": w["plane_rms_mm"]} for w in walls],
            "confidence": {"walls_mean": wall_conf, "corners_mean": corner_rel, "ceiling": ceil_conf},
        },
        "anomalies": anomalies,
    }


def technical_assessment(result: dict, p) -> dict:
    rel = result["reliability"]
    rooms = result["rooms"]
    el = result["elevations"]
    walls = [w for r in rooms for w in r["walls"]]
    corners = [c for r in rooms for c in r["corners"]]
    sm = result["summary"]
    insights: list[str] = []
    concl: list[str] = []
    recs: list[str] = []
    n_meas = sum(w["status"] == "measured" for w in walls)
    n_inf = sum(w["status"] != "measured" for w in walls)
    insights.append(f"{len(rooms)} room outline(s) reconstructed; primary room {sm['length']:.3f} × {sm['width']:.3f} m, area {sm['area']:.2f} m², shape: {sm['shape']}.")
    concl.append(f"The scan supports a {'complete' if n_inf == 0 else 'partially inferred'} floor plan: {n_meas} of {len(walls)} wall segments are fully observed, {n_inf} contain extrapolated sections.")
    h = el["height"]
    concl.append(f"Ceiling height {h['value_m']:.3f} m (±{h['uncertainty_mm']:.0f} mm statistical, 1σ) is "
                 f"{'MEASURED from ceiling and floor planes' if h['measured'] else 'ESTIMATED (' + h['basis'] + ')'}.")
    if rel["metrics"]["noise"]["wall_rms_mm_median"] is not None:
        concl.append(f"Median wall-plane residual {rel['metrics']['noise']['wall_rms_mm_median']:.1f} mm indicates "
                     f"{'a clean' if rel['metrics']['noise']['wall_rms_mm_median'] < 8 else 'a noisy'} point cloud.")
    max_u = max((w["uncertainty_mm"] for w in walls), default=0)
    concl.append(f"Propagated statistical uncertainty of wall lengths is up to ±{max_u:.0f} mm (1σ). This excludes systematic sensor / registration errors and "
                 f"is not a validated accuracy: the ±{p.accuracy_target_mm:.0f} mm target is NOT demonstrated until physical reference dimensions are compared (Stage 2).")
    if rel["level"] == "low":
        concl.append("Overall data reliability is LOW; the reconstruction should be treated as indicative only.")
    for a in rel["anomalies"]:
        if a["recommendation"] and a["recommendation"] not in recs and a["severity"] != "info":
            recs.append(a["recommendation"])
    recs += ["Measure 5-10 wall lengths and the ceiling height with a calibrated laser meter and enter them in Stage 2 to quantify real accuracy.",
             "Record the scanner position(s); use at least two stations for furnished rooms to reduce occlusion."]
    limits = []
    if n_inf:
        limits.append("Sections marked inferred/extrapolated are computed from plane intersections, not from observed returns.")
    if not result["floor"]["detected"]:
        limits.append("No floor returns: the vertical datum is estimated or user-supplied.")
    if result["stats"].get("objects_rejected"):
        limits.append("Objects classified as furniture are excluded; a real wall hidden entirely behind a built-in cabinet would appear at the cabinet face.")
    limits += ["Walls are modelled as vertical planes; curved or stepped surfaces are approximated.", "Uncertainties are statistical (fit-based) and exclude systematic scanner errors."]
    return {
        "summary": " ".join(insights), "wall_count": len(walls), "corner_count": len(corners), "interior_wall_count": sm["interior_wall_count"],
        "ceiling": {"detected": result["ceiling"]["detected"], "height_m": result["ceiling_height"], "measured": h["measured"], "uncertainty_mm": h["uncertainty_mm"],
                    "coverage_fraction": result["ceiling"]["coverage_fraction"]},
        "wall_measurements": [{"wall": f"W{w['id']}", "length_m": w["length"], "uncertainty_mm": w["uncertainty_mm"], "status": w["status"],
                               "observed_fraction": w["observed_fraction"], "orientation_deg": w["orientation_deg"], "confidence": w["confidence"]} for w in walls],
        "geometry_completeness": {"measured_walls": n_meas, "partially_or_fully_inferred_walls": n_inf,
                                  "mean_surface_completeness": rel["metrics"]["missing_data"]["wall_surface_completeness_mean"]},
        "anomalies": rel["anomalies"], "confidence": {"reliability_score": rel["score"], "reliability_level": rel["level"], **rel["metrics"]["confidence"]},
        "limitations": limits, "conclusions": concl, "recommendations": recs,
        "accuracy_target": {"target_mm": p.accuracy_target_mm, "status": "not_validated",
                            "statement": f"The ±{p.accuracy_target_mm:.0f} mm absolute accuracy target has not been validated. It can only be confirmed by Stage 2 physical reference validation."},
    }


def attach(result: dict, cl, labels, p, ceil_cov) -> None:
    result["reliability"] = assess_reliability(result, p, ceil_cov)
    result["technical_assessment"] = technical_assessment(result, p)
