# Project 1 — Preliminary Evaluation (Milestone 1)

**Status:** Stage 1 (preliminary reconstruction) implemented and tested on simulated data. **Stage 2 (physical reference validation) is implemented and waiting for the buyer's point cloud + physical reference dimensions.** The ±20 mm target is **not claimed**.

## What the buyer can do today
1. Open **Indoor Room Geometry**, load the buyer's XYZ cloud (set the input unit; up-axis is auto-detected).
2. Press *Start*: walls, corners, ceiling, diagonal/interior walls, dimensioned DXF, JSON (schema 2.0), PDF technical assessment, reliability assessment.
3. Review **Elevations** (measured vs estimated), **Data reliability assessment**, **anomalies**, **conclusions & recommendations**.
4. Measure the room on site, enter the references in **Stage 2** (mm) → per-measurement pass/fail against ±20 mm, error %, algorithm-adjustment hints, validation report.

## Requirement → implementation map
| Requirement | Where / how |
|---|---|
| Interior + boundary walls, intersections, corners, diagonal walls, ceiling, wall–ceiling intersections | `room/engine.py`, `planes.py`, `layout.py`: normal estimation → RANSAC (walls and horizontal surfaces separately) → region-growing (density clustering) of plane inliers → exact corner = plane-line intersection; wall–ceiling intersection lines exported (JSON + 3-D DXF layer) |
| Missing floor | floor optional; `floor_elevation` / `ceiling_height_user` references; otherwise floor edge estimated from wall-height density and labelled **ESTIMATED** with uncertainty; ceiling elevation in scan Z always reported (relative measurement) |
| Furnished rooms | low / short planes rejected (`object_top_gap`), objects standing in front of a wall rejected when a wall is visible behind them; all rejected planes listed with reasons |
| Diagonal walls, acute / obtuse / reflex corners | orientation never snapped by default (`regularize=False`); outline from the line arrangement, so any angle is exact |
| Partial occlusion | observed vs inferred ranges per wall, dashed in plan/DXF, uncertainty propagated; nothing is silently filled |
| Interior walls / internal junctions | a plane is "interior" only if scanned room lies on both sides; junction corners computed with extrapolation distance |
| Reliability & anomalies | `room/analysis.py`: density, completeness, noise, outliers, residuals, confidences, short walls, disconnected segments, conflicting intersections, implausible dimensions, ceiling levels, gaps |
| Outputs | DXF (layers: `NF_WALLS_OBSERVED`, `NF_WALLS_INFERRED` (dashed), `NF_WALLS_INTERIOR`, `NF_ROOM_OUTLINE`, `NF_CORNERS`, `NF_JUNCTIONS`, `NF_DIMENSIONS`, `NF_TEXT`, `NF_UNCERTAINTY`, `NF_CEILING_3D`, `NF_FRAME`), JSON v2, assessment JSON, PDF, SVG, PNG, CSV, PLY, HTML |
| Stage 2 | `modules/validation.py` + Stage-2 panel: tolerance, per-row pass/fail, uncertainty vs error, rule-based tuning recommendations |

## Automated results (SIMULATED data, exact ground truth — not real-world accuracy)
Reproduce: Test Dashboard → *Run Project 1 scenario suite*, or `pytest backend/tests/test_room_scenarios.py`.

| Scenario | Detected / expected walls | Max wall-length error | Notes |
|---|---|---|---|
| Empty rectangular | 4/4 | 0.3 mm | |
| Furnished (4 items incl. 2.1 m wardrobe, occlusion) | 4/4 | 0.3 mm | furniture rejected |
| Diagonal wall | 5/5 | 2.2 mm | 45° wall preserved |
| L-shape + interior partition (2 stations) | 6/6 + 1 interior | 0.9 mm | reflex corner, junction |
| Missing floor | 4/4 | 0.5 mm | height ESTIMATED, error 1 mm vs ±15 mm reported |
| Partially occluded walls | 4/4 | 0.8 mm | 61 % of one wall flagged inferred |
| Incomplete ceiling | 4/4 | 0.3 mm | coverage reported |
| Noisy (12 mm σ) | 4/4 | 2.0 mm | |
| Sparse (120 pts/m²) | 4/4 | 0.3 mm | |
| Irregular hexagon (no right angles) | 6/6 | ≈1 mm | |
| Acute / obtuse corners | 4/4 | 0.5 mm | |

These tests prove geometric correctness under the simulated conditions. Real scanners add systematic errors (range bias, registration drift, non-planar walls, glass/reflections) that only physical validation can measure.

## What we need from the buyer for Stage 2
* the point cloud(s) (state the unit, scanner model, number of stations);
* ≥ 5–10 physical wall lengths + ceiling height per room (laser meter, state where each was measured);
* optionally a measured floor elevation if the scan has no floor returns.

## Known limitations
Walls are vertical planes (curved/stepped walls approximated); a real wall hidden entirely behind a floor-to-ceiling built-in cabinet is reported at the cabinet face; interior partitions seen from one side only cannot be distinguished from a boundary wall (use ≥ 2 stations); multi-level ceilings report the dominant level and raise an anomaly; uncertainty values are statistical (fit-based) and exclude systematic sensor error.
