"""Command-line interface (no UI, no server, no database).

  python -m neoforge.cli room   cloud.npz  --unit m --out result.json [--floor-elevation 0.0] [--dxf plan.dxf]
  python -m neoforge.cli joints rgb.png depth.png --calib calib.json --out joints.json
  python -m neoforge.cli screws rgb.png depth.png --calib calib.json --out screws.json

The same algorithms are importable as plain Python functions:
  neoforge.modules.room.pipeline.run_room_pipeline(path, params) -> (result, arrays)
  neoforge.modules.joints.detector.detect_joints(bgr, depth_m, camera, params)
  neoforge.modules.screws.detector.detect_screws(bgr, depth_m, camera, params)
"""
from __future__ import annotations

import argparse
import json
import sys

from .utils import jsonable


def _cam_and_depth(a):
    import cv2

    from .camera import Camera, depth_to_metres, load_depth_raw, load_image_bgr
    from . import rgbd

    bgr = load_image_bgr(a.rgb)
    h, w = bgr.shape[:2]
    cfg = {"fx": 0, "fy": 0, "cx": 0, "cy": 0, "hfov_deg": 70.0, "calib_width": 0, "calib_height": 0}
    cal = None
    if a.calib:
        cal = rgbd.parse_calibration(json.load(open(a.calib)))
        c = cal.color
        cfg.update(fx=c.fx, fy=c.fy, cx=c.cx, cy=c.cy, calib_width=c.width, calib_height=c.height)
    cam = Camera.from_settings(cfg, w, h)
    depth = None
    if a.depth:
        raw, _ = load_depth_raw(a.depth)
        depth = depth_to_metres(raw, a.depth_scale, 0.05, 100.0)
        if not a.aligned:
            if cal is None or cal.depth is None:
                sys.exit("--no-aligned needs --calib with depth intrinsics and extrinsics")
            depth = rgbd.register_depth_to_color(depth, cal, (h, w))
        elif depth.shape != (h, w):
            depth = cv2.resize(depth, (w, h), interpolation=cv2.INTER_NEAREST)
    return bgr, depth, cam


def main(argv=None):
    ap = argparse.ArgumentParser(prog="neoforge.cli", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("room")
    r.add_argument("cloud")
    r.add_argument("--unit", default="m", choices=["m", "cm", "mm", "ft", "in"])
    r.add_argument("--floor-elevation", type=float)
    r.add_argument("--room-height", type=float)
    r.add_argument("--out", default="room_result.json")
    r.add_argument("--consistency", type=int, default=0, help="re-run N times with different seeds; exit code 3 if the layout is not stable")
    r.add_argument("--dxf")
    r.add_argument("--pdf")
    for name in ("joints", "screws"):
        p = sub.add_parser(name)
        p.add_argument("rgb")
        p.add_argument("depth", nargs="?")
        p.add_argument("--calib")
        p.add_argument("--depth-scale", type=float, default=0.001)
        p.add_argument("--no-aligned", dest="aligned", action="store_false")
        p.add_argument("--out", default=f"{name}_result.json")
    a = ap.parse_args(argv)
    if a.cmd == "room":
        from .modules.room import export as rx
        from .modules.room.pipeline import run_room_pipeline

        params = {"input_unit": a.unit, "floor_elevation": a.floor_elevation, "ceiling_height_user": a.room_height, "consistency_runs": a.consistency}
        res, _ = run_room_pipeline(a.cloud, params)
        doc = rx.to_json_v2(jsonable(res), {"name": "cli"}, {"id": "cli"}, "m")
        json.dump(jsonable(doc), open(a.out, "w"), indent=2, allow_nan=False)
        if a.dxf:
            rx.to_dxf(res, "mm", a.dxf)
        if a.pdf:
            rx.to_pdf(res, "mm", a.pdf, "cli", "cli")
        s = res["summary"]
        print(f"room {s['length']:.3f} x {s['width']:.3f} m, ceiling {s['ceiling_height']:.3f} m "
              f"({'measured' if s['ceiling_height_measured'] else 'ESTIMATED'}), {s['wall_count']} walls -> {a.out}")
        if res.get("consistency"):
            c = res["consistency"]
            print(f"consistency over {c['runs']} runs: {c['decision']}  (walls {c['wall_counts']}, perimeter spread {c['perimeter_spread_mm']:.0f} mm)")
            for x in c["reasons"]:
                print("  -", x)
            if not c["accepted"]:
                sys.exit(3)
    else:
        bgr, depth, cam = _cam_and_depth(a)
        if a.cmd == "joints":
            from .modules.joints.detector import detect_joints

            out = detect_joints(bgr, depth, cam, {})
            res = {"joints": out["joints"], "uncertain_joints": out["uncertain"], "camera": cam.describe()}
            n = len(out["joints"])
        else:
            from .modules.screws.detector import detect_screws

            out = detect_screws(bgr, depth, cam, {})
            res = {"detections": out["detections"], "camera": cam.describe()}
            n = len(out["detections"])
        json.dump(jsonable(res), open(a.out, "w"), indent=2, allow_nan=False)
        print(f"{a.cmd}: {n} detections -> {a.out}")


if __name__ == "__main__":
    main()
