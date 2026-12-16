"""Independent MuJoCo collision probes, not a robot/task replay."""
from __future__ import annotations

import xml.etree.ElementTree as ET
import numpy as np
import mujoco

from .physics_geometry import profile_sections
from .physics_xml import add_body, scene_root, numbers
from .scene_spec import require


def compile_fixture(root, path):
    ET.indent(root)
    path.write_text(ET.tostring(root, encoding='unicode')+'\n')
    return mujoco.MjModel.from_xml_path(str(path))


def contact_probes(bowl, plan, config, output):
    root, asset, world = scene_root(config)
    add_body(world, asset, bowl, pose=np.eye(4), dynamic=False)
    radius = config['probe']['sphere_radius_m']
    body = ET.SubElement(world, 'body', name='probe')
    ET.SubElement(body, 'freejoint')
    ET.SubElement(body, 'geom', name='probe', type='sphere', size=str(radius), mass='.01')
    model = compile_fixture(root, output/'probe_contacts.xml')
    data = mujoco.MjData(model)
    probe_id = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_GEOM, 'probe')
    sections = profile_sections(plan)
    shell = [s for s in sections if max(s['inner']) > 0]
    floor, height = shell[0]['z'][0], shell[-1]['z'][1]
    tests = []
    def check(name, position, expect_contact):
        mujoco.mj_resetData(model, data)
        data.qpos[:3] = position
        mujoco.mj_forward(model, data)
        distances = [float(c.dist) for c in data.contact[:data.ncon] if probe_id in (c.geom1,c.geom2)]
        touching = any(d <= 0 for d in distances)
        tests.append({'name':name, 'position_local_m':list(map(float,position)), 'expected_contact':expect_contact,
                      'contact_count':len(distances), 'min_distance_m':min(distances) if distances else None,
                      'passed':bool(touching == expect_contact)})
    # The complete vertical approach must stay empty until the actual cavity floor.
    for i,z in enumerate(np.linspace(floor+radius*2, height+radius*2, 25)):
        check(f'open_axis_{i:02d}', [0,0,z], False)
    check('floor', [0,0,floor+radius*.75], True)
    for j,s in enumerate(shell):
        z = sum(s['z'])/2
        inner = sum(s['inner'])/2
        # Mid-panel and seam probes, all azimuths. Tiny probes expose missing cells.
        for i in range(config['angular_segments']*2):
            theta = i*np.pi/config['angular_segments']
            check(f'wall_{j:02d}_{i:03d}', [(inner-radius*.5)*np.cos(theta),
                                          (inner-radius*.5)*np.sin(theta),z], True)
        # Off-axis free-space checks detect internal hull bridges, not just a clear axis.
        for i in range(8):
            theta = i*np.pi/4
            near_floor = z-floor < radius
            label = 'floor_zone' if near_floor else 'free'
            check(f'{label}_{j:02d}_{i}', [inner*.5*np.cos(theta),inner*.5*np.sin(theta),z], near_floor)
    # Sweep horizontal ring joins too (angular tests above are at layer midpoints).
    for j,s in enumerate(shell[:-1]):
        z, inner = s['z'][1], s['inner'][1]
        for i in range(config['angular_segments']):
            theta = (i+.5)*2*np.pi/config['angular_segments']
            check(f'join_{j:02d}_{i:03d}', [(inner-radius*.5)*np.cos(theta),
                                          (inner-radius*.5)*np.sin(theta),z], True)
    return {'success':all(t['passed'] for t in tests), 'sphere_radius_m':radius, 'test_count':len(tests),
            'failed_count':sum(not t['passed'] for t in tests), 'checks':tests,
            'scope':'Static isolated bowl, mj_forward contacts. Finite probes do not prove absence of all sub-probe-size gaps.'}


def drop_probe(bowl, can, plan, config, output):
    root, asset, world = scene_root(config)
    add_body(world, asset, bowl, pose=np.eye(4), dynamic=False)
    height = plan['height']['value_m']
    floor = height-plan['cavity_depth']['value_m']
    pose = np.eye(4);pose[2,3] = height+config['probe']['drop_start_gap_m']
    add_body(world, asset, can, pose=pose, dynamic=True)
    model = compile_fixture(root, output/'probe_drop.xml')
    data = mujoco.MjData(model)
    steps = int(round(config['probe']['drop_duration_s']/model.opt.timestep))
    samples, min_z, contact_steps = [], float('inf'), 0
    for step in range(steps+1):
        mujoco.mj_forward(model, data)
        min_z = min(min_z,float(data.qpos[2]))
        contact_steps += int(data.ncon > 0)
        if step % 10 == 0:
            samples.append([float(data.time), *data.qpos, *data.qvel, data.ncon])
        if step < steps:mujoco.mj_step(model, data)
    warnings = {mujoco.mjtWarning(i).name:int(w.number) for i,w in enumerate(data.warning) if w.number}
    final_speed = float(np.linalg.norm(data.qvel[:3]))
    passed = (np.isfinite(data.qpos).all() and np.isfinite(data.qvel).all() and not warnings
              and contact_steps > 0 and min_z >= floor-config['probe']['rest_height_tolerance_m']
              and abs(data.qpos[2]-floor) <= config['probe']['rest_height_tolerance_m']
              and np.linalg.norm(data.qpos[:2]) < .005
              and final_speed <= config['probe']['rest_speed_tolerance_m_s'])
    np.savez_compressed(output/'probe_drop_trace.npz', samples=np.array(samples),
                        columns=np.array(['time_s','x','y','z','qw','qx','qy','qz','vx','vy','vz','wx','wy','wz','contacts']))
    return {'success':bool(passed), 'duration_s':float(data.time), 'expected_floor_z_m':floor,
            'initial_can_bottom_z_m':float(pose[2,3]), 'final_can_bottom_z_m':float(data.qpos[2]),
            'minimum_can_bottom_z_m':min_z, 'final_linear_speed_m_s':final_speed,
            'final_qpos':data.qpos.tolist(), 'final_qvel':data.qvel.tolist(),
            'steps_with_contact':contact_steps, 'warnings':warnings,
            'scope':'Actual can collision cells falling into a FIXED isolated bowl. Fixture only; delivered bowl remains dynamic. Not a grasp/place baseline.'}


def check_compiled_scene(model, objects):
    result = []
    for obj in objects:
        body = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_BODY,obj['object_id'])
        inertia = obj['inertia']
        mass = float(model.body_mass[body])
        error = abs(mass-inertia['mass_kg'])
        require(error < 1e-10, 'Compiled body mass differs from explicit mass')
        require(np.allclose(model.body_ipos[body],inertia['center_of_mass_local_m'],atol=1e-9,rtol=0),
                'Compiled center of mass differs')
        require(np.allclose(np.sort(model.body_inertia[body]),inertia['principal_moments_kg_m2'],atol=1e-10,rtol=1e-6),
                'Compiled principal inertia differs')
        require(model.body_jntnum[body] == 1 and model.jnt_type[model.body_jntadr[body]] == mujoco.mjtJoint.mjJNT_FREE,
                'Objects must remain dynamic')
        result.append({'object_id':obj['object_id'],'mass_kg':mass,'inertia_kg_m2':model.body_inertia[body].tolist(),
                       'center_of_mass_local_m':model.body_ipos[body].tolist(),'free_joint':True})
    return result
