# Acceptance checklist — what to confirm on your machine

Everything marked ✅ was already verified by the automated tests on *simulated* data. The items below can only be confirmed by you, on your hardware and with your data.

## A. Installation (Ubuntu 22.04, Python 3.10) — 15 min
- [ ] `unzip` the release, run `./Launch_NeoForge.sh`; first run finishes without error (internet needed once).
- [ ] The app opens in a window; the sidebar footer shows “Local engine online”.
- [ ] **Python 3.10 specifically** (not testable in our build container): Settings → Application shows Python 3.10.x and all libraries load (Open3D not “unavailable”).
- [ ] Optional: `./install_desktop_shortcut.sh`, then double-click the icon.
- [ ] Close the window → engine stops (`./Stop_NeoForge.sh` prints “not running”).
- [ ] Optional: `cd backend && ../.venv/bin/pip install -r requirements-dev.txt && ../.venv/bin/python -m pytest -q` → 33 passed.

## B. Bundled samples (smoke test) — 10 min
- [ ] Room: all 3 samples → expected area 19.76 / 23.75 / 13.64 m², ceiling 2.6 / 2.8 / 2.4 m; export DXF and open it in your CAD tool (AutoCAD/LibreCAD/QCAD): outline + dimensions present, units correct.
- [ ] Joints sample → 3 joints; Screws sample → 35 screw heads, all with 3D coordinates.
- [ ] Validation Center with each sample’s reference CSV → near-zero errors.

## C. Your real data (the part that decides accuracy) — essential
**Room geometry**
- [ ] Upload a real scan; set the correct *input unit*; check the segmented view: walls/floor/ceiling colours are sensible.
- [ ] Compare room length, width, ceiling height and 2–3 wall lengths with laser-meter measurements in the Validation Center. Record the errors; decide if they meet your tolerance.
- [ ] Rooms with large openings, curved walls, or partial scans: check warnings and the “inferred” wall flags.

**Drywall joints / screws**
- [ ] Enter the **real camera intrinsics** (fx, fy, cx, cy) and **depth scale** (Settings). The result card must say *calibrated*, not *assumed*.
- [ ] Confirm RGB and depth are registered (same pixel grid). Check the Depth map vs RGB tab overlay.
- [ ] Measure 5–10 joint / screw positions in the camera frame (or world frame with extrinsics) and validate. Review recall/precision on a wall where you know every joint/screw.
- [ ] Tune thresholds (edge sensitivity, min confidence, radius range). For screws: review detections ✓/✗ and train the ML model if classical detection is insufficient; check the reported cross-validated accuracy.

## D. Robustness on your workload
- [ ] Largest scan you expect (we tested 3.8 M points = 5 s, 0.8 GB RAM): processing time/RAM acceptable?
- [ ] Bad inputs (wrong file type, empty file, wrong units, 8-bit depth): clear error messages.
- [ ] Data folder `~/NeoForge_Data` is where you want it (Settings → Local storage directory).

## E. Decide
- [ ] Accept as delivered / list changes needed (thresholds, new export formats, AppImage, branding).


---
# Addendum checklist (buyer specification update)

## Project 1 — verify on the buyer's point clouds
- [ ] Furnished room: furniture planes rejected (Segmented view + "Objects rejected" count), walls sensible.
- [ ] Diagonal / oblique walls keep their real orientation (Floor plan, JSON `orientation_deg`, DXF).
- [ ] Missing floor: height badge says **ESTIMATED**; enter a floor elevation / room height → **measured**.
- [ ] Occluded walls: dashed (inferred) stretches match what you know is hidden; anomalies listed.
- [ ] Internal corners / interior walls / junctions appear where expected.
- [ ] DXF opens in your CAD tool; layers `NF_*` present; dimensions correct; JSON validates in your tooling; PDF is readable.
- [ ] **Stage 2:** enter 5–10 physical wall lengths + ceiling height (mm). Review pass/fail vs ±20 mm and the recommendations. *Do not accept any accuracy claim until this has been done on your data.*

## Projects 2 & 3 — verify with Gemini 335L recordings
- [ ] Record colour + depth, export the device calibration JSON (see `docs/ORBBEC_GEMINI_335L.md`); set profile / alignment correctly.
- [ ] Working range panel: are screw heads ≥ 6 px at your real distance? If not, adjust optics/distance.
- [ ] Joints: coplanar joints visible only in RGB are detected (basis says "rgb only"); weak evidence appears under **Uncertain**, never as detections.
- [ ] Screws: 3D position, localisation σ/confidence, flags; compare with a few surveyed screw positions (Validation Center).
- [ ] Label 50–200 real images (joints / screws) and re-run the scenario evaluation on real labels; train the optional ML re-scorer if needed.
- [ ] Test Dashboard: all synthetic scenarios pass; add real-world datasets and physical validation results.

## Delivery / rights
- [ ] Read `docs/THIRD_PARTY_LICENSES.md` and `docs/COMMERCIAL_RIGHTS.md`; have counsel confirm the agreement text.
