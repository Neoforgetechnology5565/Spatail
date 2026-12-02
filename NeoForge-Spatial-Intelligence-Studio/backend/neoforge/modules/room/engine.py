"""Robust indoor room reconstruction engine (v2).

Handles: missing floor returns, furnished rooms, diagonal / acute / obtuse walls, interior walls and junctions, partially
occluded and incomplete surfaces. Never invents geometry silently: every edge / corner carries observed-vs-inferred status
and a propagated statistical uncertainty; elevations are labelled measured or estimated.
"""
from __future__ import annotations

import dataclasses
import math
import time

import cv2
import numpy as np
from scipy.spatial import ConvexHull

from ...errors import ProcessingError
from ...units import TO_METRES
from . import analysis, layout, planes as PL
from . import pipeline as P
from .pointcloud_io import describe, load_point_cloud, subsample


def _plane_info(cl, idx):
    z = cl[idx, 2]
    cells = np.unique(np.floor(cl[idx, :2] / 0.1).astype(np.int64), axis=0)
    return {"idx": idx, "z": float(np.median(z)), "rms": float(np.std(z)), "n": int(len(idx)), "area": float(len(cells) * 0.01)}


def _estimate_floor_from_walls(cl, wall_planes) -> tuple[float, float, int]:
    """Floor level = lower edge of the wall-point height distribution (half-density crossing), robust to furniture hiding wall bases."""
    zs = np.concatenate([cl[pl.idx, 2] for pl in wall_planes])
    lo = float(np.percentile(zs, 0.05)) - 0.05
    hi = float(np.percentile(zs, 40))
    if hi - lo < 0.3:
        return float(np.percentile(zs, 1)), 0.10, len(zs)
    bins = np.arange(lo, hi, 0.005)
    h, _ = np.histogram(zs, bins=bins)
    h = np.convolve(h, np.ones(3) / 3, "same")
    plateau = float(np.percentile(h[int(0.15 / 0.005):], 75)) if len(h) > 40 else float(h.max())
    k = int(np.argmax(h >= 0.5 * plateau))
    est = float(bins[k] + 0.0025)
    sig = float(np.clip(0.015 + 0.02 * (plateau < 20), 0.015, 0.1))  # edge-detection resolution; larger when the plateau is thin
    return est, sig, len(zs)


def _angle_class(a: float) -> str:
    return "reflex" if a > 180.5 else "acute" if a < 85 else "right" if a <= 95 else "obtuse"


