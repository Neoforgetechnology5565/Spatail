"""Optional machine-learning back-ends (ONNX via OpenCV DNN - no extra dependency, no AGPL code).

EXPERIMENTAL: the parsing code is unit-tested on synthetic network outputs; it has NOT been run against a trained model shipped with this
product (none is shipped). Train your own model (e.g. YOLOX - Apache-2.0 - or any detector/segmenter you are licensed to use), export to ONNX
and give its path in the parameters.  Ultralytics YOLO is AGPL-3.0 and is intentionally not a dependency.
"""
from __future__ import annotations

import functools

import cv2
import numpy as np

from ..errors import InputError


@functools.lru_cache(maxsize=4)
def _net(path: str):
    try:
        return cv2.dnn.readNetFromONNX(path)
    except cv2.error as exc:  # noqa: BLE001
        raise InputError(f"Could not load ONNX model '{path}': {exc}") from exc


def parse_yolo_output(out: np.ndarray, conf_thr: float, nms_thr: float, input_size: tuple[int, int], orig_size: tuple[int, int], class_id: int = 0):
    """Decode a YOLO-style detection tensor -> [(cx, cy, radius_px, score)] in original-image pixels.
    Supports (1, 4+nc, N) [YOLOv8 style: cx,cy,w,h,class scores] and (1, N, 5+nc) [YOLOv5/X style: cx,cy,w,h,obj,class scores]."""
    o = np.asarray(out)
    if o.ndim == 3:
        o = o[0]
    if o.shape[0] < o.shape[1] and o.shape[0] <= 128:  # (4+nc, N) -> (N, 4+nc)
        o = o.T
        scores = o[:, 4 + class_id]
    else:
        scores = o[:, 4] * o[:, 5 + class_id] if o.shape[1] > 5 + class_id else o[:, 4]
    keep = scores >= conf_thr
    if not keep.any():
        return []
    b, sc = o[keep, :4], scores[keep]
    sx, sy = orig_size[0] / input_size[0], orig_size[1] / input_size[1]
    boxes = np.stack([(b[:, 0] - b[:, 2] / 2) * sx, (b[:, 1] - b[:, 3] / 2) * sy, b[:, 2] * sx, b[:, 3] * sy], 1)
    idx = cv2.dnn.NMSBoxes(boxes.tolist(), sc.tolist(), conf_thr, nms_thr)
    res = []
    for i in np.array(idx).reshape(-1):
        x, y, w, h = boxes[i]
        res.append((float(x + w / 2), float(y + h / 2), float((w + h) / 4), float(sc[i])))
    return res


def detect_objects(path: str, bgr: np.ndarray, input_size=(640, 640), conf_thr=0.25, nms_thr=0.45, class_id=0):
    net = _net(path)
    blob = cv2.dnn.blobFromImage(bgr, 1 / 255.0, input_size, swapRB=True, crop=False)
    net.setInput(blob)
    out = net.forward()
    return parse_yolo_output(out, conf_thr, nms_thr, input_size, (bgr.shape[1], bgr.shape[0]), class_id)


def segmentation_probability(path: str, bgr: np.ndarray, input_size=(512, 512)):
    """Run a segmentation ONNX model (single-channel probability / logit map) and return a HxW map in [0,1]."""
    net = _net(path)
    blob = cv2.dnn.blobFromImage(bgr, 1 / 255.0, input_size, swapRB=True, crop=False)
    net.setInput(blob)
    out = np.squeeze(net.forward())
    if out.ndim != 2:
        return None
    if out.min() < 0 or out.max() > 1:
        out = 1 / (1 + np.exp(-out))
    return cv2.resize(out.astype(np.float32), (bgr.shape[1], bgr.shape[0]), interpolation=cv2.INTER_LINEAR)
