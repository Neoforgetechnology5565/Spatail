"""Dataset upload / inspection endpoints."""
from __future__ import annotations

import shutil
import uuid
from pathlib import Path

import cv2
import numpy as np
from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from .. import store
from ..config import paths
from ..errors import InputError
from ..modules.room.pointcloud_io import SUPPORTED, describe, load_point_cloud, subsample
from ..settings import get_settings
from ..utils import b64, jsonable

router = APIRouter(prefix="/api")
IMG_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp", ".npy"}
MAX_BYTES = 4 * 1024 ** 3


def inspect_image(path: Path) -> dict:
    if path.suffix.lower() == ".npy":
        a = np.load(path, mmap_mode="r")
        return {"width": int(a.shape[-1] if a.ndim == 2 else a.shape[1]), "height": int(a.shape[0]), "dtype": str(a.dtype), "channels": 1}
    im = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if im is None:
        raise InputError("File could not be decoded as an image.")
    return {"width": int(im.shape[1]), "height": int(im.shape[0]), "dtype": str(im.dtype), "channels": 1 if im.ndim == 2 else int(im.shape[2])}


@router.post("/datasets")
def upload_dataset(file: UploadFile = File(...), kind: str = Form("auto"), project_id: str = Form(""), input_unit: str = Form("m")):
    name = file.filename or "upload"
    ext = Path(name).suffix.lower()
    if kind == "auto":
        kind = "pointcloud" if ext in SUPPORTED and ext not in IMG_EXT else ("rgb" if ext in IMG_EXT else "reference")
    if kind not in ("pointcloud", "rgb", "depth", "reference"):
        raise HTTPException(422, "kind must be pointcloud, rgb, depth or reference")
    if kind == "pointcloud" and ext not in SUPPORTED:
        raise HTTPException(422, f"Unsupported point cloud format '{ext}'. Supported: {', '.join(sorted(SUPPORTED))}")
    if kind in ("rgb", "depth") and ext not in IMG_EXT:
        raise HTTPException(422, f"Unsupported image format '{ext}'. Supported: {', '.join(sorted(IMG_EXT))}")
    pid = project_id or store.default_project()["id"]
    try:
        store.get_project(pid)
    except KeyError:
        raise HTTPException(404, "Project not found") from None
    tmp_dir = paths.root / "tmp"
    tmp_dir.mkdir(exist_ok=True)
    tmp = tmp_dir / f"{uuid.uuid4().hex}{ext}"
    size = 0
    with open(tmp, "wb") as out:
        while chunk := file.file.read(1024 * 1024):
            size += len(chunk)
            if size > MAX_BYTES:
                out.close()
                tmp.unlink(missing_ok=True)
                raise HTTPException(413, "File exceeds the 4 GB limit.")
            out.write(chunk)
    if size == 0:
        tmp.unlink(missing_ok=True)
        raise HTTPException(422, "Uploaded file is empty.")
    try:
        if kind == "pointcloud":
            pc = load_point_cloud(tmp)
            meta = describe(pc, name)
        elif kind in ("rgb", "depth"):
            meta = inspect_image(tmp)
        else:
            meta = {}
    except InputError as exc:
        tmp.unlink(missing_ok=True)
        raise HTTPException(422, str(exc)) from None
    ds = store.add_dataset(pid, tmp, name, kind, meta)
    return jsonable(ds)


@router.get("/datasets/{did}")
def get_dataset(did: str):
    try:
        return jsonable(store.get_dataset(did))
    except KeyError:
        raise HTTPException(404, "Dataset not found") from None


@router.delete("/datasets/{did}")
def delete_dataset(did: str):
    try:
        store.delete_dataset(did)
    except KeyError:
        raise HTTPException(404, "Dataset not found") from None
    return {"ok": True}


@router.get("/datasets/{did}/preview")
def preview(did: str, max_points: int = 60000):
    """Down-sampled raw point cloud for the pre-processing 3D viewer (raw coordinates, centred)."""
    try:
        ds = store.get_dataset(did)
    except KeyError:
        raise HTTPException(404, "Dataset not found") from None
    if ds["kind"] != "pointcloud":
        raise HTTPException(422, "Not a point cloud dataset")
    pc = load_point_cloud(ds["path"])
    idx = subsample(pc.points, max(1000, min(max_points, 200000)))
    p = pc.points[idx]
    c = (pc.points.min(0) + pc.points.max(0)) / 2
    out = {"count": int(len(p)), "center": c.tolist(), "positions": b64((p - c).astype(np.float32)), "meta": ds["meta"]}
    if pc.colors is not None:
        out["colors"] = b64((pc.colors[idx] * 255).astype(np.uint8))
    return jsonable(out)


@router.get("/datasets/{did}/file")
def dataset_file(did: str):
    from fastapi.responses import FileResponse

    try:
        ds = store.get_dataset(did)
    except KeyError:
        raise HTTPException(404, "Dataset not found") from None
    return FileResponse(ds["path"], filename=ds["name"])


@router.get("/datasets/{did}/thumbnail")
def thumbnail(did: str):
    from fastapi.responses import Response

    ds = store.get_dataset(did)
    if ds["kind"] not in ("rgb", "depth"):
        raise HTTPException(422, "Not an image")
    if ds["path"].lower().endswith(".npy"):
        im = np.load(ds["path"]).astype(np.float32)
    else:
        im = cv2.imread(ds["path"], cv2.IMREAD_UNCHANGED)
    if im is None:
        raise HTTPException(422, "Cannot decode image")
    if ds["kind"] == "depth" or im.dtype != np.uint8:
        im = im if im.ndim == 2 else im[..., 0]
        v = im[im > 0]
        lo, hi = (np.percentile(v, 2), np.percentile(v, 98)) if v.size else (0, 1)
        im = cv2.applyColorMap((np.clip((im - lo) / max(hi - lo, 1e-9), 0, 1) * 255).astype(np.uint8), cv2.COLORMAP_TURBO)
    s = 640 / max(im.shape[:2])
    if s < 1:
        im = cv2.resize(im, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    return Response(cv2.imencode(".jpg", im, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes(), media_type="image/jpeg")
