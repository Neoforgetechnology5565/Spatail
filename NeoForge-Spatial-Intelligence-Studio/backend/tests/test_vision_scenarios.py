"""Project 2 (joints) and Project 3 (screws) scenario suites + registration / feasibility / ONNX parsing / localisation tests."""
import numpy as np
import pytest

from neoforge import rgbd
from neoforge.camera import Camera
from neoforge.modules import ml_onnx
from neoforge.modules.screws.detector import detect_screws, lift_to_3d
from neoforge.suites import vision_suite as V
from neoforge.synthetic import project, wall_scene


@pytest.mark.parametrize("sc", V.JOINT_SCENARIOS, ids=[s["id"] for s in V.JOINT_SCENARIOS])
def test_joint_scenario(sc):
    r = V.run_joint_scenario(sc)
    assert r["status"] == "passed", [f"{c['name']}: {c['detail']}" for c in r["checks"] if not c["passed"]]


@pytest.mark.parametrize("sc", V.SCREW_SCENARIOS, ids=[s["id"] for s in V.SCREW_SCENARIOS])
def test_screw_scenario(sc):
    r = V.run_screw_scenario(sc)
    assert r["status"] == "passed", [f"{c['name']}: {c['detail']}" for c in r["checks"] if not c["passed"]]


def test_registration_roundtrip_exact():
    """Depth rendered from a camera 50 mm to the side, re-projected into the colour frame, must match the colour-frame depth."""
    kw = dict(joint_x=(), joint_y=(), seed=1, dropout=0, depth_noise_mm=0.0, yaw_deg=10, noise_sigma=0.1)
    _, d_col, _, c = wall_scene(**kw)
    _, d_off, _, _ = wall_scene(depth_cam_offset=(0.05, 0.0, 0.0), **kw)
    cal = rgbd.Calibration(color=rgbd.Intrinsics(c["fx"], c["fy"], c["cx"], c["cy"], c["width"], c["height"]), depth=rgbd.Intrinsics(c["fx"], c["fy"], c["cx"], c["cy"], c["width"], c["height"]), t=np.array([0.05, 0, 0.0]))
    reg = rgbd.register_depth_to_color(d_off.astype(np.float32) * 0.001, cal, (c["height"], c["width"]))
    ref = d_col.astype(np.float32) * 0.001
    m = (reg > 0) & (ref > 0)
    assert m.mean() > 0.9 and np.median(np.abs(reg[m] - ref[m])) < 0.0015


def test_calibration_parsing_orbbec_style_and_errors():
    d = {"rgbIntrinsic": {"fx": 600, "fy": 601, "cx": 640, "cy": 400, "width": 1280, "height": 800},
         "depthIntrinsic": {"fx": 500, "fy": 500, "cx": 320, "cy": 200, "width": 640, "height": 400}, "transform": {"rot": [1, 0, 0, 0, 1, 0, 0, 0, 1], "trans": [-50.0, 0, 0]}}
    cal = rgbd.parse_calibration(d)
    assert cal.color.width == 1280 and cal.depth.fx == 500 and cal.t[0] == pytest.approx(-0.05) and any("MILLIMETRES" in n for n in cal.notes)
    with pytest.raises(Exception):
        rgbd.parse_calibration({"depth": {"fx": 1}})


def test_gemini_profile_does_not_assume_alignment_or_specs():
    p = rgbd.PROFILES["orbbec_gemini_335l"]
    assert p["depth_aligned"] is False and p["depth_scale"] is None  # nothing assumed; must come from the device / calibration
    assert "pyorbbecsdk2" in rgbd.ORBBEC_SDK_NOTE


def test_feasibility_flags_infeasible_screws_at_working_range():
    f = rgbd.feasibility(900.0, [0.7, 3.0], {"screw_head": 9.0})
    assert f["rows"][0]["features"]["screw_head"]["plausible"] is True and f["rows"][1]["features"]["screw_head"]["plausible"] is False
    assert f["rows"][1]["features"]["screw_head"]["pixels"] == pytest.approx(9.0 / (3.0 / 900 * 1000))


