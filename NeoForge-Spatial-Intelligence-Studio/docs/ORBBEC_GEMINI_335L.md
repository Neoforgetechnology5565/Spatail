# Orbbec Gemini 335L — integration notes (Projects 2 & 3)

## What was verified, and what was not
| Item | Status |
|---|---|
| Official Python SDK package is **`pyorbbecsdk2`** (`pip install --upgrade pyorbbecsdk2`), repository `orbbec/pyorbbecsdk` (branch v2-main), Python 3.8–3.14, Linux x64/ARM64 wheels, tested on Ubuntu 18.04–24.04; Linux needs the udev/metadata setup script from the repo | **verified** from the official README (read during this work) |
| `pyorbbecsdk` licence | **Apache-2.0** (verified from its LICENSE) |
| `OrbbecSDK_v2` licence | **MIT** for the repository, **plus a separate proprietary licence for the "extension library"** (may be used only with Orbbec products; modification / reverse engineering prohibited) — verified from `LICENSE.txt` |
| SDK lists "Gemini 335L" (minimum firmware 1.2.20, recommended 1.8.10) | verified (SDK v2 README) |
| Gemini 335L resolutions, FOV, depth range/accuracy, baseline, default depth unit, hardware D2C details | **NOT verified** — the official product page was unreachable from the build environment. **No such value is hard-coded anywhere in NeoForge.** Take them from the device/calibration or Orbbec's datasheet |
| Names of the SDK calls that return intrinsics/extrinsics | not stated in the README; consult https://orbbec.github.io/pyorbbecsdk/ and the SDK examples |
| Live capture from a real camera | **not implemented / not tested** (no hardware). Use the import workflow below |

## Supported workflow: recorded data + calibration (tested)
1. Record colour (PNG/JPG) and depth (16-bit PNG/TIFF/`.npy`) with Orbbec's tools or your own script. State whether **hardware/software D2C alignment** was enabled.
2. Read the factory calibration from the device (colour intrinsics, depth intrinsics, depth→colour extrinsics, depth unit) and save it as JSON:
```json
{ "color": {"fx":0,"fy":0,"cx":0,"cy":0,"width":1280,"height":800},
  "depth": {"fx":0,"fy":0,"cx":0,"cy":0,"width":1280,"height":800},
  "extrinsics_depth_to_color": {"R":[1,0,0,0,1,0,0,0,1], "t_m":[0,0,0]},
  "depth_unit_m": 0.001 }
```
(zeros must be replaced with the device's real values). Orbbec-style keys (`rgbIntrinsic`, `depthIntrinsic`, `transform.rot/trans`) are also accepted; `trans` is interpreted as **millimetres** and the app tells you so — verify against your export.
3. In the Joint or Screw module choose **Camera profile → Orbbec Gemini 335L**, paste/import the JSON, and set **Depth already aligned to RGB** correctly:
   * ON when you recorded with D2C alignment (depth is on the colour pixel grid);
   * OFF to let NeoForge register depth to colour (needs depth intrinsics + extrinsics; depth image must have the depth-camera resolution declared in the JSON).
4. Check **Working range & pixel footprint** and the alignment diagnostic.

## Why the 9–12 ft working range needs a feasibility check
At distance Z a feature of size s covers `s·fx/Z` pixels. With a focal length of ≈1000 px (illustrative), a 9 mm screw head at 3 m is ≈3 px — far below the ≈6 px needed for reliable detection, and a 4 mm joint seam is ≈1.3 px wide. The app computes this for **your** fx (Working range & pixel footprint panel). If the numbers are red, the detection problem is optical, not algorithmic: move closer, use a longer lens / higher resolution / crop, or accept lower recall. The synthetic scenario `s_distances` demonstrates exactly this: at the infeasible distance the detector produces **no false detections** and reports the limitation.

## Optional live capture (not shipped)
`pip install pyorbbecsdk2` into the NeoForge venv, record frames with Orbbec's examples, import them as above. A built-in capture button is deliberately not provided until it can be tested against hardware.
