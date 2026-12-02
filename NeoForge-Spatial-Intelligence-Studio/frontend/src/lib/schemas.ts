// Declarative parameter schemas rendered by <ParamForm/> on the module pages and in Settings.
export interface Field {
  key: string; label: string; type: 'number' | 'select' | 'bool' | 'optnum'; hint?: string; unit?: string
  min?: number; max?: number; step?: number; options?: { v: string; l: string }[]; advanced?: boolean
}

export const ROOM_FIELDS: Field[] = [
  { key: 'input_unit', label: 'Input file unit', type: 'select', options: [{ v: 'm', l: 'metres' }, { v: 'cm', l: 'centimetres' }, { v: 'mm', l: 'millimetres' }, { v: 'ft', l: 'feet' }, { v: 'in', l: 'inches' }], hint: 'Unit of the coordinates inside the uploaded file.' },
  { key: 'up_axis', label: 'Up axis', type: 'select', options: [{ v: 'auto', l: 'Auto-detect' }, { v: 'z', l: 'Z' }, { v: 'y', l: 'Y' }, { v: 'x', l: 'X' }] },
  { key: 'voxel_size', label: 'Voxel size', type: 'number', unit: 'm', min: 0, max: 0.5, step: 0.005, hint: 'Voxel down-sampling cell. 0 disables it.' },
  { key: 'sor_neighbors', label: 'Outlier neighbours', type: 'number', min: 3, max: 200, step: 1, hint: 'k nearest neighbours for statistical outlier removal.' },
  { key: 'sor_std_ratio', label: 'Outlier std ratio', type: 'number', min: 0.5, max: 6, step: 0.1, hint: 'Lower = more aggressive filtering.' },
  { key: 'ransac_distance', label: 'RANSAC distance', type: 'number', unit: 'm', min: 0.002, max: 0.2, step: 0.001, hint: 'Inlier distance threshold for plane segmentation.' },
  { key: 'ransac_iterations', label: 'RANSAC iterations', type: 'number', min: 100, max: 20000, step: 100, advanced: true },
  { key: 'min_plane_points', label: 'Min plane points', type: 'number', min: 20, max: 100000, step: 50, hint: 'Smallest accepted plane (after down-sampling).' },
  { key: 'max_planes', label: 'Max planes', type: 'number', min: 4, max: 100, step: 1, advanced: true },
  { key: 'min_wall_length', label: 'Min wall length', type: 'number', unit: 'm', min: 0.1, max: 5, step: 0.05, advanced: true },
  { key: 'min_wall_height_ratio', label: 'Min wall height ratio', type: 'number', min: 0.1, max: 1, step: 0.05, hint: 'Fraction of room height a plane must span to count as a wall.', advanced: true },
  { key: 'floor_elevation', label: 'Floor elevation (reference)', type: 'optnum', unit: 'input unit', hint: 'Optional user-defined floor level along the up axis (coordinate value in the file). Use when floor returns are missing.' },
  { key: 'ceiling_height_user', label: 'Room height (reference)', type: 'optnum', unit: 'input unit', hint: 'Optional user-defined height: floor = ceiling elevation − this value.' },
  { key: 'consistency_runs', label: 'Consistency runs', type: 'number', min: 0, max: 15, step: 1, hint: '0 = single run. 3–5: re-run with different seeds and ACCEPT the layout only if it is stable (for autonomous use).' },
  { key: 'object_top_gap', label: 'Object height margin', type: 'number', unit: 'm', min: 0.05, max: 1.5, step: 0.05, hint: 'Vertical planes whose top is lower than the walls by more than this are treated as furniture.', advanced: true },
  { key: 'range_correction_mm', label: 'Range correction (sensor bias)', type: 'number', unit: 'mm', min: -500, max: 500, step: 1, hint: 'EXPERIMENTAL: subtract a constant range bias along each ray from the sensor origin. Leave 0 unless validated against physical measurements.', advanced: true },
  { key: 'accuracy_target_mm', label: 'Accuracy target (validation)', type: 'number', unit: 'mm', min: 1, max: 200, step: 1, hint: 'Used only to evaluate reference measurements; never assumed to be achieved.', advanced: true },
  { key: 'regularize', label: 'Snap walls to 90° grid', type: 'bool', hint: 'OFF preserves true wall orientation (diagonal / oblique walls). Enable only for strictly rectilinear buildings.' },
  { key: 'regularize_tol_deg', label: 'Snap tolerance', type: 'number', unit: '°', min: 0.5, max: 10, step: 0.5, advanced: true },
  { key: 'footprint_resolution', label: 'Footprint resolution', type: 'number', unit: 'm', min: 0.01, max: 0.2, step: 0.005, advanced: true },
  { key: 'gap_closing', label: 'Opening bridge width', type: 'number', unit: 'm', min: 0, max: 2, step: 0.05, hint: 'Doors/windows narrower than this are bridged in the outline.', advanced: true },
  { key: 'simplify_eps', label: 'Outline simplification', type: 'number', unit: 'm', min: 0.01, max: 0.5, step: 0.01, advanced: true },
]

