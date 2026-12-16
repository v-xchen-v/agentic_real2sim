"""Appearance-only model: supplied robot, collisions and saved-state layout stay fixed."""
from pathlib import Path
import xml.etree.ElementTree as ET
import mujoco
import numpy as np
from scipy.spatial import cKDTree
from ..scene_spec import require

VISUALS = ('beverage_can_visual', 'receiving_bowl_visual')


def assert_physics_equal(original, colored):
    require((original.nq, original.nv, original.na, original.nu, original.nbody, original.ngeom) ==
            (colored.nq, colored.nv, colored.na, colored.nu, colored.nbody, colored.ngeom), 'Physics layout changed')
    fields = ['qpos0', 'qpos_spring', 'body_parentid', 'body_pos', 'body_quat', 'body_ipos', 'body_iquat',
              'body_mass', 'body_inertia', 'body_invweight0', 'body_subtreemass', 'body_gravcomp', 'body_mocapid', 'body_jntadr', 'body_jntnum',
              'site_pos', 'site_quat', 'site_bodyid', 'cam_pos', 'cam_quat', 'cam_bodyid', 'cam_fovy',
              'cam_intrinsic', 'cam_resolution', 'cam_sensorsize', 'exclude_signature']
    for name in dir(original):
        if name.startswith(('jnt_', 'dof_', 'actuator_', 'eq_', 'tendon_', 'pair_', 'key_')) and isinstance(getattr(original, name), np.ndarray):
            fields.append(name)
    for name in sorted(set(fields)):
        require(np.array_equal(getattr(original, name), getattr(colored, name)), 'Physics changed: ' + name)
    for name in dir(original.opt):
        if name.startswith('_'):
            continue
        value = getattr(original.opt, name)
        if isinstance(value, (np.ndarray, int, float)):
            require(np.array_equal(value, getattr(colored.opt, name)), 'Physics option changed: ' + name)
    geometry_fields = [name for name in dir(original) if name.startswith('geom_') and isinstance(getattr(original, name), np.ndarray)]
    appearance_fields = {'geom_rgba', 'geom_matid', 'geom_texcoord'}
    checked = 0
    for i in range(original.ngeom):
        name = original.geom(i).name
        require(name == colored.geom(i).name, 'Geom identity/order changed')
        if name in VISUALS:
            for model in (original, colored):
                require(model.geom_contype[i] == 0 and model.geom_conaffinity[i] == 0 and model.geom_group[i] == 2,
                        'Appearance geom participates in collision')
            require(original.geom_bodyid[i] == colored.geom_bodyid[i], 'Appearance body changed')
            continue
        for field in geometry_fields:
            if field not in appearance_fields:
                require(np.array_equal(getattr(original, field)[i], getattr(colored, field)[i]), 'Physical geom changed: ' + name + '/' + field)
        if original.geom_type[i] == mujoco.mjtGeom.mjGEOM_MESH:
            a, b = int(original.geom_dataid[i]), int(colored.geom_dataid[i])
            for part in ('vert', 'face'):
                aa, bb = getattr(original, 'mesh_' + part + 'adr')[a], getattr(colored, 'mesh_' + part + 'adr')[b]
                an, bn = getattr(original, 'mesh_' + part + 'num')[a], getattr(colored, 'mesh_' + part + 'num')[b]
                require(an == bn and np.array_equal(getattr(original, 'mesh_' + part)[aa:aa+an],
                        getattr(colored, 'mesh_' + part)[bb:bb+bn]), 'Physical mesh changed: ' + name)
        checked += 1
    return {'passed': True, 'non_appearance_geoms_checked': checked, 'state_dimensions': [original.nq, original.nv, original.na, original.nu],
            'checks': 'Exact body mass/inertia, joints/DOFs, actuators, tendons, constraints, options, keyframes, sites/cameras and non-appearance geom/mesh arrays; visual geoms remain collision-free.'}


def add_can_material(asset, visual_directory):
    # bake_can writes standard OBJ UVs (V = 1 - image Y). MuJoCo's OBJ loader
    # already changes V to 1 - V. Unlike inline XML texcoords, these require
    # an unflipped PNG; vflip=true would sample the opposite atlas region.
    ET.SubElement(asset, 'texture', name='cp1_can_rgb', type='2d',
                  file=str((visual_directory / 'beverage_can.png').resolve()),
                  vflip='false', colorspace='linear')
    ET.SubElement(asset, 'material', name='cp1_can_appearance', texture='cp1_can_rgb',
                  rgba='1 1 1 1', emission='1', specular='0', shininess='0')


