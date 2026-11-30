"""Point cloud import, validation and metadata (XYZ/TXT/CSV/PTS, PLY, PCD, LAS, LAZ)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ...errors import InputError

TEXT_EXT = {".xyz", ".txt", ".csv", ".pts", ".xyzn", ".asc"}
SUPPORTED = TEXT_EXT | {".ply", ".pcd", ".las", ".laz"}


@dataclass
class PointCloudData:
    points: np.ndarray  # (N,3) float64, native units
    colors: np.ndarray | None  # (N,3) float32 0..1
    fmt: str
    dropped_invalid: int = 0


def _read_text(path: Path) -> np.ndarray:
    with open(path, "r", errors="ignore") as fh:
        head = [next(fh, "") for _ in range(60)]
    skip, delim = 0, None
    num = re.compile(r"^[\s,;\t]*[-+]?(\d|\.\d)")
    for i, line in enumerate(head):
        s = line.strip()
        if not s:
            skip = i + 1
            continue
        if not num.match(s) or re.search(r"[A-Za-df-z]{3,}", s):
            skip = i + 1
            continue
        delim = "," if "," in s else (";" if ";" in s else ("\t" if "\t" in s else None))
        break
    else:
        raise InputError("No numeric XYZ rows found in the first lines of the file.")
    # PTS files start with a point-count line which is a single integer -> detect and skip it
    try:
        arr = np.loadtxt(path, delimiter=delim, skiprows=skip, usecols=(0, 1, 2), dtype=np.float64, comments="#")
    except Exception as exc:  # noqa: BLE001
        raise InputError(f"Could not parse XYZ text file (need at least 3 numeric columns): {exc}") from exc
    return np.atleast_2d(arr)


def load_point_cloud(path: str | Path) -> PointCloudData:
    path = Path(path)
    ext = path.suffix.lower()
    if ext not in SUPPORTED:
        raise InputError(f"Unsupported point cloud format '{ext}'. Supported: {', '.join(sorted(SUPPORTED))}")
    colors = None
    if ext in TEXT_EXT:
        pts = _read_text(path)
        fmt = "XYZ text"
    elif ext in (".las", ".laz"):
        try:
            import laspy
        except ImportError as exc:  # pragma: no cover
            raise InputError("LAS/LAZ support requires the 'laspy' package.") from exc
        try:
            las = laspy.read(str(path))
        except Exception as exc:  # noqa: BLE001
            raise InputError(f"Could not read LAS/LAZ file (LAZ needs the 'lazrs' package): {exc}") from exc
        pts = np.stack([np.asarray(las.x), np.asarray(las.y), np.asarray(las.z)], axis=1).astype(np.float64)
        fmt = f"LAS/LAZ v{las.header.version}"
        try:
            rgb = np.stack([las.red, las.green, las.blue], axis=1).astype(np.float32)
            if rgb.max() > 0:
                colors = rgb / (65535.0 if rgb.max() > 255 else 255.0)
        except Exception:  # noqa: BLE001
            colors = None
    else:
        try:
            import open3d as o3d
        except Exception as exc:  # noqa: BLE001
            raise InputError(f"PLY/PCD import requires Open3D ({exc}).") from exc
        pc = o3d.io.read_point_cloud(str(path))
        pts = np.asarray(pc.points, dtype=np.float64)
        if pc.has_colors():
            colors = np.asarray(pc.colors, dtype=np.float32)
        fmt = ext[1:].upper()
        if len(pts) == 0:
            raise InputError(f"{fmt} file contains no points (or is a mesh without vertices).")
    if pts.ndim != 2 or pts.shape[1] != 3:
        raise InputError("Point data must have 3 columns (X, Y, Z).")
    finite = np.isfinite(pts).all(axis=1)
    dropped = int((~finite).sum())
    pts = pts[finite]
    if colors is not None and len(colors) == len(finite):
        colors = colors[finite]
    if len(pts) < 100:
        raise InputError(f"Only {len(pts)} valid points found; at least 100 are required for reconstruction.")
    return PointCloudData(pts, colors, fmt, dropped)


def describe(pc: PointCloudData, filename: str = "") -> dict:
    p = pc.points
    mn, mx = p.min(0), p.max(0)
    size = mx - mn
    vol = max(float(np.prod(np.maximum(size, 1e-9))), 1e-9)
    warnings = []
    if pc.dropped_invalid:
        warnings.append(f"{pc.dropped_invalid} non-finite points were ignored.")
    if size.max() > 1000:
        warnings.append("Extents exceed 1000 units - the file may be in millimetres; set the input unit accordingly.")
    if size.max() < 0.5:
        warnings.append("Extents are below 0.5 units - the file may be in a larger unit (e.g. metres vs km) or not a room scan.")
    return {
        "filename": filename, "format": pc.fmt, "point_count": int(len(p)),
        "has_colors": pc.colors is not None,
        "min": mn.round(4).tolist(), "max": mx.round(4).tolist(),
        "bbox_size": size.round(4).tolist(), "centroid": p.mean(0).round(4).tolist(),
        "mean_density_pts_per_unit3": round(len(p) / vol, 2),
        "invalid_points_dropped": pc.dropped_invalid, "warnings": warnings,
    }


def subsample(points: np.ndarray, n: int, seed: int = 0) -> np.ndarray:
    if len(points) <= n:
        return np.arange(len(points))
    return np.sort(np.random.default_rng(seed).choice(len(points), n, replace=False))
