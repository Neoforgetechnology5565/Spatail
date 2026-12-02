"""Synthetic test-data generators with exact ground truth (used by tests and the bundled sample datasets).

These are *simulated* scans: they exist so every algorithm can be verified against known geometry.
They are not a substitute for validation on real sensor data.
"""
from __future__ import annotations

import math

import cv2
import numpy as np


# ------------------------------------------------------------------------------------ point clouds
def synth_room(polygon, height=2.6, density=900, noise=0.004, yaw_deg=0.0, tilt_deg=0.0, offset=(3.0, -2.0, 0.5),
               doors=True, furniture=True, outliers=300, ceiling=True, up_axis="z", seed=1):
    rng = np.random.default_rng(seed)
    poly = np.asarray(polygon, float)
    n = len(poly)
    chunks = []
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        L = np.linalg.norm(b - a)
        m = int(L * height * density)
        t, z = rng.random(m), rng.random(m) * height
        p = a + np.outer(t, b - a)
        keep = np.ones(m, bool)
        if doors and L > 2.5 and i == 0:  # door opening 0.9 x 2.0 m
            keep &= ~((t * L > L * 0.4) & (t * L < L * 0.4 + 0.9) & (z < 2.0))
        chunks.append(np.c_[p[keep], z[keep]])
    # floor & ceiling sampled by rejection inside polygon
    def inside(q):  # even-odd ray casting
        x, y = q[:, 0], q[:, 1]
        res = np.zeros(len(q), bool)
        for k in range(n):
            (x1, y1), (x2, y2) = poly[k], poly[(k + 1) % n]
            cond = (y1 > y) != (y2 > y)
            xi = (x2 - x1) * (y - y1) / (y2 - y1 + 1e-12) + x1
            res ^= cond & (x < xi)
        return res

    mn, mx = poly.min(0), poly.max(0)
    area = abs(0.5 * np.sum(poly[:, 0] * np.roll(poly[:, 1], -1) - poly[:, 1] * np.roll(poly[:, 0], -1)))
    m = int(area * density)
    q = rng.uniform(mn, mx, (m * 3, 2))
    q = q[inside(q)][:m]
    chunks.append(np.c_[q, np.zeros(len(q))])
    if ceiling:
        chunks.append(np.c_[q, np.full(len(q), height)])
    if furniture:
        for _ in range(3):  # boxes
            for _try in range(200):  # furniture must stand inside the room outline
                c = rng.uniform(mn + 1.0, mx - 1.0)
                if _inside_poly(poly, np.array([c, c + 0.5, c - 0.5]))[0] and _inside_poly(poly, (c + [[-0.5, -0.5], [0.5, 0.5], [-0.5, 0.5], [0.5, -0.5]]))[:4].all():
                    break
            sx, sy, sz = rng.uniform(0.4, 0.9), rng.uniform(0.4, 0.9), rng.uniform(0.4, 1.0)
            u = rng.random((400, 3)) * [sx, sy, sz]
            face = rng.integers(0, 3, 400)
            side = rng.integers(0, 2, 400)
            for k in range(400):
                u[k, face[k]] = side[k] * [sx, sy, sz][face[k]]
            chunks.append(u + [c[0], c[1], 0])
    pts = np.vstack(chunks) + rng.normal(0, noise, (sum(len(c) for c in chunks), 3))
    if outliers:
        lo, hi = pts.min(0) - 0.6, pts.max(0) + 0.6
        pts = np.vstack([pts, rng.uniform(lo, hi, (outliers, 3))])
    c, s = math.cos(math.radians(yaw_deg)), math.sin(math.radians(yaw_deg))
    Rz = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
    tr = math.radians(tilt_deg)
    Rx = np.array([[1, 0, 0], [0, math.cos(tr), -math.sin(tr)], [0, math.sin(tr), math.cos(tr)]])
    pts = (pts @ (Rx @ Rz).T) + np.asarray(offset)
    if up_axis == "y":
        pts = pts[:, [1, 2, 0]]  # new y = old z
    elif up_axis == "x":
        pts = pts[:, [2, 0, 1]]
    return pts


RECT_ROOM = [(0, 0), (5.2, 0), (5.2, 3.8), (0, 3.8)]
L_ROOM = [(0, 0), (6.0, 0), (6.0, 2.5), (3.5, 2.5), (3.5, 5.0), (0, 5.0)]