def build_model(scene_path, visual_directory, bowl_source, bowl_rgb, bowl_alpha, offscreen_samples=0):
    scene_path = Path(scene_path).resolve()
    root = ET.parse(scene_path).getroot()
    # M3's generated XML has no includes or meshdir; reject other layouts rather than misresolve assets.
    require(not root.findall('.//include'), 'Expected assembled M3 XML')
    compiler = root.find('compiler')
    require(compiler is None or not any(k in compiler.attrib for k in ('meshdir', 'texturedir', 'assetdir')), 'Unexpected M3 asset directories')
    asset = root.find('asset')
    for node in asset:
        if node.get('file'):
            node.set('file', str((scene_path.parent / node.get('file')).resolve()))
    asset.find("mesh[@name='beverage_can_visual']").set('file', str((visual_directory / 'beverage_can.obj').resolve()))
    asset.find("mesh[@name='receiving_bowl_visual']").set('file', str(Path(bowl_source).resolve()))
    add_can_material(asset, visual_directory)
    ET.SubElement(asset, 'material', name='cp1_bowl_tint_preview', rgba=' '.join(map(str, [*bowl_rgb, bowl_alpha])), specular='.3', shininess='.3')
    for name, material in zip(VISUALS, ('cp1_can_appearance', 'cp1_bowl_tint_preview')):
        geom = root.find(f".//worldbody//geom[@name='{name}']")
        require(geom is not None, 'Missing appearance geom ' + name)
        geom.attrib.pop('rgba', None)
        geom.set('material', material)
    original = mujoco.MjModel.from_xml_path(str(scene_path))
    colored = mujoco.MjModel.from_xml_string(ET.tostring(root, encoding='unicode'))
    # Visual extents influence the compiler's angular length scale and scene statistics.
    # Keep baseline values, including camera clip/shadow scales, in this render-only model.
    derived = {'dof_length_max_compiler_delta': float(np.max(np.abs(colored.dof_length - original.dof_length))),
               'policy': 'Copy original dof_length and scene statistics after compiling visual assets.'}
    colored.dof_length[:] = original.dof_length
    for name in ('extent', 'meansize', 'meanmass', 'meaninertia'):
        setattr(colored.stat, name, getattr(original.stat, name))
    colored.stat.center[:] = original.stat.center
    require(offscreen_samples == 0, 'Use supersampled downscaling without MSAA for stable alpha rendering')
    original.vis.quality.offsamples = colored.vis.quality.offsamples = offscreen_samples
    report = assert_physics_equal(original, colored)
    report['compiler_derived_values'] = derived
    report['visual_alignment'] = {}
    for name, source in (('beverage_can_visual', visual_directory / 'beverage_can.obj'),
                         ('receiving_bowl_visual', Path(bowl_source))):
        # OBJ-to-MuJoCo compilation recenters/rotates vertices. Verify that the geom
        # transform compensates this, without applying the CP1 world transform twice.
        points = []
        with source.open() as stream:
            for line in stream:
                if line.startswith('v '):
                    points.append([float(x) for x in line.split()[1:4]])
        points = np.array(points)
        geom = colored.geom(name).id; mesh = int(colored.geom_dataid[geom])
        start, count = colored.mesh_vertadr[mesh], colored.mesh_vertnum[mesh]
        rotation = np.empty(9); mujoco.mju_quat2Mat(rotation, colored.geom_quat[geom])
        local = colored.mesh_vert[start:start + count] @ rotation.reshape(3, 3).T + colored.geom_pos[geom]
        sample = np.linspace(0, len(points) - 1, min(2048, len(points)), dtype=int)
        error = float(cKDTree(local).query(points[sample])[0].max())
        require(error < 2e-7 and np.allclose(np.array([local.min(0), local.max(0)]),
                np.array([points.min(0), points.max(0)]), atol=2e-7, rtol=0), 'Visual mesh shifted/scaled: ' + name)
        report['visual_alignment'][name] = {'sampled_vertices': len(sample), 'max_local_error_m': error,
                                           'bounds_unchanged_within_m': 2e-7}
    return original, colored, report
