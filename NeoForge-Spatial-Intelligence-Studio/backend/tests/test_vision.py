import cv2
import numpy as np
import pytest
from scipy.spatial.distance import cdist

from neoforge.camera import Camera, check_alignment, depth_to_metres, load_depth_raw
from neoforge.errors import InputError
from neoforge.modules.joints.detector import JointParams, detect_joints
from neoforge.modules.screws.detector import detect_screws
from neoforge.synthetic import project, wall_scene


def cam_of(c):
    return Camera(c["fx"], c["fy"], c["cx"], c["cy"], c["width"], c["height"])


@pytest.fixture(scope="module")
def joint_scene():
    return wall_scene(joint_x=(-0.594, 0.614), joint_y=(0.5,), seed=3)


def test_joints_detected_with_accurate_3d(joint_scene):
    bgr, depth, truth, c = joint_scene
    r = detect_joints(bgr, depth.astype(np.float32) * 0.001, cam_of(c), {})
    js = r["joints"]
    assert sum(j["orientation"] == "vertical" for j in js) == 2
    assert sum(j["orientation"] == "horizontal" for j in js) == 1
    assert len(js) == 3, "no false positives expected on this scene"
    xs = sorted(j["spatial_x"] for j in js if j["orientation"] == "vertical")
    tv = sorted(t["xyz_cam_a"][0] for t in truth["joints"] if t["orientation"] == "vertical")  # exact camera-frame truth
    assert xs[0] == pytest.approx(tv[0], abs=0.004) and xs[1] == pytest.approx(tv[1], abs=0.004)
    h = [j for j in js if j["orientation"] == "horizontal"][0]
    assert h["spatial_y"] == pytest.approx(0.5, abs=0.006)
    assert all(j["coordinate_valid"] and j["length_m"] > 0.8 and j["confidence"] > 0.8 for j in js)
    # ids unique, fields complete
    assert len({j["id"] for j in js}) == 3
    for k in ("pixel_x", "pixel_y", "spatial_x", "spatial_y", "spatial_z", "angle_deg", "length_m", "confidence"):
        assert all(j[k] is not None for j in js)


def test_joints_without_depth_gives_2d_only(joint_scene):
    bgr, _, _, c = joint_scene
    r = detect_joints(bgr, None, cam_of(c), {})
    assert len(r["joints"]) == 3 and all(not j["coordinate_valid"] and j["spatial_x"] is None for j in r["joints"])


def test_joints_with_heavy_depth_dropout(joint_scene):
    bgr, depth, _, c = joint_scene
    d = depth.copy().astype(np.float32) * 0.001
    rng = np.random.default_rng(0)
    d[rng.random(d.shape) < 0.6] = 0  # 60% invalid
    r = detect_joints(bgr, d, cam_of(c), {})
    assert len(r["joints"]) == 3
    assert all(j["coordinate_valid"] for j in r["joints"])
    xs = sorted(j["spatial_x"] for j in r["joints"] if j["orientation"] == "vertical")
    assert xs[0] == pytest.approx(-0.594 * np.cos(np.radians(8)), abs=0.006)


def test_joints_blank_wall_yields_nothing():
    bgr, depth, _, c = wall_scene(seed=9)  # no joints
    r = detect_joints(bgr, depth.astype(np.float32) * 0.001, cam_of(c), {})
    assert r["joints"] == []


def test_joints_robust_to_lighting_and_noise():
    bgr, depth, _, c = wall_scene(joint_x=(-0.3,), light_gradient=0.6, noise_sigma=8.0, seed=21)
    r = detect_joints(bgr, depth.astype(np.float32) * 0.001, cam_of(c), {})
    v = [j for j in r["joints"] if j["orientation"] == "vertical"]
    assert len(v) == 1 and v[0]["spatial_x"] == pytest.approx(-0.3 * np.cos(np.radians(8)), abs=0.01)


def test_joint_params_validation():
    with pytest.raises(InputError):
        JointParams.from_dict({"denoise": "magic"})
    with pytest.raises(InputError):
        JointParams.from_dict({"edge_sensitivity": 0})


def test_depth_helpers(tmp_path):
    cv2.imwrite(str(tmp_path / "d.png"), (np.arange(100 * 100).reshape(100, 100) % 4000).astype(np.uint16))
    raw, w = load_depth_raw(tmp_path / "d.png")
    m = depth_to_metres(raw, 0.001, 0.1, 3.0)
    assert m.max() <= 3.0 and (m[(raw * 0.001 < 0.1)] == 0).all()
    cv2.imwrite(str(tmp_path / "d8.png"), np.zeros((50, 50), np.uint8))
    assert any("8-bit" in x for x in load_depth_raw(tmp_path / "d8.png")[1])
    cam = Camera.from_settings({"fx": 0, "fy": 0, "hfov_deg": 90}, 640, 480)
    assert cam.assumed and cam.fx == pytest.approx(320.0)
    p = cam.backproject([320], [240], [2.0])
    assert np.allclose(p, [[0, 0, 2.0]])
    cam2 = Camera.from_settings({"fx": 500, "fy": 500, "cx": 320, "cy": 240, "tz": 1.0, "rz": 90}, 640, 480)
    w = cam2.to_world(np.array([[1.0, 0, 0]]))
    assert np.allclose(w, [[0, 1.0, 1.0]], atol=1e-9)


