# Validation guide — measuring real accuracy

Open **Accuracy & Validation**, select a processed job, provide reference measurements, press *Compute validation*. Results are only computed from what you supply.

## Reference formats
**Dimensions (room module)** – CSV `name,value,unit`:
```
name,value,unit
room_length,5.20,m
room_width,380,cm
ceiling_height,2.60,m
wall_1_length,3.80,m
area,19.76,m          # unit is the length unit; area is compared in unit²
```
Available names come from the job: `room_length, room_width, ceiling_height, area, perimeter, wall_<n>_length, corner_<n>_x, corner_<n>_y`.

**Points (corners / joints / screws)** – CSV `id,x,y,z,unit` (blank cells = axis not measured):
```
id,x,y,z,unit
JR1,-0.594,0.0,1.684,m
SR7,0.30,-0.20,0.68,m
```
Coordinates must be in the **same frame as the detections**: plan frame for room corners (origin = lower-left of the footprint), camera or world frame (if extrinsics are set) for joints/screws.

## Metrics
* Scalars: signed error, absolute error, **percentage error**, mean abs. error, RMSE, max error, mean % error.
* Points: optimal one-to-one assignment (Hungarian) within the *max matching distance*; per-point dX/dY/dZ and distance; mean / median / RMSE / max error; **recall** (matched ÷ reference), **precision** (matched ÷ detections) and F1 — precision/F1 are only meaningful if your reference list is exhaustive for the imaged area.
* Joints are matched to their measured 3-D polyline (nearest sample), so a single measured point on a joint is enough.
* Reports: HTML (printable), CSV, JSON. The dashboard shows only the metrics you have actually computed.

## Recommended experiment
1. Measure 5–10 distances per room with a laser meter (and wall/ceiling heights). 2. For RGB-D: place survey targets or measure screw/joint positions with a total station / tape in the camera frame. 3. Process, validate, and keep the validation report with the project.
