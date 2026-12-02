"""Room outline from wall lines (exact line intersections), interior walls, junctions and per-element uncertainty.

The outline is *not* traced from a raster: the plane arrangement of all boundary-wall lines is polygonised with Shapely and
the cells that carry interior evidence (ceiling / floor / wall-closure mask) are unioned. Corners are therefore exact
intersections of fitted wall planes, which stays correct for diagonal / acute / obtuse walls and across occluded stretches.
"""
from __future__ import annotations

import math

import cv2
import numpy as np
from shapely.geometry import LineString, MultiPolygon, Polygon, box
from shapely.geometry.polygon import orient
from shapely.ops import polygonize, unary_union

from . import pipeline as P
from .planes import WallPlane


def _remove_collinear(pts: np.ndarray, ang_deg=0.6, min_edge=0.04) -> np.ndarray:
    pts = [p for p in pts]
    changed = True
    while changed and len(pts) > 3:
        changed = False
        n = len(pts)
        for i in range(n):
            a, b, c = pts[i - 1], pts[i], pts[(i + 1) % n]
            v1, v2 = b - a, c - b
            l1, l2 = np.linalg.norm(v1), np.linalg.norm(v2)
            if l1 < min_edge or l2 < min_edge:
                del pts[i]
                changed = True
                break
            cosang = np.clip(v1 @ v2 / (l1 * l2), -1, 1)
            if math.degrees(math.acos(cosang)) < ang_deg:
                del pts[i]
                changed = True
                break
    return np.array(pts)


def _face_score(face: Polygon, fp: np.ndarray, mn: np.ndarray, res: float) -> float:
    x0, y0, x1, y1 = face.bounds
    i0, j0 = int(max(0, (x0 - mn[0]) / res)), int(max(0, (y0 - mn[1]) / res))
    i1, j1 = int(min(fp.shape[1], (x1 - mn[0]) / res + 2)), int(min(fp.shape[0], (y1 - mn[1]) / res + 2))
    if i1 <= i0 or j1 <= j0:
        return 0.0
    loc = np.zeros((j1 - j0, i1 - i0), np.uint8)
    pts = np.round((np.array(face.exterior.coords) - mn) / res - [i0, j0]).astype(np.int32)
    cv2.fillPoly(loc, [pts], 1)
    n = loc.sum()
    return float((fp[j0:j1, i0:i1][loc > 0] > 0).mean()) if n else 0.0


def build_outlines(boundary: list[WallPlane], cl: np.ndarray, fp: np.ndarray, mn: np.ndarray, res: float, contour_polys: list[np.ndarray],
                   min_area: float) -> tuple[list[dict], list[str]]:
    """Returns [{verts, sources}], notes.  `sources[i]` = WallPlane for edge i (verts[i]->verts[i+1]) or None (inferred line)."""
    notes: list[str] = []
    allp = np.vstack([cl[w.idx][:, :2] for w in boundary])
    lo, hi = allp.min(0) - 1.5, allp.max(0) + 1.5
    bx = box(lo[0], lo[1], hi[0], hi[1])
    reach = float(np.hypot(*(hi - lo))) * 1.2
    lines: list[tuple[LineString, WallPlane | None]] = []
    for w in boundary:
        seg = LineString([w.wall.c - w.wall.d * reach, w.wall.c + w.wall.d * reach]).intersection(bx)
        if not seg.is_empty and seg.geom_type == "LineString":
            lines.append((seg, w))
    # raster-contour edges without a fitted wall -> inferred bounding lines (kept visible as "inferred")
    for poly in contour_polys:
        for i in range(len(poly)):
            a, b = poly[i], poly[(i + 1) % len(poly)]
            d = b - a
            L = np.linalg.norm(d)
            if L < 0.6:
                continue
            ang = math.atan2(d[1], d[0]) % math.pi
            mid = (a + b) / 2
            if any(P._ang_diff(ang, w.wall.angle) < math.radians(20) and abs((mid - w.wall.c) @ w.wall.n) < 0.35 for w in boundary):
                continue
            # a ragged raster edge hugging a fitted wall is not a separate wall
            if any(abs((a - w.wall.c) @ w.wall.n) < 0.4 and abs((b - w.wall.c) @ w.wall.n) < 0.4 for w in boundary):
                continue
            ln = LineString([a - d / L * reach, a + d / L * reach]).intersection(bx)
            if not ln.is_empty and ln.geom_type == "LineString":
                lines.append((ln, None))
    geoms = [ln for ln, _ in lines] + [bx.exterior]
    faces = [f for f in polygonize(unary_union(geoms)) if f.area > 0.02]
    sel = [f for f in faces if _face_score(f, fp, mn, res) >= 0.5 and not f.touches(bx.exterior) and not f.intersects(bx.exterior)]
    if not sel:
        notes.append("No interior evidence (ceiling/floor/closed walls) for the outline; using cells enclosed by the fitted wall lines only.")
        sel = [f for f in faces if not f.intersects(bx.exterior) and f.area >= min_area]
    if not sel:
        return [], notes + ["Wall lines do not enclose any area."]
    u = unary_union(sel).buffer(0.03, join_style=2).buffer(-0.03, join_style=2)
    comps = list(u.geoms) if isinstance(u, MultiPolygon) else [u]
    comps = sorted([c for c in comps if c.area >= min_area], key=lambda c: -c.area)[:6]
    out = []
    for c in comps:
        c = orient(c, 1.0)
        if len(c.interiors):
            notes.append("The outline contains an enclosed hole (pillar / shaft); it is ignored in the floor plan.")
        v = _remove_collinear(np.array(c.exterior.coords)[:-1])
        n = len(v)
        srcs: list[WallPlane | None] = []
        for i in range(n):
            a, b = v[i], v[(i + 1) % n]
            d = b - a
            L = np.linalg.norm(d)
            ang = math.atan2(d[1], d[0]) % math.pi
            mid = (a + b) / 2
            best, bd = None, 0.03
            for w in boundary:
                dist = abs((mid - w.wall.c) @ w.wall.n)
                if dist < bd and P._ang_diff(ang, w.wall.angle) < math.radians(2.0):
                    best, bd = w, dist
            srcs.append(best)
        out.append({"verts": v, "sources": srcs})
    return out, notes


