"""Drywall screw-head detection from RGB (+ depth for 3D coordinates).

Three independent detectors vote on circular / partially visible blobs:
  1. multi-scale Laplacian-of-Gaussian blob detection on an illumination-flattened image
  2. Hough circle transform (gradient-alt) on the enhanced image
  3. adaptive-threshold contour analysis (circularity, ellipse fit, border-touching partial heads)
Candidates are fused, scored from radial gradient symmetry, local contrast and detector agreement, optionally
re-scored by a classifier trained from user-reviewed detections, and then lifted to 3D through the depth map.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, fields

import cv2
import numpy as np
from scipy import ndimage as ndi

from ...camera import Camera
from ...errors import InputError
from . import ml

MAX_WORK = 1600
N_FEATURES = 7 + 8 + 64


@dataclass
class ScrewParams:
    denoise: str = "median"
    min_radius_px: float = 4
    max_radius_px: float = 20
    polarity: str = "both"
    blob_threshold: float = 4.0
    hough_param2: float = 0.85
    circularity_min: float = 0.6
    min_confidence: float = 0.6
    min_votes: int = 2
    use_ml: bool = False
    clahe_clip: float = 2.0
    depth_window_frac: float = 0.5
    working_min_m: float = 0.0
    working_max_m: float = 99.0
    backend: str = "classical"          # classical | onnx | hybrid
    onnx_model_path: str = ""
    onnx_conf: float = 0.35

    @classmethod
    def from_dict(cls, d: dict | None) -> "ScrewParams":
        names = {f.name for f in fields(cls)}
        p = cls(**{k: v for k, v in (d or {}).items() if k in names and v is not None})
        if p.denoise not in ("none", "gaussian", "median", "bilateral"):
            raise InputError("denoise must be none, gaussian, median or bilateral.")
        if p.polarity not in ("both", "dark", "bright"):
            raise InputError("polarity must be both, dark or bright.")
        if p.backend not in ("classical", "onnx", "hybrid"):
            raise InputError("backend must be classical, onnx or hybrid.")
        if p.backend != "classical" and not p.onnx_model_path:
            raise InputError("An ONNX model path is required for the onnx / hybrid backend.")
        if not (1 <= p.min_radius_px < p.max_radius_px <= 200):
            raise InputError("Require 1 <= min_radius_px < max_radius_px <= 200.")
        return p


def _rz(x):
    med = np.median(x)
    return (x - med) / (np.median(np.abs(x - med)) * 1.4826 + 1e-6)


def preprocess(bgr, p: ScrewParams, rmax: float):
    g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    if p.denoise == "median":
        g = cv2.medianBlur(g, 3)
    elif p.denoise == "gaussian":
        g = cv2.GaussianBlur(g, (0, 0), 0.9)
    elif p.denoise == "bilateral":
        g = cv2.bilateralFilter(g, 5, 30, 3)
    f = g.astype(np.float32)
    bg = cv2.GaussianBlur(f, (0, 0), max(6.0, 3 * rmax))
    z = _rz(f - bg)  # illumination-flattened, noise-normalised
    enh = cv2.createCLAHE(clipLimit=max(0.1, p.clahe_clip), tileGridSize=(8, 8)).apply(g)
    return g, z, enh


# ----------------------------------------------------------------------------------------- detectors
def det_log(z, rmin, rmax, thr, polarity):
    scales = np.geomspace(rmin, rmax, 7)
    stack = []
    for r in scales:
        s = r / math.sqrt(2)
        L = cv2.Laplacian(cv2.GaussianBlur(z, (0, 0), s), cv2.CV_32F) * s * s
        stack.append(_rz(L))
    S = np.stack(stack)  # positive: dark blob ; negative: bright blob
    out = []
    for sign, name in ((1, "dark"), (-1, "bright")):
        if polarity not in ("both", name):
            continue
        R = S * sign
        mx = ndi.maximum_filter(R, size=(3, 5, 5))
        pk = np.argwhere((R == mx) & (R > thr))
        for si, y, x in pk:
            out.append({"x": float(x), "y": float(y), "r": float(scales[si]), "strength": float(R[si, y, x]), "det": "log", "pol": name})
    return out


def det_hough(enh, rmin, rmax, param2):
    blur = cv2.GaussianBlur(enh, (0, 0), 1.2)
    try:
        c = cv2.HoughCircles(blur, cv2.HOUGH_GRADIENT_ALT, 1.5, max(4, rmin * 1.5), param1=120, param2=param2,
                             minRadius=int(max(1, math.floor(rmin))), maxRadius=int(math.ceil(rmax)))
    except cv2.error:
        c = None
    if c is None:
        return []
    return [{"x": float(x), "y": float(y), "r": float(r), "strength": 1.0, "det": "hough"} for x, y, r in c[0]]


def det_contour(enh, noise, rmin, rmax, circ_min, polarity):
    h, w = enh.shape
    block = int(2 * (2.5 * rmax) // 2 * 2 + 1)
    C = max(3, int(round(0.8 * noise)))
    out = []
    modes = []
    if polarity in ("both", "dark"):
        modes.append((cv2.THRESH_BINARY_INV, "dark"))
    if polarity in ("both", "bright"):
        modes.append((cv2.THRESH_BINARY, "bright"))
    amin, amax = math.pi * (0.55 * rmin) ** 2, math.pi * (1.35 * rmax) ** 2
    for typ, name in modes:
        bw = cv2.adaptiveThreshold(cv2.GaussianBlur(enh, (0, 0), 1.0), 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, typ, block, C)
        bw = cv2.morphologyEx(bw, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        cnts, _ = cv2.findContours(bw, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
        for c in cnts:
            a = cv2.contourArea(c)
            if a < amin or a > amax or len(c) < 5:
                continue
            per = cv2.arcLength(c, True)
            circ = 4 * math.pi * a / (per * per + 1e-9)
            x0, y0, bw_, bh_ = cv2.boundingRect(c)
            partial = x0 <= 1 or y0 <= 1 or x0 + bw_ >= w - 1 or y0 + bh_ >= h - 1
            if circ < (0.35 if partial else circ_min):
                continue
            (cx, cy), r = cv2.minEnclosingCircle(c)
            if partial:
                try:
                    (ex, ey), (ma, mi), _ = cv2.fitEllipse(c)
                    cx, cy, r = ex, ey, (ma + mi) / 4
                except cv2.error:
                    pass
            else:
                M = cv2.moments(c)
                if M["m00"] > 0:
                    cx, cy = M["m10"] / M["m00"], M["m01"] / M["m00"]
                r = math.sqrt(a / math.pi)
            if not (0.6 * rmin <= r <= 1.4 * rmax):
                continue
            out.append({"x": float(cx), "y": float(cy), "r": float(r), "strength": float(circ), "det": "contour", "pol": name,
                        "circ": float(circ), "partial": bool(partial)})
    return out


def fuse(cands: list[dict]) -> list[dict]:
    prio = {"onnx": -1, "hough": 0, "contour": 1, "log": 2}
    cands = sorted(cands, key=lambda c: (prio[c["det"]], -c["strength"]))
    clusters: list[list[dict]] = []
    for c in cands:
        for cl in clusters:
            m = cl[0]
            if math.hypot(c["x"] - m["x"], c["y"] - m["y"]) < max(3.0, 0.7 * min(c["r"], m["r"])) + 0.25 * abs(c["r"] - m["r"]):
                cl.append(c)
                break
        else:
            clusters.append([c])
    out = []
    wts = {"onnx": 2.0, "hough": 1.5, "contour": 1.0, "log": 1.0}
    for cl in clusters:
        w = np.array([wts[c["det"]] for c in cl])
        x = float(np.average([c["x"] for c in cl], weights=w))
        y = float(np.average([c["y"] for c in cl], weights=w))
        r = float(np.median([c["r"] for c in cl]))
        pol = [c["pol"] for c in cl if "pol" in c]
        circ = [c["circ"] for c in cl if "circ" in c]
        out.append({"x": x, "y": y, "r": r, "detectors": sorted({c["det"] for c in cl}), "votes": len({c["det"] for c in cl}),
                    "log_strength": max([c["strength"] for c in cl if c["det"] == "log"], default=0.0),
                    "circ": max(circ) if circ else None, "partial": any(c.get("partial") for c in cl),
                    "polarity": max(set(pol), key=pol.count) if pol else "unknown"})
    return out


# ----------------------------------------------------------------------------------------- features
def radial_symmetry(gx, gy, x, y, r) -> float:
    h, w = gx.shape
    best = 0.0
    ang = np.linspace(0, 2 * math.pi, 32, endpoint=False)
    ca, sa = np.cos(ang), np.sin(ang)
    for k in (0.7, 0.9, 1.1, 1.3):
        px, py = x + k * r * ca, y + k * r * sa
        ok = (px >= 0) & (px < w - 1) & (py >= 0) & (py < h - 1)
        if ok.sum() < 8:
            continue
        ix, iy = px[ok].astype(int), py[ok].astype(int)
        g = np.stack([gx[iy, ix], gy[iy, ix]], 1)
        mag = np.linalg.norm(g, axis=1) + 1e-6
        cosang = (g[:, 0] * ca[ok] + g[:, 1] * sa[ok]) / mag
        wgt = mag / mag.sum()
        best = max(best, abs(float((cosang * wgt).sum())))
    return best


def local_features(z, gx, gy, c) -> tuple[float, float, float, np.ndarray]:
    h, w = z.shape
    x, y, r = c["x"], c["y"], c["r"]
    yy, xx = np.ogrid[max(0, int(y - 3 * r)): min(h, int(y + 3 * r) + 1), max(0, int(x - 3 * r)): min(w, int(x + 3 * r) + 1)]
    y0, x0 = max(0, int(y - 3 * r)), max(0, int(x - 3 * r))
    d = np.sqrt((xx - x) ** 2 + (yy - y) ** 2)
    patch = z[y0: y0 + d.shape[0], x0: x0 + d.shape[1]]
    inner = patch[d <= 0.7 * r]
    ring = patch[(d >= 1.5 * r) & (d <= 2.4 * r)]
    if inner.size < 3 or ring.size < 8:
        return 0.0, 0.0, 0.0, np.zeros(8 + 64, np.float32)
    contrast = abs(float(inner.mean() - ring.mean())) / (float(ring.std()) + 0.3)
    sym = radial_symmetry(gx, gy, x, y, r)
    prof = np.array([patch[(d >= a * r) & (d < (a + 0.3) * r)].mean() if ((d >= a * r) & (d < (a + 0.3) * r)).any() else 0
                     for a in np.arange(0, 2.4, 0.3)], np.float32)
    pa = cv2.resize(patch.astype(np.float32), (8, 8), interpolation=cv2.INTER_AREA).ravel()
    pa = (pa - pa.mean()) / (pa.std() + 1e-3)
    return contrast, sym, float(inner.mean() - ring.mean()), np.concatenate([prof, pa]).astype(np.float32)


# ----------------------------------------------------------------------------------------- depth
def _fit_plane_robust(P: np.ndarray):
    keep = np.ones(len(P), bool)
    for _ in range(3):
        c = P[keep].mean(0)
        n = np.linalg.svd(P[keep] - c, full_matrices=False)[2][-1]
        dist = np.abs((P - c) @ n)
        mad = np.median(dist[keep]) * 1.4826 + 1e-4
        new = dist < max(3 * mad, 0.0015)
        if new.sum() < 8:
            break
        keep = new
    c = P[keep].mean(0)
    n = np.linalg.svd(P[keep] - c, full_matrices=False)[2][-1]
    rms = float(np.sqrt(np.mean(((P[keep] - c) @ n) ** 2)))
    return n, float(-(n @ c)), rms, int(keep.sum())


def lift_to_3d(depth_m, cam: Camera, x, y, r, win_frac, wmin: float = 0.0, wmax: float = 99.0):
    """3-D position of a screw centre. Preferred: ray / local-wall-plane intersection (robust to a recessed or specular head);
    fallbacks: head median, surround median. Returns coordinates, localisation sigma/confidence and explicit flags."""
    h, w = depth_m.shape
    rr = max(2.0, win_frac * r)
    y0, y1, x0, x1 = int(max(0, y - 3.4 * r - 1)), int(min(h, y + 3.4 * r + 2)), int(max(0, x - 3.4 * r - 1)), int(min(w, x + 3.4 * r + 2))
    patch = depth_m[y0:y1, x0:x1]
    yy, xx = np.mgrid[y0:y1, x0:x1]
    d = np.sqrt((xx - x) ** 2 + (yy - y) ** 2)
    disk = d <= rr
    head = patch[disk & (patch > 0)]
    ann_m = (d >= 1.6 * r) & (d <= 3.4 * r) & (patch > 0)
    sur = patch[ann_m]
    frac_head = float(head.size / max(int(disk.sum()), 1))
    info = {"depth_m": None, "validity": "invalid_no_depth", "surround_depth_m": float(np.median(sur)) if sur.size >= 8 else None, "recess_mm": None,
            "depth_valid_fraction": frac_head, "localization_method": "none", "plane_rms_mm": None, "incidence_deg": None, "localization_sigma_mm": None,
            "localization_confidence": 0.0, "flags": []}
    plane = None
    if sur.size >= 12:
        P3 = cam.backproject(xx[ann_m], yy[ann_m], patch[ann_m])
        n, dd, rms, ninl = _fit_plane_robust(P3)
        if ninl >= 10 and rms <= 0.006:
            plane = (n, dd, rms, ninl)
    ray = np.array([(x - cam.cx) / cam.fx, (y - cam.cy) / cam.fy, 1.0])
    Z, method, sigma_z, rms_mm, inc = None, "none", None, None, None
    if plane is not None:
        n, dd, rms, ninl = plane
        den = float(n @ ray)
        if abs(den) > 1e-3:
            t = -dd / den
            if t > 0:
                Z, method = float(t), "plane_intersection"
                inc = float(math.degrees(math.acos(min(1.0, abs(den) / np.linalg.norm(ray)))))
                rms_mm = rms * 1000
                sigma_z = max(rms, 0.001) / math.sqrt(min(ninl, 30)) / max(math.cos(math.radians(inc)), 0.2)
                if head.size >= 4:
                    info["recess_mm"] = round((float(np.median(head)) - Z) * 1000, 2)
    if Z is None and head.size >= 4:
        Z, method = float(np.median(head)), "head_median"
        sigma_z = max(float(np.std(head)), 0.001) / math.sqrt(min(head.size, 30))
    if Z is None and info["surround_depth_m"] is not None:
        Z, method = info["surround_depth_m"], "surround_median"
        sigma_z = max(float(np.std(sur)), 0.002)
    if Z is not None:
        info.update({"depth_m": Z, "localization_method": method, "depth_source": {"plane_intersection": "plane", "head_median": "head", "surround_median": "surround"}[method],
                     "plane_rms_mm": rms_mm, "incidence_deg": inc})
        info["validity"] = {"plane_intersection": "valid", "head_median": "valid", "surround_median": "valid_surround_only"}[method]
        if method == "plane_intersection" and head.size < 4:
            info["flags"].append("head_depth_missing")
        P = cam.backproject(np.array([x]), np.array([y]), np.array([Z]))
        W = cam.to_world(P)[0]
        info.update({"spatial_x": float(W[0]), "spatial_y": float(W[1]), "spatial_z": float(W[2])})
        sig_lat = 0.5 * Z / cam.fx
        sigma = math.hypot(sig_lat, sigma_z or 0.0)
        info["localization_sigma_mm"] = sigma * 1000
        pq = 1.0 if method == "plane_intersection" else (0.6 if method == "head_median" else 0.35)
        qual = 1.0 - min(1.0, (rms_mm or 3.0) / 10.0)
        incq = 1.0 - min(1.0, (inc or 0.0) / 75.0)
        info["localization_confidence"] = float(np.clip(0.25 * min(1.0, frac_head / 0.5) + 0.40 * pq * (0.5 + 0.5 * qual) + 0.20 * incq + 0.15 * min(1.0, sur.size / 60), 0, 1))
        if sur.size < 12 and head.size < 8:
            info["flags"].append("insufficient_depth")
        if inc is not None and inc > 60:
            info["flags"].append("steep_incidence")
        if not (wmin <= Z <= wmax):
            info["flags"].append("outside_working_range")
    return info


# ----------------------------------------------------------------------------------------- main
def detect_screws(bgr: np.ndarray, depth_m: np.ndarray | None, cam: Camera, params: dict | None) -> dict:
    p = ScrewParams.from_dict(params)
    H0, W0 = bgr.shape[:2]
    sc = min(1.0, MAX_WORK / max(H0, W0))
    work = cv2.resize(bgr, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA) if sc < 1 else bgr
    rmin, rmax = max(2.0, p.min_radius_px * sc), max(3.0, p.max_radius_px * sc)
    g, z, enh = preprocess(work, p, rmax)
    noise = float(np.median(np.abs(g.astype(np.float32) - cv2.GaussianBlur(g.astype(np.float32), (0, 0), 3))) * 1.4826 + 1e-3)
    cands = det_log(z, rmin, rmax, p.blob_threshold, p.polarity) + det_hough(enh, rmin, rmax, p.hough_param2) \
        + det_contour(enh, noise, rmin, rmax, p.circularity_min, p.polarity)
    if p.backend in ("onnx", "hybrid"):
        from ..ml_onnx import detect_objects

        onx = [{"x": cx * sc, "y": cy * sc, "r": max(1.5, rad * sc), "strength": score, "det": "onnx", "pol": "dark"} for cx, cy, rad, score in detect_objects(p.onnx_model_path, bgr, conf_thr=p.onnx_conf)]
        cands = onx if p.backend == "onnx" else cands + onx
    fused = fuse(cands)
    gs = cv2.GaussianBlur(z, (0, 0), 1.0)
    gx, gy = cv2.Sobel(gs, cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(gs, cv2.CV_32F, 0, 1, ksize=3)

    feats, rows = [], []
    for c in fused:
        contrast, sym, signed, vec = local_features(z, gx, gy, c)
        shape = c["circ"] if c["circ"] is not None else sym
        clip = lambda v: float(np.clip(v, 0.0, 1.0))  # noqa: E731
        heur = (0.30 * clip((c["votes"] - 1) / 2) + 0.25 * clip((sym - 0.5) / 0.45)
                + 0.30 * clip((contrast - 1.0) / 4.0) + 0.15 * clip((shape - 0.5) / 0.4))
        c.update({"contrast_z": contrast, "symmetry": sym, "heuristic": float(np.clip(heur, 0, 1))})
        feats.append(np.concatenate([[c["log_strength"], sym, contrast, shape, c["votes"], c["r"], 1.0 if signed > 0 else 0.0], vec]).astype(np.float32))
        rows.append(c)
    X = np.array(feats, np.float32) if feats else np.zeros((0, N_FEATURES), np.float32)
    pml = ml.predict(X) if (p.use_ml and len(X)) else None
    ml_used = pml is not None

    items = []
    for i, c in enumerate(rows):
        conf = c["heuristic"] if pml is None else 0.4 * c["heuristic"] + 0.6 * float(pml[i])
        accept = conf >= p.min_confidence and c["votes"] >= p.min_votes
        if conf < 0.5 * p.min_confidence and c["votes"] < 2:
            continue  # too weak to be worth reviewing
        it = {
            "pixel_x": c["x"] / sc, "pixel_y": c["y"] / sc, "radius_px": c["r"] / sc,
            "confidence": round(float(conf), 3), "heuristic_score": round(c["heuristic"], 3),
            "ml_probability": None if pml is None else round(float(pml[i]), 3),
            "votes": c["votes"], "detectors": c["detectors"], "partial": c["partial"], "polarity": c["polarity"],
            "contrast_z": round(c["contrast_z"], 2), "symmetry": round(c["symmetry"], 3), "accepted": bool(accept), "_f": i,
        }
        if depth_m is not None:
            it.update(lift_to_3d(depth_m, cam, it["pixel_x"], it["pixel_y"], it["radius_px"], p.depth_window_frac, p.working_min_m, p.working_max_m))
        else:
            it.update({"validity": "no_depth_supplied", "depth_m": None})
        it.setdefault("spatial_x", None), it.setdefault("spatial_y", None), it.setdefault("spatial_z", None)
        it["coordinate_valid"] = it["validity"] in ("valid", "valid_surround_only")
        items.append((it, X[i]))

    items.sort(key=lambda t: (not t[0]["accepted"], round(t[0]["pixel_y"] / 20), t[0]["pixel_x"]))
    detections, candidates, Xc = [], [], []
    ia = ic = 0
    for it, vec in items:
        if it["accepted"]:
            ia += 1
            it["id"] = f"S{ia:03d}"
            detections.append(it)
        else:
            ic += 1
            it["id"] = f"C{ic:03d}"
            candidates.append(it)
        it["_row"] = len(Xc)
        Xc.append(vec)
    for it in detections + candidates:
        it.pop("_f", None)
    return {"detections": detections, "candidates": candidates, "features": np.array(Xc, np.float32) if Xc else np.zeros((0, N_FEATURES), np.float32),
            "params": asdict(p), "ml_used": ml_used, "work_scale": sc}


# ----------------------------------------------------------------------------------------- rendering
def render_overlay(bgr, detections, candidates=None, show_ids=True):
    img = bgr.copy()
    th = max(1, round(max(img.shape) / 700))
    for c in candidates or []:
        cv2.circle(img, (int(c["pixel_x"]), int(c["pixel_y"])), int(c["radius_px"] + 2), (160, 160, 160), 1, cv2.LINE_AA)
    for d in detections:
        c = (int(round(d["pixel_x"])), int(round(d["pixel_y"])))
        col = (80, 220, 80) if d.get("coordinate_valid") else (60, 80, 255)
        r = int(round(d["radius_px"] + 3))
        cv2.circle(img, c, r, col, th + 1, cv2.LINE_AA)
        cv2.rectangle(img, (c[0] - r, c[1] - r), (c[0] + r, c[1] + r), (255, 220, 40), 1, cv2.LINE_AA)
        cv2.drawMarker(img, c, (255, 255, 255), cv2.MARKER_CROSS, max(6, r), 1, cv2.LINE_AA)
        if show_ids:
            cv2.putText(img, d["id"], (c[0] + r + 2, c[1] - r), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 3, cv2.LINE_AA)
            cv2.putText(img, d["id"], (c[0] + r + 2, c[1] - r), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1, cv2.LINE_AA)
    return img


def render_processed(bgr, p_params: dict):
    p = ScrewParams.from_dict(p_params)
    g, z, enh = preprocess(bgr, p, p.max_radius_px)
    heat = cv2.applyColorMap(np.clip(128 + z * 18, 0, 255).astype(np.uint8), cv2.COLORMAP_VIRIDIS)
    return heat
