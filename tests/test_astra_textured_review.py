"""Appearance conversion must preserve colors/UV orientation and every physics parameter."""
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET
import numpy as np

try:
    import cv2
    import mujoco
    from ar2s.astra63.textured_review.bake import can_uv, rasterize, linear_to_srgb, srgb_to_linear, bake_can
    from ar2s.astra63.textured_review.model import assert_physics_equal, add_can_material
    HAS_DEPS = True
except ImportError:
    HAS_DEPS = False


@unittest.skipUnless(HAS_DEPS, 'Install optional CP2 render dependencies')
class TexturedReviewTests(unittest.TestCase):
    def test_linear_interpolation_preserves_srgb_midpoint(self):
        c = linear_to_srgb((srgb_to_linear(np.array([0., .2, 1.])) + srgb_to_linear(np.array([1., .2, 0.]))) / 2)
        np.testing.assert_allclose(c, [.73535698, .2, .73535698], atol=1e-8)

    def test_uv_side_seam_and_separate_caps(self):
        angles = np.radians([355, 5, 355])
        side = np.column_stack((np.cos(angles), np.sin(angles), [0, 0, 1]))
        top = np.array([[0, 0, 1], [1, 0, 1], [0, 1, 1]])
        bottom = top.copy(); bottom[:, 2] = 0
        v = np.concatenate((side, top, bottom))
        f = np.arange(9).reshape(3, 3)
        xy, charts = can_uv(v, f, 128, 128, 64)
        self.assertEqual(charts.tolist(), [0, 1, 2])
        self.assertLess(np.ptp(xy[0, :, 0]), 4)
        self.assertTrue((xy[1:, :, 1] >= 128).all())
        self.assertTrue((xy[1, :, 0] < 64).all())
        self.assertTrue((xy[2, :, 0] >= 64).all())
        colors = np.repeat(np.eye(3), 3, axis=0)
        image, counts = rasterize(v, colors, f, xy, charts, 128, 192, 128)
        self.assertTrue(all(x > 0 for x in counts))
        # Every chart's padded texture has its own color, no bleeding from the other caps.
        np.testing.assert_array_equal(image[40, 0], [255, 0, 0])
        np.testing.assert_array_equal(image[40, 127], [255, 0, 0])
        np.testing.assert_array_equal(image[150, 25], [0, 255, 0])
        np.testing.assert_array_equal(image[150, 100], [0, 0, 255])

    def test_inline_texcoords_need_png_flip_and_no_second_gamma_decode(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'texture.png'
            image = np.zeros((32, 32, 3), np.uint8)
            image[:16] = [32, 64, 128]; image[16:] = [160, 96, 48]
            cv2.imwrite(str(path), image)
            # Thin closed pyramid avoids planar-mesh convex hull failure; front is a UV quad.
            xml = f'''<mujoco><asset><texture name="t" type="2d" colorspace="linear" vflip="true" file="{path}"/>
              <material name="m" texture="t" emission="1" specular="0"/>
              <mesh name="q" vertex="-.5 -.5 0 .5 -.5 0 .5 .5 0 -.5 .5 0 0 0 -.01"
                texcoord="0 0 1 0 1 1 0 1 .5 .5" face="0 1 2 0 2 3 0 4 1 1 4 2 2 4 3 3 4 0"/>
              </asset><worldbody><camera name="c" pos="0 0 2"/><geom type="mesh" mesh="q" material="m"/></worldbody></mujoco>'''
            m = mujoco.MjModel.from_xml_string(xml); d = mujoco.MjData(m); mujoco.mj_forward(m, d)
            with mujoco.Renderer(m, 256, 256) as r:
                r.update_scene(d, camera='c'); actual = r.render()
            np.testing.assert_allclose(actual[90, 128], image[0, 0, ::-1], atol=1)
            np.testing.assert_allclose(actual[160, 128], image[-1, 0, ::-1], atol=1)

    def test_physics_check_rejects_mass_friction_timestep_and_visual_collision(self):
        xml = '''<mujoco><worldbody><body name="can"><freejoint/><inertial pos="0 0 0" mass="1" diaginertia=".1 .1 .1"/>
          <geom name="collision" type="sphere" size=".1"/><geom name="beverage_can_visual" type="sphere" size=".1"
          contype="0" conaffinity="0" group="2" mass="0"/></body></worldbody></mujoco>'''
        original = mujoco.MjModel.from_xml_string(xml)
        changed = mujoco.MjModel.from_xml_string(xml)
        changed.geom_rgba[1] = [1, 0, 0, 1]
        self.assertTrue(assert_physics_equal(original, changed)['passed'])
        for field in ('mass', 'friction', 'collision', 'timestep'):
            changed = mujoco.MjModel.from_xml_string(xml)
            if field == 'mass': changed.body_mass[1] *= 2
            if field == 'friction': changed.geom_friction[0, 0] *= 2
            if field == 'collision': changed.geom_contype[1] = 1
            if field == 'timestep': changed.opt.timestep *= 2
            with self.assertRaises(ValueError, msg=field): assert_physics_equal(original, changed)

    def test_obj_import_flips_v_and_material_must_not_flip_png_again(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            bgr = np.zeros((32, 32, 3), np.uint8)
            bgr[:16, :16] = [32, 64, 128]
            bgr[:16, 16:] = [160, 96, 48]
            bgr[16:, :16] = [70, 180, 90]
            bgr[16:, 16:] = [210, 40, 100]
            cv2.imwrite(str(root / 'beverage_can.png'), bgr)
            (root / 'beverage_can.obj').write_text(
                'v -.5 -.5 0\nv .5 -.5 0\nv .5 .5 0\nv -.5 .5 0\nv 0 0 -.01\n'
                'vt 0 0\nvt 1 0\nvt 1 1\nvt 0 1\nvt .5 .5\n'
                'f 1/1 2/2 3/3\nf 1/1 3/3 4/4\nf 1/1 5/5 2/2\n'
                'f 2/2 5/5 3/3\nf 3/3 5/5 4/4\nf 4/4 5/5 1/1\n')
            xml = ET.fromstring('<mujoco><asset/><worldbody><camera name="c" pos="0 0 2"/>'
                                '<geom type="mesh" mesh="q" material="cp1_can_appearance"/></worldbody></mujoco>')
            asset = xml.find('asset')
            ET.SubElement(asset, 'mesh', name='q', file=str(root / 'beverage_can.obj'))
            add_can_material(asset, root)  # Actual production material, not a second hand-written convention.
            model = mujoco.MjModel.from_xml_string(ET.tostring(xml, encoding='unicode'))
            np.testing.assert_allclose(model.mesh_texcoord[:4], [[0, 1], [1, 1], [1, 0], [0, 0]])
            data = mujoco.MjData(model); mujoco.mj_forward(model, data)
            with mujoco.Renderer(model, 256, 256) as renderer:
                renderer.update_scene(data, camera='c'); actual = renderer.render()
            for y, x, sy, sx in ((90, 90, 0, 0), (90, 160, 0, 31), (160, 90, 31, 0), (160, 160, 31, 31)):
                np.testing.assert_allclose(actual[y, x], bgr[sy, sx, ::-1], atol=1)

    def test_baked_obj_atlas_matches_vertex_colors_after_mujoco_import(self):
        import trimesh
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            mesh = trimesh.creation.cylinder(radius=1, height=2, sections=64)
            v, f = np.array(mesh.vertices), np.array(mesh.faces)
            v[:, 2] += 1
            colors = .2 + .6 * (v + [1, 1, 0]) / 2
            source = root / 'source.obj'
            with source.open('w') as stream:
                for point, color in zip(v, colors):
                    stream.write('v ' + ' '.join(map(str, [*point, *color])) + '\n')
                for face in f:
                    stream.write('f ' + ' '.join(str(int(x) + 1) for x in face) + '\n')
            bake_can(source, root, width=256, side_height=256, cap_size=128)
            xml = ET.fromstring('<mujoco><asset/><worldbody>'
                                '<geom type="mesh" mesh="q" material="cp1_can_appearance"/></worldbody></mujoco>')
            asset = xml.find('asset')
            ET.SubElement(asset, 'mesh', name='q', file=str(root / 'beverage_can.obj'))
            add_can_material(asset, root)
            model = mujoco.MjModel.from_xml_string(ET.tostring(xml, encoding='unicode'))
            # Compare triangle-center colors through the actual compiled corner UVs and
            # loaded texture pixels. This catches atlas inversion even when all UVs are valid.
            uv = model.mesh_texcoord[model.mesh_facetexcoord].mean(axis=1)
            width, height = int(model.tex_width[0]), int(model.tex_height[0])
            rgb = model.tex_data.reshape(height, width, -1)[:, :, :3]
            x = np.floor(uv[:, 0] * width).astype(int) % width
            y = np.floor(uv[:, 1] * height).astype(int) % height
            actual = rgb[y, x] / 255
            expected = linear_to_srgb(srgb_to_linear(colors)[f].mean(axis=1))
            _, charts = can_uv(v, f, 256, 256, 128)
            for chart in (0, 1, 2):
                self.assertLess(float(np.max(np.abs(actual[charts == chart] - expected[charts == chart]))), .025)


if __name__ == '__main__':
    unittest.main()
