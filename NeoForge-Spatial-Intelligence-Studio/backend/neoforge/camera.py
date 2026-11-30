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
    """Heuristic RGB/depth alignment check via phase correlation of gradient-magnitude maps."""
    h, w = gray.shape
    s = 320.0 / max(h, w)
    g = cv2.resize(gray, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else gray
    d = cv2.resize(depth_m, (g.shape[1], g.shape[0]), interpolation=cv2.INTER_NEAREST)

    def grad(x):
        x = x.astype(np.float32)
        gx, gy = cv2.Sobel(x, cv2.CV_32F, 1, 0), cv2.Sobel(x, cv2.CV_32F, 0, 1)
        m = cv2.magnitude(gx, gy)
        return m / (m.max() + 1e-9)

    valid = (d > 0).astype(np.float32)
    coverage = float(valid.mean())
    if coverage < 0.05:
        return {"status": "inconclusive", "reason": "depth map is almost empty", "valid_depth_fraction": coverage}
    gd, gg = grad(d * valid), grad(g)
    if gg.std() < 1e-3 or gd.std() < 1e-3:
        return {"status": "inconclusive", "reason": "not enough structure to compare", "valid_depth_fraction": coverage}
    win = cv2.createHanningWindow((g.shape[1], g.shape[0]), cv2.CV_32F)
    (dx, dy), resp = cv2.phaseCorrelate(gg.astype(np.float32), gd.astype(np.float32), win)
    dx, dy = dx / s, dy / s
    ok = resp < 0.05 or (abs(dx) <= 3 and abs(dy) <= 3)
    status = "aligned" if ok else "possible_misalignment"
    return {
        "status": status, "estimated_shift_px": [round(float(dx), 2), round(float(dy), 2)],
        "correlation_response": round(float(resp), 3), "valid_depth_fraction": round(coverage, 3),
        "note": "Heuristic check from edge-structure correlation; low-texture scenes can be inconclusive.",
    }
