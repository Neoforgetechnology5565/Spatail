"""Indoor room geometry reconstruction: raw point cloud -> walls, corners, ceiling, dimensioned floor plan.

Pipeline: import -> unit scaling -> up-axis detection -> voxel downsample -> statistical outlier removal
-> sequential RANSAC plane segmentation -> tilt levelling -> floor/ceiling extraction -> wall line fitting,
merging and Manhattan regularisation -> raster footprint -> polygon simplification, snapping to fitted wall
planes and corner computation -> dimensions.
"""
from __future__ import annotations

import math
import time
from dataclasses import asdict, dataclass, fields

import cv2
import numpy as np
from scipy.spatial import cKDTree

from ...errors import InputError, ProcessingError
from ...units import TO_METRES
from .pointcloud_io import describe, load_point_cloud, subsample

try:  # Open3D is the primary engine; numpy/scipy fallbacks keep the app usable if it cannot load.
    import open3d as o3d

    HAVE_O3D = True
except Exception:  # noqa: BLE001
    o3d = None
    HAVE_O3D = False

LABEL_OTHER, LABEL_FLOOR, LABEL_CEILING, LABEL_PLANAR, LABEL_WALL0 = 0, 1, 2, 3, 10


@dataclass
class RoomParams:
    input_unit: str = "m"
    up_axis: str = "auto"
    voxel_size: float = 0.03
    sor_neighbors: int = 20
    sor_std_ratio: float = 2.0
    ransac_distance: float = 0.02
    ransac_iterations: int = 2000
    min_plane_points: int = 400
    max_planes: int = 30
    horizontal_tol_deg: float = 15.0
    vertical_tol_deg: float = 10.0
    merge_angle_deg: float = 6.0
    merge_dist: float = 0.15
    min_wall_length: float = 0.5
    min_wall_height_ratio: float = 0.5
    min_room_height: float = 1.5
    regularize: bool = False          # preserve true wall orientation by default (diagonal / non-90-degree walls)
    regularize_tol_deg: float = 2.0
    floor_elevation: float | None = None       # user-defined floor level along the up axis (input units)
    ceiling_height_user: float | None = None   # user-defined room height (input units) -> floor = ceiling - height
    object_top_gap: float = 0.30      # planes whose top is lower than the wall-top reference by more than this are objects
    wall_normal_max_nz: float = 0.35  # |nz| limit of points considered for wall segmentation
    normal_radius: float = 0.15
    cluster_eps: float = 0.25         # region-growing radius (m) when clustering plane inliers
    boundary_behind_ratio: float = 0.15
    sensor_sigma_mm: float = 3.0      # assumed per-point sensor noise floor used in uncertainty propagation
    accuracy_target_mm: float = 20.0
    consistency_runs: int = 0          # >=2: re-run with different seeds and accept the result only if the layout is stable
    consistency_tol_mm: float = 30.0
    deterministic: bool = True         # reproducible RANSAC (identical input + parameters => identical output)
    range_correction_mm: float = 0.0   # optional constant range-bias correction about the sensor origin (raw sensor-frame clouds)
    align_to_walls: bool = True
    footprint_resolution: float = 0.05
    gap_closing: float = 0.30
    simplify_eps: float = 0.08
    min_room_area: float = 2.0
    max_working_points: int = 700_000
    max_preview_points: int = 80_000
    seed: int = 7

    @classmethod
    def from_dict(cls, d: dict | None) -> "RoomParams":  # noqa: C901
        names = {f.name for f in fields(cls)}
        p = cls(**{k: v for k, v in (d or {}).items() if k in names and v is not None})
        if p.input_unit not in TO_METRES:
            raise InputError(f"Unknown input unit '{p.input_unit}'.")
        if p.up_axis not in ("auto", "x", "y", "z"):
            raise InputError("up_axis must be auto, x, y or z.")
        if p.voxel_size < 0 or p.ransac_distance <= 0:
            raise InputError("voxel_size must be >= 0 and ransac_distance > 0.")
        return p


# ----------------------------------------------------------------------------- helpers
def _perm(axis: str) -> np.ndarray:
    return {"z": np.eye(3), "x": np.array([[0, 1, 0], [0, 0, 1], [1, 0, 0]], float),
            "y": np.array([[0, 0, 1], [1, 0, 0], [0, 1, 0]], float)}[axis]


def _axis_score(v: np.ndarray) -> float:
    rng = float(v.max() - v.min())
    if rng < 1e-6:
        return 0.0
    bins = int(max(20, min(400, rng / 0.03)))
    h, _ = np.histogram(v, bins=bins)
    h = np.convolve(h / h.sum(), np.ones(3) / 3, "same")
    i1 = int(h.argmax())
    gap = max(1, int(1.0 / (rng / bins)))
    m = np.ones_like(h, bool)
    m[max(0, i1 - gap): i1 + gap + 1] = False
    return float(h[i1] + (h[m].max() if m.any() else 0))


