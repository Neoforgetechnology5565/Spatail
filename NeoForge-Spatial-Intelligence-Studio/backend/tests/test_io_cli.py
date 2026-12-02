import json

import numpy as np
import pytest

from neoforge import cli
from neoforge.errors import InputError
from neoforge.modules.room.pointcloud_io import load_point_cloud
from neoforge.synthetic import RECT_ROOM, synth_scene


@pytest.fixture(scope="module")
def pts():
    return synth_scene(RECT_ROOM, yaw_deg=7, seed=2)[0]


def test_npz_npy_and_bin_formats(pts, tmp_path):
    np.savez(tmp_path / "a.npz", points=pts)
    np.savez(tmp_path / "b.npz", arr_0=np.c_[pts, np.ones(len(pts))])  # XYZI, unnamed key
    np.save(tmp_path / "c.npy", pts)
    np.c_[pts, np.ones(len(pts))].astype("<f4").tofile(tmp_path / "d.bin")  # XYZI float32
    pts.astype("<f4").tofile(tmp_path / "e.bin")  # XYZ float32
    for n in ("a.npz", "b.npz", "c.npy", "d.bin", "e.bin"):
        pc = load_point_cloud(tmp_path / n)
        assert len(pc.points) == len(pts) and np.allclose(pc.points, pts, atol=1e-3), n
    np.savez(tmp_path / "bad.npz", x=np.zeros((5, 2)))
    with pytest.raises(InputError, match="No"):
        load_point_cloud(tmp_path / "bad.npz")


def test_cli_room_without_ui(pts, tmp_path, capsys):
    np.savez(tmp_path / "r.npz", points=pts)
    cli.main(["room", str(tmp_path / "r.npz"), "--out", str(tmp_path / "o.json"), "--dxf", str(tmp_path / "p.dxf"), "--pdf", str(tmp_path / "p.pdf")])
    doc = json.loads((tmp_path / "o.json").read_text())
    assert doc["schema_version"] == "2.0" and abs(doc["room_geometry"][0]["length_m"] - 5.2) < 0.02
    assert (tmp_path / "p.dxf").exists() and (tmp_path / "p.pdf").read_bytes()[:4] == b"%PDF"
