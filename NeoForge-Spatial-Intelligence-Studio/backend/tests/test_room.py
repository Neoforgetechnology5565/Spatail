import numpy as np
import pytest

from neoforge.errors import InputError, ProcessingError
from neoforge.modules.room import export as rx
from neoforge.modules.room.pipeline import run_room_pipeline
from neoforge.modules.room.pointcloud_io import load_point_cloud
from neoforge.synthetic import RECT_ROOM, synth_room


def test_rectangular_room_dimensions(rect_xyz):
    r, arrays = run_room_pipeline(rect_xyz, {})
    s = r["summary"]
    assert s["room_count"] == 1 and s["corner_count"] == 4 and s["shape"] == "rectangular"
    assert s["length"] == pytest.approx(5.2, abs=0.02)
    assert s["width"] == pytest.approx(3.8, abs=0.02)
    assert s["ceiling_height"] == pytest.approx(2.6, abs=0.02)
    assert s["area"] == pytest.approx(5.2 * 3.8, abs=0.1)
    assert abs(r["orientation"]["tilt_corrected_deg"] - 1.0) < 0.15
    assert sorted(round(w["length"], 1) for w in r["rooms"][0]["walls"]) == [3.8, 3.8, 5.2, 5.2]
    # labels exist for floor, ceiling and walls
    labs = set(arrays["cleaned_labels"].tolist())
    assert {1, 2}.issubset(labs) and any(l >= 11 for l in labs)


def test_l_shaped_room_concave(l_xyz):
    r, _ = run_room_pipeline(l_xyz, {})
    s = r["summary"]
    assert s["corner_count"] == 6 and s["shape"] == "L/complex"
    assert s["area"] == pytest.approx(23.75, abs=0.15)
    assert s["perimeter"] == pytest.approx(22.0, abs=0.15)
    assert any(c["type"] == "reflex" for c in r["rooms"][0]["corners"])


@pytest.mark.parametrize("axis", ["x", "y"])
def test_auto_up_axis(tmpdir_session, axis):
    p = tmpdir_session / f"up_{axis}.xyz"
    np.savetxt(p, synth_room(RECT_ROOM, up_axis=axis, yaw_deg=5, seed=4), fmt="%.4f")
    r, _ = run_room_pipeline(p, {})
    assert r["orientation"]["up_axis"] == axis
    assert r["summary"]["ceiling_height"] == pytest.approx(2.6, abs=0.03)


def test_units_millimetres(tmpdir_session):
    p = tmpdir_session / "mm.xyz"
    np.savetxt(p, synth_room(RECT_ROOM, seed=6) * 1000, fmt="%.2f")
    r, _ = run_room_pipeline(p, {"input_unit": "mm"})
    assert r["summary"]["length"] == pytest.approx(5.2, abs=0.02)


def test_numpy_fallback_matches(rect_xyz, monkeypatch):
    from neoforge.modules.room import pipeline

    monkeypatch.setattr(pipeline, "HAVE_O3D", False)
    r, _ = pipeline.run_room_pipeline(rect_xyz, {})
    assert r["stats"]["engine"] == "numpy-fallback"
    assert r["summary"]["length"] == pytest.approx(5.2, abs=0.03)


def test_missing_ceiling_warns(tmpdir_session):
    p = tmpdir_session / "noceil.xyz"
    np.savetxt(p, synth_room(RECT_ROOM, ceiling=False, seed=8), fmt="%.4f")
    r, _ = run_room_pipeline(p, {})
    assert r["ceiling"]["detected"] is False
    assert any("ceiling" in w.lower() for w in r["warnings"])


def test_invalid_inputs(tmpdir_session):
    bad = tmpdir_session / "bad.xyz"
    bad.write_text("hello world\nthis is not a point cloud\n")
    with pytest.raises(InputError):
        load_point_cloud(bad)
    tiny = tmpdir_session / "tiny.xyz"
    tiny.write_text("1 2 3\n4 5 6\n")
    with pytest.raises(InputError):
        load_point_cloud(tiny)
    with pytest.raises(InputError):
        load_point_cloud(tmpdir_session / "x.stl")
    rnd = tmpdir_session / "rnd.xyz"
    np.savetxt(rnd, np.random.default_rng(0).random((3000, 3)) * 0.2)
    with pytest.raises((ProcessingError, InputError)):
        run_room_pipeline(rnd, {})


def test_csv_and_header_formats(tmpdir_session):
    p = tmpdir_session / "h.csv"
    pts = synth_room(RECT_ROOM, seed=9)
    np.savetxt(p, pts, delimiter=",", header="x,y,z", comments="", fmt="%.4f")
    pc = load_point_cloud(p)
    assert len(pc.points) == len(pts)


def test_exports(l_xyz, tmp_path):
    import ezdxf

    r, a = run_room_pipeline(l_xyz, {})
    dxf = tmp_path / "p.dxf"
    rx.to_dxf(r, "mm", str(dxf))
    doc = ezdxf.readfile(dxf)
    assert not doc.audit().errors
    ents = [e.dxftype() for e in doc.modelspace()]
    assert ents.count("LWPOLYLINE") == 1 and ents.count("DIMENSION") == 6
    xs = [p[0] for p in doc.modelspace().query("LWPOLYLINE").first.get_points()]
    assert max(xs) - min(xs) == pytest.approx(6000, abs=20)  # millimetre drawing units
    assert "<svg" in rx.to_svg(r, "m") and "6.000 m" in rx.to_svg(r, "m")
    rx.to_png(r, "cm", str(tmp_path / "p.png"))
    assert (tmp_path / "p.png").stat().st_size > 5000
    csv = rx.to_csv(r, "m")
    assert "corner" in csv and "ceiling_height" in csv
    rx.to_ply(a["cleaned_pts"], a["cleaned_labels"], str(tmp_path / "c.ply"))
    assert load_point_cloud(tmp_path / "c.ply").points.shape[0] == len(a["cleaned_pts"])