export const JOINT_FIELDS: Field[] = [
  { key: 'orientation', label: 'Orientation', type: 'select', options: [{ v: 'both', l: 'Vertical + horizontal' }, { v: 'vertical', l: 'Vertical only' }, { v: 'horizontal', l: 'Horizontal only' }] },
  { key: 'edge_sensitivity', label: 'Edge sensitivity (z)', type: 'number', min: 1, max: 20, step: 0.25, hint: 'Evidence threshold in robust z-scores. Lower finds fainter joints (more false positives).' },
  { key: 'min_confidence', label: 'Min quality score', type: 'number', min: 0, max: 1, step: 0.05, hint: 'Heuristic score threshold (not a probability).' },
  { key: 'min_length_frac', label: 'Min length (image fraction)', type: 'number', min: 0.02, max: 1, step: 0.02 },
  { key: 'max_gap_px', label: 'Max gap', type: 'number', unit: 'px', min: 0, max: 400, step: 5, hint: 'Gaps bridged when joining collinear segments.' },
  { key: 'angle_tol_deg', label: 'Angle tolerance', type: 'number', unit: '°', min: 1, max: 30, step: 0.5, hint: 'Allowed deviation from perfectly vertical/horizontal.' },
  { key: 'denoise', label: 'Noise reduction', type: 'select', options: [{ v: 'auto', l: 'Auto (noise-adaptive)' }, { v: 'none', l: 'None' }, { v: 'gaussian', l: 'Gaussian' }, { v: 'median', l: 'Median' }, { v: 'bilateral', l: 'Bilateral' }, { v: 'nlmeans', l: 'Non-local means (slow)' }] },
  { key: 'denoise_strength', label: 'Denoise strength', type: 'number', min: 0.1, max: 4, step: 0.1, advanced: true },
  { key: 'clahe_clip', label: 'Contrast (CLAHE clip)', type: 'number', min: 0.5, max: 10, step: 0.5 },
  { key: 'flatten_illumination', label: 'Flatten uneven lighting', type: 'bool' },
  { key: 'sharpen_amount', label: 'Edge enhancement', type: 'number', min: 0, max: 3, step: 0.1, advanced: true },
  { key: 'merge_dist_px', label: 'Merge distance', type: 'number', unit: 'px', min: 2, max: 60, step: 1, advanced: true },
  { key: 'canny_low', label: 'Canny low (0 = auto)', type: 'number', min: 0, max: 255, step: 1, advanced: true },
  { key: 'canny_high', label: 'Canny high (0 = auto)', type: 'number', min: 0, max: 255, step: 1, advanced: true },
  { key: 'sample_step_px', label: 'Depth sample step', type: 'number', unit: 'px', min: 1, max: 40, step: 1, advanced: true },
  { key: 'depth_window', label: 'Depth window radius', type: 'number', unit: 'px', min: 0, max: 8, step: 1, advanced: true },
  { key: 'border_margin_frac', label: 'Border margin', type: 'number', min: 0, max: 0.2, step: 0.005, advanced: true },
]

