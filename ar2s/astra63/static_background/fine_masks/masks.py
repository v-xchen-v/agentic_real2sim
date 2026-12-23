"""Crop-coordinate polygons, tight masks and uncertainty-dependent exclusions."""
import cv2
import numpy as np
from ...scene_spec import require

LABELS = ['robot', 'gripper', 'can', 'bowl', 'person', 'moving_shadow', 'other_dynamic']


def to_source(points, image):
    p = np.asarray(points, dtype=float)
    width, height = image['sent_size']
    x, y, crop_width, crop_height = image['crop_xywh']
    # Pixel-center mapping: both resize and native/full-image coordinates agree.
    return (p + .5) * [crop_width / width, crop_height / height] - .5 + [x, y]


def hole_errors(reply, images):
    """Reject every other geometry error before reporting repairable containment errors."""
    require(isinstance(reply.get('polygons'), list), 'Missing polygons')
    mapping = {image['id']: image for image in images}
    labels = set()
    for polygon in reply['polygons']:
        require(polygon['image_id'] in mapping, 'Unknown image coordinate frame')
        require(polygon['label'] in LABELS, 'Unknown polygon label')
        require(polygon['uncertainty'] in ('low', 'medium', 'high'), 'Unknown uncertainty')
        image = mapping[polygon['image_id']]
        width, height = image['sent_size']
        for points in [polygon['points'], *polygon['holes']]:
            a = np.asarray(points, float)
            require(a.ndim == 2 and a.shape[1] == 2 and 3 <= len(a) <= 512 and np.isfinite(a).all(), 'Invalid polygon points')
            require((a >= 0).all() and (a[:, 0] < width).all() and (a[:, 1] < height).all(), 'Polygon outside referenced image')
            require(abs(cv2.contourArea(a.astype(np.float32))) > 1, 'Degenerate polygon')
        require(polygon['label'] != 'bowl' or not polygon['holes'], 'Transparent bowl must exclude its whole silhouette')
        labels.add(polygon['label'])
    require('robot' in labels and 'bowl' in labels, 'Robot and stationary transparent bowl must be excluded')

    errors = []
    for i, polygon in enumerate(reply['polygons']):
        outer = np.asarray(polygon['points'], np.float32)
        for j, ring in enumerate(polygon['holes']):
            outside = [k for k, p in enumerate(ring)
                       if cv2.pointPolygonTest(outer, tuple(map(float, p)), False) < 0]
            if outside:
                errors.append(dict(polygon_index=i, hole_index=j, outside_vertices=outside))
    return errors


def validate_reply(reply, images):
    require(not hole_errors(reply, images), 'Hole outside outer polygon')
    return reply


def raster_masks(reply, images, config):
    validate_reply(reply, images)
    width, height = config['source_size']
    mapping = {image['id']: image for image in images}
    tight = np.zeros((height, width), np.uint8)
    shadows = tight.copy()
    exclusion = tight.copy()
    for polygon in reply['polygons']:
        image = mapping[polygon['image_id']]
        layer = np.zeros_like(tight)
        points = np.rint(to_source(polygon['points'], image)).astype(np.int32)
        cv2.fillPoly(layer, [points], 1)
        for hole in polygon['holes']:
            cv2.fillPoly(layer, [np.rint(to_source(hole, image)).astype(np.int32)], 0)
        if polygon['label'] == 'moving_shadow':
            shadows |= layer
        else:
            tight |= layer
        radius = config['dilation_native_px'][polygon['uncertainty']]
        require(isinstance(radius, int) and 0 <= radius <= 16, 'Invalid native-pixel uncertainty margin')
        if radius:
            layer = cv2.dilate(layer, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * radius + 1, 2 * radius + 1)))
        exclusion |= layer
    # Preserve any excluded native pixel when feeding the existing 640x360 reconstruction.
    reduced = exclusion.reshape(height // 2, 2, width // 2, 2).max(axis=(1, 3))
    return {'tight': tight.astype(bool), 'shadows': shadows.astype(bool),
            'exclusion': exclusion.astype(bool), 'reconstruction': reduced.astype(bool)}