def test_plane_localisation_recovers_screw_when_head_depth_missing():
    sc = [(0.0, 0.0)]
    bgr, depth, truth, c = wall_scene(dist=0.7, screws=sc, seed=5, yaw_deg=10, joint_x=(), joint_y=(), dropout=0)
    cam = Camera(c["fx"], c["fy"], c["cx"], c["cy"], c["width"], c["height"])
    dm = depth.astype(np.float32) * 0.001
    x, y = project(c, truth["screws"][0]["xyz_cam"])
    dm[int(y) - 7:int(y) + 8, int(x) - 7:int(x) + 8] = 0  # hole exactly at the head (specular / unmatched pixels)
    info = lift_to_3d(dm, cam, x, y, 8.0, 0.5)
    err = np.linalg.norm(np.array([info["spatial_x"], info["spatial_y"], info["spatial_z"]]) - np.array(truth["screws"][0]["xyz_cam"])) * 1000
    assert info["localization_method"] == "plane_intersection" and "head_depth_missing" in info["flags"] and err < 2.0
    assert info["localization_sigma_mm"] > 0 and 0 < info["localization_confidence"] <= 1


def test_working_range_flag_and_insufficient_depth():
    bgr, depth, truth, c = wall_scene(dist=0.7, screws=[(0, 0)], seed=5, joint_x=(), joint_y=())
    cam = Camera(c["fx"], c["fy"], c["cx"], c["cy"], c["width"], c["height"])
    x, y = project(c, truth["screws"][0]["xyz_cam"])
    info = lift_to_3d(depth.astype(np.float32) * 0.001, cam, x, y, 8.0, 0.5, 2.74, 3.66)
    assert "outside_working_range" in info["flags"]
    sparse = np.zeros_like(depth, np.float32)
    sparse[int(y) - 20:int(y) - 18, int(x) - 20:int(x) - 18] = 0.7
    info2 = lift_to_3d(sparse, cam, x, y, 8.0, 0.5)
    assert info2["coordinate_valid"] if "coordinate_valid" in info2 else info2["validity"] in ("invalid_no_depth", "valid_surround_only")
    assert info2["localization_confidence"] < 0.5


def test_onnx_yolo_output_parsing():
    # (1, 4+nc, N) YOLOv8-style tensor with two overlapping boxes for one object and one separate object
    out = np.zeros((1, 5, 100))
    out[0, :, 0] = [320, 320, 20, 20, 0.9]
    out[0, :, 1] = [322, 321, 22, 20, 0.7]  # duplicate -> removed by NMS
    out[0, :, 2] = [100, 200, 16, 16, 0.8]
    out[0, :, 3] = [500, 500, 10, 10, 0.1]  # below threshold
    res = ml_onnx.parse_yolo_output(out, 0.35, 0.45, (640, 640), (1280, 1280))
    assert len(res) == 2 and sorted(round(r[0]) for r in res) == [200, 640] and all(r[2] > 5 for r in res)
    out5 = np.zeros((1, 300, 6))  # YOLOv5/X-style (N, 5+nc)
    out5[0, 0] = [100, 100, 20, 20, 0.9, 0.9]
    out5[0, 1] = [300, 300, 20, 20, 0.2, 0.9]
    assert len(ml_onnx.parse_yolo_output(out5, 0.35, 0.45, (640, 640), (640, 640))) == 1


def test_onnx_backend_requires_model_and_reports_missing_file():
    bgr, depth, truth, c = wall_scene(dist=0.7, seed=5, joint_x=(), joint_y=())
    cam = Camera(c["fx"], c["fy"], c["cx"], c["cy"], c["width"], c["height"])
    with pytest.raises(Exception, match="ONNX"):
        detect_screws(bgr, None, cam, {"backend": "onnx"})
    with pytest.raises(Exception, match="ONNX"):
        detect_screws(bgr, None, cam, {"backend": "onnx", "onnx_model_path": "/nonexistent.onnx"})
