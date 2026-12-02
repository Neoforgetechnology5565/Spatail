# NeoForge Spatial Intelligence Studio
**by NeoForge Technology** — *Advanced Point Cloud Processing, Spatial Computer Vision & 3D Geometry Reconstruction.*

A local, offline engineering workstation with three independent processing modules behind one professional interface:

| Module | Input | Output |
|---|---|---|
| **Indoor Room Geometry** | raw XYZ / PLY / PCD / LAS / LAZ point cloud — furnished, occluded, diagonal walls, missing floor supported | walls, corners, interior walls, ceiling, dimensioned **CAD floor plan** (layered DXF · SVG · PNG · CSV), **JSON v2**, **PDF technical assessment**, data-reliability & anomaly report, Stage-2 physical validation vs ±20 mm target |
| **Drywall Joint Detection** | RGB image + depth (aligned, or registered by NeoForge from calibration; Orbbec Gemini 335L profile) | vertical / horizontal joints — **works on coplanar sheets via RGB evidence**, weak evidence reported as *uncertain* — with pixel + calibrated **3D coordinates**, orientation, length, quality score |
| **Screw Head Detection** | RGB image + depth | screw-head centres (incl. partial heads) with **plane-intersection 3D localisation**, σ, confidence, flags; working-range feasibility; optional ML re-scoring / ONNX (YOLO-style) back-end |

Plus: Projects & Datasets · Processing History (compare runs) · **Accuracy & Validation Center** (compare with physical measurements) · Export Center · Settings.

No cloud, no accounts, no subscription, **no API keys**. Everything runs on your machine; data is stored in a plain folder (`~/NeoForge_Data`).

---
## Quick start (Ubuntu 22.04)
```bash
unzip NeoForge_Spatial_Intelligence_Studio.zip
cd NeoForge-Spatial-Intelligence-Studio
./Launch_NeoForge.sh          # or double-click it → "Run"
```
First launch checks system packages, creates a Python virtual environment and installs dependencies (≈1–2 GB download, a few minutes, **internet needed once**). Later launches take seconds and open the app in a desktop window. Optional desktop icon: `./install_desktop_shortcut.sh`. Details, offline install and troubleshooting: **[INSTALL.md](INSTALL.md)**.

Try it immediately: open any module → **“Try a bundled sample”** → *Load sample dataset* → *Start*.

**Windows:** double-click `Launch_NeoForge.bat` (needs Python 3.12) — see [INSTALL_WINDOWS.md](INSTALL_WINDOWS.md).

## What you get
```
NeoForge-Spatial-Intelligence-Studio/
├── Launch_NeoForge.sh / Stop_NeoForge.sh   one-click launcher / stopper
├── install.sh, install_desktop_shortcut.sh first-time setup, desktop icon
├── backend/                                Python engine (FastAPI)
│   ├── neoforge/modules/room|joints|screws the three processing modules (+ validation, exports)
│   ├── neoforge/{camera,store,services,api} calibration model, storage, orchestration, REST API
│   ├── requirements.txt                    runtime dependencies
│   └── tests/                              80+ automated tests (11 room + 11 joint + 10 screw scenarios, Test Dashboard) (algorithms + full API workflow)
├── frontend/                               React + TypeScript + Tailwind + Three.js source
│   └── dist/                               pre-built UI (no Node.js needed to run)
├── samples/                                bundled test datasets + generator (synthetic, with exact ground truth)
├── docs/                                   ALGORITHMS · VALIDATION · DATASETS · ACCEPTANCE_CHECKLIST · PROJECT1_PRELIMINARY_EVALUATION
│                                           · THIRD_PARTY_LICENSES · COMMERCIAL_RIGHTS · ORBBEC_GEMINI_335L
└── scripts/package.sh                      rebuilds the release ZIP
```
Tech stack — Frontend: React 18, TypeScript, Tailwind CSS, React-Three-Fiber/Three.js, Recharts. Backend: Python ≥3.10, FastAPI, Open3D, OpenCV, NumPy, SciPy, scikit-learn, ezdxf, laspy.

## Honest performance statement
Accuracy figures below come from **simulated data with exact ground truth** (the bundled samples) and are *not* a claim about real-world performance. The only way to know accuracy on your sensor and your walls is the **Accuracy & Validation Center** with your own reference measurements.