def run(path, params: dict | None = None) -> tuple[dict, dict]:  # noqa: C901
    t0 = time.time()
    p = P.RoomParams.from_dict(params)
    warnings: list[str] = []
    timing: dict[str, float] = {}
    pc = load_point_cloud(path)
    meta = describe(pc, str(path).split("/")[-1])
    S = TO_METRES[p.input_unit]
    raw = pc.points * S
    if p.range_correction_mm:
        # EXPERIMENTAL / user-supplied: subtract a constant range bias along each ray from the sensor origin (0,0,0). Raw sensor-frame clouds only.
        rr = np.linalg.norm(raw, axis=1, keepdims=True)
        raw = raw * np.clip(1.0 - (p.range_correction_mm / 1000.0) / np.maximum(rr, 1e-6), 0.0, None)
        warnings.append(f"A constant range correction of {p.range_correction_mm:+.1f} mm was applied along each ray from the sensor origin (user-supplied; not validated by NeoForge).")
    up = P.detect_up_axis(raw) if p.up_axis == "auto" else p.up_axis
    Pm = P._perm(up)
    pts_all = raw @ Pm.T

    # ---------------------------------------------------------------- cleaning
    t1 = time.time()
    voxel = p.voxel_size
    work = P.voxel_downsample(pts_all, voxel)
    while len(work) > p.max_working_points and voxel > 0:
        voxel *= 1.4
        work = P.voxel_downsample(pts_all, voxel)
    if voxel > p.voxel_size:
        warnings.append(f"Voxel size automatically raised from {p.voxel_size:.3f} m to {voxel:.3f} m to keep processing fast.")
    n_voxel = len(work)
    cl = work[P.stat_outlier_removal(work, p.sor_neighbors, p.sor_std_ratio)]
    n_clean = len(cl)
    if n_clean < 500:
        raise ProcessingError("Too few points remain after cleaning. Reduce the voxel size or loosen the outlier filter.")
    timing["cleaning"] = time.time() - t1

    # ---------------------------------------------------------------- normals + tilt
    t2 = time.time()
    nrm = PL.estimate_normals(cl, max(p.normal_radius, 4 * voxel), 30)
    min_pts = int(max(60, min(p.min_plane_points, 0.02 * n_clean)))
    p_h = dataclasses.replace(p, max_planes=8)
    R_tilt, tilt = np.eye(3), 0.0
    hidx = np.where(np.abs(nrm[:, 2]) > 0.8)[0]
    if len(hidx) >= min_pts:
        pl_h = P.sequential_ransac(cl[hidx], p_h, min_pts)
        ns = []
        for ix in pl_h:
            n, _ = P.fit_plane(cl[hidx[ix]])
            if abs(n[2]) >= math.cos(math.radians(25)):
                ns.append(len(ix) * n * (1 if n[2] >= 0 else -1))
        if ns:
            nn = np.sum(ns, axis=0)
            nn /= np.linalg.norm(nn)
            tilt = math.degrees(math.acos(np.clip(nn[2], -1, 1)))
            if tilt > 0.5:
                R_tilt = P.rodrigues_align(nn)
                cl = cl @ R_tilt.T
                nrm = nrm @ R_tilt.T
    timing["tilt"] = time.time() - t2

    # ---------------------------------------------------------------- horizontal surfaces (floor / ceiling candidates)
    t3 = time.time()
    hidx = np.where(np.abs(nrm[:, 2]) > 0.85)[0]
    horiz = []
    if len(hidx) >= min_pts:
        for ix in P.sequential_ransac(cl[hidx], p_h, min_pts):
            gi = hidx[ix]
            n, _ = P.fit_plane(cl[gi])
            if abs(n[2]) >= math.cos(math.radians(p.horizontal_tol_deg)):
                horiz.append(_plane_info(cl, gi))

    # ---------------------------------------------------------------- vertical planes (wall candidates)
    widx = np.where(np.abs(nrm[:, 2]) < p.wall_normal_max_nz)[0]
    if len(widx) < min_pts:
        raise ProcessingError("Almost no vertical surfaces found. Check the up axis / units, or whether this is an indoor room scan.")
    raw_planes = []
    for ix in P.sequential_ransac(cl[widx], p, min_pts):
        gi = widx[ix]
        n, _ = P.fit_plane(cl[gi])
        if abs(n[2]) <= math.sin(math.radians(p.vertical_tol_deg)):
            raw_planes.append(gi)
    wplanes = PL.build_wall_planes(cl, raw_planes, p)
    wplanes = [w for w in wplanes if sum(b - a for a, b in w.ranges) >= 0.3]
    if not wplanes:
        raise ProcessingError("No wall planes were detected. Try lowering 'min_plane_points', raising the RANSAC distance, or check the units.")
    big = [w for w in wplanes if sum(b - a for a, b in w.ranges) >= 1.0] or wplanes
    z_top_ref_walls = float(np.percentile([w.z_top for w in big], 90))
    z_bot_ref_walls = float(np.percentile([w.z_bottom for w in big], 10))
    hull_pts = np.vstack([cl[w.idx][::max(1, len(w.idx) // 500), :2] for w in big])
    try:
        hull_area = float(ConvexHull(hull_pts).volume)
    except Exception:  # noqa: BLE001
        hull_area = float(np.prod(hull_pts.max(0) - hull_pts.min(0)))
    large = [h for h in horiz if h["area"] >= max(1.0, 0.12 * hull_area)]

    # ---------------------------------------------------------------- ceiling / floor / height with provenance
    ceil_c = [h for h in large if h["z"] >= z_top_ref_walls - 0.4]
    ceil_pl = max(ceil_c, key=lambda h: h["area"]) if ceil_c else None
    floor_c = [h for h in large if h["z"] <= z_bot_ref_walls + 0.35 and h is not ceil_pl]
    floor_pl = max(floor_c, key=lambda h: h["area"]) if floor_c else None
    levels = sorted({round(h["z"], 2) for h in ceil_c}) if len(ceil_c) > 1 else []
    z_ceil = ceil_pl["z"] if ceil_pl else z_top_ref_walls
    ceil_src = "plane" if ceil_pl else "wall_top"
    if not ceil_pl:
        warnings.append("No ceiling plane detected: ceiling elevation is ESTIMATED from the top of the wall surfaces.")
    sig_floor = None
    if p.floor_elevation is not None:
        z_floor, floor_src, sig_floor = float(p.floor_elevation * S * math.cos(math.radians(tilt))), "user", 0.0
    elif p.ceiling_height_user is not None:
        z_floor, floor_src, sig_floor = z_ceil - p.ceiling_height_user * S, "user_height", 0.0
    elif floor_pl:
        z_floor, floor_src, sig_floor = floor_pl["z"], "plane", math.sqrt(floor_pl["rms"] ** 2 / max(floor_pl["n"] / 20, 4) + (p.sensor_sigma_mm / 1000.0) ** 2)
    else:
        z_floor, sig_floor, nvals = _estimate_floor_from_walls(cl, big)
        floor_src = "wall_bottom"
        warnings.append("No floor returns: floor level is ESTIMATED from the lowest visible wall columns "
                        f"(±{sig_floor * 1000:.0f} mm, {nvals} columns). Enter a user-defined floor elevation or room height for a measured reference.")
    H = z_ceil - z_floor
    if H < 1.5:
        warnings.append(f"Estimated room height {H:.2f} m is unusually small; check up-axis and units.")
    timing["segmentation"] = time.time() - t3

    # ---------------------------------------------------------------- classify planes: boundary / interior / object
    t4 = time.time()
    # a floor that is only a user reference (never observed) must not be used to judge how tall a wall piece 'should' be
    PL.classify_planes(wplanes, cl, z_ceil, z_floor, p, floor_known=(floor_src == "plane"))
    cand = [w for w in wplanes if w.kind in ("boundary", "interior")]
    for w in cand:
        w.kind = "candidate"
    cand = PL.merge_planes(cand, cl, math.radians(p.merge_angle_deg), p.merge_dist, p)
    boundary, interior = list(cand), []     # final boundary / interior split is decided from the outline geometry below
    objects = [w for w in wplanes if w.kind in ("object", "short")]
    if len(boundary) < 2:
        raise ProcessingError(f"Only {len(boundary)} architectural wall plane(s) found ({len(objects)} planes were rejected as furniture/objects). "
                              "Need at least 2 - the scan may cover only part of the room.")

    # ---------------------------------------------------------------- yaw alignment (output only) + optional regularisation
    theta0, manhattan = 0.0, False
    if p.align_to_walls:
        wts = np.array([sum(b - a for a, b in w.ranges) * math.sqrt(len(w.idx)) for w in boundary])
        z4 = np.sum(wts * np.exp(1j * 4 * np.array([w.wall.angle for w in boundary])))
        manhattan = abs(z4) / wts.sum() > 0.5
        theta0 = float(np.angle(z4) / 4) if manhattan else max(boundary, key=lambda w: sum(b - a for a, b in w.ranges)).wall.angle
    Rz = P.rot_z(-theta0)
    cl = cl @ Rz.T
    for w in boundary + interior + objects:
        w.wall.c, w.wall.d = Rz[:2, :2] @ w.wall.c, Rz[:2, :2] @ w.wall.d
        if w.wall.d[0] < 0 or (abs(w.wall.d[0]) < 1e-9 and w.wall.d[1] < 0):
            w.wall.d = -w.wall.d
            w.ranges = [(-b, -a) for a, b in reversed(w.ranges)]
    if p.regularize:
        for w in boundary + interior:
            before = w.wall.angle
            P.snap_wall_axis(w.wall, cl, math.radians(p.regularize_tol_deg))
            if w.wall.snapped:
                t = (cl[w.idx][:, :2] - w.wall.c) @ w.wall.d
                w.ranges, _ = PL.observed_ranges(t, cl[w.idx][:, 2], eps=p.cluster_eps)
                warnings.append(f"Wall orientation snapped to the axis (was {math.degrees(before) % 180:.2f}°) because 'regularize' is enabled.")

    # ---------------------------------------------------------------- outline
    wall_xy = np.vstack([cl[w.idx][:, :2] for w in boundary])
    ev = [cl[floor_pl["idx"]][:, :2]] if floor_pl else []
    if ceil_pl:
        ev.append(cl[ceil_pl["idx"]][:, :2])
    ev_xy = np.vstack(ev) if ev else np.empty((0, 2))
    fp, mn, res = P.build_footprint_masks(wall_xy, ev_xy, p.footprint_resolution, p.gap_closing)
    cpolys = P.contour_polygons(fp, mn, res, p.simplify_eps, p.min_room_area)
    outlines, notes = layout.build_outlines(cand, cl, fp, mn, res, cpolys, p.min_room_area)
    warnings += notes
    if not outlines:
        raise ProcessingError("Could not build a closed room outline from the detected wall planes (walls do not enclose an area).")
    # a plane is an INTERIOR wall only if scanned room interior lies on both of its sides; otherwise it bounds the room
    from shapely.geometry import MultiPolygon as _MP, Point as _Pt, Polygon as _Pg
    room_union = _MP([_Pg(o["verts"]) for o in outlines]) if len(outlines) > 1 else _Pg(outlines[0]["verts"])
    used = {id(sr) for o in outlines for sr in o["sources"] if sr is not None}
    interior = []
    for w in cand:
        w.kind = "boundary"
        mids = [w.wall.c + w.wall.d * (a + b) / 2 for a, b in w.ranges if b - a > 0.3]
        if not mids:
            continue
        both = any(room_union.contains(_Pt(m + w.wall.n * 0.3)) and room_union.contains(_Pt(m - w.wall.n * 0.3)) for m in mids)
        if both and id(w) not in used:
            w.kind = "interior"
            interior.append(w)
    boundary = [w for w in cand if w.kind == "boundary"]

    # ---------------------------------------------------------------- final frame
    allv = np.vstack([o["verts"] for o in outlines])
    shift = np.array([allv[:, 0].min(), allv[:, 1].min(), z_floor])
    sig2 = (p.sensor_sigma_mm / 1000.0) ** 2
    rooms, gid = [], 0
    wall_label: dict[int, int] = {}
    for ri, o in enumerate(outlines):
        v, srcs = o["verts"], o["sources"]
        n = len(v)
        # corner covariance (statistical, propagated from the fitted lines)
        covs, extr = [], []
        for i in range(n):
            sp, sn = srcs[i - 1], srcs[i]
            cv = layout.vertex_covariance(layout.line_params(sp, v[i]), layout.line_params(sn, v[i]), v[i]) + np.eye(2) * sig2
            covs.append(cv)
            extr.append((layout.extrapolation_distance(sp, v[i]), layout.extrapolation_distance(sn, v[i])))
        corners, edges = [], []
        for i in range(n):
            q, a1, a2 = v[i], v[i - 1] - v[i], v[(i + 1) % n] - v[i]
            ang = math.degrees(math.acos(np.clip(a1 @ a2 / (np.linalg.norm(a1) * np.linalg.norm(a2) + 1e-12), -1, 1)))
            cross = (v[i] - v[i - 1])[0] * a2[1] - (v[i] - v[i - 1])[1] * a2[0]
            inner = ang if cross > 0 else 360 - ang
            sig = float(math.sqrt(max(np.linalg.eigvalsh(covs[i])[-1], 0.0)))
            ex = [e for e in extr[i] if e is not None]
            inferred_edge = srcs[i - 1] is None or srcs[i] is None
            rel = float(np.clip(1.0 - 0.45 * min(1.0, (max(ex) if ex else 1.0) / 1.5) - (0.35 if inferred_edge else 0.0) - 0.3 * min(1.0, sig / 0.05), 0.0, 1.0))
            corners.append({"id": i + 1, "x": float(q[0]), "y": float(q[1]), "z_floor": 0.0, "z_ceiling": float(H),
                            "interior_angle_deg": float(inner), "type": "reflex" if cross <= 0 else "convex", "angle_class": _angle_class(inner),
                            "kind": "room_corner", "uncertainty_mm": sig * 1000, "extrapolation_m": [None if e is None else float(e) for e in extr[i]],
                            "reliability": rel, "inferred": bool(inferred_edge or (max(ex) if ex else 1) > 0.3)})
        for i in range(n):
            a, b = v[i], v[(i + 1) % n]
            L = float(np.linalg.norm(b - a))
            dvec = (b - a) / max(L, 1e-9)
            src = srcs[i]
            rng = layout.edge_ranges(a, b, src)
            obs = float(sum(y - x for x, y in rng))
            inferred = []
            cur = 0.0
            for x, y in rng + [(L, L)]:
                if x - cur > 0.12:
                    inferred.append((cur, x))
                cur = max(cur, y)
            frac = obs / L if L else 0.0
            status = "measured" if frac >= 0.9 else "partially_inferred" if frac > 0.05 else "inferred"
            sig_l = float(math.sqrt(max(dvec @ covs[i] @ dvec + dvec @ covs[(i + 1) % n] @ dvec, 0.0)))
            gid += 1
            e = {"id": i + 1, "global_id": gid, "kind": "boundary", "start": [float(a[0]), float(a[1])], "end": [float(b[0]), float(b[1])], "length": L,
                 "orientation_deg": float(math.degrees(math.atan2(dvec[1], dvec[0])) % 180), "normal_inward": [float(-dvec[1]), float(dvec[0])],
                 "height": float(H), "detected_plane": src is not None, "status": status, "observed_fraction": float(min(frac, 1.0)),
                 "support_coverage": float(min(frac, 1.0)), "observed_ranges": [[float(x), float(y)] for x, y in rng],
                 "inferred_ranges": [[float(x), float(y)] for x, y in inferred], "inferred_length": float(max(L - obs, 0.0)),
                 "uncertainty_mm": sig_l * 1000, "plane_inliers": int(len(src.idx)) if src else 0, "plane_rms": float(src.wall.rms) if src else None,
                 "plane_rms_mm": float(src.wall.rms * 1000) if src else None, "axis_aligned": bool(src.wall.snapped) if src else False,
                 "z_bottom": float(src.z_bottom - z_floor) if src else None, "z_top": float(src.z_top - z_floor) if src else None,
                 "diagonal": bool(min(abs(math.degrees(math.atan2(dvec[1], dvec[0])) % 90), 90 - abs(math.degrees(math.atan2(dvec[1], dvec[0])) % 90)) > 5)}
            if src:
                e["density_pts_m2"] = float(len(src.idx) / max(obs * max(src.z_top - src.z_bottom, 0.3), 0.1))
                # completeness of the wall surface: occupied 10 cm cells in (along-wall, height)
                pts_ = cl[src.idx]
                tt = (pts_[:, :2] - a) @ dvec
                m_ = (tt > -0.05) & (tt < L + 0.05)
                cells = len(np.unique(np.c_[np.floor(tt[m_] / 0.1), np.floor((pts_[m_, 2] - z_floor) / 0.1)], axis=0)) if m_.any() else 0
                e["surface_completeness"] = float(min(1.0, cells / max(1.0, (L / 0.1) * (H / 0.1))))
                topfrac = 0.0
                if m_.any():
                    top = m_ & (pts_[:, 2] > z_ceil - 0.2)
                    topfrac = len(np.unique(np.floor(tt[top] / 0.1))) / max(1.0, L / 0.1) if top.any() else 0.0
                e["ceiling_junction_observed_fraction"] = float(min(1.0, topfrac))
                res_q = float(np.clip(1.0 - (src.wall.rms * 1000 - 5) / 25.0, 0, 1))
                e["confidence"] = float(np.clip(0.40 * min(1, frac) + 0.20 * res_q + 0.20 * min(1.0, e["density_pts_m2"] / 300.0) +
                                                0.10 * min(1.0, (src.z_top - src.z_bottom) / max(H, 0.1)) + 0.10 * (1 - 0.0), 0, 1))
                wall_label.setdefault(id(src), gid)
            else:
                e.update({"density_pts_m2": 0.0, "surface_completeness": 0.0, "ceiling_junction_observed_fraction": 0.0, "confidence": 0.1})
            e["ceiling_intersection"] = {"start": [float(a[0]), float(a[1]), float(H)], "end": [float(b[0]), float(b[1]), float(H)],
                                         "z_source": ceil_src, "observed_fraction": e["ceiling_junction_observed_fraction"]}
            edges.append(e)
        # interior walls + junctions
        iws, junctions = [], []
        pv = np.vstack([v, v[:1]])
        from shapely.geometry import LineString, Point, Polygon
        poly_sh = Polygon(v)
        for k, w in enumerate(interior):
            lo_, hi_ = w.ranges[0][0], w.ranges[-1][1]
            pa, pb = w.wall.c + w.wall.d * lo_, w.wall.c + w.wall.d * hi_
            if not (poly_sh.buffer(0.3).contains(Point(pa)) or poly_sh.buffer(0.3).contains(Point(pb))):
                continue
            gid += 1
            iw = {"id": len(iws) + 1, "global_id": gid, "kind": "interior", "start": pa.tolist(), "end": pb.tolist(), "length": float(hi_ - lo_),
                  "orientation_deg": float(math.degrees(w.wall.angle)), "observed_ranges": [[float(x), float(y)] for x, y in w.ranges],
                  "plane_rms_mm": float(w.wall.rms * 1000), "plane_inliers": int(len(w.idx)), "confidence": float(np.clip(0.5 + 0.3 * (1 - w.wall.rms / 0.02), 0.1, 0.8)),
                  "note": "Interior wall / full-height partition (could also be a built-in cabinet): verify on site.", "detected_plane": True}
            wall_label[id(w)] = gid
            for end_name, pe in (("start", pa), ("end", pb)):
                best = None
                for ei, ed in enumerate(edges):
                    ea, eb = np.array(ed["start"]), np.array(ed["end"])
                    dv = (eb - ea) / max(ed["length"], 1e-9)
                    nn = np.array([-dv[1], dv[0]])
                    den = w.wall.d @ nn
                    if abs(den) < 0.2:
                        continue
                    t = ((ea - w.wall.c) @ nn) / den  # position on the interior line where it meets this boundary line
                    J = w.wall.c + w.wall.d * t
                    u = (J - ea) @ dv
                    gap = float(np.linalg.norm(J - pe))
                    if -0.05 <= u <= ed["length"] + 0.05 and gap <= 0.6 and (best is None or gap < best[0]):
                        best = (gap, J, ei)
                if best:
                    junctions.append({"id": len(junctions) + 1, "kind": "internal_junction", "x": float(best[1][0]), "y": float(best[1][1]), "interior_wall": iw["id"],
                                      "boundary_wall": edges[best[2]]["id"], "extrapolation_m": best[0], "inferred": best[0] > 0.05,
                                      "uncertainty_mm": float(math.sqrt((w.sigma_d ** 2 + (best[0] * w.sigma_theta) ** 2) + sig2) * 1000 + best[0] * 200)})
            iws.append(iw)
        rect = cv2.minAreaRect(v.astype(np.float32))
        wl = sorted(rect[1], reverse=True)
        area = abs(0.5 * float(np.dot(v[:, 0], np.roll(v[:, 1], -1)) - np.dot(v[:, 1], np.roll(v[:, 0], -1))))
        # largest inscribed point for label placement
        res_ = 0.05
        mn_, mx_ = v.min(0) - res_, v.max(0) + res_
        wh = np.ceil((mx_ - mn_) / res_).astype(int) + 1
        canvas = np.zeros((wh[1], wh[0]), np.uint8)
        cv2.fillPoly(canvas, [np.round((v - mn_) / res_).astype(np.int32)], 255)
        dist = cv2.distanceTransform(canvas, cv2.DIST_L2, 3)
        iy, ix = np.unravel_index(int(dist.argmax()), dist.shape)
        rooms.append({
            "id": ri + 1, "polygon": v.tolist(), "label_point": [float(mn_[0] + ix * res_), float(mn_[1] + iy * res_)], "corners": corners, "walls": edges,
            "interior_walls": iws, "junction_corners": junctions, "area": area, "perimeter": float(sum(e["length"] for e in edges)),
            "length": float(wl[0]), "width": float(wl[1]), "bbox": [float(v[:, 0].min()), float(v[:, 1].min()), float(v[:, 0].max()), float(v[:, 1].max())],
            "shape": "rectangular" if (n == 4 and all(abs(c["interior_angle_deg"] - 90) < 3 for c in corners)) else
                     ("with diagonal / oblique walls" if any(e["diagonal"] for e in edges) else ("L/complex" if any(c["type"] == "reflex" for c in corners) else "convex polygon")),
        })
    # shift to plan frame
    for r in rooms:
        r["polygon"] = (np.array(r["polygon"]) - shift[:2]).tolist()
        r["label_point"] = [r["label_point"][0] - shift[0], r["label_point"][1] - shift[1]]
        r["bbox"] = [r["bbox"][0] - shift[0], r["bbox"][1] - shift[1], r["bbox"][2] - shift[0], r["bbox"][3] - shift[1]]
        for c in r["corners"]:
            c["x"] -= shift[0]; c["y"] -= shift[1]  # noqa: E702
        for j in r["junction_corners"]:
            j["x"] -= shift[0]; j["y"] -= shift[1]  # noqa: E702
        for e in r["walls"] + r["interior_walls"]:
            e["start"] = [e["start"][0] - shift[0], e["start"][1] - shift[1]]
            e["end"] = [e["end"][0] - shift[0], e["end"][1] - shift[1]]
        for e in r["walls"]:
            for k in ("start", "end"):
                e["ceiling_intersection"][k][0] -= shift[0]; e["ceiling_intersection"][k][1] -= shift[1]  # noqa: E702
    cl_f = cl - shift
    labels = np.zeros(len(cl_f), np.uint8)
    for h in horiz:
        labels[h["idx"]] = P.LABEL_PLANAR
    for w in objects:
        labels[w.idx] = P.LABEL_PLANAR
    for w in boundary + interior:
        labels[w.idx] = P.LABEL_WALL0 + min(wall_label[id(w)], 200) if id(w) in wall_label else P.LABEL_PLANAR
    if floor_pl:
        labels[floor_pl["idx"]] = P.LABEL_FLOOR
    if ceil_pl:
        labels[ceil_pl["idx"]] = P.LABEL_CEILING
    timing["geometry"] = time.time() - t4

    M = P._mat4(t=-shift) @ P._mat4(Rz) @ P._mat4(R_tilt) @ P._mat4(Pm) @ P._mat4(s=S)
    oi = subsample(pc.points, p.max_preview_points, p.seed)
    orig_prev = (pc.points[oi] @ M[:3, :3].T + M[:3, 3]).astype(np.float32)
    orig_col = pc.colors[oi].astype(np.float32) if pc.colors is not None else None
    ci = subsample(cl_f, p.max_preview_points, p.seed)

    prim = rooms[0]
    sig_c = math.sqrt(ceil_pl["rms"] ** 2 / max(ceil_pl["n"] / 20, 4) + sig2) if ceil_pl else 0.02
    sigma_h = math.sqrt(sig_c ** 2 + (sig_floor ** 2 if sig_floor is not None else 0.0))
    # ceiling coverage over the footprint (10 cm cells)
    ceil_cov = None
    if ceil_pl:
        poly0 = (np.array(prim["polygon"]) + shift[:2])
        g = 0.1
        mn0 = poly0.min(0)
        W, Hh = np.ceil((poly0.max(0) - mn0) / g).astype(int) + 1
        mask = np.zeros((Hh, W), np.uint8)
        cv2.fillPoly(mask, [np.round((poly0 - mn0) / g).astype(np.int32)], 1)
        occ = np.zeros_like(mask)
        ij = ((cl[ceil_pl["idx"]][:, :2] - mn0) / g).astype(int)
        okk = (ij[:, 0] >= 0) & (ij[:, 0] < W) & (ij[:, 1] >= 0) & (ij[:, 1] < Hh)
        occ[ij[okk, 1], ij[okk, 0]] = 1
        occ = cv2.dilate(occ, np.ones((3, 3), np.uint8))
        ceil_cov = float((occ & mask).sum() / max(mask.sum(), 1))
    elevations = {
        "reference_frame": "plan: Z=0 at the floor reference; scan: up-axis coordinate of the input file (metres, after unit scaling)",
        "ceiling": {"height_above_floor_m": float(H), "elevation_scan_m": float(z_ceil), "source": ceil_src, "measured": ceil_src == "plane",
                    "uncertainty_mm": float(sig_c * 1000 + (0 if ceil_pl else 50))},
        "floor": {"elevation_scan_m": float(z_floor), "source": floor_src, "measured": floor_src in ("plane", "user", "user_height"),
                  "uncertainty_mm": float((sig_floor or 0) * 1000)},
        "height": {"value_m": float(H), "measured": bool(ceil_src == "plane" and floor_src in ("plane", "user", "user_height")),
                   "uncertainty_mm": float(sigma_h * 1000 + (0 if ceil_src == "plane" else 50)),
                   "basis": f"ceiling {ceil_src} − floor {floor_src}"},
    }
    ceil_info = {"detected": ceil_pl is not None, "z": float(H), "inliers": int(ceil_pl["n"]) if ceil_pl else 0, "rms": ceil_pl["rms"] if ceil_pl else None,
                 "rms_mm": ceil_pl["rms"] * 1000 if ceil_pl else None, "coverage_fraction": ceil_cov, "levels_scan_m": levels,
                 "elevation_scan_m": float(z_ceil), "source": ceil_src, "uncertainty_mm": elevations["ceiling"]["uncertainty_mm"]}
    result = {
        "meta": meta, "params": dataclasses.asdict(p),
        "stats": {"points_raw": int(len(pc.points)), "points_after_voxel": int(n_voxel), "points_clean": int(n_clean), "outliers_removed": int(n_voxel - n_clean),
                  "voxel_used": float(voxel), "planes_found": len(wplanes) + len(horiz), "walls_detected": len(boundary), "interior_walls_detected": len(interior),
                  "objects_rejected": len(objects), "engine": "open3d" if P.HAVE_O3D else "numpy-fallback", "timing_s": {k: round(v, 3) for k, v in timing.items()}},
        "orientation": {"up_axis": up, "tilt_corrected_deg": round(tilt, 3), "yaw_alignment_deg": round(math.degrees(theta0), 3), "manhattan": bool(manhattan),
                        "transform_raw_to_plan": M.tolist()},
        "floor": {"z": 0.0, "detected": floor_pl is not None, "source": floor_src, "measured": elevations["floor"]["measured"],
                  "inliers": int(floor_pl["n"]) if floor_pl else 0, "rms": floor_pl["rms"] if floor_pl else None},
        "ceiling": ceil_info, "ceiling_height": float(H), "elevations": elevations, "rooms": rooms,
        "rejected_planes": [{"kind": w.kind, "reason": w.reason, "length_m": float(sum(b - a for a, b in w.ranges)), "z_top_m": float(w.z_top - z_floor),
                             "points": int(len(w.idx))} for w in objects],
        "summary": {"room_count": len(rooms), "area": prim["area"], "width": prim["width"], "length": prim["length"], "perimeter": prim["perimeter"],
                    "ceiling_height": float(H), "wall_count": len(prim["walls"]), "corner_count": len(prim["corners"]), "shape": prim["shape"],
                    "interior_wall_count": len(prim["interior_walls"]), "ceiling_height_measured": elevations["height"]["measured"]},
        "warnings": warnings + meta["warnings"], "duration_s": round(time.time() - t0, 3),
    }
    analysis.attach(result, cl_f, labels, p, ceil_cov)
    result["duration_s"] = round(time.time() - t0, 3)
    arrays = {"cleaned_pts": cl_f[ci].astype(np.float32), "cleaned_labels": labels[ci], "original_pts": orig_prev, "original_colors": orig_col,
              "full_cleaned_pts": cl_f.astype(np.float32), "full_cleaned_labels": labels}
    return result, arrays
