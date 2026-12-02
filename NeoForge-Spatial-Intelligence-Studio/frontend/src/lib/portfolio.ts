/**
 * Technical capabilities & research portfolio data.
 *
 * `verifiedProjects` is intentionally EMPTY. NeoForge Technology may add real, verified client / project references here (name, scope, year,
 * outcome, evidence link). Nothing is invented: until then the page presents demonstrable engineering prototypes only.
 */
export interface VerifiedProject { name: string; year: string; scope: string; outcome: string; evidence?: string }
export const verifiedProjects: VerifiedProject[] = []

export interface Capability { id: string; title: string; summary: string; implemented: string[]; evidence: { label: string; to: string }[]; notClaimed: string[] }
export const capabilities: Capability[] = [
  { id: 'cv', title: '1 · Computer vision & image processing',
    summary: 'Classical OpenCV pipelines with explicit, inspectable intermediate results.',
    implemented: ['Drywall joints: percentile normalisation, noise-adaptive denoising, illumination flattening, CLAHE, unsharp edge enhancement, oriented step/ridge evidence maps, Canny + Hough line hypotheses, line verification and scoring', 'Screw heads: multi-scale Laplacian-of-Gaussian blobs, gradient-Hough circles, adaptive-threshold contour analysis with partial-head handling, radial-symmetry and contrast features'],
    evidence: [{ label: 'Drywall joint module', to: '/joints' }, { label: 'Screw head module', to: '/screws' }, { label: 'Scenario tests', to: '/tests' }],
    notClaimed: ['Performance on real drywall has not been measured (no real labelled drywall dataset has been supplied yet).'] },
  { id: 'yolo', title: '2 · Object detection & YOLO',
    summary: 'A licence-safe integration point for a trained detector; no model is shipped.',
    implemented: ['Optional ONNX detector back-end via OpenCV DNN (YOLO-style output decoding with NMS, unit-tested on synthetic tensors)', 'Review → label → train loop for a local random-forest re-scorer on detection features (cross-validated on the user’s own labels)', 'Ultralytics YOLO (AGPL-3.0) deliberately excluded to keep commercial rights unrestricted'],
    evidence: [{ label: 'Screw module · ML refinement', to: '/screws' }, { label: 'Third-party licences', to: '/settings' }],
    notClaimed: ['No YOLO model has been trained, benchmarked or shipped in this product.', 'The ONNX back-end has not been run against a real trained model yet.'] },
  { id: 'rgbd', title: '3 · RGB-D camera processing',
    summary: 'Calibrated depth handling that does not assume alignment.',
    implemented: ['Pinhole back-projection verified against Open3D (and on real PrimeSense frames)', 'Software depth→colour registration with z-buffering (verified on a simulated offset depth camera)', 'Calibration import (NeoForge / Orbbec-style JSON), depth-unit handling, validity filtering, working-range and pixel-footprint feasibility analysis', 'Orbbec Gemini 335L profile: no specification is assumed — values must come from the device/calibration'],
    evidence: [{ label: 'Camera profile & registration', to: '/joints' }, { label: 'Orbbec notes', to: '/settings' }],
    notClaimed: ['Live capture from a Gemini 335L has not been tested (no hardware / SDK access in the build environment).', 'Gemini 335L datasheet figures could not be verified from official sources and are not used.'] },
  { id: 'pcl', title: '4 · Point cloud segmentation',
    summary: 'Plane- and region-based segmentation of cluttered indoor scans.',
    implemented: ['Open3D normal estimation, RANSAC plane segmentation (horizontal and vertical sets), density clustering (region growing) in wall coordinates', 'Architecture-vs-object classification: furniture, occluders and partitions are separated and reported with reasons'],
    evidence: [{ label: 'Room geometry module', to: '/room' }, { label: 'Scenario tests', to: '/tests' }],
    notClaimed: ['Verified on simulated rooms with exact ground truth and on public RGB-D fragments for robustness only; real furnished-room accuracy requires the buyer’s scans.'] },
  { id: 'loc', title: '5 · 3D coordinate localisation',
    summary: 'Pixel → metric coordinates with explicit uncertainty and validity.',
    implemented: ['Ray / local-wall-plane intersection for screw centres (works when the head depth is missing), localisation σ, confidence and flags (insufficient depth, steep incidence, outside working range)', 'Joint 3D lines by robust fitting of depth samples; coordinate validity per detection', 'Validation Center: reference points → deviations, RMSE, precision/recall/F1'],
    evidence: [{ label: 'Validation Center', to: '/validation' }, { label: 'Scenario tests', to: '/tests' }],
    notClaimed: ['Millimetre-level results shown in tests are simulated; physical accuracy depends on the camera calibration and must be validated.'] },
  { id: 'room', title: '6 · Indoor geometry reconstruction',
    summary: 'Dimensioned CAD output from raw XYZ with reliability reporting.',
    implemented: ['Furnished / occluded rooms, diagonal walls, interior walls, missing floor, incomplete ceilings', 'Layered DXF, JSON v2, PDF technical assessment, reliability & anomaly assessment, Stage-2 physical validation vs ±20 mm target'],
    evidence: [{ label: 'Room geometry module', to: '/room' }, { label: 'Test dashboard', to: '/tests' }],
    notClaimed: ['The ±20 mm target is NOT claimed; it is evaluated only against physical reference measurements.'] },
]
