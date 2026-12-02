import os
import sys
import tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="nf_test_")
os.environ["NEOFORGE_DATA_DIR"] = _tmp
os.environ["NEOFORGE_HOME"] = _tmp + "/home"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
import pytest  # noqa: E402

from neoforge.synthetic import L_ROOM, RECT_ROOM, synth_room, wall_scene  # noqa: E402

SAMPLES = Path(__file__).resolve().parents[2] / "samples"
os.environ["NEOFORGE_SAMPLES"] = str(SAMPLES)


@pytest.fixture(scope="session")
def tmpdir_session():
    return Path(tempfile.mkdtemp(prefix="nf_files_"))


@pytest.fixture(scope="session")
def rect_xyz(tmpdir_session):
    p = tmpdir_session / "rect.xyz"
    np.savetxt(p, synth_room(RECT_ROOM, yaw_deg=17, tilt_deg=1.0), fmt="%.4f")
    return p


@pytest.fixture(scope="session")
def l_xyz(tmpdir_session):
    p = tmpdir_session / "l.xyz"
    np.savetxt(p, synth_room(L_ROOM, yaw_deg=-25), fmt="%.4f")
    return p


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from neoforge.main import app

    return TestClient(app)
