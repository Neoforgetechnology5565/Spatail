"""CSV / JSON / report exports shared by the joint and screw modules."""
from __future__ import annotations

import base64
import csv
import io
import json

from ..reports import build_report, kv, table
from ..units import DECIMALS, TO_METRES


def _u(v, unit):
    return None if v is None else round(v / TO_METRES[unit], DECIMALS.get(unit, 3) + 2)


def joints_csv(result: dict, unit: str) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["joint_id", "orientation", "pixel_x", "pixel_y", f"spatial_x_{unit}", f"spatial_y_{unit}", f"spatial_z_{unit}",
                "angle_deg", "tilt_from_axis_deg", f"length_{unit}", "length_px", "confidence", "coordinate_valid", "valid_depth_fraction",
                "start_px_x", "start_px_y", "end_px_x", "end_px_y"])
    for j in result["joints"]:
        w.writerow([j["id"], j["orientation"], round(j["pixel_x"], 2), round(j["pixel_y"], 2), _u(j["spatial_x"], unit),
                    _u(j["spatial_y"], unit), _u(j["spatial_z"], unit), round(j["angle_deg"], 2), j["tilt_deg"], _u(j["length_m"], unit),
                    round(j["length_px"], 1), j["confidence"], j["coordinate_valid"], j["valid_depth_fraction"],
                    round(j["start_px"][0], 1), round(j["start_px"][1], 1), round(j["end_px"][0], 1), round(j["end_px"][1], 1)])
    return buf.getvalue()


def screws_csv(result: dict, unit: str, review: dict | None = None) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["screw_id", "pixel_x", "pixel_y", "radius_px", f"spatial_x_{unit}", f"spatial_y_{unit}", f"spatial_z_{unit}",
                f"depth_{unit}", "confidence", "coordinate_valid", "validity", "partially_visible", "votes", "review"])
    for d in result["detections"]:
        w.writerow([d["id"], round(d["pixel_x"], 2), round(d["pixel_y"], 2), round(d["radius_px"], 2), _u(d["spatial_x"], unit),
                    _u(d["spatial_y"], unit), _u(d["spatial_z"], unit), _u(d.get("depth_m"), unit), d["confidence"],
                    d["coordinate_valid"], d["validity"], d["partial"], d["votes"], (review or {}).get(d["id"], "")])
    return buf.getvalue()


def _slim(result: dict) -> dict:
    return json.loads(json.dumps({k: v for k, v in result.items() if k != "maps"}, default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o)))


def to_json(result: dict) -> str:
    return json.dumps(_slim(result), indent=2)


def detection_report(module: str, result: dict, unit: str, overlay_png: str | None, job_name: str) -> str:
    s = result["summary"]
    secs = [("Summary", kv(list(s.items())))]
    cam = result["camera"]
    secs.append(("Camera / calibration", kv([(k, v) for k, v in cam.items()])))
    if overlay_png:
        secs.append(("Annotated result", f"<img src='data:image/png;base64,{base64.b64encode(open(overlay_png, 'rb').read()).decode()}'/>"))
    if module == "joints":
        secs.append(("Detected joints", table(
            ["ID", "Orientation", "Pixel (x,y)", f"X ({unit})", f"Y ({unit})", f"Z ({unit})", "Length", "Angle°", "Quality"],
            [[j["id"], j["orientation"], f"{j['pixel_x']:.1f}, {j['pixel_y']:.1f}", _u(j["spatial_x"], unit), _u(j["spatial_y"], unit),
              _u(j["spatial_z"], unit), _u(j["length_m"], unit), round(j["angle_deg"], 2), j["confidence"]] for j in result["joints"]])))
    else:
        secs.append(("Detected screw heads", table(
            ["ID", "Pixel (x,y)", "Radius px", f"X ({unit})", f"Y ({unit})", f"Z ({unit})", "Confidence", "Depth validity"],
            [[d["id"], f"{d['pixel_x']:.1f}, {d['pixel_y']:.1f}", round(d["radius_px"], 1), _u(d["spatial_x"], unit), _u(d["spatial_y"], unit),
              _u(d["spatial_z"], unit), d["confidence"], d["validity"]] for d in result["detections"]])))
    secs.append(("Parameters", kv(list(result["params"].items()))))
    secs.append(("Notes", "<div class='note'>Confidence / quality scores are heuristic indicators computed from image evidence. "
                          "They are not probabilities or measured accuracy. Measured accuracy requires reference data (Validation Center).</div>"))
    return build_report(f"{'Drywall Joint' if module == 'joints' else 'Screw Head'} Detection Report - {job_name}", result["inputs"]["rgb"], secs, result["warnings"])