# ------------------------------------------------------------------------------------ RGB-D wall scenes
def _fbm(h, w, rng, octaves=5, base=8):
    out = np.zeros((h, w), np.float32)
    amp, tot = 1.0, 0.0
    for o in range(octaves):
        n = base * 2 ** o
        g = rng.random((max(2, int(n * h / w)) + 1, n + 1)).astype(np.float32)
        out += amp * cv2.resize(g, (w, h), interpolation=cv2.INTER_CUBIC)
        tot += amp
        amp *= 0.5
    return out / tot


def wall_scene(width=1280, height=960, hfov=62.0, dist=1.6, yaw_deg=8.0, pitch_deg=0.0, sheet_w=1.2192, sheet_h=2.4384,
               joint_x=(), joint_y=(), screws=(), seed=3, depth_noise_mm=1.5, dropout=0.03, light_gradient=0.25,
               noise_sigma=3.0, joint_width_mm=4.0, tape=True, joint_strength=1.0, depth_ridge_mm=1.2, screw_strength=1.0,
               screw_radius=0.0045, screw_polarity=-1, occluders=(), depth_shift_px=0, depth_invalid_rects=(), depth_cam_offset=None):
    """Render a fronto-parallel-ish drywall surface with exact ground truth.

    Wall coordinates (u: right, v: down, metres) with wall origin where the optical axis would hit a
    fronto-parallel wall. The wall is rotated by yaw/pitch. Returns (bgr, depth_mm_uint16, truth, camera dict).
    """
    rng = np.random.default_rng(seed)
    fx = (width / 2) / math.tan(math.radians(hfov) / 2)
    cx, cy = width / 2, height / 2
    uu, vv = np.meshgrid(np.arange(width), np.arange(height))
    rays = np.stack([(uu - cx) / fx, (vv - cy) / fx, np.ones_like(uu, float)], -1)
    yaw, pit = math.radians(yaw_deg), math.radians(pitch_deg)
    Ry = np.array([[math.cos(yaw), 0, math.sin(yaw)], [0, 1, 0], [-math.sin(yaw), 0, math.cos(yaw)]])
    Rx = np.array([[1, 0, 0], [0, math.cos(pit), -math.sin(pit)], [0, math.sin(pit), math.cos(pit)]])
    R = Ry @ Rx  # wall frame -> camera: columns are wall axes (u, v, normal)
    n = R[:, 2]
    p0 = np.array([0, 0, dist])
    tden = rays @ n
    tt = (p0 @ n) / tden
    P = rays * tt[..., None]  # camera-frame 3D point per pixel
    W = (P - p0) @ R  # wall coords: (u, v, w)
    wu, wv = W[..., 0], W[..., 1]

    base = 205 + 25 * (_fbm(height, width, rng, 6, 6) - 0.5)
    grain = rng.normal(0, 1, (height, width)).astype(np.float32)
    img = base + cv2.GaussianBlur(grain, (0, 0), 1.2) * 4
    depth = P[..., 2].copy()

    truth = {"joints": [], "screws": []}
    sw = sheet_w
    # sheet-to-sheet tonal variation (different boards / paper)
    ci = np.searchsorted(np.sort(np.asarray(joint_x, float)), wu) if len(joint_x) else np.zeros_like(wu, int)
    rj = np.searchsorted(np.sort(np.asarray(joint_y, float)), wv) if len(joint_y) else np.zeros_like(wv, int)
    img += ((ci * 7 + rj * 13) % 5 - 2) * 1.2  # slight board-to-board tone change, only at true joints

    jw = joint_width_mm / 1000
    for x in joint_x:  # vertical joints at wall coordinate u = x
        d = np.abs(wu - x)
        prof = np.exp(-(d / jw) ** 2) * (-10 if tape else -4) + np.exp(-(d / (jw * 5)) ** 2) * 5  # tape ridge + feathered mud
        img += prof * joint_strength
        depth -= np.exp(-(d / (jw * 3)) ** 2) * depth_ridge_mm / 1000
        pa, pb = np.array([x, -10.0, 0]), np.array([x, 10.0, 0])
        truth["joints"].append({"orientation": "vertical", "u": x})
    for y in joint_y:
        d = np.abs(wv - y)
        img += (np.exp(-(d / jw) ** 2) * (-10 if tape else -4) + np.exp(-(d / (jw * 5)) ** 2) * 5) * joint_strength
        depth -= np.exp(-(d / (jw * 3)) ** 2) * depth_ridge_mm / 1000
        truth["joints"].append({"orientation": "horizontal", "v": y})

    for (su, sv) in screws:  # screw heads: dark recessed centre with bright rim + mud dimple
        d = np.sqrt((wu - su) ** 2 + (wv - sv) ** 2)
        r = screw_radius
        img += screw_strength * (screw_polarity * 55 * np.exp(-(d / (r * 0.8)) ** 2) - screw_polarity * 18 * np.exp(-((d - r * 1.9) / (r * 0.7)) ** 2) + screw_polarity * 6 * np.exp(-(d / (r * 4)) ** 2))
        depth += 0.0014 * np.exp(-(d / (r * 1.5)) ** 2)  # recessed (farther)
        pt = np.array([su, sv, 0.0]) @ R.T + p0
        truth["screws"].append({"u": su, "v": sv, "xyz_cam": pt.tolist()})

    # lighting: gradient + vignetting
    gx = (uu / width - 0.5) * light_gradient
    vig = 1 - 0.25 * (((uu - cx) / cx) ** 2 + ((vv - cy) / cy) ** 2)
    img = img * (1 + gx) * vig + rng.normal(0, noise_sigma, img.shape)
    img = np.clip(img, 0, 255)
    bgr = np.stack([img * 0.96, img * 0.98, img * 1.0], -1).astype(np.uint8)

    depth = depth + rng.normal(0, depth_noise_mm / 1000, depth.shape)
    depth_mm = np.clip(depth * 1000, 0, 65535)
    if dropout:
        holes = np.zeros((height, width), np.uint8)
        for _ in range(int(40 * dropout * 10)):
            cv2.circle(holes, (int(rng.integers(0, width)), int(rng.integers(0, height))), int(rng.integers(4, 22)), 1, -1)
        depth_mm[holes > 0] = 0
    depth_mm[:, :6] = 0  # sensor edge invalid
    for (x0, y0, x1, y1) in occluders:   # nearby object hiding part of the wall (RGB grey, depth nearer)
        bgr[y0:y1, x0:x1] = (90, 90, 95)
        depth_mm[y0:y1, x0:x1] = np.clip(depth_mm[y0:y1, x0:x1] - 300, 0, None)
    for (x0, y0, x1, y1) in depth_invalid_rects:
        depth_mm[y0:y1, x0:x1] = 0
    if depth_cam_offset is not None:        # depth sensor sits at a different position (stereo baseline) -> depth image in ITS frame
        o = np.asarray(depth_cam_offset, float)
        zz = ((p0 @ n) - (o @ n)) / tden   # ray-plane depth for rays leaving the offset origin (same intrinsics / orientation)
        dm = zz * 1000 + rng.normal(0, depth_noise_mm, zz.shape)
        depth_mm = np.clip(dm, 0, 65535)
    if depth_shift_px:                      # RGB/depth registration error
        depth_mm = np.roll(depth_mm, depth_shift_px, axis=1)
    cam = {"fx": fx, "fy": fx, "cx": cx, "cy": cy, "width": width, "height": height, "depth_scale": 0.001}

    # ground truth in pixels + camera frame
    for j in truth["joints"]:
        if j["orientation"] == "vertical":
            a, b = np.array([j["u"], -0.6, 0.0]), np.array([j["u"], 0.6, 0.0])
        else:
            a, b = np.array([-0.8, j["v"], 0.0]), np.array([0.8, j["v"], 0.0])
        j["xyz_cam_a"], j["xyz_cam_b"] = (a @ R.T + p0).tolist(), (b @ R.T + p0).tolist()
    return bgr, depth_mm.astype(np.uint16), truth, cam


