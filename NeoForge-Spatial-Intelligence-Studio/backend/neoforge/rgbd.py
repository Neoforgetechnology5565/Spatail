"""RGB-D utilities: camera profiles (Orbbec Gemini 335L), calibration import, depth-to-colour registration, working-range
and pixel-footprint feasibility analysis.

IMPORTANT: no Gemini 335L specification value is hard-coded. The official product page could not be verified when this module was
written, so fields such as field of view, depth range or default depth unit must come from the *calibration file or the device*
(`pipeline.get_camera_param()` in the Orbbec SDK) and are never assumed. Registration/feasibility maths below is generic pinhole geometry.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import cv2
import numpy as np

from .errors import InputError

ORBBEC_SDK_NOTE = ("Live capture needs the official Python SDK: `pip install pyorbbecsdk2` (Apache-2.0). The SDK is not bundled and live capture has NOT "
                   "been tested against hardware in this build; the supported, tested workflow is importing recorded RGB + depth + calibration.")

PROFILES = {
    "generic": {"title": "Generic RGB-D camera", "depth_scale": 0.001, "depth_aligned": True,
                "notes": "Enter your own calibration."},
    "orbbec_gemini_335l": {"title": "Orbbec Gemini 335L", "depth_scale": None, "depth_aligned": False,
                           "notes": "Stereo-depth camera with separate colour and depth sensors. Depth is NOT assumed to be aligned to colour: either enable the camera's "
                                    "D2C alignment when recording (and say so here) or supply depth intrinsics + depth→colour extrinsics so NeoForge can register it. "
                                    "Read intrinsics/extrinsics/depth unit from the device (Orbbec SDK `get_camera_param()`), do not use nominal datasheet values for metric work.",
                           "requires": ["colour intrinsics", "depth intrinsics (if not D2C aligned)", "depth→colour extrinsics (if not D2C aligned)", "depth unit"]},
}


@dataclass
class Intrinsics:
    fx: float
    fy: float
    cx: float
    cy: float
    width: int
    height: int

    @classmethod
    def from_dict(cls, d: dict) -> "Intrinsics":
        g = lambda *ks: next((float(d[k]) for k in ks if k in d), None)  # noqa: E731
        fx, fy, cx, cy = g("fx"), g("fy"), g("cx", "ppx"), g("cy", "ppy")
        w, h = g("width", "w"), g("height", "h")
        if None in (fx, fy, cx, cy, w, h):
            raise InputError("Intrinsics need fx, fy, cx, cy, width and height.")
        return cls(fx, fy, cx, cy, int(w), int(h))

    def K(self) -> np.ndarray:
        return np.array([[self.fx, 0, self.cx], [0, self.fy, self.cy], [0, 0, 1.0]])


@dataclass
class Calibration:
    color: Intrinsics
    depth: Intrinsics | None = None
    R: np.ndarray = field(default_factory=lambda: np.eye(3))   # depth -> colour rotation
    t: np.ndarray = field(default_factory=lambda: np.zeros(3))  # depth -> colour translation, metres
    depth_unit_m: float | None = None
    notes: list[str] = field(default_factory=list)


def parse_calibration(d: dict) -> Calibration:
    """Accepts NeoForge schema  {color:{fx..}, depth:{fx..}, extrinsics_depth_to_color:{R:[9], t_m:[3]}, depth_unit_m}
    or an Orbbec-style export {rgbIntrinsic/colorIntrinsic, depthIntrinsic, transform:{rot:[9], trans:[3] (millimetres)}}."""
    notes: list[str] = []
    ck = next((k for k in ("color", "rgb", "rgbIntrinsic", "colorIntrinsic", "color_intrinsic") if k in d), None)
    dk = next((k for k in ("depth", "depthIntrinsic", "depth_intrinsic") if k in d), None)
    if ck is None:
        raise InputError("Calibration JSON needs a 'color' (or rgbIntrinsic) block.")
    cal = Calibration(color=Intrinsics.from_dict(d[ck]), depth=Intrinsics.from_dict(d[dk]) if dk else None)
    ex = d.get("extrinsics_depth_to_color") or d.get("transform") or d.get("extrinsic")
    if ex:
        R = ex.get("R") or ex.get("rot")
        if R is not None:
            cal.R = np.array(R, float).reshape(3, 3)
        if "t_m" in ex:
            cal.t = np.array(ex["t_m"], float).reshape(3)
        elif "trans" in ex or "t_mm" in ex:
            cal.t = np.array(ex.get("t_mm", ex.get("trans")), float).reshape(3) / 1000.0
            notes.append("Translation interpreted as MILLIMETRES (Orbbec convention, unverified) and converted to metres - check against your calibration.")
    if "depth_unit_m" in d:
        cal.depth_unit_m = float(d["depth_unit_m"])
    cal.notes = notes
    return cal


def register_depth_to_color(depth_m: np.ndarray, cal: Calibration, out_shape: tuple[int, int]) -> np.ndarray:
    """Re-project a depth map (metres) from the depth camera into the colour camera image (z-buffered splat + 1-pixel hole filling)."""
    if cal.depth is None:
        raise InputError("Depth registration needs depth intrinsics.")
    h, w = depth_m.shape
    v, u = np.nonzero(depth_m > 0)
    z = depth_m[v, u].astype(np.float64)
    d, c = cal.depth, cal.color
    P = np.stack([(u - d.cx) * z / d.fx, (v - d.cy) * z / d.fy, z], 1)
    Pc = P @ cal.R.T + cal.t
    ok = Pc[:, 2] > 1e-3
    Pc = Pc[ok]
    uc = np.round(c.fx * Pc[:, 0] / Pc[:, 2] + c.cx).astype(int)
    vc = np.round(c.fy * Pc[:, 1] / Pc[:, 2] + c.cy).astype(int)
    H, W = out_shape
    inb = (uc >= 0) & (uc < W) & (vc >= 0) & (vc < H)
    out = np.full(H * W, np.inf)
    np.minimum.at(out, vc[inb] * W + uc[inb], Pc[inb, 2])  # nearest surface wins (occlusion handling)
    out = out.reshape(H, W)
    out[~np.isfinite(out)] = 0
    # close single-pixel gaps caused by the splat (only where >=5 of 8 neighbours are valid)
    valid = (out > 0).astype(np.float32)
    cnt = cv2.filter2D(valid, -1, np.ones((3, 3), np.float32)) - valid
    med = cv2.medianBlur(out.astype(np.float32), 3)
    fill = (out == 0) & (cnt >= 5)
    out[fill] = med[fill]
    return out.astype(np.float32)


def feasibility(fx_px: float, distances_m: list[float], objects_mm: dict[str, float], min_px: dict[str, float] | None = None) -> dict:
    """Pixel footprint of physical features at given distances (pinhole, fronto-parallel) + whether detection is plausible."""
    min_px = min_px or {"screw_head": 6.0, "joint_width": 1.5}
    rows = []
    for Z in distances_m:
        gsd = Z / fx_px * 1000.0  # mm per pixel
        row = {"distance_m": Z, "mm_per_pixel": gsd, "features": {}}
        for name, mm in objects_mm.items():
            px = mm / gsd
            row["features"][name] = {"size_mm": mm, "pixels": px, "plausible": bool(px >= min_px.get(name, 3.0)), "min_pixels_needed": min_px.get(name, 3.0)}
        rows.append(row)
    return {"fx_px": fx_px, "rows": rows,
            "note": "Geometric footprint only (ignores blur, noise, compression, contrast). Features below the minimum pixel size cannot be expected to be detected reliably."}


def working_range_check(depth_m: np.ndarray | None, lo: float, hi: float) -> dict | None:
    if depth_m is None:
        return None
    v = depth_m[depth_m > 0]
    if v.size == 0:
        return {"valid_pixels": 0}
    inside = float(((v >= lo) & (v <= hi)).mean())
    return {"valid_pixels": int(v.size), "fraction_inside_range": inside, "median_depth_m": float(np.median(v)), "p5_m": float(np.percentile(v, 5)),
            "p95_m": float(np.percentile(v, 95)), "range_m": [lo, hi]}
