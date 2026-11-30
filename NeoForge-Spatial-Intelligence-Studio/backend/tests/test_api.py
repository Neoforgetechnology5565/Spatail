import base64
import io
import json
import zipfile

import ezdxf
import numpy as np
import pytest


def up(client, path, kind="auto", project_id="", name=None):
    with open(path, "rb") as f:
        return client.post("/api/datasets", files={"file": (name or path.name, f)}, data={"kind": kind, "project_id": project_id})


def test_health_and_system(client):
    assert client.get("/api/health").json()["status"] == "ok"
    s = client.get("/api/system").json()
    assert s["libs"]["open3d"] and "opencv" in s["libs"]


def test_project_crud_and_settings(client):
    p = client.post("/api/projects", json={"name": "  Site A ", "module": "room", "description": "d"}).json()
    assert p["name"] == "Site A"
    assert client.post("/api/projects", json={"name": "", "module": "room"}).status_code == 422
    assert client.post("/api/projects", json={"name": "x", "module": "bogus"}).status_code == 422
    client.patch(f"/api/projects/{p['id']}", json={"name": "Site B", "config": {"saved_configs": [{"name": "c1", "module": "room", "params": {"voxel_size": 0.05}}]}})
    g = client.get(f"/api/projects/{p['id']}").json()
    assert g["name"] == "Site B" and g["config"]["saved_configs"][0]["name"] == "c1"
    s = client.put("/api/settings", json={"units": "cm", "room": {"voxel_size": 0.04}}).json()["settings"]
    assert s["units"] == "cm" and s["room"]["voxel_size"] == 0.04 and s["room"]["sor_neighbors"] == 20
    assert client.put("/api/settings", json={"units": "parsec"}).status_code == 422
    client.post("/api/settings/reset")
    assert client.get("/api/settings").json()["settings"]["units"] == "m"
    assert client.delete(f"/api/projects/{p['id']}").json()["ok"]
    assert client.get(f"/api/projects/{p['id']}").status_code == 404


def test_room_workflow_end_to_end(client, rect_xyz, tmp_path):
    pid = client.post("/api/projects", json={"name": "Room test", "module": "room"}).json()["id"]
    ds = up(client, rect_xyz, project_id=pid).json()
    assert ds["kind"] == "pointcloud" and ds["meta"]["point_count"] > 50000 and len(ds["meta"]["bbox_size"]) == 3
    prev = client.get(f"/api/datasets/{ds['id']}/preview").json()
    assert prev["count"] > 1000 and len(base64.b64decode(prev["positions"])) == prev["count"] * 12
    job = client.post("/api/room/process", json={"dataset_id": ds["id"], "params": {"voxel_size": 0.03}}).json()
    assert job["status"] == "succeeded", job
    sm = job["result"]["summary"]
    assert sm["length"] == pytest.approx(5.2, abs=0.02) and sm["ceiling_height"] == pytest.approx(2.6, abs=0.02)
    for view in ("original", "cleaned"):
        c = client.get(f"/api/jobs/{job['id']}/cloud?view={view}").json()
        assert c["count"] > 1000
    assert "labels" in client.get(f"/api/jobs/{job['id']}/cloud?view=cleaned").json()
    # exports
    files = {}
    for fmt in ("dxf", "svg", "png", "csv", "json", "assessment", "pdf", "ply", "report"):
        r = client.post(f"/api/jobs/{job['id']}/export", json={"format": fmt, "unit": "mm"})
        assert r.status_code == 200, (fmt, r.text)
        dl = client.get(f"/api/exports/{r.json()['id']}/download")
        assert dl.status_code == 200 and len(dl.content) > 100
        files[fmt] = dl.content
    assert files["dxf"][:3] == b"  0" or b"SECTION" in files["dxf"][:200]
    assert files["png"][:4] == b"\x89PNG" and files["ply"][:3] == b"ply" and files["pdf"][:5] == b"%PDF-"
    doc = json.loads(files["json"])
    assert doc["schema_version"] == "2.0" and doc["accuracy_target"]["status"] == "not_validated" and len(doc["walls"]) == 4
    assert json.loads(files["assessment"])["technical_assessment"]["recommendations"]
    (tmp_path / "x.dxf").write_bytes(files["dxf"])
    assert not ezdxf.readfile(tmp_path / "x.dxf").audit().errors
    assert client.post(f"/api/jobs/{job['id']}/export", json={"format": "exe"}).status_code == 422
    assert len(client.get(f"/api/exports?project_id={pid}").json()) == 9
    # validation: manual + csv references
    q = client.get(f"/api/jobs/{job['id']}/quantities").json()
    assert "room_length" in q["scalars"] and len(q["points"]) == 4
    v = client.post("/api/validation", json={"job_id": job["id"], "references": [{"name": "room_length", "value": 5.2, "unit": "m"}],
                                              "csv": "name,value,unit\nroom_width,380,cm\nceiling_height,2.62,m\nbogus_thing,1,m\n"}).json()
    rows = {r["name"]: r for r in v["report"]["scalars"]}
    assert rows["room_length"]["abs_error_m"] < 0.02 and rows["room_width"]["pct_error"] < 1.0
    assert rows["ceiling_height"]["abs_error_m"] == pytest.approx(abs(sm["ceiling_height"] - 2.62), abs=1e-6)
    assert rows["bogus_thing"]["status"].startswith("no matching")
    # corner point validation: derive references from the true corners
    refs = [{"id": f"K{i}", "x": x, "y": y, "z": 0, "unit": "m"} for i, (x, y) in enumerate([(0, 0), (5.2, 0), (5.2, 3.8), (0, 3.8)])]
    v2 = client.post("/api/validation", json={"job_id": job["id"], "references": refs}).json()["report"]
    assert v2["summary"]["matched"] == 4 or v2["summary"]["matched"] >= 3
    for fmt in ("html", "csv", "json"):
        assert client.get(f"/api/validation/{v['id']}/report?format={fmt}").status_code == 200
    # history / compare / dashboard
    assert any(j["id"] == job["id"] for j in client.get("/api/jobs?module=room").json())
    cmp_ = client.get(f"/api/compare?ids={job['id']}").json()
    assert cmp_[0]["summary"]["area"] > 19
    st = client.get("/api/stats").json()
    assert st["point_clouds"] >= 1 and st["validated_runs"] >= 2 and st["accuracy"]
    # project bundle
    b = client.post(f"/api/projects/{pid}/bundle").json()
    z = zipfile.ZipFile(client.get(f"/api/exports/{b['id']}/download").content and io.BytesIO(client.get(f"/api/exports/{b['id']}/download").content))
    assert any(n.endswith(".dxf") for n in z.namelist())
    # delete job + project cleans up
    assert client.delete(f"/api/jobs/{job['id']}").json()["ok"]
    assert client.get(f"/api/jobs/{job['id']}").status_code == 404
    client.delete(f"/api/projects/{pid}")