def detect_up_axis(pts: np.ndarray) -> str:
    sub = pts[subsample(pts, 200_000)]
    scores = {a: _axis_score(sub[:, i]) for i, a in enumerate("xyz")}
    ext = sub.max(0) - sub.min(0)
    scores[("x", "y", "z")[int(ext.argmin())]] *= 1.25  # floors/ceilings span more area than walls are tall
    return max(scores, key=scores.get)


def fit_plane(p: np.ndarray) -> tuple[np.ndarray, float]:
    c = p.mean(0)
    n = np.linalg.svd(p - c, full_matrices=False)[2][-1]
    return n, -float(n @ c)


def _np_ransac(pts: np.ndarray, thr: float, iters: int, rng) -> np.ndarray:
    sub = pts if len(pts) <= 20000 else pts[rng.choice(len(pts), 20000, replace=False)]
    best_cnt, best = -1, None
    for _ in range(max(1, iters // 100)):
        i = rng.integers(0, len(sub), (100, 3))
        a, b, c = sub[i[:, 0]], sub[i[:, 1]], sub[i[:, 2]]
        n = np.cross(b - a, c - a)
        ln = np.linalg.norm(n, axis=1)
        ok = ln > 1e-9
        if not ok.any():
            continue
        n, a = n[ok] / ln[ok, None], a[ok]
        d = -(n * a).sum(1)
        cnt = (np.abs(sub @ n.T + d) < thr).sum(0)
        k = int(cnt.argmax())
        if cnt[k] > best_cnt:
            best_cnt, best = int(cnt[k]), (n[k], d[k])
    if best is None:
        return np.array([], int)
    n, d = best
    return np.where(np.abs(pts @ n + d) < thr)[0]


def det_ransac(pts: np.ndarray, thr: float, iters: int, seed: int) -> np.ndarray:
    """Deterministic RANSAC plane fit: fixed-seed NumPy hypotheses, deterministic tie-breaking, iterative least-squares refinement.
    Identical points + parameters always return the identical inlier set (no multithreaded randomness)."""
    rng = np.random.default_rng(seed)
    n = len(pts)
    sub = pts if n <= 30000 else pts[np.sort(rng.choice(n, 30000, replace=False))]
    best_cnt, best = -1, None
    chunk = 200
    for _ in range(max(1, int(iters) // chunk)):
        i = rng.integers(0, len(sub), (chunk, 3))
        a, b, c = sub[i[:, 0]], sub[i[:, 1]], sub[i[:, 2]]
        nrm = np.cross(b - a, c - a)
        ln = np.linalg.norm(nrm, axis=1)
        ok = ln > 1e-9
        if not ok.any():
            continue
        nrm, a = nrm[ok] / ln[ok, None], a[ok]
        d = -(nrm * a).sum(1)
        cnt = (np.abs(sub @ nrm.T + d) < thr).sum(0)
        k = int(np.argmax(cnt))  # first maximum -> deterministic
        if cnt[k] > best_cnt:
            best_cnt, best = int(cnt[k]), (nrm[k], float(d[k]))
    if best is None:
        return np.array([], np.int64)
    nrm, d = best
    # Seed-independent refinement: robust IRLS (Tukey biweight, MAD scale) over a window wider than the RANSAC threshold. Thick / noisy walls
    # (bands several cm wide) converge to the centre of the band instead of whichever sub-band the random hypothesis happened to hit.
    W = 3.0 * thr
    for _ in range(8):
        r = pts @ nrm + d
        m = np.abs(r) < W
        if m.sum() < 3:
            break
        rm = r[m]
        s = max(1.4826 * float(np.median(np.abs(rm - np.median(rm)))), thr / 4.0)
        c_ = min(4.685 * s, W)
        w = (1 - (rm / c_) ** 2) ** 2 * (np.abs(rm) < c_)
        if w.sum() < 3:
            break
        P_ = pts[m]
        cen = (P_ * w[:, None]).sum(0) / w.sum()
        cov = ((P_ - cen) * w[:, None]).T @ (P_ - cen)
        n2 = np.linalg.eigh(cov)[1][:, 0]
        if n2 @ nrm < 0:
            n2 = -n2
        nrm, d = n2, -float(n2 @ cen)
    r = pts @ nrm + d
    rm = r[np.abs(r) < W]
    s = max(1.4826 * float(np.median(np.abs(rm - np.median(rm)))), thr / 4.0) if len(rm) else thr / 4.0
    return np.where(np.abs(r) < max(thr, 2.5 * s))[0]


def segment_plane(pts: np.ndarray, thr: float, iters: int, rng, seed: int = 0, deterministic: bool = True) -> np.ndarray:
    if deterministic:
        return det_ransac(pts, thr, iters, seed)
    if HAVE_O3D:
        pc = o3d.geometry.PointCloud(o3d.utility.Vector3dVector(pts))
        _, inl = pc.segment_plane(thr, 3, int(iters))
        return np.asarray(inl, dtype=np.int64)
    return _np_ransac(pts, thr, iters, rng)


def sequential_ransac(pts: np.ndarray, p: RoomParams, min_pts: int) -> list[np.ndarray]:
    rng = np.random.default_rng(p.seed)
    if HAVE_O3D and not p.deterministic:
        o3d.utility.random.seed(p.seed)
    remaining = np.arange(len(pts))
    planes: list[np.ndarray] = []
    while len(planes) < p.max_planes and len(remaining) >= min_pts:
        inl = segment_plane(pts[remaining], p.ransac_distance, p.ransac_iterations, rng, seed=p.seed * 1009 + len(planes), deterministic=p.deterministic)
        if len(inl) < min_pts:
            break
        planes.append(remaining[inl])
        keep = np.ones(len(remaining), bool)
        keep[inl] = False
        remaining = remaining[keep]
    return planes


def voxel_downsample(pts: np.ndarray, v: float) -> np.ndarray:
    if v <= 0:
        return pts
    if HAVE_O3D:
        pc = o3d.geometry.PointCloud(o3d.utility.Vector3dVector(pts))
        return np.asarray(pc.voxel_down_sample(v).points)
    key = np.floor(pts / v).astype(np.int64)
    _, first = np.unique(key, axis=0, return_index=True)
    return pts[first]


def stat_outlier_removal(pts: np.ndarray, nb: int, ratio: float) -> np.ndarray:
    """Return a boolean keep-mask."""
    if len(pts) <= nb + 1:
        return np.ones(len(pts), bool)
    if HAVE_O3D:
        pc = o3d.geometry.PointCloud(o3d.utility.Vector3dVector(pts))
        _, ind = pc.remove_statistical_outlier(nb_neighbors=int(nb), std_ratio=float(ratio))
        m = np.zeros(len(pts), bool)
        m[np.asarray(ind, int)] = True
        return m
    d = cKDTree(pts).query(pts, k=nb + 1)[0][:, 1:].mean(1)
    return d <= d.mean() + ratio * d.std()


def rot_z(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


def rodrigues_align(n: np.ndarray, target=np.array([0, 0, 1.0])) -> np.ndarray:
    n = n / np.linalg.norm(n)
    v = np.cross(n, target)
    s, c = np.linalg.norm(v), float(n @ target)
    if s < 1e-12:
        return np.eye(3)
    vx = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + vx + vx @ vx * ((1 - c) / s ** 2)


def _mat4(R=None, t=None, s=1.0) -> np.ndarray:
    M = np.eye(4)
    if R is not None:
        M[:3, :3] = R * s
    if t is not None:
        M[:3, 3] = t
    return M


# ----------------------------------------------------------------------------- wall model
@dataclass
class Wall:
    idx: np.ndarray
    c: np.ndarray  # point on line (xy)
    d: np.ndarray  # unit direction (xy)
    rms: float = 0.0
    zmin: float = 0.0
    zmax: float = 0.0
    tmin: float = 0.0
    tmax: float = 0.0
    snapped: bool = False

    @property
    def n(self) -> np.ndarray:
        return np.array([-self.d[1], self.d[0]])

    @property
    def length(self) -> float:
        return self.tmax - self.tmin

    @property
    def angle(self) -> float:
        return math.atan2(self.d[1], self.d[0]) % math.pi


def make_wall(pts: np.ndarray, idx: np.ndarray) -> Wall:
    P = pts[idx]
    xy = P[:, :2]
    c = xy.mean(0)
    d = np.linalg.svd(xy - c, full_matrices=False)[2][0]
    if d[0] < 0 or (abs(d[0]) < 1e-9 and d[1] < 0):
        d = -d
    w = Wall(idx, c, d)
    refresh_wall(w, P)
    return w


def refresh_wall(w: Wall, P: np.ndarray) -> None:
    xy = P[:, :2]
    t = (xy - w.c) @ w.d
    w.rms = float(np.sqrt(np.mean(((xy - w.c) @ w.n) ** 2)))
    w.tmin, w.tmax = (float(np.percentile(t, 1)), float(np.percentile(t, 99)))
    w.zmin, w.zmax = float(np.percentile(P[:, 2], 2)), float(np.percentile(P[:, 2], 98))


def _ang_diff(a: float, b: float) -> float:
    return abs((a - b + math.pi / 2) % math.pi - math.pi / 2)


def merge_walls(walls: list[Wall], pts: np.ndarray, ang_tol: float, dist_tol: float) -> list[Wall]:
    changed = True
    while changed:
        changed = False
        for i in range(len(walls)):
            for j in range(i + 1, len(walls)):
                a, b = walls[i], walls[j]
                if _ang_diff(a.angle, b.angle) > ang_tol:
                    continue
                dist = max(abs((b.c - a.c) @ a.n), abs((a.c - b.c) @ b.n))
                if dist < dist_tol:
                    walls[i] = make_wall(pts, np.concatenate([a.idx, b.idx]))
                    del walls[j]
                    changed = True
                    break
            if changed:
                break
    return walls


def snap_wall_axis(w: Wall, pts: np.ndarray, tol: float) -> None:
    ang = w.angle
    xy = pts[w.idx][:, :2]
    if min(ang, math.pi - ang) < tol:  # parallel to X : y = const
        w.d, w.c, w.snapped = np.array([1.0, 0.0]), np.array([xy[:, 0].mean(), float(np.median(xy[:, 1]))]), True
    elif abs(ang - math.pi / 2) < tol:  # parallel to Y : x = const
        w.d, w.c, w.snapped = np.array([0.0, 1.0]), np.array([float(np.median(xy[:, 0])), xy[:, 1].mean()]), True
    if w.snapped:
        refresh_wall(w, pts[w.idx])


# ----------------------------------------------------------------------------- footprint -> polygon
def _line_intersect(p1, d1, p2, d2):
    A = np.array([d1, -d2]).T
    if abs(np.linalg.det(A)) < 1e-9:
        return None
    t = np.linalg.solve(A, p2 - p1)
    return p1 + t[0] * d1


def _poly_area(v: np.ndarray) -> float:
    x, y = v[:, 0], v[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def build_footprint_masks(wall_xy: np.ndarray, floor_xy: np.ndarray, res: float, closing: float):
    allxy = np.vstack([a for a in (wall_xy, floor_xy) if len(a)])
    mn = allxy.min(0) - 0.5
    mx = allxy.max(0) + 0.5
    while ((mx - mn) / res).prod() > 6e6:
        res *= 1.5
    W, H = (np.ceil((mx - mn) / res).astype(int) + 1)

    def raster(xy):
        m = np.zeros((H, W), np.uint8)
        if len(xy):
            ij = ((xy - mn) / res).astype(int)
            m[np.clip(ij[:, 1], 0, H - 1), np.clip(ij[:, 0], 0, W - 1)] = 255
        return m

    k = max(3, int(closing / res) | 1)
    ker = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
    walls = cv2.morphologyEx(raster(wall_xy), cv2.MORPH_CLOSE, ker)
    floor = cv2.morphologyEx(raster(floor_xy), cv2.MORPH_CLOSE, ker)
    inv = (walls == 0).astype(np.uint8)
    ff = inv.copy()
    cv2.floodFill(ff, np.zeros((H + 2, W + 2), np.uint8), (0, 0), 2)
    interior = (ff != 2)
    fp = (interior | (floor > 0)).astype(np.uint8) * 255
    fp = cv2.morphologyEx(fp, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3)))
    return fp, mn, res


def contour_polygons(fp: np.ndarray, mn: np.ndarray, res: float, eps: float, min_area: float):
    n, lab, stats, _ = cv2.connectedComponentsWithStats(fp, connectivity=8)
    out = []
    for i in range(1, n):
        if stats[i, cv2.CC_STAT_AREA] * res * res < min_area:
            continue
        comp = (lab == i).astype(np.uint8)
        cnts, _ = cv2.findContours(comp, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        c = max(cnts, key=cv2.contourArea)
        ap = cv2.approxPolyDP(c, max(1.0, eps / res), True)[:, 0, :].astype(float)
        if len(ap) < 3:
            continue
        out.append((mn + (ap + 0.5) * res, stats[i, cv2.CC_STAT_AREA] * res * res))
    out.sort(key=lambda t: -t[1])
    return [o[0] for o in out[:6]]


def snap_polygon(verts: np.ndarray, walls: list[Wall], snap_dist=0.30, snap_angle=math.radians(20)):
    """Replace polygon edges by fitted wall lines; corners = intersections of consecutive lines."""
    n = len(verts)
    lines = []  # (point, dir, wall_index|None)
    for i in range(n):
        a, b = verts[i], verts[(i + 1) % n]
        d = b - a
        L = np.linalg.norm(d)
        if L < 1e-9:
            lines.append((a, np.array([1.0, 0.0]), None))
            continue
        d = d / L
        ang = math.atan2(d[1], d[0]) % math.pi
        best, bd = None, 1e9
        for k, w in enumerate(walls):
            if _ang_diff(ang, w.angle) > snap_angle:
                continue
            dist = max(abs((p - w.c) @ w.n) for p in (a, (a + b) / 2, b))
            if dist < snap_dist and dist < bd:
                best, bd = k, dist
        if best is not None:
            w = walls[best]
            lines.append((w.c, w.d, best))
        else:
            lines.append((a, d, None))
    vs = [v for v in verts]  # vs[i] = start vertex of edge i
    # drop vertices between collinear edges
    changed = True
    while changed and len(lines) > 3:
        changed = False
        for i in range(len(lines)):
            j = (i + 1) % len(lines)
            (p1, d1, k1), (p2, d2, k2) = lines[i], lines[j]
            cross = abs(d1[0] * d2[1] - d1[1] * d2[0])
            if (k1 is not None and k1 == k2) or (cross < math.sin(math.radians(3)) and (k1 is None) == (k2 is None)):
                lines[i] = (p1, d1, k1 if k1 is not None else k2)
                del lines[j]
                del vs[j]
                changed = True
                break
    # collapse short un-matched edges (raster chamfers at corners) that sit between two fitted walls
    changed = True
    while changed and len(lines) > 3:
        changed = False
        for i in range(len(lines)):
            j = (i + 1) % len(lines)
            if lines[i][2] is None and lines[i - 1][2] is not None and lines[j][2] is not None \
                    and np.linalg.norm(vs[j] - vs[i]) < 0.45:
                del lines[i]
                del vs[j]
                changed = True
                break
    out = []
    n = len(lines)
    for i in range(n):
        p0, d0, _ = lines[i - 1]
        p1, d1, _ = lines[i]
        inter = _line_intersect(p0, d0, p1, d1)
        orig = vs[i]
        if inter is None or np.linalg.norm(inter - orig) > 0.6:
            inter = orig
        out.append(inter)
    return np.array(out), lines


def _drop_short_edges(v: np.ndarray, lines: list, min_len=0.12):
    changed = True
    while changed and len(v) > 3:
        changed = False
        for i in range(len(v)):
            j = (i + 1) % len(v)
            if np.linalg.norm(v[j] - v[i]) < min_len:
                v[j] = (v[i] + v[j]) / 2
                v = np.delete(v, i, 0)
                del lines[i]
                changed = True
                break
    return v, lines


def build_room(v: np.ndarray, lines: list, walls: list[Wall], pts: np.ndarray, z_floor: float, H: float):
    if _poly_area(v) < 0:
        v = v[::-1].copy()
        m = len(lines)  # new edge j runs old vertex m-1-j -> m-2-j, i.e. old edge (m-2-j) reversed
        lines = [(lines[(m - 2 - j) % m][0], -lines[(m - 2 - j) % m][1], lines[(m - 2 - j) % m][2]) for j in range(m)]
    n = len(v)
    corners, edges = [], []
    for i in range(n):
        p, q, r = v[i - 1], v[i], v[(i + 1) % n]
        a1, a2 = p - q, r - q
        ang = math.degrees(math.acos(np.clip(a1 @ a2 / (np.linalg.norm(a1) * np.linalg.norm(a2) + 1e-12), -1, 1)))
        cross = (q - p)[0] * (r - q)[1] - (q - p)[1] * (r - q)[0]
        interior = ang if cross > 0 else 360 - ang  # CCW polygon: left turn = convex
        corners.append({"id": i + 1, "x": float(q[0]), "y": float(q[1]), "z_floor": 0.0, "z_ceiling": float(H),
                        "interior_angle_deg": float(interior), "type": "convex" if cross > 0 else "reflex"})
    band = pts[(pts[:, 2] > z_floor + 0.15) & (pts[:, 2] < z_floor + H - 0.15)] if H > 0.5 else pts
    for i in range(n):
        a, b = v[i], v[(i + 1) % n]
        L = float(np.linalg.norm(b - a))
        d = (b - a) / max(L, 1e-12)
        k = lines[i][2] if i < len(lines) else None
        w = walls[k] if k is not None else None
        rel = band[:, :2] - a
        t, s = rel @ d, rel @ np.array([-d[1], d[0]])
        sel = (t > -0.05) & (t < L + 0.05) & (np.abs(s) < 0.10)
        cov = 0.0
        if L > 0 and sel.any():
            bins = np.clip((t[sel] / 0.1).astype(int), 0, max(0, int(math.ceil(L / 0.1)) - 1))
            cov = len(np.unique(bins)) / max(1, math.ceil(L / 0.1))
        edges.append({
            "id": i + 1, "start": [float(a[0]), float(a[1])], "end": [float(b[0]), float(b[1])], "length": L,
            "orientation_deg": float(math.degrees(math.atan2(d[1], d[0])) % 180), "normal_inward": [float(-d[1]), float(d[0])],
            "height": float(H), "detected_plane": w is not None, "support_coverage": float(min(1.0, cov)),
            "plane_inliers": int(len(w.idx)) if w else 0, "plane_rms": float(w.rms) if w else None,
            "axis_aligned": bool(w.snapped) if w else False, "_wall": k,
        })
    # label anchor = point deepest inside the outline (pole of inaccessibility), good for concave rooms
    res_ = 0.05
    mn_, mx_ = v.min(0) - res_, v.max(0) + res_
    wh = np.ceil((mx_ - mn_) / res_).astype(int) + 1
    canvas = np.zeros((wh[1], wh[0]), np.uint8)
    cv2.fillPoly(canvas, [np.round((v - mn_) / res_).astype(np.int32)], 255)
    dist = cv2.distanceTransform(canvas, cv2.DIST_L2, 3)
    iy, ix = np.unravel_index(int(dist.argmax()), dist.shape)
    label_pt = [float(mn_[0] + ix * res_), float(mn_[1] + iy * res_)]
    rect = cv2.minAreaRect(v.astype(np.float32))
    wl = sorted(rect[1], reverse=True)
    mn, mx = v.min(0), v.max(0)
    room = {
        "polygon": v.tolist(), "label_point": label_pt, "corners": corners, "walls": edges, "area": abs(_poly_area(v)),
        "perimeter": float(sum(e["length"] for e in edges)), "length": float(wl[0]), "width": float(wl[1]),
        "bbox": [float(mn[0]), float(mn[1]), float(mx[0]), float(mx[1])],
        "shape": "rectangular" if (n == 4 and all(abs(c["interior_angle_deg"] - 90) < 5 for c in corners)) else
                 ("L/complex" if any(c["type"] == "reflex" for c in corners) else "convex polygon"),
    }
    return room


# ----------------------------------------------------------------------------- main entry
def run_room_pipeline_legacy(path, params: dict | None = None) -> tuple[dict, dict]:
    t0 = time.time()
    p = RoomParams.from_dict(params)
    warnings: list[str] = []
    timing: dict[str, float] = {}

    pc = load_point_cloud(path)
    meta = describe(pc, str(path).split("/")[-1])
    S = TO_METRES[p.input_unit]
    raw = pc.points * S
    timing["import"] = time.time() - t0
    size = raw.max(0) - raw.min(0)
    if size.max() > 200:
        warnings.append("Scene extent > 200 m after unit scaling - check the input unit setting.")

    up = detect_up_axis(raw) if p.up_axis == "auto" else p.up_axis
    P = _perm(up)
    pts_all = raw @ P.T

    # --- cleaning -------------------------------------------------------------------------
    t1 = time.time()
    voxel = p.voxel_size
    work = voxel_downsample(pts_all, voxel)
    while len(work) > p.max_working_points and voxel > 0:
        voxel *= 1.4
        work = voxel_downsample(pts_all, voxel)
    if voxel > p.voxel_size:
        warnings.append(f"Voxel size automatically raised from {p.voxel_size:.3f} m to {voxel:.3f} m to keep processing fast.")
    n_voxel = len(work)
    keep = stat_outlier_removal(work, p.sor_neighbors, p.sor_std_ratio)
    cl = work[keep]
    n_clean = len(cl)
    if n_clean < 500:
        raise ProcessingError("Too few points remain after cleaning. Reduce the voxel size or loosen the outlier filter.")
    timing["cleaning"] = time.time() - t1

    # --- planes ---------------------------------------------------------------------------
    t2 = time.time()
    min_pts = int(max(60, min(p.min_plane_points, 0.02 * n_clean)))
    planes = sequential_ransac(cl, p, min_pts)
    R_tilt = np.eye(3)
    tilt = 0.0
    htol = math.cos(math.radians(25))
    hor = [(len(ix),) + fit_plane(cl[ix]) for ix in planes]
    hor = [(m, n * (1 if n[2] >= 0 else -1)) for m, n, _ in hor if abs(n[2]) >= htol]
    if hor:
        nn = sum(m * n for m, n in hor)
        nn /= np.linalg.norm(nn)
        tilt = math.degrees(math.acos(np.clip(nn[2], -1, 1)))
        if tilt > 0.5:
            R_tilt = rodrigues_align(nn)
            cl = cl @ R_tilt.T
            planes = sequential_ransac(cl, p, min_pts)
    else:
        warnings.append("No horizontal plane found; floor/ceiling were estimated from height percentiles.")
    timing["planes"] = time.time() - t2
    if not planes:
        raise ProcessingError("No planar surfaces were detected. Check the input unit, up axis and RANSAC distance.")

    # --- classify -------------------------------------------------------------------------
    t3 = time.time()
    ch, cv_ = math.cos(math.radians(p.horizontal_tol_deg)), math.sin(math.radians(p.vertical_tol_deg))
    horiz, vert = [], []
    for ix in planes:
        n, _ = fit_plane(cl[ix])
        if abs(n[2]) >= ch:
            horiz.append({"idx": ix, "z": float(np.median(cl[ix, 2])), "rms": float(np.std(cl[ix, 2]))})
        elif abs(n[2]) <= cv_:
            vert.append(ix)
    z_lo, z_hi = float(np.percentile(cl[:, 2], 1)), float(np.percentile(cl[:, 2], 99))
    floor_pl, ceil_pl = None, None
    if horiz:
        big = max(len(h["idx"]) for h in horiz)
        cand = sorted([h for h in horiz if len(h["idx"]) >= 0.25 * big], key=lambda h: h["z"])
        if len(cand) >= 2 and cand[-1]["z"] - cand[0]["z"] >= p.min_room_height:
            floor_pl, ceil_pl = cand[0], cand[-1]
        else:
            h = max(cand, key=lambda h: len(h["idx"]))
            if h["z"] < (z_lo + z_hi) / 2:
                floor_pl = h
            else:
                ceil_pl = h
    if floor_pl is None:
        warnings.append("Floor plane not detected; floor level estimated from the lowest 1% of points.")
    if ceil_pl is None:
        warnings.append("Ceiling plane not detected; ceiling height estimated from the highest 1% of points (may be inaccurate).")
    z_floor = floor_pl["z"] if floor_pl else z_lo
    z_ceil = ceil_pl["z"] if ceil_pl else z_hi
    H = z_ceil - z_floor
    if H < p.min_room_height:
        warnings.append(f"Estimated room height {H:.2f} m is unusually small; check up-axis and units.")
    used = {id(h["idx"]) for h in (floor_pl, ceil_pl) if h}

    walls: list[Wall] = []
    for ix in vert:
        w = make_wall(cl, ix)
        if (w.zmax - w.zmin) >= p.min_wall_height_ratio * H and w.length >= p.min_wall_length:
            walls.append(w)
    walls = merge_walls(walls, cl, math.radians(p.merge_angle_deg), p.merge_dist)
    walls = [w for w in walls if w.length >= p.min_wall_length]
    if len(walls) < 2:
        raise ProcessingError(f"Only {len(walls)} wall plane(s) detected. Need at least 2. Try lowering 'min_plane_points' or raising the RANSAC distance.")

    # --- yaw alignment + regularisation -------------------------------------------------------
    theta0, manhattan = 0.0, False
    if p.align_to_walls:
        wts = np.array([w.length * math.sqrt(len(w.idx)) for w in walls])
        z4 = np.sum(wts * np.exp(1j * 4 * np.array([w.angle for w in walls])))
        manhattan = abs(z4) / wts.sum() > 0.5
        theta0 = float(np.angle(z4) / 4) if manhattan else max(walls, key=lambda w: w.length).angle
    Rz = rot_z(-theta0)
    cl = cl @ Rz.T
    walls = [make_wall(cl, w.idx) for w in walls]
    if p.regularize:
        for w in walls:
            snap_wall_axis(w, cl, math.radians(p.regularize_tol_deg))
        walls = merge_walls(walls, cl, math.radians(p.merge_angle_deg), p.merge_dist)

    # --- footprint ----------------------------------------------------------------------------
    wall_xy = np.vstack([cl[w.idx][:, :2] for w in walls])
    floor_xy = cl[floor_pl["idx"]][:, :2] if floor_pl else np.empty((0, 2))
    fp, mn, res = build_footprint_masks(wall_xy, floor_xy, p.footprint_resolution, p.gap_closing)
    polys = contour_polygons(fp, mn, res, p.simplify_eps, p.min_room_area)
    if not polys:
        hull = cv2.convexHull(wall_xy.astype(np.float32))[:, 0, :].astype(float)
        polys = [hull]
        warnings.append("Footprint extraction failed; using the convex hull of wall points.")
    rooms = []
    for poly in polys:
        verts, lines = snap_polygon(poly, walls)
        verts, lines = _drop_short_edges(verts, lines)
        if len(verts) < 3 or abs(_poly_area(verts)) < p.min_room_area:
            continue
        rooms.append(build_room(verts, lines, walls, cl, z_floor, H))
    if not rooms:
        raise ProcessingError("Could not build a closed room outline from the detected walls.")

    # --- final frame: origin at the lower-left of the footprint, floor at z=0 ----------------------
    allv = np.vstack([np.array(r["polygon"]) for r in rooms])
    shift = np.array([allv[:, 0].min(), allv[:, 1].min(), z_floor])
    gid = 0
    wall_label: dict[int, int] = {}
    for ri, r in enumerate(rooms):
        r["id"] = ri + 1
        r["polygon"] = (np.array(r["polygon"]) - shift[:2]).tolist()
        for c in r["corners"]:
            c["x"] -= shift[0]
            c["y"] -= shift[1]
        for e in r["walls"]:
            e["start"] = [e["start"][0] - shift[0], e["start"][1] - shift[1]]
            e["end"] = [e["end"][0] - shift[0], e["end"][1] - shift[1]]
            gid += 1
            e["global_id"] = gid
            k = e.pop("_wall")
            if k is not None:
                wall_label.setdefault(k, gid)
        b = r["bbox"]
        r["bbox"] = [b[0] - shift[0], b[1] - shift[1], b[2] - shift[0], b[3] - shift[1]]
        r["label_point"] = [r["label_point"][0] - shift[0], r["label_point"][1] - shift[1]]
    cl_f = cl - shift
    labels = np.zeros(len(cl_f), np.uint8)
    for h in horiz:
        labels[h["idx"]] = LABEL_PLANAR
    for k, w in enumerate(walls):
        labels[w.idx] = LABEL_WALL0 + min(wall_label[k], 200) if k in wall_label else LABEL_PLANAR
    if floor_pl:
        labels[floor_pl["idx"]] = LABEL_FLOOR
    if ceil_pl:
        labels[ceil_pl["idx"]] = LABEL_CEILING
    timing["geometry"] = time.time() - t3

    M = _mat4(t=-shift) @ _mat4(Rz) @ _mat4(R_tilt) @ _mat4(P) @ _mat4(s=S)
    # original preview in the same frame
    k = p.max_preview_points
    oi = subsample(pc.points, k, p.seed)
    orig_prev = (pc.points[oi] @ (M[:3, :3]).T + M[:3, 3]).astype(np.float32)
    orig_col = pc.colors[oi].astype(np.float32) if pc.colors is not None else None
    ci = subsample(cl_f, k, p.seed)

    prim = rooms[0]
    ceil_info = {
        "detected": ceil_pl is not None, "z": float(H),
        "inliers": int(len(ceil_pl["idx"])) if ceil_pl else 0, "rms": ceil_pl["rms"] if ceil_pl else None,
    }
    result = {
        "meta": meta, "params": asdict(p),
        "stats": {
            "points_raw": int(len(pc.points)), "points_after_voxel": int(n_voxel), "points_clean": int(n_clean),
            "outliers_removed": int(n_voxel - n_clean), "voxel_used": float(voxel), "planes_found": len(planes),
            "walls_detected": len(walls), "engine": "open3d" if HAVE_O3D else "numpy-fallback",
            "timing_s": {k_: round(v, 3) for k_, v in timing.items()},
        },
        "orientation": {"up_axis": up, "tilt_corrected_deg": round(tilt, 3), "yaw_alignment_deg": round(math.degrees(theta0), 3),
                        "manhattan": bool(manhattan), "transform_raw_to_plan": M.tolist()},
        "floor": {"z": 0.0, "detected": floor_pl is not None, "inliers": int(len(floor_pl["idx"])) if floor_pl else 0,
                  "rms": floor_pl["rms"] if floor_pl else None},
        "ceiling": ceil_info, "ceiling_height": float(H), "rooms": rooms,
        "summary": {
            "room_count": len(rooms), "area": prim["area"], "width": prim["width"], "length": prim["length"],
            "perimeter": prim["perimeter"], "ceiling_height": float(H), "wall_count": len(prim["walls"]),
            "corner_count": len(prim["corners"]), "shape": prim["shape"],
        },
        "warnings": warnings + meta["warnings"],
        "duration_s": round(time.time() - t0, 3),
    }
    arrays = {
        "cleaned_pts": cl_f[ci].astype(np.float32), "cleaned_labels": labels[ci],
        "original_pts": orig_prev, "original_colors": orig_col,
        "full_cleaned_pts": cl_f.astype(np.float32), "full_cleaned_labels": labels,
    }
    return result, arrays


def run_room_pipeline(path, params: dict | None = None) -> tuple[dict, dict]:
    """Public entry point (robust v2 engine: furniture, occlusion, missing floor, diagonal walls, interior walls)."""
    from .engine import run

    p = RoomParams.from_dict(params)
    if p.consistency_runs >= 2:
        from .consistency import run_consistent

        r, arr, _ = run_consistent(path, params, p.consistency_runs, p.consistency_tol_mm)
        return r, arr
    return run(path, params)
