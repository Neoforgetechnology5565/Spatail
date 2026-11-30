# Algorithms, parameters and known limits

All processing is classical, deterministic and local (Open3D, OpenCV, NumPy, SciPy, scikit-learn). Internally everything is in **metres**.

## 1. Indoor Room Geometry (`backend/neoforge/modules/room/pipeline.py`)
1. **Import & validation** – XYZ/TXT/CSV/PTS (delimiter and header auto-detected), PLY/PCD (Open3D), LAS/LAZ (laspy + lazrs). Non-finite points dropped; <100 points, unreadable or unsupported files raise a user-facing error. Metadata: point count, ranges, bbox, density, colour, warnings (e.g. probable unit mismatch).
2. **Units & up-axis** – coordinates scaled from the chosen input unit; up axis auto-detected from height histograms (two strong, well-separated peaks = floor/ceiling) or set manually.
3. **Cleaning** – voxel down-sampling (auto-enlarged for >700 k points), **statistical outlier removal** (k neighbours, std ratio).
4. **Plane segmentation** – sequential **RANSAC** (Open3D `segment_plane`; NumPy fallback if Open3D cannot load). Planes within 25° of horizontal define the **tilt** of the scan, which is corrected (Rodrigues rotation) and RANSAC is re-run.
5. **Floor / ceiling** – large horizontal planes; lowest = floor, highest = ceiling (≥1.5 m apart). Ceiling height = Δz of plane medians. If a plane is missing the value is *estimated* from height percentiles and flagged.
6. **Walls** – near-vertical planes spanning ≥50 % of room height and ≥0.5 m length; 2-D total-least-squares line fit per wall; collinear fragments merged; **yaw alignment** to the dominant (Manhattan) direction and optional exact right-angle snapping (tolerance configurable).
7. **Footprint** – raster occupancy of wall + floor points → morphological closing (bridges doors/windows narrower than *opening bridge width*) → flood-fill → connected components (multiple rooms) → contour → polygon simplification.
8. **Corners & dimensions** – polygon edges are snapped to the fitted wall lines; **corners are intersections of adjacent wall lines** (so they are exact even where the scan is occluded); short chamfers collapse. Wall lengths, perimeter, area (shoelace), room length/width (minimum-area rectangle), interior angles (convex/reflex) are computed. Walls without a fitted plane are marked *inferred*.
9. **Output frame** – origin at the lower-left of the footprint, floor Z = 0. The 4×4 raw→plan transform is stored in the JSON export.
10. **Exports** – DXF (R2010, layers NF_WALLS/NF_CORNERS/NF_DIMENSIONS/NF_TEXT, real aligned DIMENSION entities, `$INSUNITS` = chosen unit), SVG, PNG, CSV, JSON, PLY (colour = segment label), HTML report.

Limits: needs floor and ≥2 walls to be visible; assumes planar vertical walls and a flat ceiling; free-standing pillars/holes inside the outline are filled; tilt >25° from the chosen axis is not corrected; scans of a single object or fragment are refused with an explanation.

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
