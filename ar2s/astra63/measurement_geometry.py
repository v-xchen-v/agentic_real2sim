"""Deterministic, conservative stereo measurements. All lengths are metres.

OpenCV SGBM is an explicit lightweight backend, not FoundationStereo or a VLM
depth estimate. Invalid depths remain NaN; never interpolate them into evidence.
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from .scene_spec import require


@dataclass(frozen=True)
class GeometryConfig:
    num_disparities: int = 256
    block_size: int = 7
    lr_tolerance_px: float = 1.0
    min_texture_std: float = 2.0
    min_depth_m: float = 0.25
    max_depth_m: float = 4.0
    boundary_erosion_px: int = 3
    plane_inlier_distance_m: float = 0.008
    min_plane_points: int = 100
    plane_min_inlier_fraction: float = 0.55
    plane_trials: int = 512
    cross_view_plane_angle_deg: float = 5.0
    cross_view_plane_distance_m: float = 0.02
    random_seed: int = 0


def validate_rectification(camera: dict, evidence: dict) -> None:
    require(evidence["serial"] == camera["serial"], "Stereo camera serial mismatch")
    left = np.asarray(evidence["left"]["K"], float)
    right = np.asarray(evidence["right"]["K"], float)
    require(left.shape == right.shape == (3, 3) and np.isfinite(left).all() and np.isfinite(right).all(),
            "Invalid rectified intrinsics")
    require(np.allclose(left, camera["K_left"], atol=1e-4, rtol=0), "Rectified K differs from M1")
    require(left[0, 0] > 0 and left[1, 1] > 0 and np.allclose(left[2], [0, 0, 1]), "Invalid focal length")
    require(np.allclose(left[:2, :2], right[:2, :2], atol=1e-4)
            and abs(left[1, 2] - right[1, 2]) < 1e-4, "Non-horizontal/unmatched stereo intrinsics")
    for eye in ("left", "right"):
        require(evidence[eye]["image_size"] == camera["eye_size"], "Stereo resolution mismatch")
        require(np.allclose(evidence[eye]["distortion"], 0), "Images must be rectified, not raw distorted views")
    require(np.isclose(evidence["baseline_m"], camera["baseline_m"], rtol=0, atol=1e-8), "Baseline mismatch")
    transform = np.asarray(evidence["sdk_stereo_transform_mm"], float)
    require(transform.shape == (4, 4) and np.isfinite(transform).all()
            and np.allclose(transform[:3, :3], np.eye(3), atol=1e-5)
            and np.allclose(transform[1:3, 3], 0, atol=1e-4)
            and np.isclose(transform[0, 3] / 1000, camera["baseline_m"], atol=1e-8)
            and np.allclose(transform[3], [0, 0, 0, 1]), "Unsupported stereo transform")


def epipolar_report(left: np.ndarray, right: np.ndarray) -> dict:
    """Independent sparse image check before dense horizontal stereo matching."""
    sift = cv2.SIFT_create(nfeatures=4000)
    kl, dl = sift.detectAndCompute(left, None)
    kr, dr = sift.detectAndCompute(right, None)
    matches = [] if dl is None or dr is None or len(dr) < 2 or len(dl) < 2 else cv2.BFMatcher().knnMatch(dl, dr, k=2)
    # Do NOT pre-filter by vertical residual: that would make this check circular.
    good = [pair[0] for pair in matches if len(pair) == 2 and pair[0].distance < 0.7 * pair[1].distance]
    reverse = [] if not matches else cv2.BFMatcher().knnMatch(dr, dl, k=2)
    reverse_pairs = {(p[0].queryIdx, p[0].trainIdx) for p in reverse if len(p) == 2 and p[0].distance < 0.7 * p[1].distance}
    good = [m for m in good if (m.trainIdx, m.queryIdx) in reverse_pairs]
    pairs = np.array([[*kl[m.queryIdx].pt, *kr[m.trainIdx].pt] for m in good], dtype=float).reshape(-1, 4)
    raw_residual = np.abs(pairs[:, 1] - pairs[:, 3])
    inlier = np.zeros(len(pairs), bool)
    if len(pairs) >= 20:
        cv2.setRNGSeed(0)
        # Estimate a GENERAL F, without imposing horizontal epipolar lines. A
        # vertically shifted pair still fits F but must fail the residual check.
        fundamental, accepted = cv2.findFundamentalMat(pairs[:, :2], pairs[:, 2:],
                                                       cv2.USAC_MAGSAC, 1.0, .999, 10000)
        if fundamental is not None and accepted is not None:
            inlier = accepted.ravel().astype(bool)
    clean = pairs[inlier]
    residual = np.abs(clean[:, 1] - clean[:, 3])
    horizontal = clean[:, 0] - clean[:, 2]
    count = len(clean)
    result = {"method": "Mutual SIFT ratio 0.7 + unconstrained fundamental-matrix MAGSAC (1px); no horizontal prefilter",
              "matches": len(good), "geometry_inliers": count,
              "raw_p90_abs_vertical_px": float(np.percentile(raw_residual, 90)) if len(good) else None,
              "median_abs_vertical_px": float(np.median(residual)) if count else None,
              "p90_abs_vertical_px": float(np.percentile(residual, 90)) if count else None,
              "positive_disparity_fraction": float(np.mean(horizontal > 0)) if count else None}
    result["passed"] = bool(count >= 20 and count / max(len(good), 1) >= .6 and np.median(residual) < 0.75
                             and np.percentile(residual, 90) < 2 and np.mean(horizontal > 0) > 0.8)
    return result


def disparity_to_depth(disparity: np.ndarray, k_left: np.ndarray, k_right: np.ndarray,
                       baseline_m: float) -> np.ndarray:
    # Offset of rectified principal points must not be mistaken for parallax.
    corrected = disparity - (k_left[0, 2] - k_right[0, 2])
    result = np.full(disparity.shape, np.nan, np.float32)
    valid = np.isfinite(corrected) & (corrected > 0)
    result[valid] = k_left[0, 0] * baseline_m / corrected[valid]
    return result


def stereo_depth(left: np.ndarray, right: np.ndarray, calibration: dict,
                 cfg: GeometryConfig) -> tuple[dict, dict]:
    require(left.shape == right.shape and left.ndim == 2, "Stereo grayscale images must match")
    require(cfg.num_disparities > 0 and cfg.num_disparities % 16 == 0
            and cfg.num_disparities < left.shape[1], "Invalid disparity search range")
    require(cfg.block_size >= 3 and cfg.block_size % 2 == 1, "Block size must be odd and >=3")
    params = dict(numDisparities=cfg.num_disparities, blockSize=cfg.block_size,
                  P1=8 * cfg.block_size ** 2, P2=32 * cfg.block_size ** 2,
                  disp12MaxDiff=-1, uniquenessRatio=12, speckleWindowSize=100,
                  speckleRange=2, preFilterCap=31, mode=cv2.STEREO_SGBM_MODE_SGBM_3WAY)
    dl = cv2.StereoSGBM_create(minDisparity=0, **params).compute(left, right).astype(np.float32) / 16
    dr = cv2.StereoSGBM_create(minDisparity=-cfg.num_disparities + 1, **params).compute(right, left).astype(np.float32) / 16
    yy, xx = np.indices(dl.shape)
    xr = np.rint(xx - dl).astype(int)
    in_bounds = (xr >= 0) & (xr < left.shape[1])
    sampled = dr[yy, np.clip(xr, 0, left.shape[1] - 1)]
    lr_error = np.abs(dl + sampled)
    gray = left.astype(np.float32)
    mean = cv2.boxFilter(gray, -1, (7, 7))
    std = np.sqrt(np.maximum(0, cv2.boxFilter(gray ** 2, -1, (7, 7)) - mean ** 2))
    valid = (dl > 0) & (dl < cfg.num_disparities - 1) & in_bounds
    valid &= (sampled < 0) & (sampled > -cfg.num_disparities) & (lr_error <= cfg.lr_tolerance_px)
    valid &= std >= cfg.min_texture_std
    kl, kr = np.array(calibration["left"]["K"]), np.array(calibration["right"]["K"])
    depth = disparity_to_depth(dl, kl, kr, calibration["baseline_m"])
    valid &= np.isfinite(depth) & (depth >= cfg.min_depth_m) & (depth <= cfg.max_depth_m)
    depth[~valid] = np.nan
    uncertainty = depth ** 2 / (kl[0, 0] * calibration["baseline_m"])
    arrays = {"disparity_px": dl, "depth_m": depth, "valid": valid,
              "lr_error_px": lr_error, "texture_std": std,
              "depth_sensitivity_m_per_disparity_px": uncertainty}
    stats = {"valid_pixels": int(valid.sum()), "valid_fraction": float(valid.mean()),
             "depth_formula": "fx * baseline / (disparity - (cx_left - cx_right))",
             "depth_sensitivity_note": "First-order change for 1 px disparity error, NOT a calibrated confidence interval",
             "filled_or_interpolated_depth": False}
    return arrays, stats


def points_from_depth(depth: np.ndarray, k: np.ndarray, t_camera_from_world: np.ndarray) -> np.ndarray:
    yy, xx = np.indices(depth.shape)
    camera = np.stack(((xx - k[0, 2]) * depth / k[0, 0],
                       (yy - k[1, 2]) * depth / k[1, 1], depth), axis=-1)
    # Row-vector inverse of p_camera = R p_world + t.
    return (camera - t_camera_from_world[:3, 3]) @ t_camera_from_world[:3, :3]


def polygon_mask(polygons: list, size: tuple[int, int], erosion: int = 0) -> np.ndarray:
    width, height = size
    mask = np.zeros((height, width), np.uint8)
    for polygon in polygons:
        p = np.asarray(polygon, float)
        require(p.ndim == 2 and p.shape[1] == 2 and len(p) >= 3 and np.isfinite(p).all(), "Invalid polygon")
        require(np.all(p >= 0) and np.all(p[:, 0] < width) and np.all(p[:, 1] < height), "Polygon out of bounds")
        # Crossing polygon edges can silently mark unrelated pixels as foreground.
        def cross(a, b, c):
            return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        for i in range(len(p)):
            for j in range(i + 2, len(p)):
                if i == 0 and j == len(p) - 1:
                    continue
                a, b, c, d = p[i], p[(i + 1) % len(p)], p[j], p[(j + 1) % len(p)]
                require(not (cross(a, b, c) * cross(a, b, d) < 0 and cross(c, d, a) * cross(c, d, b) < 0),
                        "Self-intersecting polygon")
        contour = np.rint(p).astype(np.int32)
        require(abs(cv2.contourArea(contour)) >= 25, "Polygon too small or degenerate")
        cv2.fillPoly(mask, [contour], 1)
    if erosion:
        mask = cv2.erode(mask, np.ones((2 * erosion + 1,) * 2, np.uint8))
    return mask.astype(bool)


def fit_plane(points: np.ndarray, camera_center: np.ndarray, cfg: GeometryConfig) -> dict:
    pts = points[np.isfinite(points).all(axis=1)]
    if len(pts) < cfg.min_plane_points:
        return {"status": "insufficient_points", "points": len(pts)}
    rng = np.random.default_rng(cfg.random_seed)
    if len(pts) > 8000:
        pts = pts[rng.choice(len(pts), 8000, replace=False)]
    best = np.zeros(len(pts), bool)
    for _ in range(cfg.plane_trials):
        a, b, c = pts[rng.choice(len(pts), 3, replace=False)]
        normal = np.cross(b - a, c - a)
        norm = np.linalg.norm(normal)
        if norm < 1e-8:
            continue
        normal /= norm
        residual = np.abs(np.sum((pts - a) * normal, axis=1))
        inliers = residual < cfg.plane_inlier_distance_m
        if inliers.sum() > best.sum():
            best = inliers
    if best.sum() < cfg.min_plane_points or best.mean() < cfg.plane_min_inlier_fraction:
        return {"status": "no_dominant_plane", "points": len(pts), "inlier_fraction": float(best.mean())}
    center = pts[best].mean(axis=0)
    _, singular, vt = np.linalg.svd(pts[best] - center, full_matrices=False)
    if singular[1] / np.sqrt(best.sum()) < 0.02:
        return {"status": "degenerate_support_points", "points": len(pts)}
    normal = vt[-1]
    if np.dot(camera_center - center, normal) < 0:
        normal = -normal
    offset = -float(np.dot(normal, center))
    residual = np.abs(pts @ normal + offset)
    selected = residual < cfg.plane_inlier_distance_m
    return {"status": "candidate", "normal_world": normal.tolist(), "offset_m": offset,
            "equation": "dot(normal_world, point_world) + offset_m = 0",
            "orientation": "normal faces observing camera; gravity direction not independently verified",
            "centroid_world_m": center.tolist(), "points": len(pts), "inliers": int(selected.sum()),
            "inlier_fraction": float(selected.mean()),
            "rms_residual_m": float(np.sqrt(np.mean(residual[selected] ** 2))),
            "p95_residual_m": float(np.percentile(residual[selected], 95)),
            "limitations": ["Plane inferred only from model-selected visible support patches",
                            "Physical table edges and sink cutout are not measured by this fit"]}


def compare_planes(a: dict, b: dict, cfg: GeometryConfig) -> dict:
    if a["status"] != "candidate" or b["status"] != "candidate":
        return {"status": "insufficient_data", "passed": False}
    na, nb = np.array(a["normal_world"]), np.array(b["normal_world"])
    angle = float(np.degrees(np.arccos(np.clip(abs(np.dot(na, nb)), 0, 1))))
    distances = [abs(np.dot(na, b["centroid_world_m"]) + a["offset_m"]),
                 abs(np.dot(nb, a["centroid_world_m"]) + b["offset_m"])]
    passed = angle <= cfg.cross_view_plane_angle_deg and max(distances) <= cfg.cross_view_plane_distance_m
    return {"status": "consistent_candidates" if passed else "conflict", "passed": bool(passed),
            "normal_angle_deg": angle, "centroid_to_other_plane_m": [float(x) for x in distances],
            "limitations": "Agreement is a diagnostic on shared input/calibration, not independent metric ground truth"}


def surface_measurement(points: np.ndarray, plane: dict, surface_kind: str) -> dict:
    """Report observed surface bounds, not full-object dimensions from a coarse mask."""
    pts = points[np.isfinite(points).all(axis=1)]
    result = {"surface_points": len(pts), "status": "insufficient_points",
              "full_dimensions_m": None, "T_world_from_object": None,
              "limitations": ["Coarse model-selected regions are not exact object silhouettes",
                              "Visible point extent is not full object width/diameter or hidden geometry"]}
    if len(pts) < 50:
        return result
    lo, hi = np.percentile(pts, [5, 95], axis=0)
    result.update(status="visible_surface_candidate", median_world_m=np.median(pts, axis=0).tolist(),
                  visible_world_bounds_p05_p95_m=[lo.tolist(), hi.tolist()])
    if plane["status"] == "candidate":
        heights = pts @ np.array(plane["normal_world"]) + plane["offset_m"]
        result["signed_distance_to_support_p05_p50_p95_m"] = np.percentile(heights, [5, 50, 95]).tolist()
        result["fraction_below_support_by_more_than_1cm"] = float(np.mean(heights < -0.01))
    if surface_kind in {"transparent_or_specular", "unknown"}:
        result["status"] = "untrusted_surface_depth"
        result["limitations"].append("Stereo may match transmitted background/reflections; these points cannot be asserted as the object's surface")
    return result
