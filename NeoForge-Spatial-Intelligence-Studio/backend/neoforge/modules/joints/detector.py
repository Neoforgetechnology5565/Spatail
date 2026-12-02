"""Drywall joint detection from RGB + depth.

Pipeline: percentile normalisation -> denoise -> illumination flattening -> CLAHE -> unsharp (edge enhancement)
-> oriented step/ridge evidence maps (anisotropic smoothing, Sobel + DoG, robust z-scores) + Canny
-> Hough line hypotheses restricted to near-vertical/horizontal -> clustering -> support-verified extents along
each fitted line -> scoring -> depth sampling, robust 3D line fit, calibrated back-projection.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, fields

import cv2
import numpy as np

from ...camera import Camera
from ...errors import InputError

MAX_WORK = 1600


@dataclass
class JointParams:
    denoise: str = "auto"          # auto = adapt to the measured image noise (bilateral for clean, Gaussian for noisy images)
    denoise_strength: float = 1.0
    clahe_clip: float = 2.0
    clahe_grid: int = 8
    flatten_illumination: bool = True
    sharpen_amount: float = 0.5
    canny_low: float = 0
    canny_high: float = 0
    edge_sensitivity: float = 3.0
    min_length_frac: float = 0.2
    max_gap_px: int = 60
    angle_tol_deg: float = 8.0
    merge_dist_px: float = 10
    min_confidence: float = 0.60
    orientation: str = "both"
    sample_step_px: int = 4
    depth_window: int = 2
    border_margin_frac: float = 0.03
    multiscale: bool = False           # optional: also analyse a half-resolution pyramid level (wide / feathered compound joints)
    report_uncertain: bool = True      # list weak candidates as UNCERTAIN instead of dropping or inventing them
    uncertain_min_conf: float = 0.40
    model_path: str = ""               # optional ONNX segmentation model (joint probability map) used as extra evidence

    @classmethod
    def from_dict(cls, d: dict | None) -> "JointParams":
        names = {f.name for f in fields(cls)}
        p = cls(**{k: v for k, v in (d or {}).items() if k in names and v is not None})
        if p.denoise not in ("auto", "none", "gaussian", "median", "bilateral", "nlmeans"):
            raise InputError("denoise must be auto, none, gaussian, median, bilateral or nlmeans.")
        if p.orientation not in ("both", "vertical", "horizontal"):
            raise InputError("orientation must be both, vertical or horizontal.")
        if not (0 < p.edge_sensitivity < 50):
            raise InputError("edge_sensitivity must be between 0 and 50.")
        return p


# ---------------------------------------------------------------------------------------- preprocessing
def preprocess(bgr: np.ndarray, p: JointParams) -> dict:
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    lo, hi = np.percentile(gray, (1, 99))
    g = np.clip((gray - lo) / max(hi - lo, 1e-3), 0, 1) * 255  # normalisation
    g8 = g.astype(np.uint8)
    s = max(0.1, p.denoise_strength)
    mode = p.denoise
    noise_sigma = None
    if mode == "auto":   # Immerkaer fast noise estimate -> choose the filter
        k = np.array([[1, -2, 1], [-2, 4, -2], [1, -2, 1]], np.float32)
        noise_sigma = float(np.sqrt(np.pi / 2) / (6.0 * (g8.shape[0] - 2) * (g8.shape[1] - 2)) * np.abs(cv2.filter2D(g8.astype(np.float32), -1, k)[1:-1, 1:-1]).sum())
        mode = "gaussian" if noise_sigma > 4.0 else "bilateral"
        s = s * float(np.clip(noise_sigma / 4.0, 1.0, 2.5)) if mode == "gaussian" else s
    if mode == "gaussian":
        g8 = cv2.GaussianBlur(g8, (0, 0), 1.0 * s)
    elif mode == "median":
        g8 = cv2.medianBlur(g8, int(2 * round(s * 1.5) + 1))
    elif mode == "bilateral":
        g8 = cv2.bilateralFilter(g8, 7, 25 * s, 5)
    elif mode == "nlmeans":
        g8 = cv2.fastNlMeansDenoising(g8, None, h=7 * s)
    f = g8.astype(np.float32)
    if p.flatten_illumination:
        bg = cv2.GaussianBlur(f, (0, 0), max(f.shape) / 12)
        f = np.clip(f / (bg + 1.0) * float(bg.mean()), 0, 255)
    clahe = cv2.createCLAHE(clipLimit=max(0.1, p.clahe_clip), tileGridSize=(max(2, p.clahe_grid),) * 2)
    enh = clahe.apply(f.astype(np.uint8)).astype(np.float32)
    if p.sharpen_amount > 0:
        enh = np.clip(enh + p.sharpen_amount * (enh - cv2.GaussianBlur(enh, (0, 0), 2.0)), 0, 255)
    mu = cv2.blur(f, (9, 9))
    tex = np.sqrt(np.maximum(cv2.blur(f * f, (9, 9)) - mu * mu, 0))  # local standard deviation = texture
    return {"gray": gray, "enhanced": enh, "texture": tex, "flat": f, "noise_sigma": noise_sigma, "denoise_used": mode}


def _rz(x: np.ndarray) -> np.ndarray:
    med = np.median(x)
    mad = np.median(np.abs(x - med)) * 1.4826 + 1e-6
    return (x - med) / mad


def evidence_maps(enh: np.ndarray, orient: str, multiscale: bool = False) -> tuple[np.ndarray | None, np.ndarray | None]:
    """Oriented step+ridge evidence (robust z-score). Ev: vertical lines, Eh: horizontal lines."""

    def one(img):
        sm = cv2.GaussianBlur(img, (0, 0), sigmaX=1.0, sigmaY=8.0)  # smooth along the line direction
        step = _rz(np.abs(cv2.Sobel(sm, cv2.CV_32F, 1, 0, ksize=3)))
        # prominence: a real edge is a local gradient peak; smooth illumination ramps (vignetting) are not
        step = np.maximum(step - 0.5 * (np.roll(step, 6, axis=1) + np.roll(step, -6, axis=1)), 0)
        ridge = np.abs(cv2.GaussianBlur(sm, (0, 0), sigmaX=1.2, sigmaY=0.01) - cv2.GaussianBlur(sm, (0, 0), sigmaX=3.5, sigmaY=0.01))
        return np.maximum(step, _rz(ridge) * 1.15)

    def multi(img):
        e = one(img)
        if multiscale and min(img.shape) >= 240:
            half = cv2.pyrDown(img)
            e = np.maximum(e, 0.9 * cv2.resize(one(half), (img.shape[1], img.shape[0]), interpolation=cv2.INTER_LINEAR))
        return e

    ev = multi(enh) if orient in ("both", "vertical") else None
    eh = multi(np.ascontiguousarray(enh.T)).T if orient in ("both", "horizontal") else None
    return ev, eh


def _nms_across(E: np.ndarray, thr: float) -> np.ndarray:
    left, right = np.roll(E, 1, 1), np.roll(E, -1, 1)
    return ((E >= left) & (E >= right) & (E > thr)).astype(np.uint8)


def hough_segments(E: np.ndarray, canny: np.ndarray, thr: float, min_len: int, max_gap: int) -> list[tuple]:
    """Segments for lines near-vertical in E's orientation (call with transposed maps for horizontal)."""
    cand = _nms_across(E, thr) | ((canny > 0) & (E > 0.5 * thr)).astype(np.uint8)
    cand = cand * 255
    cand = cv2.morphologyEx(cand, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (3, max(3, max_gap // 3) | 1)))
    cand = cv2.morphologyEx(cand, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(5, min_len // 6))))
    segs = cv2.HoughLinesP(cand, 1, math.pi / 180, threshold=25, minLineLength=max(10, min_len // 2), maxLineGap=max_gap)
    return [] if segs is None else [tuple(map(float, s)) for s in np.asarray(segs).reshape(-1, 4)]


# ---------------------------------------------------------------------------------------- line handling
def cluster_segments(segs: list[tuple], size: tuple[int, int], p: JointParams) -> list[dict]:
    """Group near-collinear vertical-ish segments (x as function of y) and fit one line per group."""
    h, w = size
    tol = math.radians(p.angle_tol_deg)
    items = []
    for x1, y1, x2, y2 in segs:
        if y2 < y1:
            x1, y1, x2, y2 = x2, y2, x1, y1
        dy = y2 - y1
        if dy < 1:
            continue
        ang = math.atan2(x2 - x1, dy)  # deviation from vertical
        if abs(ang) > tol:
            continue
        x0 = x1 + (h / 2 - y1) * (x2 - x1) / dy
        items.append((x0, ang, (x1, y1, x2, y2), math.hypot(x2 - x1, dy)))
    items.sort(key=lambda t: t[0])
    groups: list[list] = []
    for it in items:
        if groups and abs(it[0] - groups[-1][-1][0]) < p.merge_dist_px and abs(it[1] - groups[-1][-1][1]) < tol:
            groups[-1].append(it)
        else:
            groups.append([it])
    lines = []
    for g in groups:
        pts = np.array([[s[2][0], s[2][1]] for s in g] + [[s[2][2], s[2][3]] for s in g], np.float32)
        wts = np.array([s[3] for s in g] * 2)
        rep = np.repeat(pts, np.maximum(1, (wts / wts.min()).astype(int).clip(1, 6)), axis=0)
        vx, vy, x0, y0 = [float(v) for v in cv2.fitLine(rep, cv2.DIST_L2, 0, 0.01, 0.01).ravel()]
        if vy < 0:
            vx, vy = -vx, -vy
        lines.append({"p0": (x0, y0), "d": (vx, vy), "n_seg": len(g)})
    return lines


def verify_line(line: dict, E: np.ndarray, thr: float, size: tuple[int, int], p: JointParams) -> dict | None:
    """Walk the whole line across the image, find the supported chain, and compute support statistics."""
    h, w = size
    (x0, y0), (vx, vy) = line["p0"], line["d"]
    m = p.border_margin_frac
    ts = np.arange(-h * 1.5, h * 1.5, 1.0)
    xs, ys = x0 + vx * ts, y0 + vy * ts
    inside = (xs > w * m) & (xs < w * (1 - m)) & (ys > h * m) & (ys < h * (1 - m))
    if inside.sum() < 20:
        return None
    ts, xs, ys = ts[inside], xs[inside], ys[inside]
    xi, yi = np.round(xs).astype(int), np.round(ys).astype(int)
    prof = np.full(len(ts), -9.0)
    for dx in (-2, -1, 0, 1, 2):  # tolerate 2px offset
        prof = np.maximum(prof, E[yi, np.clip(xi + dx, 0, w - 1)])
    sup = prof > thr * 0.8
    # chains of supported samples with gaps <= max_gap
    idx = np.where(sup)[0]
    if len(idx) < 10:
        return None
    breaks = np.where(np.diff(idx) > p.max_gap_px)[0]
    starts = np.r_[idx[0], idx[breaks + 1]]
    ends = np.r_[idx[breaks], idx[-1]]
    k = int(np.argmax(ends - starts))
    a, b = int(starts[k]), int(ends[k])
    length = float(ts[b] - ts[a])
    if length < p.min_length_frac * h:
        return None
    seg = slice(a, b + 1)
    cover = float(sup[seg].mean())
    med_z = float(np.median(prof[seg][sup[seg]]))
    contrast = float(np.clip((med_z - thr) / (thr * 1.5), 0, 1))
    return {"t0": float(ts[a]), "t1": float(ts[b]), "length_px": length, "coverage": cover, "median_z": med_z,
            "contrast": contrast, "p0": line["p0"], "d": line["d"]}


# ---------------------------------------------------------------------------------------- depth
def sample_depth(depth_m: np.ndarray, u: np.ndarray, v: np.ndarray, win: int, min_frac=0.3) -> np.ndarray:
    h, w = depth_m.shape
    out = np.zeros(len(u), np.float32)
    ui, vi = np.round(u).astype(int), np.round(v).astype(int)
    for k, (x, y) in enumerate(zip(ui, vi)):
        if x < 0 or y < 0 or x >= w or y >= h:
            continue
        patch = depth_m[max(0, y - win): y + win + 1, max(0, x - win): x + win + 1]
        valid = patch[patch > 0]
        if valid.size >= max(1, min_frac * patch.size):
            out[k] = np.median(valid)
    return out


def robust_line_3d(P: np.ndarray):
    """Fit a 3D line, reject outliers (MAD). Returns (kept_points, centroid, direction)."""
    keep = np.ones(len(P), bool)
    for _ in range(3):
        c = np.median(P[keep], axis=0)
        d = np.linalg.svd(P[keep] - c, full_matrices=False)[2][0]
        res = np.linalg.norm(np.cross(P - c, d), axis=1)
        mad = np.median(res[keep]) * 1.4826
        new = res < max(3 * mad, 0.004)
        if new.sum() < 3 or (new == keep).all():
            break
        keep = new
    c = P[keep].mean(0)
    d = np.linalg.svd(P[keep] - c, full_matrices=False)[2][0]
    return keep, c, d


# ---------------------------------------------------------------------------------------- main
def _detect(bgr: np.ndarray, depth_m: np.ndarray | None, cam: Camera, params: dict | None) -> dict:
    p = JointParams.from_dict(params)
    H0, W0 = bgr.shape[:2]
    sc = min(1.0, MAX_WORK / max(H0, W0))
    work = cv2.resize(bgr, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA) if sc < 1 else bgr
    h, w = work.shape[:2]
    pre = preprocess(work, p)
    ev, eh = evidence_maps(pre["enhanced"], p.orientation, p.multiscale)
    if p.model_path:
        from ..ml_onnx import segmentation_probability

        prob = segmentation_probability(p.model_path, work)
        if prob is not None:   # trained-model evidence: probability 1 -> strong evidence on both orientations
            boost = prob * (p.edge_sensitivity * 4.0)
            ev = boost if ev is None else np.maximum(ev, boost)
            eh = boost if eh is None else np.maximum(eh, boost)
    enh8 = np.clip(pre["enhanced"], 0, 255).astype(np.uint8)
    blur = cv2.GaussianBlur(enh8, (0, 0), 1.4)
    med = float(np.median(blur))
    lo = p.canny_low or max(5, 0.5 * med * 0.4)
    hi = p.canny_high or max(lo * 2.5, 0.9 * med * 0.4)
    canny = cv2.Canny(blur, lo, hi)
    thr = float(p.edge_sensitivity)

    found: list[dict] = []
    for orient, E, cy in (("vertical", ev, canny), ("horizontal", None if eh is None else np.ascontiguousarray(eh.T), canny.T.copy())):
        if E is None:
            continue
        size = (h, w) if orient == "vertical" else (w, h)
        segs = hough_segments(E, cy, thr, int(p.min_length_frac * size[0]), p.max_gap_px)
        for ln in cluster_segments(segs, size, p):
            v = verify_line(ln, E, thr, size, p)
            if v:
                v["orientation"] = orient
                found.append(v)

    joints = []
    for v in found:
        # convert (possibly transposed) line to original-image pixel coordinates
        (x0, y0), (vx, vy) = v["p0"], v["d"]
        t = np.arange(v["t0"], v["t1"] + 1e-6, max(1.0, p.sample_step_px * sc))
        xs, ys = x0 + vx * t, y0 + vy * t
        if v["orientation"] == "horizontal":
            xs, ys = ys, xs
            dx, dy = vy, vx
        else:
            dx, dy = vx, vy
        xs, ys = xs / sc, ys / sc
        ang_dev = math.degrees(math.atan2(dx, dy)) if v["orientation"] == "vertical" else math.degrees(math.atan2(dy, dx))
        joints.append({"orientation": v["orientation"], "u": xs, "v": ys, "tilt_deg": ang_dev, "v_info": v})

    # de-duplicate (same orientation, nearly the same position)
    joints.sort(key=lambda j: -(j["v_info"]["coverage"] * j["v_info"]["length_px"]))
    kept: list[dict] = []

    def _perp(pt, k):  # distance of a point from the (extended) line of an already kept joint
        a, b = np.array([k["u"][0], k["v"][0]]), np.array([k["u"][-1], k["v"][-1]])
        d = (b - a) / max(np.linalg.norm(b - a), 1e-9)
        r = np.asarray(pt) - a
        return abs(r[0] * d[1] - r[1] * d[0])

    for j in joints:
        cu, cv_ = j["u"].mean(), j["v"].mean()
        if any(k["orientation"] == j["orientation"] and _perp((cu, cv_), k) < max(p.merge_dist_px / sc * 1.5, 26.0) for k in kept):
            continue  # a weaker parallel line within ~2 cm of a stronger one is the same joint's feathered edge, not another joint
        kept.append(j)

    have_depth = depth_m is not None
    out = []
    for j in kept:
        vi = j["v_info"]
        length_score = float(min(1.0, vi["length_px"] / (0.6 * (h if j["orientation"] == "vertical" else w))))
        rec = {
            "orientation": j["orientation"], "tilt_deg": round(j["tilt_deg"], 3),
            "pixel_x": float(j["u"].mean()), "pixel_y": float(j["v"].mean()),
            "start_px": [float(j["u"][0]), float(j["v"][0])], "end_px": [float(j["u"][-1]), float(j["v"][-1])],
            "length_px": float(vi["length_px"] / sc), "coverage": round(vi["coverage"], 3), "contrast_z": round(vi["median_z"], 2),
        }
        rec["angle_deg"] = float(math.degrees(math.atan2(-(rec["end_px"][1] - rec["start_px"][1]), rec["end_px"][0] - rec["start_px"][0])) % 180)
        depth_ev, depth_valid = None, 0.0
        P = None
        if have_depth:
            z = sample_depth(depth_m, j["u"], j["v"], p.depth_window)
            ok = z > 0
            depth_valid = float(ok.mean())
            if ok.sum() >= 3:
                P3 = cam.backproject(j["u"][ok], j["v"][ok], z[ok])
                keep, c, d = robust_line_3d(P3)
                if keep.sum() >= 3:
                    Pk = P3[keep]
                    tproj = (Pk - c) @ d
                    a3, b3 = c + d * tproj.min(), c + d * tproj.max()
                    W3 = cam.to_world(np.vstack([c, a3, b3]))
                    dirw = (W3[2] - W3[1])
                    ln = float(np.linalg.norm(dirw))
                    rec.update({
                        "spatial_x": float(W3[0][0]), "spatial_y": float(W3[0][1]), "spatial_z": float(W3[0][2]),
                        "length_m": ln if keep.sum() >= 2 and ln > 1e-4 else None,
                        "start_3d": W3[1].tolist(), "end_3d": W3[2].tolist(),
                        "direction_3d": (dirw / max(ln, 1e-9)).tolist(),
                        "depth_samples_valid": int(keep.sum()), "coordinate_valid": True,
                    })
                    pts_w = cam.to_world(Pk)
                    ui, vi_ = j["u"][ok][keep], j["v"][ok][keep]
                    sel = np.linspace(0, len(Pk) - 1, min(len(Pk), 120)).astype(int)
                    P = [[round(float(ui[s]), 1), round(float(vi_[s]), 1), *[round(float(q), 5) for q in pts_w[s]]] for s in sel]
                    # depth evidence: median depth ridge/step across the joint vs. measurement noise
                    off = 7 if j["orientation"] == "vertical" else 0
                    offy = 7 if j["orientation"] == "horizontal" else 0
                    zl = sample_depth(depth_m, j["u"][ok] - off, j["v"][ok] - offy, p.depth_window)
                    zr = sample_depth(depth_m, j["u"][ok] + off, j["v"][ok] + offy, p.depth_window)
                    m_ = (zl > 0) & (zr > 0)
                    if m_.sum() >= 8:
                        rid = z[ok][m_] - 0.5 * (zl[m_] + zr[m_])  # centre vs. mean of both sides: wall tilt cancels
                        se = float(1.4826 * np.median(np.abs(rid - np.median(rid))) * 1.25 / math.sqrt(len(rid)) + 1e-5)
                        ridge = float(np.median(rid))
                        depth_ev = float(np.clip(abs(ridge) / se / 6.0, 0, 1))  # significance of a depth ridge
                        rec["depth_ridge_mm"] = round(ridge * 1000, 3)
        if "spatial_x" not in rec:
            rec.update({"spatial_x": None, "spatial_y": None, "spatial_z": None, "length_m": None,
                        "coordinate_valid": False, "depth_samples_valid": 0, "start_3d": None, "end_3d": None, "direction_3d": None})
        rec["valid_depth_fraction"] = round(depth_valid, 3)
        # contrast gates the score: long, well-covered lines of weak contrast (texture) must not score highly
        base = (0.25 + 0.75 * vi["contrast"]) * (0.6 * vi["coverage"] + 0.4 * length_score)
        conf = base if depth_ev is None else base + 0.08 * depth_ev  # significant depth ridge is a small bonus only
        rec["confidence"] = round(float(np.clip(conf, 0, 1)), 3)
        rec["score_components"] = {"coverage": round(vi["coverage"], 3), "contrast": round(vi["contrast"], 3),
                                   "length": round(length_score, 3), "depth_evidence": None if depth_ev is None else round(depth_ev, 3)}
        rec["samples_3d"] = P or []
        rec["cues"] = {"rgb_contrast_z": round(vi["median_z"], 2), "coverage": round(vi["coverage"], 3), "depth_ridge_mm": rec.get("depth_ridge_mm"),
                       "depth_cue_significant": bool(depth_ev is not None and depth_ev > 0.3)}
        rec["basis"] = "rgb texture/edge evidence + depth ridge" if rec["cues"]["depth_cue_significant"] else "rgb texture/edge evidence only (no usable depth cue - coplanar sheets)"
        rec["status"] = "detected"
        if rec["confidence"] >= p.min_confidence:
            out.append(rec)

    out.sort(key=lambda r: (r["orientation"] != "vertical", r["pixel_x"] if r["orientation"] == "vertical" else r["pixel_y"]))
    for i, r in enumerate(out, 1):
        r["id"] = f"J{i:02d}"
    maps = {"enhanced": pre["enhanced"], "texture": pre["texture"], "evidence": np.maximum(ev if ev is not None else 0, eh if eh is not None else 0),
            "canny": canny, "scale": sc}
    return {"joints": out, "params": asdict(p), "maps": maps, "work_size": [w, h]}


# ---------------------------------------------------------------------------------------- rendering
def colorize_depth(depth_m: np.ndarray, size: tuple[int, int] | None = None) -> np.ndarray:
    valid = depth_m > 0
    out = np.zeros((*depth_m.shape, 3), np.uint8)
    if valid.any():
        lo, hi = np.percentile(depth_m[valid], (2, 98))
        n = np.clip((depth_m - lo) / max(hi - lo, 1e-6), 0, 1)
        out = cv2.applyColorMap((n * 255).astype(np.uint8), cv2.COLORMAP_TURBO)
        out[~valid] = (20, 20, 20)
    return out


def render_processed(maps: dict, shape: tuple[int, int]) -> np.ndarray:
    enh = np.clip(maps["enhanced"], 0, 255).astype(np.uint8)
    ev = np.clip(maps["evidence"] / 12.0, 0, 1)
    heat = cv2.applyColorMap((ev * 255).astype(np.uint8), cv2.COLORMAP_INFERNO)
    base = cv2.cvtColor(enh, cv2.COLOR_GRAY2BGR)
    img = cv2.addWeighted(base, 0.55, heat, 0.45, 0)
    return cv2.resize(img, (shape[1], shape[0]), interpolation=cv2.INTER_LINEAR)


def render_overlay(bgr: np.ndarray, joints: list[dict], uncertain: list[dict] | None = None) -> np.ndarray:
    img = bgr.copy()
    th = max(2, round(max(img.shape) / 500))
    for j in uncertain or []:   # weak evidence: thin grey, never presented as a detection
        cv2.line(img, tuple(int(round(v)) for v in j["start_px"]), tuple(int(round(v)) for v in j["end_px"]), (170, 170, 170), max(1, th // 2), cv2.LINE_AA)
        cv2.putText(img, j["id"] + "?", (int(j["pixel_x"]) + 6, int(j["pixel_y"]) - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (200, 200, 200), 1, cv2.LINE_AA)
    for j in joints:
        col = (255, 220, 40) if j["orientation"] == "vertical" else (40, 160, 255)
        a, b = tuple(int(round(v)) for v in j["start_px"]), tuple(int(round(v)) for v in j["end_px"])
        cv2.line(img, a, b, col, th, cv2.LINE_AA)
        for s in j.get("samples_3d", [])[::3]:
            cv2.circle(img, (int(s[0]), int(s[1])), max(2, th), (80, 255, 120), -1, cv2.LINE_AA)
        c = (int(j["pixel_x"]), int(j["pixel_y"]))
        cv2.drawMarker(img, c, (255, 255, 255), cv2.MARKER_CROSS, th * 8, th, cv2.LINE_AA)
        label = f"{j['id']} {j['confidence']:.2f}"
        cv2.putText(img, label, (c[0] + 8, c[1] - 8), cv2.FONT_HERSHEY_SIMPLEX, max(0.5, th * 0.28), (0, 0, 0), th + 2, cv2.LINE_AA)
        cv2.putText(img, label, (c[0] + 8, c[1] - 8), cv2.FONT_HERSHEY_SIMPLEX, max(0.5, th * 0.28), col, th, cv2.LINE_AA)
    return img


def detect_joints(bgr: np.ndarray, depth_m: np.ndarray | None, cam: Camera, params: dict | None, scale_depth_valid=True) -> dict:
    """Detect joints; weak evidence is returned in `uncertain` (never promoted to a detection, never discarded silently)."""
    p = JointParams.from_dict(params)
    out = _detect(bgr, depth_m, cam, params)
    out["uncertain"] = []
    if p.report_uncertain:
        relaxed = dict(params or {})
        relaxed.update(edge_sensitivity=max(1.0, p.edge_sensitivity * 0.7), min_confidence=0.0)
        weak = _detect(bgr, depth_m, cam, relaxed)["joints"]
        tol = 15.0
        for j in sorted(weak, key=lambda r: -r["confidence"]):
            if j["confidence"] < p.uncertain_min_conf or j["confidence"] >= p.min_confidence:
                continue
            key = "pixel_x" if j["orientation"] == "vertical" else "pixel_y"
            if any(d["orientation"] == j["orientation"] and abs(d[key] - j[key]) < tol for d in out["joints"] + out["uncertain"]):
                continue
            j["status"] = "uncertain"
            j["basis"] = "weak evidence below the detection threshold - NOT confirmed as a joint"
            out["uncertain"].append(j)
            if len(out["uncertain"]) >= 5:
                break
        for i, j in enumerate(out["uncertain"], 1):
            j["id"] = f"U{i:02d}"
    return out