def project(cam: dict, xyz) -> tuple[float, float]:
    x, y, z = xyz
    return cam["fx"] * x / z + cam["cx"], cam["fy"] * y / z + cam["cy"]


# ------------------------------------------------------------------------------------ realistic scenes (v2)
def _inside_poly(poly, q):
    n = len(poly)
    x, y = q[:, 0], q[:, 1]
    res = np.zeros(len(q), bool)
    for k in range(n):
        (x1, y1), (x2, y2) = poly[k], poly[(k + 1) % n]
        cond = (y1 > y) != (y2 > y)
        xi = (x2 - x1) * (y - y1) / (y2 - y1 + 1e-12) + x1
        res ^= cond & (x < xi)
    return res


def _sample_quad(a, b, c, d, density, rng):
    """Uniform samples on a planar parallelogram a,b,c,d (b-a and d-a are the edge vectors)."""
    u, v = b - a, d - a
    area = np.linalg.norm(np.cross(u, v))
    m = int(area * density)
    s, t = rng.random(m), rng.random(m)
    return a + np.outer(s, u) + np.outer(t, v)


def box_faces(c, size, density, rng, bottom=False):
    cx, cy = c
    sx, sy, sz = size
    x0, x1, y0, y1 = cx - sx / 2, cx + sx / 2, cy - sy / 2, cy + sy / 2
    P = lambda x, y, z: np.array([x, y, z], float)  # noqa: E731
    faces = [
        (P(x0, y0, sz), P(x1, y0, sz), P(x1, y0, sz), P(x0, y1, sz)),  # top
        (P(x0, y0, 0), P(x1, y0, 0), P(x1, y0, 0), P(x0, y0, sz)),  # y0 side
        (P(x0, y1, 0), P(x1, y1, 0), P(x1, y1, 0), P(x0, y1, sz)),  # y1 side
        (P(x0, y0, 0), P(x0, y1, 0), P(x0, y1, 0), P(x0, y0, sz)),  # x0 side
        (P(x1, y0, 0), P(x1, y1, 0), P(x1, y1, 0), P(x1, y0, sz)),  # x1 side
    ]
    out = []
    for a, b, _, d in faces:
        out.append(_sample_quad(a, b, None, d, density, rng))
    return np.vstack(out)


