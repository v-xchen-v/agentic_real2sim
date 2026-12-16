"""Evidence gaps, camera conventions and physical invariants for the M7 extension."""
from pathlib import Path
import tempfile
import unittest
import numpy as np

try:
    import cv2
    import mujoco
    from ar2s.astra63.static_background.observations import validate_reply
    from ar2s.astra63.static_background.reconstruction import (
        temporal_background, exclusion_mask, scaled_calibration, mesh_from_depth,
        write_obj, backdrop, stability_report)
    from ar2s.astra63.static_background.model import physical_invariants, hide_support
    HAS_DEPS = True
except ImportError:
    HAS_DEPS = False


@unittest.skipUnless(HAS_DEPS, 'Install optional CP2 render dependencies')
class StaticBackgroundTests(unittest.TestCase):
    def test_masked_foreground_and_unstable_color_never_become_observed(self):
        images=np.full((4,24,24,3),80,np.uint8); masks=np.zeros((4,24,24),bool)
        images[0,2:5,2:5]=255; masks[0,2:5,2:5]=True
        masks[:,10:14,10:14]=True  # Permanently occluded stationary bowl.
        images[:,18,18]=np.array([0,40,120,240])[:,None]
        result=temporal_background(images,masks,{'min_observations':2,'temporal_mad_limit':12,'inpaint_radius_px':3})
        np.testing.assert_array_equal(result['clean'][3,3],[80]*3)
        self.assertFalse(result['observed'][11,11]);self.assertFalse(result['observed'][18,18])
        self.assertEqual(result['count'][11,11],0)
        self.assertFalse(np.array_equal(result['audit'][11,11],result['filled'][11,11]))

    def test_stationary_bowl_robot_required_and_mask_dilates(self):
        polygon={'label':'robot','points':[[5,5],[9,5],[9,9],[5,9]]}
        reply={'frames':[{'frame_index':0,'polygons':[polygon]}]}
        with self.assertRaises(ValueError):validate_reply(reply,[0],20,20)
        reply['frames'][0]['polygons'].append({**polygon,'label':'bowl'})
        validate_reply(reply,[0],20,20)
        mask=exclusion_mask(reply['frames'][0],(20,20),2)
        self.assertTrue(mask[7,3]);self.assertFalse(mask[0,0])
        reply['frames'][0]['polygons'][0]['points'][0]=[np.nan,2]
        with self.assertRaises(ValueError):validate_reply(reply,[0],20,20)

    def test_resize_pixel_centers_preserves_metric_depth(self):
        c={'left':{'K':[[500,0,639.5],[0,500,359.5],[0,0,1]],'image_size':[1280,720]},
           'right':{'K':[[500,0,639.5],[0,500,359.5],[0,0,1]],'image_size':[1280,720]},'baseline_m':.12}
        scaled=scaled_calibration(c,640)
        self.assertEqual(scaled['left']['K'][0][2],319.5)
        self.assertEqual(scaled['left']['image_size'],[640,360])
        self.assertEqual(500*.12/30,scaled['left']['K'][0][0]*scaled['baseline_m']/15)
        self.assertEqual(c['left']['image_size'],[1280,720])

    def test_surface_world_projection_and_holes_discontinuities(self):
        depth=np.ones((24,24)); depth[:,12:]=2;depth[5:9,3:7]=np.nan
        k=np.array([[20,0,11.5],[0,20,11.5],[0,0,1]])
        world=np.eye(4);world[:3,3]=[1,-2,.5]
        v,uv,f=mesh_from_depth(depth,k,world,1,.05)
        camera=v-world[:3,3];pixels=camera@k.T;pixels=pixels[:,:2]/pixels[:,2:]
        np.testing.assert_allclose(pixels,np.c_[uv[:,0]*24-.5,(1-uv[:,1])*24-.5],atol=1e-12)
        self.assertTrue((np.ptp(camera[f,2],axis=1)==0).all())
        self.assertFalse(((pixels[:,0]>=3)&(pixels[:,0]<=6)&(pixels[:,1]>=5)&(pixels[:,1]<=8)).any())

    def test_coarse_mesh_cannot_bridge_unsampled_missing_pixel(self):
        depth=np.ones((40,40));depth[1,1]=np.nan
        k=np.array([[20,0,20],[0,20,20],[0,0,1]])
        v,uv,f=mesh_from_depth(depth,k,np.eye(4),3,.05)
        pixel=np.c_[uv[:,0]*40-.5,(1-uv[:,1])*40-.5]
        triangles=pixel[f]
        # The missing pixel lies inside the top-left coarse cell, not at a sampled corner.
        self.assertFalse(((triangles[:,:,0].max(1)<=3.01)&(triangles[:,:,1].max(1)<=3.01)).any())

    def test_camera_motion_rejected(self):
        rng=np.random.default_rng(42);image=rng.integers(0,256,(160,240,3),dtype=np.uint8)
        images=np.stack([image]*4);masks=np.zeros(images.shape[:3],bool)
        self.assertTrue(stability_report(images,masks)['passed'])
        images[2]=np.roll(image,8,axis=1)
        with self.assertRaises(ValueError):stability_report(images,masks)

    def test_appended_world_geoms_preserve_physics_and_reject_changes(self):
        body='<body name="can"><freejoint/><geom name="can_collision" type="sphere" size=".1" mass="1"/></body>'
        original=mujoco.MjModel.from_xml_string('<mujoco><worldbody>'+body+'</worldbody></mujoco>')
        xml='<mujoco><worldbody><geom name="bg" type="box" size="1 1 .01" mass="0" contype="0" conaffinity="0"/>'+body+'</worldbody></mujoco>'
        changed=mujoco.MjModel.from_xml_string(xml);changed.dof_length[:]=original.dof_length
        self.assertTrue(physical_invariants(original,changed,['bg'])['passed'])
        for field in ('friction','mass','collision','timestep'):
            changed=mujoco.MjModel.from_xml_string(xml);changed.dof_length[:]=original.dof_length
            if field=='friction':changed.geom('can_collision').friction[0]*=2
            if field=='mass':changed.body('can').mass[0]*=2
            if field=='collision':changed.geom('bg').contype[0]=1
            if field=='timestep':changed.opt.timestep*=2
            with self.assertRaises(ValueError,msg=field):physical_invariants(original,changed,['bg'])

    def test_background_obj_texture_depth_occlusion_and_transparency(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);k=np.array([[64,0,63.5],[0,64,63.5],[0,0,1]])
            v,uv,f=backdrop(k,np.eye(4),(128,128),2)
            write_obj(root/'bg.obj',v,uv,f)
            bgr=np.zeros((128,128,3),np.uint8);bgr[:64]=[50,100,150];bgr[64:]=[150,100,50]
            cv2.imwrite(str(root/'bg.png'),bgr)
            # CV camera looks +Z, MuJoCo camera looks -Z. A 180deg X rotation aligns axes.
            xml=f'''<mujoco><visual><global offwidth="128" offheight="128"/><quality offsamples="0"/></visual>
            <asset><mesh name="bg" file="{root/'bg.obj'}" inertia="shell"/>
            <texture name="t" type="2d" file="{root/'bg.png'}" vflip="false" colorspace="linear"/>
            <material name="m" texture="t" emission="1" specular="0"/></asset>
            <worldbody><camera name="c" pos="0 0 0" quat="0 1 0 0" fovy="90"/>
            <geom name="background" type="mesh" mesh="bg" material="m" contype="0" conaffinity="0"/>
            <geom name="foreground" type="sphere" pos="0 0 1" size=".2" rgba="1 0 0 1"/>
            <body name="support"><geom name="support" type="box" pos="-.6 0 1" size=".15 .15 .1"/></body>
            </worldbody></mujoco>'''
            m=mujoco.MjModel.from_xml_string(xml);d=mujoco.MjData(m);mujoco.mj_forward(m,d)
            with mujoco.Renderer(m,128,128) as r:
                r.update_scene(d,camera='c');hide_support(r.scene,m,m.body('support').id);front=r.render().copy()
                np.testing.assert_allclose(front[20,64],bgr[0,0,::-1],atol=1)
                np.testing.assert_allclose(front[108,64],bgr[-1,0,::-1],atol=1)
                np.testing.assert_allclose(front[60,25],bgr[0,0,::-1],atol=1)
                self.assertGreater(int(front[64,64,0]),int(front[64,64,1])+30)
                # A physically identical body moved only for this synthetic render test: behind surface is hidden.
                m.geom('foreground').pos[2]=3;mujoco.mj_forward(m,d);r.update_scene(d,camera='c');behind=r.render().copy()
                self.assertFalse(np.array_equal(front[64,64],behind[64,64]))
                m.geom('foreground').pos[2]=1;m.geom('foreground').rgba[3]=.35;mujoco.mj_forward(m,d)
                r.update_scene(d,camera='c');transparent=r.render().copy()
                self.assertFalse(np.array_equal(front[64,64],transparent[64,64]))
                self.assertFalse(np.array_equal(behind[64,64],transparent[64,64]))
            self.assertEqual(m.geom('support').contype[0],1)
            self.assertEqual(m.geom('support').rgba[3],1)


if __name__=='__main__':unittest.main()