def edge_ranges(a: np.ndarray, b: np.ndarray, pl: WallPlane | None, tol: float = 0.12) -> list[tuple[float, float]]:
    """Observed intervals expressed as distances along the edge a->b (empty list for edges without a fitted plane)."""
    L = float(np.linalg.norm(b - a))
    if pl is None:
        return []
    e = (b - a) / max(L, 1e-9)
    w = pl.wall
    sgn = 1.0 if e @ w.d >= 0 else -1.0
    ta = (a - w.c) @ w.d
    out = []
    for t0, t1 in pl.ranges:
        u0, u1 = sorted((sgn * (t0 - ta), sgn * (t1 - ta)))
        u0, u1 = max(u0, 0.0), min(u1, L)
        if u1 - u0 > 0.02:
            out.append((u0, u1))
    out.sort()
    merged: list[list[float]] = []
    for u0, u1 in out:
        if merged and u0 - merged[-1][1] < tol:
            merged[-1][1] = max(merged[-1][1], u1)
        else:
            merged.append([u0, u1])
    if merged and merged[0][0] < tol:      # gaps below the scan resolution at the very ends are not real gaps
        merged[0][0] = 0.0
    if merged and L - merged[-1][1] < tol:
        merged[-1][1] = L
    return [(a_, b_) for a_, b_ in merged]


def vertex_covariance(a_line: tuple, b_line: tuple, v: np.ndarray):
    """2x2 covariance of the intersection of two uncertain lines. Each line: (normal(2,), sigma_d, sigma_theta, lever_arm_m)."""
    (n1, d1, t1, e1), (n2, d2, t2, e2) = a_line, b_line
    N = np.array([n1, n2])
    if abs(np.linalg.det(N)) < 1e-3:
        return np.diag([0.5, 0.5]) ** 2  # near-parallel: position along the lines is not constrained
    v1, v2 = d1 ** 2 + (e1 * t1) ** 2, d2 ** 2 + (e2 * t2) ** 2
    Ni = np.linalg.inv(N)
    return Ni @ np.diag([v1, v2]) @ Ni.T


def line_params(pl: WallPlane | None, v: np.ndarray, inferred_sigma=(0.05, 0.02)) -> tuple:
    if pl is None:
        d = np.array([1.0, 0.0])
        return (np.array([0.0, 1.0]), inferred_sigma[0], inferred_sigma[1], 1.0)
    w = pl.wall
    t_center = np.mean([(a + b) / 2 for a, b in pl.ranges])
    lever = abs((v - w.c) @ w.d - t_center)
    return (w.n, pl.sigma_d, pl.sigma_theta, lever)


def extrapolation_distance(pl: WallPlane | None, v: np.ndarray) -> float | None:
    """Distance from a vertex to the nearest *observed* part of the supporting plane along the wall (0 = observed at the corner)."""
    if pl is None:
        return None
    t = (v - pl.wall.c) @ pl.wall.d
    best = min((0.0 if a <= t <= b else min(abs(t - a), abs(t - b))) for a, b in pl.ranges)
    return float(best)
