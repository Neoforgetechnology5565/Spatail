"""Plane analysis for room reconstruction: normals, wall-plane clustering, and architectural-vs-object classification."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from scipy.spatial import cKDTree
from sklearn.cluster import DBSCAN

from . import pipeline as P


def estimate_normals(pts: np.ndarray, radius: float = 0.15, max_nn: int = 30) -> np.ndarray:
    """Unit surface normals (sign arbitrary). Open3D when available, otherwise kNN-PCA with NumPy/SciPy."""
    if P.HAVE_O3D:
        pc = P.o3d.geometry.PointCloud(P.o3d.utility.Vector3dVector(pts))
        pc.estimate_normals(P.o3d.geometry.KDTreeSearchParamHybrid(radius=radius, max_nn=max_nn))
        return np.asarray(pc.normals)
    tree = cKDTree(pts)
    k = min(max_nn, 20, len(pts))
    out = np.zeros_like(pts)
    for s in range(0, len(pts), 100_000):
        q = pts[s:s + 100_000]
        idx = tree.query(q, k=k)[1]
        nb = pts[idx] - pts[idx].mean(1, keepdims=True)
        cov = np.einsum("nki,nkj->nij", nb, nb)
        w, v = np.linalg.eigh(cov)
        out[s:s + 100_000] = v[:, :, 0]
    return out


@dataclass
class WallPlane:
    idx: np.ndarray                    # indices into the working cloud
    wall: P.Wall                       # fitted 2-D line (c, d, rms, extents)
    kind: str = "boundary"             # boundary | interior | object | short
    reason: str = ""
    ranges: list[tuple[float, float]] = field(default_factory=list)  # observed intervals along the line parameter t
    z_top: float = 0.0
    z_bottom: float = 0.0
    n_eff: float = 1.0
    sigma_d: float = 0.0               # 1-sigma line offset (m)
    sigma_theta: float = 0.0           # 1-sigma line direction (rad)
    behind_ratio: float = 0.0
    id: int = 0


def observed_ranges(t: np.ndarray, z: np.ndarray, eps: float = 0.25, min_pts: int = 12, min_cluster: int = 40) -> tuple[list[tuple[float, float]], np.ndarray]:
    """Cluster inliers in the (along-wall, height) plane (region-growing by density) -> observed t-intervals + keep-mask."""
    if len(t) < min_cluster:
        return [], np.zeros(len(t), bool)
    sub = np.arange(len(t))
    if len(t) > 25_000:
        sub = np.random.default_rng(0).choice(len(t), 25_000, replace=False)
    X = np.c_[t[sub], z[sub]]
    scale = len(t) / len(sub)
    lab = DBSCAN(eps=eps, min_samples=max(5, int(min_pts / scale))).fit_predict(X)
    keep_sub = np.zeros(len(t), bool)
    ranges = []
    for l in set(lab) - {-1}:
        m = lab == l
        if m.sum() * scale < min_cluster:
            continue
        ranges.append((float(np.percentile(X[m, 0], 0.5)), float(np.percentile(X[m, 0], 99.5))))
        keep_sub[sub[m]] = True
    # propagate keep-flag to unsampled points by nearest neighbour in (t,z)
    if len(sub) < len(t) and keep_sub.any():
        tree = cKDTree(np.c_[t[keep_sub], z[keep_sub]])
        keep = tree.query(np.c_[t, z], distance_upper_bound=eps)[0] < np.inf
    else:
        keep = keep_sub
    ranges.sort()
    merged: list[list[float]] = []
    for a, b in ranges:
        if merged and a - merged[-1][1] < 0.35:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return [(a, b) for a, b in merged], keep


def line_uncertainty(rms: float, n: int, length_obs: float, bin_size: float = 0.05) -> tuple[float, float, float]:
    """(sigma_offset, sigma_angle, n_eff) of a fitted line from residual rms, point count and observed length."""
    n_eff = max(2.0, min(float(n), length_obs / bin_size * 4))  # neighbouring returns are correlated -> cap
    sd = max(rms, 1e-4) / math.sqrt(n_eff)
    st = max(rms, 1e-4) * math.sqrt(12.0) / (max(length_obs, 0.2) * math.sqrt(n_eff))
    return sd, st, n_eff


def build_wall_planes(cl: np.ndarray, plane_idx: list[np.ndarray], p) -> list[WallPlane]:
    out: list[WallPlane] = []
    for ix in plane_idx:
        w = P.make_wall(cl, ix)
        pts = cl[ix]
        t = (pts[:, :2] - w.c) @ w.d
        ranges, keep = observed_ranges(t, pts[:, 2], eps=p.cluster_eps)
        if not ranges:
            continue
        ix2 = ix[keep] if keep.any() else ix
        if len(ix2) < len(ix):
            w = P.make_wall(cl, ix2)
            t = (cl[ix2][:, :2] - w.c) @ w.d
            ranges, _ = observed_ranges(t, cl[ix2][:, 2], eps=p.cluster_eps)
            if not ranges:
                continue
        z = cl[ix2, 2]
        lo, hi = ranges[0][0], ranges[-1][1]
        sd, st, ne = line_uncertainty(w.rms, len(ix2), sum(b - a for a, b in ranges))
        out.append(WallPlane(ix2, w, ranges=ranges, z_top=float(np.percentile(z, 98)), z_bottom=float(np.percentile(z, 2)), n_eff=ne,
                             sigma_d=sd, sigma_theta=st))
    return out


def merge_planes(planes: list[WallPlane], cl: np.ndarray, ang_tol: float, dist_tol: float, p) -> list[WallPlane]:
    changed = True
    while changed:
        changed = False
        for i in range(len(planes)):
            for j in range(i + 1, len(planes)):
                a, b = planes[i], planes[j]
                if a.kind != b.kind:
                    continue
                if P._ang_diff(a.wall.angle, b.wall.angle) > ang_tol:
                    continue
                dist = max(abs((b.wall.c - a.wall.c) @ a.wall.n), abs((a.wall.c - b.wall.c) @ b.wall.n))
                if dist < dist_tol:
                    ix = np.concatenate([a.idx, b.idx])
                    nw = build_wall_planes(cl, [ix], p)
                    if nw:
                        nw[0].kind = a.kind
                        planes[i] = nw[0]
                        del planes[j]
                        changed = True
                        break
            if changed:
                break
    return planes


def classify_planes(planes: list[WallPlane], cl: np.ndarray, z_top_ref: float, z_floor: float, p, floor_known: bool = True) -> None:
    """Decide for every vertical plane whether it is a boundary wall, an interior wall or an object (furniture etc.)."""
    centroid = np.array([cl[:, 0].mean(), cl[:, 1].mean()])
    tree = cKDTree(cl[:, :2])
    for pl in planes:
        w = pl.wall
        length_obs = sum(b - a for a, b in pl.ranges)
        if length_obs < p.min_wall_length:
            pl.kind, pl.reason = "short", f"observed length {length_obs:.2f} m < minimum {p.min_wall_length:.2f} m"
            continue
        gap = z_top_ref - pl.z_top
        # The 'top lower than the walls' test needs a trustworthy floor. Without one (e.g. an upward-facing LiDAR that only sees the
        # upper part of the room) the visible wall tops are limited by the sensor cone, so wall pieces must not be rejected by it.
        if floor_known and gap > p.object_top_gap:
            pl.kind, pl.reason = "object", f"top is {gap:.2f} m below the wall-top reference (low object / furniture)"
            continue
        if floor_known and (pl.z_top - pl.z_bottom) < p.min_wall_height_ratio * max(z_top_ref - z_floor, 1.0):
            pl.kind, pl.reason = "object", "does not span enough of the room height"
            continue
        # points behind the plane (away from the room interior) inside its lateral extent and height band
        sgn = 1.0 if (centroid - w.c) @ w.n >= 0 else -1.0  # +side faces the interior
        lo, hi = pl.ranges[0][0], pl.ranges[-1][1]
        mid = w.c + w.d * (lo + hi) / 2
        rad = math.hypot((hi - lo) / 2, 0.5) + 0.4
        cand = np.array(tree.query_ball_point(mid, rad))
        if len(cand) == 0:
            continue
        q = cl[cand]
        rel = q[:, :2] - w.c
        t, s = rel @ w.d, -sgn * (rel @ w.n)  # s>0 : behind the plane
        zmin = z_floor + 0.3
        band = (t > lo - 0.05) & (t < hi + 0.05) & (q[:, 2] > max(zmin, pl.z_bottom)) & (q[:, 2] < z_top_ref - 0.05)
        behind = band & (s > 0.15) & (s < 4.0)
        support = band & (np.abs(s) < 0.05)
        pl.behind_ratio = float(behind.sum() / max(support.sum(), 1))
        if behind.sum() >= 60 and pl.behind_ratio > p.boundary_behind_ratio:
            # something is behind it: a thin partition (full-height, long) or an object standing in front of a wall
            wall_behind = False
            for o in planes:
                if o is pl or o.kind in ("short",):
                    continue
                if P._ang_diff(o.wall.angle, w.angle) > math.radians(6):
                    continue
                dd = -sgn * ((o.wall.c - w.c) @ w.n)
                ov = min(hi, ((o.ranges[-1][1]) + 0) ) - max(lo, o.ranges[0][0])
                if 0.15 < dd < 1.2 and o.z_top - pl.z_top > 0.05 and (o.z_top >= z_top_ref - p.object_top_gap):
                    wall_behind = True
            if wall_behind or length_obs < 1.2:
                pl.kind, pl.reason = "object", "a wall is visible behind it (object standing in front of a wall)"
            else:
                pl.kind, pl.reason = "interior", "full-height plane with scanned space on both sides (interior wall / partition)"
        else:
            pl.kind = "boundary"
