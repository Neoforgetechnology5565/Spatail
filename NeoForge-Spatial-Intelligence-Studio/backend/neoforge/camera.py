"""Camera model, depth loading and 2D->3D back-projection."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import cv2
import numpy as np

from .errors import InputError


@dataclass
class Camera:
    fx: float
    fy: float
    cx: float
    cy: float
    width: int
    height: int
    assumed: bool = False  # intrinsics derived from an assumed FOV, not a calibration
    R: np.ndarray = field(default_factory=lambda: np.eye(3))
    t: np.ndarray = field(default_factory=lambda: np.zeros(3))
    has_extrinsics: bool = False

    @classmethod
    def from_settings(cls, cam: dict, width: int, height: int) -> "Camera":
        fx, fy, cx, cy = (float(cam.get(k, 0) or 0) for k in ("fx", "fy", "cx", "cy"))
        cw, ch = int(cam.get("calib_width") or 0), int(cam.get("calib_height") or 0)
        assumed = False
        if fx <= 0 or fy <= 0:
            hfov = float(cam.get("hfov_deg") or 70.0)
            fx = (width / 2.0) / math.tan(math.radians(hfov) / 2.0)
            fy = fx
            assumed = True
        elif cw and ch and (cw != width or ch != height):
            sx, sy = width / cw, height / ch  # calibrated at another resolution
            fx, fy, cx, cy = fx * sx, fy * sy, cx * sx, cy * sy
        if cx <= 0:
            cx = width / 2.0
        if cy <= 0:
            cy = height / 2.0
        rx, ry, rz = (math.radians(float(cam.get(k, 0) or 0)) for k in ("rx", "ry", "rz"))
        t = np.array([float(cam.get(k, 0) or 0) for k in ("tx", "ty", "tz")])
        Rx = np.array([[1, 0, 0], [0, math.cos(rx), -math.sin(rx)], [0, math.sin(rx), math.cos(rx)]])
        Ry = np.array([[math.cos(ry), 0, math.sin(ry)], [0, 1, 0], [-math.sin(ry), 0, math.cos(ry)]])
        Rz = np.array([[math.cos(rz), -math.sin(rz), 0], [math.sin(rz), math.cos(rz), 0], [0, 0, 1]])
        R = Rz @ Ry @ Rx
        has = bool(np.any(t != 0) or rx or ry or rz)
        return cls(fx, fy, cx, cy, width, height, assumed, R, t, has)

    def backproject(self, u, v, z) -> np.ndarray:
        """Pixel + metric depth -> 3D points in camera frame (X right, Y down, Z forward)."""
        u, v, z = (np.asarray(a, dtype=np.float64) for a in (u, v, z))
        return np.stack([(u - self.cx) * z / self.fx, (v - self.cy) * z / self.fy, z], axis=-1)

    def to_world(self, pts_cam: np.ndarray) -> np.ndarray:
        pts = np.asarray(pts_cam, dtype=np.float64)
        return pts @ self.R.T + self.t if self.has_extrinsics else pts

    def describe(self) -> dict:
        return {
            "fx": self.fx, "fy": self.fy, "cx": self.cx, "cy": self.cy,
            "width": self.width, "height": self.height, "intrinsics_assumed": self.assumed,
            "frame": "world (extrinsics applied)" if self.has_extrinsics else "camera (X right, Y down, Z forward)",
        }


def load_image_bgr(path) -> np.ndarray:
    img = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if img is None:
        raise InputError("Could not decode the RGB image. Supported: PNG, JPG, BMP, TIFF, WEBP.")
    if img.shape[0] < 32 or img.shape[1] < 32:
        raise InputError(f"RGB image is too small ({img.shape[1]}x{img.shape[0]}).")
    return img


def load_depth_raw(path) -> tuple[np.ndarray, list[str]]:
    """Return depth in raw sensor units as float32 + warnings. Supports 16-bit PNG/TIFF, float TIFF, NPY."""
    warnings: list[str] = []
    p = str(path)
    if p.lower().endswith(".npy"):
        d = np.load(p)
    else:
        d = cv2.imread(p, cv2.IMREAD_UNCHANGED)
        if d is None:
            raise InputError("Could not decode the depth image. Use 16-bit PNG, TIFF or .npy.")
    if d.ndim == 3:
        warnings.append("Depth image has multiple channels; using the first channel.")
        d = d[..., 0]
    if d.dtype == np.uint8:
        warnings.append("Depth image is 8-bit: precision is very low. Use 16-bit PNG/TIFF for metric accuracy.")
    return d.astype(np.float32), warnings


def depth_to_metres(raw: np.ndarray, scale: float, min_d: float, max_d: float) -> np.ndarray:
    z = raw * float(scale)
    bad = ~np.isfinite(z) | (z < min_d) | (z > max_d)
    z = z.copy()
    z[bad] = 0.0
    return z


def check_alignment(gray: np.ndarray, depth_m: np.ndarray) -> dict:
    """Heuristic RGB/depth registration check.

    Matches RGB edges against depth discontinuities over a +/-R pixel search window (normalised cross-correlation).
    Only reports aligned / misaligned when the scene has enough *shared* structure (depth steps that also show up as
    image edges). Flat, textured walls are reported as inconclusive - no verdict is invented.
    """
    h, w = gray.shape
    s = min(1.0, 400.0 / max(h, w))
    g = cv2.resize(gray, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else gray
    d = cv2.resize(depth_m, (g.shape[1], g.shape[0]), interpolation=cv2.INTER_NEAREST)
    valid = (d > 0).astype(np.uint8)
    cov = float(valid.mean())
    base = {"valid_depth_fraction": round(cov, 3), "note": "Heuristic check from depth-step / image-edge correlation; flat low-contrast scenes are inconclusive."}
    if cov < 0.05:
        return {**base, "status": "inconclusive", "reason": "depth map is almost empty"}
    dm = cv2.medianBlur(np.where(valid > 0, d, np.median(d[valid > 0])).astype(np.float32), 5)
    gx, gy = cv2.Sobel(dm, cv2.CV_32F, 1, 0), cv2.Sobel(dm, cv2.CV_32F, 0, 1)
    mag = cv2.magnitude(gx, gy)
    inner = cv2.erode(valid, np.ones((9, 9), np.uint8)) > 0
    thr = max(0.03, 8 * float(np.median(mag[inner])) * 1.4826) if inner.any() else 1.0
    dedge = ((mag > thr) & inner).astype(np.float32)
    if dedge.mean() < 0.004:
        return {**base, "status": "inconclusive", "reason": "no significant depth discontinuities to compare against image edges"}
    g8 = cv2.GaussianBlur(g.astype(np.uint8), (0, 0), 1.0)
    gedge = (cv2.Canny(g8, 40, 100) > 0).astype(np.float32)
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    gd, dd = cv2.dilate(gedge, k), cv2.dilate(dedge, k)
    R = max(4, int(0.04 * max(g.shape)))
    tpl = dd[R:-R, R:-R]
    if tpl.std() < 1e-3 or gd.std() < 1e-3:
        return {**base, "status": "inconclusive", "reason": "not enough structure to compare"}
    ncc = cv2.matchTemplate(gd, tpl, cv2.TM_CCOEFF_NORMED)
    _, best, _, loc = cv2.minMaxLoc(ncc)
    zero = float(ncc[R, R])
    dx, dy = (loc[0] - R) / s, (loc[1] - R) / s
    shifted = (abs(loc[0] - R) > 2 or abs(loc[1] - R) > 2) and best > 0.25 and best - zero > 0.12
    status = "possible_misalignment" if shifted else ("aligned" if zero > 0.25 else "inconclusive")
    out = {**base, "status": status, "ncc_at_zero_shift": round(zero, 3), "ncc_best": round(float(best), 3)}
    if shifted:
        out["estimated_shift_px"] = [round(float(dx), 1), round(float(dy), 1)]
    if status == "inconclusive":
        out["reason"] = "image edges and depth steps do not correlate strongly enough to judge registration"
    return out
