"""Optional calibrated M7 background. Rendering never steps the physics model."""
from pathlib import Path

import cv2
import mujoco as mj
import numpy as np

CAMERAS = ('ext1', 'ext2')


def find_background(source):
    root = Path(source)
    for rel in ('fine/background_package.json', 'cp2/m7/background_package.json', 'm7/background_package.json'):
        if (root/rel).is_file():
            return root/rel
    return None


def background_model(physics, package):
    from ar2s.astra63.checkpoint_contract import load_json
    from ar2s.astra63.pipeline_sources import asset
    from ar2s.astra63.replay_inputs import check_reference
    from ar2s.astra63.static_background.model import make_model

    package = Path(package).resolve()
    bg = load_json(package)

    def follow(path, key):
        return check_reference(load_json(path)['sources'][key], path.parent)

    coarse = follow(package, 'coarse_background') if 'coarse_background' in bg['sources'] else package
    colored = follow(coarse, 'colored_review')
    scene = follow(follow(colored, 'baseline_review'), 'sim_scene')
    manifest = load_json(scene)
    if bg['episode_uuid'] != manifest['episode_uuid']:
        raise ValueError('背景与场景的 episode 不一致')
    xml = asset(scene.parent, manifest, manifest['scene'])
    colors = load_json(colored)
    appearance = load_json(asset(colored.parent, colors, 'appearance.json'))
    for camera in CAMERAS:
        for part in ('surface.obj', 'backdrop.obj', 'filled.png', 'audit.png'):
            asset(package.parent, bg, f'background/{camera}_{part}')
    for name in ('beverage_can.obj', 'beverage_can.png', 'receiving_bowl.obj'):
        asset(colored.parent, colors, 'visual/'+name)
    model, _ = make_model(xml, colored.parent/'visual', appearance, package.parent, CAMERAS)

    # M9 can move the entire support group and change friction. Copy only the
    # translated static support here. Free objects use the live qpos below.
    for key in ('nq', 'nv', 'nu', 'njnt', 'nbody', 'ncam', 'jnt_type', 'jnt_qposadr', 'body_parentid',
                'cam_pos', 'cam_quat', 'cam_fovy', 'cam_intrinsic', 'cam_resolution'):
        if not np.array_equal(getattr(model, key), getattr(physics, key)):
            raise ValueError('背景不适配当前物理模型 · '+key)
    for collection, count in [('joint', model.njnt), ('body', model.nbody), ('cam', model.ncam)]:
        if any(getattr(model, collection)(i).name != getattr(physics, collection)(i).name for i in range(count)):
            raise ValueError('背景与物理模型的名称或顺序不匹配 · '+collection)
    support = model.body('countertop')
    offset = physics.body('countertop').pos - support.pos
    initial = model.key('cp2_initial').qpos.copy()
    for name in ('beverage_can_free', 'receiving_bowl_free'):
        i = int(model.joint(name).qposadr[0])
        initial[i:i+3] += offset
    if not np.allclose(initial, physics.key('cp2_initial').qpos, atol=1e-6, rtol=0):
        raise ValueError('背景基线与当前场景初态不匹配')
    support.pos[:] += offset
    return model


class Viewer:
    def __init__(self, sim, background=None):
        self.sim = sim
        self.has_background = background is not None
        self.model = background_model(sim.model, background) if background else sim.model
        self.data = mj.MjData(self.model)
        self.renderer = mj.Renderer(self.model, height=540, width=960)

    def jpeg(self, camera='ext1', background=None):
        if camera not in CAMERAS:
            raise ValueError('请选择 ext1 或 ext2')
        if background is None:
            background = self.has_background
        if background and not self.has_background:
            raise ValueError('未加载背景包')
        data, live = self.data, self.sim.data
        data.time = live.time
        data.qpos[:] = live.qpos
        data.qvel[:] = live.qvel
        data.ctrl[:] = live.ctrl
        mj.mj_forward(self.model, data)
        options = mj.MjvOption()
        options.geomgroup[:] = [1, 1, 1, 0, 0, 0]
        options.sitegroup[:] = 0
        if background:
            from ar2s.astra63.static_background.model import scene_options, hide_support
            options = scene_options(camera, CAMERAS)
        self.renderer.update_scene(data, camera=camera, scene_option=options)
        if background:
            hide_support(self.renderer.scene, self.model, self.model.body('countertop').id)
        bgr = cv2.cvtColor(self.renderer.render(), cv2.COLOR_RGB2BGR)
        return cv2.imencode('.jpg', bgr, [cv2.IMWRITE_JPEG_QUALITY, 92])[1].tobytes()

    def close(self):
        self.renderer.close()