def test_invalid_uploads(client, tmp_path):
    bad = tmp_path / "bad.xyz"
    bad.write_text("not,a,cloud\nfoo bar baz\n")
    assert up(client, bad, "pointcloud").status_code == 422
    empty = tmp_path / "e.xyz"
    empty.write_bytes(b"")
    assert up(client, empty, "pointcloud").status_code == 422
    stl = tmp_path / "m.stl"
    stl.write_bytes(b"solid x")
    assert up(client, stl, "pointcloud").status_code == 422
    junk = tmp_path / "j.png"
    junk.write_bytes(b"not a png")
    assert up(client, junk, "rgb").status_code == 422
    assert client.post("/api/room/process", json={}).status_code == 422
    assert client.post("/api/room/process", json={"dataset_id": "nope"}).status_code == 404


def test_samples_all_modules(client):
    samples = client.get("/api/samples").json()
    assert {s["module"] for s in samples} == {"room", "joints", "screws"}
    pid = client.post("/api/projects", json={"name": "Samples", "module": "general"}).json()["id"]
    # all room samples
    for name, expect_area in (("room_rectangular", 19.76), ("room_L_shaped", 23.75), ("room_small_yup", 4.4 * 3.1)):
        L = client.post(f"/api/samples/{name}/load", json={"project_id": pid}).json()
        j = client.post("/api/room/process", json={"dataset_id": L["datasets"]["pointcloud"]["id"]}).json()
        assert j["status"] == "succeeded", (name, j["error"])
        assert j["result"]["summary"]["area"] == pytest.approx(expect_area, abs=0.2), name
    # joints
    L = client.post("/api/samples/drywall_joints/load", json={"project_id": pid}).json()
    d = L["datasets"]
    j = client.post("/api/joints/process", json={"rgb_id": d["rgb"]["id"], "depth_id": d["depth"]["id"], "calibration": L["sample"]["calibration"]}).json()
    assert j["status"] == "succeeded" and j["result"]["summary"]["joints"] == 3 and j["result"]["summary"]["with_valid_3d"] == 3
    assert not j["result"]["camera"]["intrinsics_assumed"]
    for name in ("rgb", "depth", "overlay", "processed"):
        r = client.get(f"/api/jobs/{j['id']}/artifact/{name}")
        assert r.status_code == 200 and r.content[:4] == b"\x89PNG"
    assert client.get(f"/api/jobs/{j['id']}/cloud?view=depth").json()["count"] > 5000
    ref = open(__import__("neoforge.api.projects_api", fromlist=["x"]).samples_dir() / "joints/wall_reference.csv").read()
    v = client.post("/api/validation", json={"job_id": j["id"], "csv": ref, "max_match_m": 0.05}).json()["report"]
    assert v["summary"]["matched"] == 3 and v["summary"]["max_error_m"] < 0.008, v["summary"]
    for fmt in ("csv", "json", "png", "report"):
        assert client.post(f"/api/jobs/{j['id']}/export", json={"format": fmt}).status_code == 200
    # screws
    L = client.post("/api/samples/drywall_screws/load", json={"project_id": pid}).json()
    d = L["datasets"]
    j = client.post("/api/screws/process", json={"rgb_id": d["rgb"]["id"], "depth_id": d["depth"]["id"], "calibration": L["sample"]["calibration"]}).json()
    assert j["status"] == "succeeded" and j["result"]["summary"]["screws"] == 35
    ref = open(__import__("neoforge.api.projects_api", fromlist=["x"]).samples_dir() / "screws/screws_reference.csv").read()
    v = client.post("/api/validation", json={"job_id": j["id"], "csv": ref, "max_match_m": 0.02}).json()["report"]["summary"]
    assert v["matched"] == 35 and v["recall"] == 1.0 and v["precision"] == 1.0 and v["rmse_m"] < 0.003, v
    for fmt in ("csv", "json", "png", "report"):
        r = client.post(f"/api/jobs/{j['id']}/export", json={"format": fmt})
        assert r.status_code == 200
    jid = j["id"]
    exp = client.post(f"/api/jobs/{jid}/export", json={"format": "csv"}).json()
    csvtxt = client.get(f"/api/exports/{exp['id']}/download").text
    assert csvtxt.count("\n") == 36
    # review + training flow
    client.put(f"/api/jobs/{j['id']}/review", json={"S001": "reject"})
    assert client.get(f"/api/jobs/{j['id']}").json()["review"] == {"S001": "reject"}
    assert client.post("/api/screws/train", json={"job_id": j["id"], "labels": {"S001": False}}).status_code == 422
    client.delete(f"/api/projects/{pid}")


