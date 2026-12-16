"""Same background geometry/color processing, with explicitly supplied finer masks."""
import cv2
import numpy as np
from ...measurement_geometry import GeometryConfig, stereo_depth, epipolar_report
from ...scene_spec import require
from ..reconstruction import temporal_background, stability_report, scaled_calibration, masked_median


def reconstruct(frames, masks, calibration, config, progress=print):
    cv2.setNumThreads(1); cv2.setRNGSeed(0)
    indices = config['frame_indices']
    images = np.stack([frames[i][0] for i in indices])
    require(masks.shape == images.shape[:3], 'Fine-mask frame/image mismatch')
    background = temporal_background(images, masks, config)
    stability = stability_report(images, masks)
    scaled = scaled_calibration(calibration, config['width'])
    cfg = GeometryConfig(num_disparities=config['disparities'], lr_tolerance_px=config['lr_tolerance_px'],
                         min_depth_m=config['depth_range_m'][0], max_depth_m=config['depth_range_m'][1])
    depths, reports = [], []
    for j, index in enumerate(indices):
        left, right = [cv2.cvtColor(im, cv2.COLOR_BGR2GRAY) for im in frames[index]]
        epi = epipolar_report(left, right); require(epi['passed'], 'Stereo epipolar validation failed')
        arrays, stats = stereo_depth(left, right, scaled, cfg)
        depth = arrays['depth_m'].copy(); depth[masks[j]] = np.nan; depths.append(depth)
        reports.append({'frame_index': index, 'epipolar': epi, 'stereo': stats})
        if progress: progress(f'Fine background stereo {index}: {stats["valid_fraction"]:.1%} valid')
    depths = np.stack(depths); depth = masked_median(depths); n = np.isfinite(depths).sum(0)
    mad = masked_median(np.abs(depths - depth))
    valid = background['observed'] & (n >= config['min_depth_observations'])
    valid &= np.isfinite(depth) & (mad <= config['depth_relative_mad'] * depth)
    valid = cv2.erode(valid.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    depth[~valid] = np.nan
    require(valid.sum() > 1000, 'Too few supported metric background pixels')
    return {**background, 'depth': depth, 'depth_valid': valid, 'depth_count': n, 'depth_mad': mad,
            'masks': masks, 'images': images, 'K': np.array(scaled['left']['K']),
            'stereo_reports': reports, 'stability': stability}