def _blocked(points, origin, blockers, shrink=0.03):
    """True where the segment origin->point passes through any blocker box (xmin,xmax,ymin,ymax,zmin,zmax)."""
    blocked = np.zeros(len(points), bool)
    d = points - origin
    with np.errstate(divide="ignore", invalid="ignore"):
        for (x0, x1, y0, y1, z0, z1) in blockers:
            lo = np.array([x0 + shrink, y0 + shrink, z0 + shrink])
            hi = np.array([x1 - shrink, y1 - shrink, z1 - shrink])
            if np.any(hi <= lo):
                continue
            t1, t2 = (lo - origin) / d, (hi - origin) / d
            tmin = np.nanmax(np.minimum(t1, t2), axis=1)
            tmax = np.nanmin(np.maximum(t1, t2), axis=1)
            blocked |= (tmax >= np.maximum(tmin, 0)) & (tmin < 1.0) & (tmax > 0)
    return blocked


def synth_scene(polygon, height=2.6, density=700, noise=0.004, furniture=(), partitions=(), scanner=None, floor=True,
                ceiling=True, ceiling_drop=(), wall_drop=(), openings=True, outliers=150, yaw_deg=0.0, tilt_deg=0.0,
                offset=(3.0, -2.0, 0.5), up_axis="z", seed=1):
    """Furnished / occluded room simulation viewed from a scanner position.

    furniture : list of (cx, cy, sx, sy, sz) boxes standing on the floor (axis-aligned in the room frame).
    partitions: list of ((x1,y1),(x2,y2)) full-height thin interior walls (0.10 m thick; both faces visible).
    scanner   : (x,y,z) viewpoint used for line-of-sight occlusion (default = room centroid, 1.2 m).
    ceiling_drop / wall_drop: lists of (x0,y0,x1,y1) plan rectangles whose ceiling / wall returns are removed.
    Returns points (N,3) and a ground-truth dict (edge lengths in polygon order, corners, height).
    """
    rng = np.random.default_rng(seed)
    poly = np.asarray(polygon, float)
    n = len(poly)
    cen = poly.mean(0)
    scans = [np.array(sc, float) for sc in (scanner if (scanner is not None and np.ndim(scanner) == 2) else [scanner if scanner is not None else (cen[0], cen[1], 1.2)])]
    chunks = []
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        L = np.linalg.norm(b - a)
        m = int(L * height * density)
        t, z = rng.random(m), rng.random(m) * height
        p = a + np.outer(t, b - a)
        keep = np.ones(m, bool)
        if openings and L > 2.5 and i == 0:
            keep &= ~((t * L > L * 0.4) & (t * L < L * 0.4 + 0.9) & (z < 2.0))
        chunks.append(np.c_[p[keep], z[keep]])
    mn, mx = poly.min(0), poly.max(0)
    area = abs(0.5 * np.sum(poly[:, 0] * np.roll(poly[:, 1], -1) - poly[:, 1] * np.roll(poly[:, 0], -1)))
    q = rng.uniform(mn, mx, (int(area * density * 3), 2))
    q = q[_inside_poly(poly, q)][: int(area * density)]
    if floor:
        chunks.append(np.c_[q, np.zeros(len(q))])
    if ceiling:
        chunks.append(np.c_[q, np.full(len(q), height)])
    blockers = []
    for (cx, cy, sx, sy, sz) in furniture:
        chunks.append(box_faces((cx, cy), (sx, sy, sz), density, rng))
        blockers.append((cx - sx / 2, cx + sx / 2, cy - sy / 2, cy + sy / 2, 0.0, sz))
    for (a, b) in partitions:
        a, b = np.array(a, float), np.array(b, float)
        L = np.linalg.norm(b - a)
        d = (b - a) / L
        nrm = np.array([-d[1], d[0]])
        for sgn in (-1, 1):
            m = int(L * height * density)
            t, z = rng.random(m), rng.random(m) * height
            chunks.append(np.c_[a + np.outer(t * L, d) + sgn * 0.05 * nrm, z])
        pts4 = np.array([a - 0.05 * nrm, a + 0.05 * nrm, b - 0.05 * nrm, b + 0.05 * nrm])
        blockers.append((pts4[:, 0].min(), pts4[:, 0].max(), pts4[:, 1].min(), pts4[:, 1].max(), 0.0, height))
    pts = np.vstack(chunks)
    # remove returns hidden from the scanner
    if blockers:
        vis = np.zeros(len(pts), bool)
        for sc in scans:
            vis |= ~_blocked(pts, sc, blockers)
        pts = pts[vis]
    for (x0, y0, x1, y1) in ceiling_drop:
        pts = pts[~((pts[:, 2] > height - 0.02) & (pts[:, 0] > x0) & (pts[:, 0] < x1) & (pts[:, 1] > y0) & (pts[:, 1] < y1))]
    for (x0, y0, x1, y1) in wall_drop:
        pts = pts[~((pts[:, 0] > x0) & (pts[:, 0] < x1) & (pts[:, 1] > y0) & (pts[:, 1] < y1) & (pts[:, 2] > 0.05) & (pts[:, 2] < height - 0.05))]
    pts = pts + rng.normal(0, noise, pts.shape)
    if outliers:
        lo, hi = pts.min(0) - 0.6, pts.max(0) + 0.6
        pts = np.vstack([pts, rng.uniform(lo, hi, (outliers, 3))])
    c, s = math.cos(math.radians(yaw_deg)), math.sin(math.radians(yaw_deg))
    Rz = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
    tr = math.radians(tilt_deg)
    Rx = np.array([[1, 0, 0], [0, math.cos(tr), -math.sin(tr)], [0, math.sin(tr), math.cos(tr)]])
    pts = (pts @ (Rx @ Rz).T) + np.asarray(offset)
    if up_axis == "y":
        pts = pts[:, [1, 2, 0]]
    elif up_axis == "x":
        pts = pts[:, [2, 0, 1]]
    truth = {"edge_lengths": [float(np.linalg.norm(poly[(i + 1) % n] - poly[i])) for i in range(n)], "corners": poly.tolist(),
             "height": height, "area": float(area), "n_walls": n, "partitions": [[list(a), list(b)] for a, b in partitions]}
    return pts, truth


# canonical test geometries -------------------------------------------------------------------------------------
DIAG_ROOM = [(0, 0), (6, 0), (6, 3), (4, 5), (0, 5)]            # one 45-degree diagonal wall
ACUTE_ROOM = [(0, 0), (6, 0), (4.5, 4), (0, 4)]                  # acute + obtuse corners
IRREGULAR_ROOM = [(0, 0), (5, 0), (6.2, 2.2), (4.0, 4.6), (1.2, 4.0), (-0.4, 2.1)]  # no right angles
