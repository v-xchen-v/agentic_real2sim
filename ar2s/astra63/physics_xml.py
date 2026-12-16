"""Portable collision-only MJCF, reusable by M3; no robot or control loop."""
from __future__ import annotations

import xml.etree.ElementTree as ET
import numpy as np
from scipy.spatial.transform import Rotation

from .checkpoint_contract import rigid_transform


def numbers(values):
    return ' '.join(format(float(x), '.17g') for x in values)


def add_body(world, asset, obj, *, pose=None, dynamic=True):
    transform = rigid_transform(obj['T_world_from_object'] if pose is None else pose)
    q = Rotation.from_matrix(transform[:3,:3]).as_quat()
    body = ET.SubElement(world, 'body', name=obj['object_id'], pos=numbers(transform[:3,3]), quat=numbers(q[[3,0,1,2]]))
    if dynamic:
        ET.SubElement(body, 'freejoint', name=obj['object_id']+'_free')
        inertial = obj['inertia']
        ET.SubElement(body, 'inertial', pos=numbers(inertial['center_of_mass_local_m']),
                      mass=str(inertial['mass_kg']), fullinertia=numbers(inertial['fullinertia_mujoco']))
    for i, piece in enumerate(obj['collision_pieces']):
        name = f"{obj['object_id']}_{i:03d}"
        ET.SubElement(asset, 'mesh', name=name, file=piece['path'])
        color = [.2 + .55*(i%3==0), .3 + .5*(i%3==1), .3 + .5*(i%3==2), 1.]
        ET.SubElement(body, 'geom', name=name, type='mesh', mesh=name, mass='0',
                      friction=numbers(obj['friction']['value']), rgba=numbers(color))
    return body


def scene_root(config):
    root = ET.Element('mujoco', model='CP2_M2_collision_fixture')
    ET.SubElement(root, 'compiler', angle='radian', autolimits='true', inertiafromgeom='auto')
    option = ET.SubElement(root, 'option', timestep=str(config['probe']['timestep_s']), gravity='0 0 -9.81',
                           integrator='implicitfast', solver='Newton', iterations='100', tolerance='1e-10')
    ET.SubElement(option, 'flag', multiccd='enable' if config['contact_solver']['multiccd'] else 'disable')
    default = ET.SubElement(root, 'default')
    ET.SubElement(default, 'geom', condim='6', contype='1', conaffinity='1', margin='0', gap='0',
                  solref=numbers(config['contact_solver']['solref']),
                  solimp=numbers(config['contact_solver']['solimp']), priority='0', solmix='1')
    return root, ET.SubElement(root, 'asset'), ET.SubElement(root, 'worldbody')


def scene_xml(objects, support, config):
    root, asset, world = scene_root(config)
    for obj in objects:add_body(world, asset, obj)
    t = rigid_transform(support['T_world_from_object'])
    q = Rotation.from_matrix(t[:3,:3]).as_quat()
    body = ET.SubElement(world, 'body', name=support['object_id'], pos=numbers(t[:3,3]), quat=numbers(q[[3,0,1,2]]))
    ET.SubElement(body, 'geom', name=support['object_id'], type='box',
                  pos=numbers(support['local_center_m']), size=numbers(np.array(support['extent_xyz_m'])/2),
                  friction=numbers(support['friction']['value']), mass='0', rgba='.65 .65 .65 1')
    ET.indent(root)
    return ET.tostring(root, encoding='unicode')+'\n'