| Check (automated tests / bundled samples) | Result |
|---|---|
| Rectangular room 5.2 × 3.8 × 2.6 m, yawed 17°, tilted 1°, with door gap, furniture, outliers | length/width/area exact, ceiling error 0.2 mm |
| L-shaped (concave) room, 23.75 m² | area & perimeter exact, 6 corners incl. reflex corner |
| Y-up / X-up files, mm units, LAS offsets, missing ceiling | up-axis auto-detected; missing ceiling reported as *estimated* with a warning |
| 3.8 M-point scan (82 MB XYZ) | 5.3 s, ≈0.8 GB RAM, exact dimensions |
| Drywall joints (2 vertical + 1 horizontal, noise, uneven light, 60 % depth dropout) | 3/3 found, 0 false positives, 3.7 mm RMSE vs 3-D truth |
| Blank wall (no joints) | 0 detections |
| Screw grid (35 heads, mottled texture, depth holes) | 35/35, 0 false positives, 1.0 mm RMSE in 3-D |
| Back-projection vs Open3D reference (and on real Redwood PrimeSense frames) | max difference 2·10⁻⁷ m |
| Real data stress-tests (Redwood RGB-D frames, living-room fragments) | no crashes; non-room / partial scans give explanatory failures or warnings, not wrong numbers |

**Limits you should know** (details in [docs/ALGORITHMS.md](docs/ALGORITHMS.md)): the room module needs a reasonably complete scan (floor + ≥2 walls); curved walls and pillars-as-holes are not modelled; the joint detector finds *visible* straight seams — on non-drywall scenes it will report any long straight vertical/horizontal edge; screw detection thresholds may need tuning for your finish/lighting (use the review → train-ML loop); spatial accuracy of RGB-D modules depends on correct camera calibration and RGB↔depth registration — without calibration the app uses an assumed field of view and flags results as such.

## Using your own data
* **Point clouds**: `.xyz .txt .csv .pts .ply .pcd .las .laz` (units selectable; any up-axis; tilt is corrected).
* **Images**: RGB (PNG/JPG/BMP/TIFF/WEBP) + depth (16-bit PNG/TIFF in e.g. millimetres, float TIFF or `.npy`) registered to the RGB. Enter **fx, fy, cx, cy** and the **depth scale** in Settings (or per run). Optional extrinsics (camera→world).
* **Reference measurements** for validation: CSV templates are downloadable inside the Validation Center.

See [docs/DATASETS.md](docs/DATASETS.md) for public datasets (S3DIS, ScanNet, Matterport3D, Redwood, NYU Depth, …) and how to feed them in.

## Running tests
```bash
cd backend && ../.venv/bin/python -m pip install -r requirements-dev.txt && ../.venv/bin/python -m pytest -q
```
## Development
`cd frontend && npm install && npm run dev` (proxies `/api` to a backend started with `python -m neoforge 8765`). `npm run build` regenerates `frontend/dist`. API docs: `http://127.0.0.1:8765/api/docs`.

## Optional access key
No key is needed. On shared machines you can protect the local API: `NEOFORGE_API_KEY=secret ./Launch_NeoForge.sh`, then enter the key in the browser prompt / Settings.

© NeoForge Technology. Third-party libraries retain their own licences (Open3D MIT, OpenCV Apache-2.0, FastAPI MIT, Three.js MIT, …).

## Use without the interface (integration)
The three algorithms are plain Python functions and also available from the command line and the local REST API (`/api/docs`):
```bash
python -m neoforge.cli room cloud.npz --unit m --out result.json --dxf plan.dxf --pdf report.pdf
python -m neoforge.cli joints rgb.png depth.png --calib calib.json --out joints.json
python -m neoforge.cli screws rgb.png depth.png --calib calib.json --out screws.json
```
```python
from neoforge.modules.room.pipeline import run_room_pipeline   # result, arrays = run_room_pipeline("cloud.npz", {"input_unit": "m"})
```
Point-cloud formats: XYZ/TXT/CSV/PTS, **NPZ/NPY**, **BIN (float32 XYZI or XYZ)**, PLY, PCD, LAS/LAZ.