def test_processing_failure_is_reported_not_raised(client, tmp_path):
    p = tmp_path / "noise.xyz"
    np.savetxt(p, np.random.default_rng(1).random((5000, 3)) * 0.3)
    ds = up(client, p, "pointcloud").json()
    j = client.post("/api/room/process", json={"dataset_id": ds["id"]}).json()
    assert j["status"] == "failed" and j["error"]
    # mismatched image sizes
    import cv2

    cv2.imwrite(str(tmp_path / "a.png"), np.zeros((100, 200, 3), np.uint8) + 100)
    cv2.imwrite(str(tmp_path / "b.png"), np.ones((200, 100), np.uint16) * 1000)
    a, b = up(client, tmp_path / "a.png", "rgb").json(), up(client, tmp_path / "b.png", "depth").json()
    j = client.post("/api/joints/process", json={"rgb_id": a["id"], "depth_id": b["id"]}).json()
    assert j["status"] == "failed" and "aspect" in j["error"]
    # depth all zero
    cv2.imwrite(str(tmp_path / "z.png"), np.zeros((100, 200), np.uint16))
    z = up(client, tmp_path / "z.png", "depth").json()
    j = client.post("/api/screws/process", json={"rgb_id": a["id"], "depth_id": z["id"]}).json()
    assert j["status"] == "failed" and "valid" in j["error"]


def test_api_key_guard(client, monkeypatch):
    monkeypatch.setenv("NEOFORGE_API_KEY", "s3cret")
    assert client.get("/api/projects").status_code == 401
    assert client.get("/api/projects", headers={"x-api-key": "s3cret"}).status_code == 200
    assert client.get("/api/projects?key=s3cret").status_code == 200
    assert client.get("/api/health").status_code == 200


def test_stage2_tolerance_via_api_and_test_dashboard(client, rect_xyz):
    pid = client.post("/api/projects", json={"name": "Stage2", "module": "room"}).json()["id"]
    ds = up(client, rect_xyz, project_id=pid).json()
    job = client.post("/api/room/process", json={"dataset_id": ds["id"]}).json()
    q = client.get(f"/api/jobs/{job['id']}/quantities").json()
    assert "ceiling_height" in q["uncertainty"] and "wall_1_length" in q["uncertainty"]
    v = client.post("/api/validation", json={"job_id": job["id"], "tolerance_mm": 20, "references": [
        {"name": "wall_1_length", "value": 3.8, "unit": "m"}, {"name": "wall_2_length", "value": 5.25, "unit": "m"}, {"name": "ceiling_height", "value": 2.6, "unit": "m"}]}).json()["report"]
    assert v["summary"]["tolerance_checked"] == 3 and v["summary"]["outside_tolerance"] == 1 and v["summary"]["target_status"] == "target_not_met"
    assert client.get("/api/tests/catalog").json()["scenarios"]
    run = client.post("/api/tests/run", json={"suite": "room", "ids": ["empty_rect", "diagonal_walls"]}).json()
    assert [r["status"] for r in run["results"]] == ["passed", "passed"] and all(r["kind"] == "synthetic_simulation" for r in run["results"])
    s = client.get("/api/tests/summary").json()
    assert s["synthetic_simulation"]["passed"] == 2 and s["real_world_dataset"]["run"] == 0 and s["physical_validation"]["runs"] >= 1
    assert client.post("/api/tests/run", json={"suite": "nope"}).status_code == 422
