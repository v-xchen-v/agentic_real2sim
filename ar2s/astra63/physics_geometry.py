"""Deterministic convex cells for the already-known CP1 revolution profiles."""
from __future__ import annotations

import numpy as np
import trimesh
from scipy.spatial import cKDTree

from .scene_geometry import revolution_mesh
from .scene_spec import require


def load_mesh(path):
    mesh = trimesh.load(str(path), force='mesh', process=True)
    require(isinstance(mesh, trimesh.Trimesh) and len(mesh.vertices) > 3
            and np.isfinite(mesh.vertices).all() and mesh.is_watertight
            and mesh.is_winding_consistent and mesh.volume > 0, 'Invalid closed source mesh')
    return mesh


def verify_profile_mesh(plan, mesh):
    """Reject stale plans rather than silently reconstructing an earlier CP1 shape."""
    vertices, faces = revolution_mesh(plan, 96)
    vertices = np.asarray(vertices)
    error = max(cKDTree(mesh.vertices).query(vertices)[0].max(),
                cKDTree(vertices).query(mesh.vertices)[0].max())
    require(error < 1e-8, 'Selected profile does not match packaged CP1 mesh')
    triangles = [[f[0], f[j], f[j+1]] for f in faces for j in range(1, len(f)-1)]
    expected = trimesh.Trimesh(vertices, triangles, process=True)
    require(abs(expected.volume-mesh.volume) < mesh.volume*1e-7, 'Profile/source topology volume mismatch')
    return float(error)


def profile_sections(plan):
    h = plan['height']['value_m']
    radius = plan['outer_diameter']['value_m']/2
    profile = np.asarray(plan['outer_profile_zr'], float)
    require(plan['geometry'] in ('closed_revolution', 'open_bowl')
            and np.isfinite(profile).all() and profile.ndim == 2 and profile.shape[1] == 2
            and np.all(np.diff(profile[:, 0]) > 0) and profile[0, 0] == 0
            and profile[-1, 0] == 1 and np.all(profile[:, 1] > 0)
            and h > 0 and radius > 0, 'Invalid revolution profile')
    z = profile[:, 0]*h
    outer = profile[:, 1]*radius
    floor, thickness = h, 0.
    if plan['geometry'] == 'open_bowl':
        floor = h-plan['cavity_depth']['value_m']
        thickness = radius-plan['inner_opening_diameter']['value_m']/2
        require(0 < floor < h and 0 < thickness < outer.min(), 'Invalid open cavity')
    levels = sorted(set(z.tolist()+[floor]))
    result = []
    for lo, hi in zip(levels, levels[1:]):
        radii = np.interp([lo, hi], z, outer)
        inner = radii-thickness if lo >= floor and floor < h else np.zeros(2)
        result.append({'z': [lo, hi], 'outer': radii.tolist(), 'inner': inner.tolist()})
    return result


def convex_cells(plan, segments=48):
    require(isinstance(segments, int) and 16 <= segments <= 192 and segments % 4 == 0,
            'Collision segments must be a multiple of four in [16,192]')
    angles = np.arange(segments)*2*np.pi/segments
    circle = np.column_stack((np.cos(angles), np.sin(angles)))
    cells = []
    sections = profile_sections(plan)
    if plan['geometry'] == 'closed_revolution':
        # A stack of very thin solid frusta exposes internal horizontal contact
        # faces after soft-contact penetration. Use one continuous central core
        # and a disjoint annular skin instead; retain the exact outer profile.
        core_radius = min(min(s['outer']) for s in sections)
        vertices = np.concatenate([np.column_stack((circle*core_radius,np.full(segments,z)))
                                   for z in (0.,plan['height']['value_m'])])
        cells.append(('core',trimesh.convex.convex_hull(vertices)))
        for section in sections:section['inner'] = [core_radius,core_radius]
    for slab, section in enumerate(sections):
        z, outer, inner = (section[k] for k in ('z', 'outer', 'inner'))
        if np.allclose(outer,inner,atol=1e-14,rtol=0):continue
        if max(inner) == 0:
            vertices = np.concatenate([np.column_stack((circle*r, np.full(segments, zz))) for r,zz in zip(outer,z)])
            cells.append((f'layer_{slab:02d}', trimesh.convex.convex_hull(vertices)))
        else:
            for i in range(segments):
                arc = circle[[i,(i+1)%segments]]
                vertices = np.concatenate([np.column_stack((arc*r, [zz, zz]))
                                           for k,zz in enumerate(z) for r in (inner[k],outer[k])])
                cells.append((f'layer_{slab:02d}_sector_{i:03d}', trimesh.convex.convex_hull(vertices)))
    # Merge a convex bowl base exactly, removing needless internal slab faces.
    if plan['geometry'] == 'open_bowl':
        base = [(n,m) for n,m in cells if '_sector_' not in n]
        if len(base) > 1:
            hull = trimesh.convex.convex_hull(np.concatenate([m.vertices for _,m in base]))
            volume = sum(m.volume for _,m in base)
            if abs(hull.volume-volume) < volume*1e-10:
                cells = [('base',hull)]+[(n,m) for n,m in cells if '_sector_' in n]
    require(all(m.is_watertight and m.volume > 0 and m.is_convex for _,m in cells), 'Invalid convex collision cell')
    return cells


def inertia_from_mesh(mesh, mass):
    require(np.isfinite(mass) and mass > 0, 'Mass must be positive')
    tensor = mesh.moment_inertia * (mass/mesh.volume)
    eigen = np.linalg.eigvalsh(tensor)
    require(np.isfinite(tensor).all() and np.all(eigen > 0)
            and eigen[-1] <= eigen[:2].sum()+1e-12, 'Invalid rigid-body inertia')
    return {'mass_kg': mass, 'center_of_mass_local_m': mesh.center_mass.tolist(),
            'tensor_com_local_kg_m2': tensor.tolist(),
            'fullinertia_mujoco': [float(tensor[i,j]) for i,j in [(0,0),(1,1),(2,2),(0,1),(0,2),(1,2)]],
            'principal_moments_kg_m2': eigen.tolist(), 'source_volume_m3': float(mesh.volume),
            'effective_uniform_density_kg_m3': mass/float(mesh.volume),
            'method': 'Uniform mass over closed CP1 geometry volume; normalized to declared total mass, NOT material-density mass estimation'}


def export_obj(mesh, path):
    # Full double precision: thin walls should not suffer the default OBJ rounding.
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('# CP2-M2 convex collision; object-local metres\n'+
                    ''.join('v '+' '.join(format(float(v), '.17g') for v in p)+'\n' for p in mesh.vertices)+
                    ''.join('f '+' '.join(str(int(v)+1) for v in f)+'\n' for f in mesh.faces))
