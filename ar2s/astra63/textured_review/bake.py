"""Bake this CP1 can's sRGB vertex colors to cylindrical/cap UVs, without remeshing."""
from pathlib import Path
import cv2
import numpy as np
from scipy.ndimage import distance_transform_edt
from ..scene_spec import require


def srgb_to_linear(c):
    return np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4)


def linear_to_srgb(c):
    c = np.clip(c, 0, 1)
    return np.where(c <= .0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - .055)


def read_colored_obj(path):
    vertices, colors, faces = [], [], []
    with Path(path).open() as stream:
        for line in stream:
            parts = line.split()
            if not parts:
                continue
            if parts[0] == 'v':
                require(len(parts) == 7, 'Expected XYZ and sRGB vertex colors')
                vertices.append([float(x) for x in parts[1:4]])
                colors.append([float(x) for x in parts[4:7]])
            elif parts[0] == 'f':
                require(len(parts) == 4, 'Expected triangulated CP1 OBJ')
                faces.append([int(x.split('/')[0]) - 1 for x in parts[1:]])
    v, c, f = np.array(vertices), np.array(colors), np.array(faces, dtype=np.int32)
    require(v.ndim == 2 and v.shape == c.shape and v.shape[1] == 3 and len(f) > 0, 'Invalid colored OBJ')
    require(np.isfinite(v).all() and np.isfinite(c).all() and (c >= 0).all() and (c <= 1).all(), 'Invalid OBJ numbers')
    require(f.min() >= 0 and f.max() < len(v), 'Invalid OBJ indices')
    return v, c, f


def can_uv(vertices, faces, width=1024, side_height=1024, cap_size=512, padding=8):
    """Return per-corner pixel centers, plus side=0/lid=1/bottom=2 chart IDs."""
    require(width == 2 * cap_size and min(width, side_height, cap_size) > 4 * padding, 'Invalid atlas dimensions')
    tri = vertices[faces]
    normals = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    flat = np.abs(normals[:, 2]) > np.linalg.norm(normals[:, :2], axis=1)
    lo, hi = vertices[:, 2].min(), vertices[:, 2].max()
    require(hi > lo, 'Can has zero height')
    charts = np.where(flat, np.where(tri[:, :, 2].mean(axis=1) > (lo + hi) / 2, 1, 2), 0)
    theta = np.mod(np.arctan2(tri[:, :, 1], tri[:, :, 0]) / (2 * np.pi), 1)
    seam = np.ptp(theta, axis=1) > .5
    theta = np.where(seam[:, None] & (theta < .5), theta + 1, theta)
    xy = np.empty((len(faces), 3, 2))
    xy[:, :, 0] = theta * width - .5
    xy[:, :, 1] = padding + (1 - (tri[:, :, 2] - lo) / (hi - lo)) * (side_height - 1 - 2 * padding)
    radius = np.linalg.norm(vertices[:, :2], axis=1).max()
    require(radius > 0, 'Can has zero radius')
    for chart in (1, 2):
        mask = charts == chart
        xy[mask, :, 0] = (chart - 1) * cap_size + padding + (tri[mask, :, 0] / radius + 1) / 2 * (cap_size - 1 - 2 * padding)
        xy[mask, :, 1] = side_height + padding + (1 - tri[mask, :, 1] / radius) / 2 * (cap_size - 1 - 2 * padding)
    return xy, charts


def rasterize(vertices, colors, faces, xy, charts, width, height, side_height):
    """Interpolate in linear light, fill chart gutters independently, wrap the side seam."""
    canvas = np.zeros((height, width, 3), np.float64)
    valid = np.zeros((height, width), bool)
    linear = srgb_to_linear(colors)
    for index, (corners, chart) in enumerate(zip(xy, charts)):
        x0, y0 = np.floor(corners.min(axis=0)).astype(int)
        x1, y1 = np.ceil(corners.max(axis=0)).astype(int)
        y0, y1 = max(0, y0), min(height - 1, y1)
        if y0 > y1:
            continue
        yy, xx = np.mgrid[y0:y1 + 1, x0:x1 + 1]
        a, b, c = corners
        denominator = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
        if abs(denominator) < 1e-12:
            continue
        w0 = ((b[1] - c[1]) * (xx - c[0]) + (c[0] - b[0]) * (yy - c[1])) / denominator
        w1 = ((c[1] - a[1]) * (xx - c[0]) + (a[0] - c[0]) * (yy - c[1])) / denominator
        w2 = 1 - w0 - w1
        inside = (w0 >= -1e-8) & (w1 >= -1e-8) & (w2 >= -1e-8)
        if chart:
            inside &= (xx >= 0) & (xx < width)
        u, v = xx[inside] % width, yy[inside]
        canvas[v, u] = np.stack((w0[inside], w1[inside], w2[inside]), axis=1) @ linear[faces[index]]
        valid[v, u] = True
    counts = []
    for ys, xs in ((slice(0, side_height), slice(None)),
                   (slice(side_height, height), slice(0, width // 2)),
                   (slice(side_height, height), slice(width // 2, width))):
        mask = valid[ys, xs]
        require(mask.any(), 'Empty UV chart')
        counts.append(int(mask.sum()))
        nearest = distance_transform_edt(~mask, return_distances=False, return_indices=True)
        panel = canvas[ys, xs]
        panel[:] = panel[tuple(nearest)]
    return np.rint(linear_to_srgb(canvas) * 255).astype(np.uint8), counts


def bake_can(source, output, width=1024, side_height=1024, cap_size=512):
    output.mkdir(parents=True, exist_ok=True)
    v, c, f = read_colored_obj(source)
    xy, charts = can_uv(v, f, width, side_height, cap_size)
    height = side_height + cap_size
    rgb, counts = rasterize(v, c, f, xy, charts, width, height, side_height)
    texture = output / 'beverage_can.png'
    require(cv2.imwrite(str(texture), cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)), 'Cannot save texture')
    uv = (xy + .5) / np.array([width, height])
    uv[:, :, 1] = 1 - uv[:, :, 1]
    obj = output / 'beverage_can.obj'
    with obj.open('w') as stream:
        stream.write('# CP1 coordinates and triangles unchanged; per-corner UVs; PNG uses vflip=false; MuJoCo OBJ loader already flips V\n')
        for point in v:
            stream.write('v ' + ' '.join(format(float(x), '.17g') for x in point) + '\n')
        for point in uv.reshape(-1, 2):
            stream.write('vt ' + ' '.join(format(float(x), '.17g') for x in point) + '\n')
        for i, face in enumerate(f):
            stream.write('f ' + ' '.join(f'{int(vertex) + 1}/{3 * i + j + 1}' for j, vertex in enumerate(face)) + '\n')
    return {'vertices': len(v), 'triangles': len(f), 'texture_size': [width, height],
            'charts': ['cylindrical_side', 'planar_lid', 'planar_bottom'],
            'uv_convention': 'Export standard OBJ V=1-image_Y; MuJoCo OBJ import flips V internally; PNG vflip=false.',
            'chart_triangles': [int((charts == i).sum()) for i in range(3)],
            'chart_covered_texels': counts, 'geometry_modified': False,
            'interpolation': 'linear RGB barycentric interpolation, PNG encoded sRGB; separate chart gutters',
            'renderer_color_policy': 'legacy MuJoCo display: colorspace=linear prevents second sRGB decoding; emission=1 preserves baked illumination',
            'limitations': 'UV resampling approximates existing vertex colors; no added image detail, no unobserved surface recovery.'}