export const SCREW_FIELDS: Field[] = [
  { key: 'min_radius_px', label: 'Min head radius', type: 'number', unit: 'px', min: 1.5, max: 100, step: 0.5, hint: 'Radius range in original image pixels.' },
  { key: 'max_radius_px', label: 'Max head radius', type: 'number', unit: 'px', min: 3, max: 200, step: 0.5 },
  { key: 'polarity', label: 'Head appearance', type: 'select', options: [{ v: 'both', l: 'Dark or bright' }, { v: 'dark', l: 'Darker than wall' }, { v: 'bright', l: 'Brighter than wall' }] },
  { key: 'min_confidence', label: 'Min confidence', type: 'number', min: 0, max: 1, step: 0.05, hint: 'Heuristic score (or blended with ML if enabled).' },
  { key: 'min_votes', label: 'Min detector votes', type: 'number', min: 1, max: 3, step: 1, hint: 'How many of the 3 detectors (LoG, Hough, contour) must agree.' },
  { key: 'blob_threshold', label: 'Blob threshold (z)', type: 'number', min: 1, max: 30, step: 0.5, advanced: true },
  { key: 'hough_param2', label: 'Hough circularity', type: 'number', min: 0.3, max: 1, step: 0.01, advanced: true },
  { key: 'circularity_min', label: 'Min contour circularity', type: 'number', min: 0.2, max: 1, step: 0.05, advanced: true },
  { key: 'denoise', label: 'Noise reduction', type: 'select', options: [{ v: 'none', l: 'None' }, { v: 'gaussian', l: 'Gaussian' }, { v: 'median', l: 'Median' }, { v: 'bilateral', l: 'Bilateral' }] },
  { key: 'clahe_clip', label: 'Contrast (CLAHE clip)', type: 'number', min: 0.5, max: 10, step: 0.5, advanced: true },
  { key: 'use_ml', label: 'Use trained ML re-scoring', type: 'bool', hint: 'Requires a model trained from your reviewed detections.' },
]

export const CAMERA_FIELDS: Field[] = [
  { key: 'fx', label: 'fx', type: 'number', unit: 'px', min: 0, max: 20000, step: 0.1, hint: '0 = derive from field of view (assumed).' },
  { key: 'fy', label: 'fy', type: 'number', unit: 'px', min: 0, max: 20000, step: 0.1 },
  { key: 'cx', label: 'cx', type: 'number', unit: 'px', min: 0, max: 20000, step: 0.1, hint: '0 = image centre.' },
  { key: 'cy', label: 'cy', type: 'number', unit: 'px', min: 0, max: 20000, step: 0.1 },
  { key: 'hfov_deg', label: 'Assumed H-FOV', type: 'number', unit: '°', min: 10, max: 170, step: 0.5, hint: 'Used only when fx/fy are 0.' },
  { key: 'calib_width', label: 'Calibration width', type: 'number', unit: 'px', min: 0, max: 20000, step: 1, hint: 'If calibrated at another resolution, intrinsics are rescaled.' },
  { key: 'calib_height', label: 'Calibration height', type: 'number', unit: 'px', min: 0, max: 20000, step: 1 },
  { key: 'depth_scale', label: 'Depth scale', type: 'number', unit: 'm / unit', min: 0.000001, max: 100, step: 0.0001, hint: '0.001 for millimetre depth PNGs, 1 for metres.' },
  { key: 'depth_aligned', label: 'Depth already aligned to RGB', type: 'bool', hint: 'OFF = register depth to colour with the calibration JSON (needs depth intrinsics + depth→colour extrinsics).' },
  { key: 'working_min_m', label: 'Working range min', type: 'number', unit: 'm', min: 0, max: 100, step: 0.05, hint: 'Buyer target 9–12 ft = 2.74–3.66 m camera-to-surface distance.' },
  { key: 'working_max_m', label: 'Working range max', type: 'number', unit: 'm', min: 0.1, max: 100, step: 0.05 },
  { key: 'camera_height_m', label: 'Camera height (info)', type: 'number', unit: 'm', min: 0, max: 30, step: 0.05, hint: 'Installation geometry, recorded in reports.' },
  { key: 'camera_tilt_deg', label: 'Camera tilt (info)', type: 'number', unit: '°', min: -180, max: 180, step: 0.5 },
  { key: 'min_depth', label: 'Min valid depth', type: 'number', unit: 'm', min: 0, max: 100, step: 0.05 },
  { key: 'max_depth', label: 'Max valid depth', type: 'number', unit: 'm', min: 0.1, max: 1000, step: 0.5 },
]
export const EXTRINSIC_FIELDS: Field[] = [
  { key: 'tx', label: 'tx', type: 'number', unit: 'm', min: -1000, max: 1000, step: 0.001 },
  { key: 'ty', label: 'ty', type: 'number', unit: 'm', min: -1000, max: 1000, step: 0.001 },
  { key: 'tz', label: 'tz', type: 'number', unit: 'm', min: -1000, max: 1000, step: 0.001 },
  { key: 'rx', label: 'rx (roll)', type: 'number', unit: '°', min: -360, max: 360, step: 0.1 },
  { key: 'ry', label: 'ry (pitch)', type: 'number', unit: '°', min: -360, max: 360, step: 0.1 },
  { key: 'rz', label: 'rz (yaw)', type: 'number', unit: '°', min: -360, max: 360, step: 0.1 },
]
