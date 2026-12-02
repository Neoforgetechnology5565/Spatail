# Algorithms, parameters and known limits

All processing is classical, deterministic and local (Open3D, OpenCV, NumPy, SciPy, scikit-learn). Internally everything is in **metres**.

## 1. Indoor Room Geometry (`backend/neoforge/modules/room/` — engine v2)
1. **Import & validation** – XYZ/TXT/CSV/PTS, PLY/PCD (Open3D), LAS/LAZ (laspy). Non-finite points dropped; unreadable / <100 point files rejected with an explanation.
2. **Units, up-axis, cleaning** – unit scaling; up-axis from height-histogram peaks; voxel down-sampling; statistical outlier removal.
3. **Normals + tilt** – Open3D normal estimation (kNN-PCA fallback). Horizontal-normal points → RANSAC → scan tilt corrected (Rodrigues).
4. **Horizontal surfaces** – RANSAC on vertical-normal points; large planes near the wall tops = ceiling (levels listed if several), near the wall bases = floor. **Floor is optional.**
5. **Wall planes** – RANSAC on horizontal-normal points; per plane a 2-D total-least-squares line, density clustering (region growing) in (along-wall, height) → **observed ranges**, outlier-free inliers, propagated line uncertainty (σ offset, σ angle).
6. **Architecture vs objects** – a plane is rejected as an *object* when its top is lower than the wall tops, it is too short/low, or a wall is visible behind it. Everything rejected is listed with its reason.
7. **Vertical datum** – priority: user floor elevation → user room height → measured floor plane → floor edge estimated from the wall-height point density. Each elevation carries `source`, `measured|estimated` and σ. Ceiling elevation in scan coordinates is always available (relative measurement).
8. **Outline** – plane lines (clipped to the scene) + raster-contour edges that no wall explains are polygonised (Shapely); cells with interior evidence (ceiling/floor/closed-wall mask) are unioned → corners are **exact intersections of fitted planes**, any angle, no 90° forcing (`regularize` defaults to OFF).
9. **Interior walls** – a plane whose both sides lie inside the outline; junction corners with extrapolation distance.
10. **Observed vs inferred** – every outline edge is split into observed ranges (scan returns within ~12 cm) and inferred stretches (dashed in plan/DXF); corner uncertainty is propagated from the two lines and the extrapolation lever arm; wall-length σ from its two corner covariances; height σ from ceiling and floor σ.
11. **Reliability & report** – `analysis.py`: density, completeness, noise, outliers, residuals, confidence, anomaly rules, conclusions, recommendations; PDF/JSON export.
Limits: see `PROJECT1_PRELIMINARY_EVALUATION.md`.

## 2. Drywall joint detection (`modules/joints/detector.py`)
Preprocessing → percentile **normalisation**, denoise (none/Gaussian/median/bilateral/NL-means), **illumination flattening**, **CLAHE**, **unsharp** edge enhancement, local-std **texture map**.
Detection → oriented **step + ridge evidence** (anisotropic smoothing along the candidate direction, Sobel gradient *prominence* so smooth vignetting is ignored, DoG ridge response, robust MAD z-scores) + Canny → **Hough** line hypotheses limited to near-vertical/horizontal → clustering of collinear segments → each hypothesis is **verified along the whole line** (support chain with gap bridging) and scored.
Quality score = (0.25 + 0.75·contrast) · (0.6·coverage + 0.4·length) (+ ≤0.08 if a statistically significant depth ridge exists). It is a *heuristic ranking*, not a probability.
Depth → median of valid depth in a window at every sample along the line, invalid/out-of-range rejected, **calibrated back-projection** `X=(u−cx)Z/fx, Y=(v−cy)Z/fy`, robust (MAD) 3-D line fit, optional extrinsics → centre, endpoints, 3-D length (only when ≥2 valid samples), direction, orientation (image angle + tilt from ideal axis).
Limits: finds straight, visible seams; on non-drywall scenes it reports any long straight edge; seams that are flush *and* painted to invisibility cannot be seen in RGB (a depth ridge adds only a small bonus).

## 3. Screw head detection (`modules/screws/detector.py`)
Three independent detectors vote: **multi-scale LoG** blob detection on a flattened, noise-normalised image, **Hough circles** (gradient-alt), **adaptive-threshold contours** (circularity, ellipse fit, border-touching **partial heads**). Candidates are fused by position; each gets features – detector votes, **radial gradient symmetry**, local contrast z-score, shape – combined into a heuristic confidence.
Depth → median depth inside the head disk (fallback: surrounding annulus → flagged `valid_surround_only`; none → `invalid_no_depth`), recess depth vs surround, calibrated 3-D coordinates, validity flag.
**Optional ML** → review detections/candidates (✓/✗) in the UI, train a local RandomForest on the stored feature vectors (≥10 positives and ≥10 negatives), enable *Use trained ML re-scoring*. The reported accuracy is **k-fold cross-validated on your own labels** — nothing is claimed otherwise.
Limits: tiny heads (<4 px radius) are unreliable — move closer or raise resolution; strong specular glare, stains or outlet screws may need review; thresholds are tuned on simulated data and should be tuned on yours.

## 4. Camera model & depth
`Camera.from_settings`: intrinsics (fx, fy, cx, cy); if fx/fy = 0 → derived from an assumed horizontal FOV and **flagged "assumed"**; rescaled if calibrated at another resolution. Extrinsics: translation + Euler rotation `R = Rz·Ry·Rx`; world = R·p_cam + t. Depth: raw units × scale → metres, invalid outside [min,max]. RGB/depth sizes must share an aspect ratio (otherwise refused); a heuristic registration check reports *aligned / possible misalignment / inconclusive* (flat walls are inconclusive by design).

## Reproducibility, stability and the consistency check (Room module)
* **Deterministic:** RANSAC uses fixed-seed NumPy hypotheses with deterministic tie-breaking (Open3D's multithreaded RANSAC is *not* repeatable and is no longer used by default; `deterministic=false` restores it). Identical file + parameters ⇒ bit-identical output, across runs and processes.
* **Seed-stable:** the plane position is refined by robust IRLS (Tukey biweight, MAD scale) over a window wider than the RANSAC threshold, so thick/noisy wall bands (several cm) converge to the band centre whatever the random hypothesis was.
* **Consistency check** (`consistency_runs` ≥ 2, CLI `--consistency N`): re-runs with different seeds; the layout is ACCEPTED only if wall count is identical and wall lengths / perimeter / ceiling height agree within `consistency_tol_mm` (30 mm) and area within 1 %, **and** structural checks pass (valid outline, every wall plane-supported and mostly observed, no tiny walls, angle sum, plausible height). Otherwise the result is marked REJECTED with reasons (CLI exit code 3). Nothing is silently corrected.
* **Upward-facing / partial-height sensors:** the "low object" rejection rule is applied only when a real floor was observed; otherwise visible wall tops are limited by the sensor cone and walls are not discarded.
* **Optional `range_correction_mm`:** experimental constant range-bias correction about the sensor origin; off by default, reported in the warnings when used, not validated by NeoForge.
