#!/usr/bin/env python3
"""Regenerate the bundled SYNTHETIC sample datasets (with exact ground truth).

These samples are simulated scans / renders. They exist so you can try every workflow immediately and so the test-suite can
verify the algorithms against known geometry. They are NOT real sensor data - validate on your own scans before relying on results.
"""
import json
import sys
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "backend"))
from neoforge.synthetic import DIAG_ROOM, L_ROOM, RECT_ROOM, project, synth_room, synth_scene, wall_scene  # noqa: E402


def write_ply(path, pts):
    import open3d as o3d

    pc = o3d.geometry.PointCloud(o3d.utility.Vector3dVector(pts))
    o3d.io.write_point_cloud(str(path), pc)


def write_las(path, pts):
    import laspy

    hdr = laspy.LasHeader(point_format=3, version="1.2")
    hdr.scales = [0.001] * 3
    hdr.offsets = pts.min(0)
    las = laspy.LasData(hdr)
    las.x, las.y, las.z = pts[:, 0], pts[:, 1], pts[:, 2]
    las.write(str(path))


def main():
    (HERE / "room").mkdir(exist_ok=True)
    (HERE / "joints").mkdir(exist_ok=True)
    (HERE / "screws").mkdir(exist_ok=True)
    manifest = []

    # ---- rooms ---------------------------------------------------------------------------------------
    pts = synth_room(RECT_ROOM, height=2.6, yaw_deg=17, tilt_deg=1.0, seed=11)
    np.savetxt(HERE / "room/room_rectangular.xyz", pts, fmt="%.4f")
    (HERE / "room/room_rectangular_reference.csv").write_text(
        "name,value,unit\nroom_length,5.2,m\nroom_width,3.8,m\nceiling_height,2.6,m\narea,19.76,m\n")
    manifest.append({"name": "room_rectangular", "module": "room", "title": "Rectangular office · XYZ",
                     "description": "5.2 m x 3.8 m room, 2.6 m ceiling, yawed 17 deg and tilted 1 deg, with door opening, furniture and stray outlier points.",
                     "files": {"pointcloud": "room/room_rectangular.xyz", "reference": "room/room_rectangular_reference.csv"}})

    pts = synth_room(L_ROOM, height=2.8, yaw_deg=-25, seed=12, offset=(10, 4, 0))
    write_ply(HERE / "room/room_L_shaped.ply", pts)
    (HERE / "room/room_L_shaped_reference.csv").write_text("name,value,unit\nceiling_height,2.8,m\narea,23.75,m\nperimeter,22.0,m\n")
    manifest.append({"name": "room_L_shaped", "module": "room", "title": "L-shaped room · PLY",
                     "description": "Concave L-shaped floor plan (23.75 m2, 2.8 m ceiling) rotated -25 deg: tests concave corners and non-axis-aligned scans.",
                     "files": {"pointcloud": "room/room_L_shaped.ply", "reference": "room/room_L_shaped_reference.csv"}})

    pts = synth_room([(0, 0), (4.4, 0), (4.4, 3.1), (0, 3.1)], height=2.4, yaw_deg=40, up_axis="y", seed=13, offset=(120.0, 5.0, 33.0))
    write_las(HERE / "room/room_small_yup.las", pts)
    (HERE / "room/room_small_yup_reference.csv").write_text("name,value,unit\nroom_length,4.4,m\nroom_width,3.1,m\nceiling_height,2.4,m\n")
    manifest.append({"name": "room_small_yup", "module": "room", "title": "Small Y-up room · LAS",
                     "description": "4.4 m x 3.1 m room stored with Y as the up axis in a LAS file with large georeference offsets; exercises auto up-axis detection.",
                     "files": {"pointcloud": "room/room_small_yup.las", "reference": "room/room_small_yup_reference.csv"}})

    # ---- hard room conditions (furniture + occlusion + diagonal wall + missing floor, and an interior partition)
    furn = [(1.6, 3.9, 1.8, 0.9, 0.75), (4.6, 0.9, 1.0, 1.0, 0.5), (0.35, 2.2, 0.6, 1.8, 2.15), (2.8, 2.4, 0.9, 0.9, 0.8)]
    pts, tr = synth_scene(DIAG_ROOM, height=2.6, furniture=furn, floor=False, scanner=[(2.5, 3.0, 1.2), (4.0, 1.5, 1.2)], yaw_deg=21, seed=21, offset=(12.0, 7.0, 101.3))
    np.savetxt(HERE / "room/room_hard_diagonal_nofloor.xyz", pts, fmt="%.4f")
    (HERE / "room/room_hard_diagonal_nofloor_reference.csv").write_text("name,value,unit\narea,28.0,m\nperimeter,20.828,m\nceiling_height,2.6,m\n")
    manifest.append({"name": "room_hard_diagonal_nofloor", "module": "room", "title": "Hard case: diagonal + furnished + no floor",
                     "description": "Pentagon with a 45 deg diagonal wall (28 m2), four furniture pieces incl. a 2.15 m wardrobe, NO floor returns, two scanner stations, floor offset 101.3 m. Ceiling height must be reported as ESTIMATED.",
                     "files": {"pointcloud": "room/room_hard_diagonal_nofloor.xyz", "reference": "room/room_hard_diagonal_nofloor_reference.csv"}})
    pts, tr = synth_scene([(0, 0), (7, 0), (7, 4), (3.5, 4), (3.5, 6.5), (0, 6.5)], height=2.6, partitions=[((2.0, 0), (2.0, 2.5))], scanner=[(1.0, 4.0, 1.2), (5.0, 1.0, 1.2), (3.0, 1.0, 1.2)], yaw_deg=-17, seed=22)
    write_ply(HERE / "room/room_internal_partition.ply", pts)
    (HERE / "room/room_internal_partition_reference.csv").write_text(f"name,value,unit\narea,{tr['area']:.3f},m\nceiling_height,2.6,m\n")
    manifest.append({"name": "room_internal_partition", "module": "room", "title": "L-shaped room with interior partition",
                     "description": "Concave L outline (reflex corner) with a 2.5 m full-height interior partition; shows interior wall + internal junction detection.",
                     "files": {"pointcloud": "room/room_internal_partition.ply", "reference": "room/room_internal_partition_reference.csv"}})

    # ---- drywall joints -----------------------------------------------------------------------------------
    jx, jy = (-0.594, 0.614), (0.5,)
    bgr, depth, truth, cam = wall_scene(joint_x=jx, joint_y=jy, seed=3)
    cv2.imwrite(str(HERE / "joints/wall_rgb.png"), bgr)
    cv2.imwrite(str(HERE / "joints/wall_depth.png"), depth)
    ref = ["id,x,y,z,unit"]
    for i, j in enumerate(truth["joints"], 1):
        a, b = np.array(j["xyz_cam_a"]), np.array(j["xyz_cam_b"])
        m = (a + b) / 2
        ref.append(f"JR{i},{m[0]:.4f},{m[1]:.4f},{m[2]:.4f},m")
    (HERE / "joints/wall_reference.csv").write_text("\n".join(ref) + "\n")
    manifest.append({"name": "drywall_joints", "module": "joints", "title": "Wall with 3 joints · RGB-D",
                     "description": "Simulated 1280x960 RGB + 16-bit depth (mm) of a wall with 2 vertical and 1 horizontal joint, uneven lighting, sensor noise and depth dropouts. Reference = true 3D mid-point of each joint (camera frame).",
                     "files": {"rgb": "joints/wall_rgb.png", "depth": "joints/wall_depth.png", "reference": "joints/wall_reference.csv"},
                     "calibration": {k: round(float(cam[k]), 4) for k in ("fx", "fy", "cx", "cy")} | {"depth_scale": 0.001, "working_min_m": 1.0, "working_max_m": 2.5}})

    # ---- screws -------------------------------------------------------------------------------------
    sc = [(u, v) for u in np.arange(-0.30, 0.31, 0.1) for v in np.arange(-0.20, 0.21, 0.1)]
    bgr, depth, truth, cam = wall_scene(dist=0.7, screws=sc, seed=5, yaw_deg=6)
    cv2.imwrite(str(HERE / "screws/screws_rgb.png"), bgr)
    cv2.imwrite(str(HERE / "screws/screws_depth.png"), depth)
    ref = ["id,x,y,z,unit"] + [f"SR{i},{s['xyz_cam'][0]:.4f},{s['xyz_cam'][1]:.4f},{s['xyz_cam'][2]:.4f},m" for i, s in enumerate(truth["screws"], 1)]
    (HERE / "screws/screws_reference.csv").write_text("\n".join(ref) + "\n")
    manifest.append({"name": "drywall_screws", "module": "screws", "title": "Screw grid (35) · RGB-D",
                     "description": "Simulated close-up (0.7 m) with a 7 x 5 grid of 35 recessed screw heads, noise, mottled drywall texture and depth dropouts. Reference = true 3D head positions (camera frame).",
                     "files": {"rgb": "screws/screws_rgb.png", "depth": "screws/screws_depth.png", "reference": "screws/screws_reference.csv"},
                     "calibration": {k: round(float(cam[k]), 4) for k in ("fx", "fy", "cx", "cy")} | {"depth_scale": 0.001, "working_min_m": 0.4, "working_max_m": 1.2}})
    (HERE / "manifest.json").write_text(json.dumps(manifest, indent=2))
    print("samples written:", [m["name"] for m in manifest])


if __name__ == "__main__":
    main()