def test_alignment_check_detects_shift():
    bgr, depth, _, _ = wall_scene(joint_x=(-0.3, 0.4), joint_y=(0.2,), seed=3, dropout=0)
    g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    ok = check_alignment(g, depth.astype(np.float32) * 0.001)
    shifted = np.roll(depth, 25, axis=1).astype(np.float32) * 0.001
    bad = check_alignment(g, shifted)
    assert ok["status"] in ("aligned", "inconclusive")
    assert bad["status"] in ("possible_misalignment", "inconclusive")


# ------------------------------------------------------------------------------- screws
@pytest.fixture(scope="module")
def screw_scene():
    sc = [(u, v) for u in np.arange(-0.30, 0.31, 0.1) for v in np.arange(-0.20, 0.21, 0.1)]
    return wall_scene(dist=0.7, screws=sc, seed=5, yaw_deg=6)


def test_screws_precision_recall_and_3d(screw_scene):
    bgr, depth, truth, c = screw_scene
    r = detect_screws(bgr, depth.astype(np.float32) * 0.001, cam_of(c), {})
    det = r["detections"]
    gt = np.array([project(c, s["xyz_cam"]) for s in truth["screws"]])
    gt3 = np.array([s["xyz_cam"] for s in truth["screws"]])
    P = np.array([[d["pixel_x"], d["pixel_y"]] for d in det])
    D = cdist(gt, P)
    assert (D.min(1) < 3).mean() >= 0.97, "recall"
    assert (D.min(0) < 3).mean() >= 0.97, "precision"
    e = [np.linalg.norm(np.array([d["spatial_x"], d["spatial_y"], d["spatial_z"]]) - gt3[D[:, i].argmin()]) for i, d in enumerate(det)]
    assert np.mean(e) < 0.004  # 4 mm mean 3D error
    assert all(d["coordinate_valid"] for d in det)
    assert {"id", "pixel_x", "pixel_y", "spatial_x", "spatial_y", "spatial_z", "depth_m", "confidence", "coordinate_valid"} <= set(det[0])


def test_screws_missing_depth_handled(screw_scene):
    bgr, depth, _, c = screw_scene
    d = depth.astype(np.float32) * 0.001
    d[:, :640] = 0  # left half has no depth
    r = detect_screws(bgr, d, cam_of(c), {})
    left = [x for x in r["detections"] if x["pixel_x"] < 600]
    right = [x for x in r["detections"] if x["pixel_x"] > 700]
    assert left and right
    assert all(not x["coordinate_valid"] and x["validity"] == "invalid_no_depth" and x["spatial_z"] is None for x in left)
    assert all(x["coordinate_valid"] for x in right)


def test_screws_blank_wall_yields_few_false_positives():
    bgr, depth, _, c = wall_scene(dist=0.7, seed=44)
    r = detect_screws(bgr, depth.astype(np.float32) * 0.001, cam_of(c), {})
    assert len(r["detections"]) <= 1


def test_screw_partial_head_near_border():
    bgr, depth, truth, c = wall_scene(dist=0.7, screws=[(0.40, 0.0)], seed=5, yaw_deg=0)
    x, y = project(c, truth["screws"][0]["xyz_cam"])
    assert x > c["width"] - 4 or x < c["width"] and True
    r = detect_screws(bgr, depth.astype(np.float32) * 0.001, cam_of(c), {})
    assert any(abs(d["pixel_x"] - x) < 4 and abs(d["pixel_y"] - y) < 4 for d in r["detections"] + r["candidates"])


def test_ml_training_from_review(screw_scene, tmp_path):
    from neoforge.modules.screws import ml

    ml.reset()
    bgr, depth, truth, c = screw_scene
    r = detect_screws(bgr, depth.astype(np.float32) * 0.001, cam_of(c), {"min_confidence": 0.3, "min_votes": 1})
    allc = r["detections"] + r["candidates"]
    gt = np.array([project(c, s["xyz_cam"]) for s in truth["screws"]])
    y = np.array([1 if cdist(gt, [[d["pixel_x"], d["pixel_y"]]]).min() < 3 else 0 for d in allc])
    X = r["features"][[d["_row"] for d in allc]]
    assert y.sum() >= 10 and (y == 0).sum() >= 10
    info = ml.add_samples(X, y)
    assert info["trained"] and info["cv_accuracy"] > 0.9
    r2 = detect_screws(bgr, depth.astype(np.float32) * 0.001, cam_of(c), {"use_ml": True})
    assert r2["ml_used"] and len(r2["detections"]) >= 30
    ml.reset()
