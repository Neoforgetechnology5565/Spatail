"""Persistent application settings with defaults (stored in SQLite)."""
from __future__ import annotations

import copy
import json
from typing import Any

from .db import db

DEFAULTS: dict[str, Any] = {
    "units": "m",  # display + export unit: m | cm | mm
    "room": {
        "input_unit": "m",
        "up_axis": "auto",
        "voxel_size": 0.03,
        "sor_neighbors": 20,
        "sor_std_ratio": 2.0,
        "ransac_distance": 0.02,
        "ransac_iterations": 2000,
        "min_plane_points": 400,
        "max_planes": 30,
        "min_wall_length": 0.5,
        "min_wall_height_ratio": 0.5,
        "regularize": False,
        "regularize_tol_deg": 2.0,
        "floor_elevation": None,
        "consistency_runs": 0,
        "range_correction_mm": 0.0,
        "ceiling_height_user": None,
        "object_top_gap": 0.30,
        "accuracy_target_mm": 20.0,
        "footprint_resolution": 0.05,
        "gap_closing": 0.30,
        "simplify_eps": 0.08,
    },
    "camera": {
        "fx": 0.0, "fy": 0.0, "cx": 0.0, "cy": 0.0,  # 0 -> derive from hfov_deg
        "hfov_deg": 70.0,
        "calib_width": 0, "calib_height": 0,
        "depth_scale": 0.001,  # metres per depth unit (0.001 = millimetre PNG)
        "min_depth": 0.1, "max_depth": 10.0,
        "tx": 0.0, "ty": 0.0, "tz": 0.0, "rx": 0.0, "ry": 0.0, "rz": 0.0,  # extrinsics (m, deg)
        "profile": "generic",
        "depth_aligned": True,  # False -> register depth to colour using calibration_json
        "working_min_m": 2.743, "working_max_m": 3.658,  # buyer target: 9-12 ft camera-to-surface working range
        "camera_height_m": 0.0, "camera_tilt_deg": 0.0,  # informational installation geometry
        "calibration_json": "",
    },
    "joints": {
        "denoise": "auto", "denoise_strength": 1.0, "clahe_clip": 2.0, "clahe_grid": 8,
        "flatten_illumination": True, "sharpen_amount": 0.5,
        "canny_low": 0, "canny_high": 0, "edge_sensitivity": 3.0,
        "min_length_frac": 0.2, "max_gap_px": 60, "angle_tol_deg": 8.0, "merge_dist_px": 10,
        "min_confidence": 0.60, "orientation": "both", "sample_step_px": 4, "depth_window": 2,
        "border_margin_frac": 0.03,
    },
    "screws": {
        "denoise": "median", "min_radius_px": 4, "max_radius_px": 20, "polarity": "both",
        "blob_threshold": 4.0, "hough_param2": 0.85, "circularity_min": 0.6,
        "min_confidence": 0.6, "min_votes": 2, "use_ml": False, "clahe_clip": 2.0,
    },
    "preferences": {"auto_open_results": True, "max_preview_points": 80000, "theme": "dark"},
}


def deep_merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def get_settings() -> dict:
    row = db.one("SELECT value FROM settings WHERE key='app'")
    stored = json.loads(row["value"]) if row else {}
    return deep_merge(DEFAULTS, stored)


def save_settings(patch: dict) -> dict:
    merged = deep_merge(get_settings(), patch)
    db.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('app',?)", [json.dumps(merged)])
    return merged


def reset_settings() -> dict:
    db.execute("DELETE FROM settings WHERE key='app'")
    return get_settings()
