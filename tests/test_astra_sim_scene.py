"""M3 must preserve mechanics and bind native-time targets without moving objects."""
from copy import deepcopy
import os
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET

import numpy as np

try:
    import mujoco
    from ar2s.astra63.checkpoint_contract import load_json
    from ar2s.astra63.sim_robot import attach_robot,control_mapping,initialize,validate_targets,verify_robot_preserved
    from ar2s.astra63.sim_runtime import apply_recorded_targets,reset_scene
    from ar2s.astra63.sim_scene import preserve_robot_geom_defaults
    from ar2s.astra63.sim_camera import add_camera,raster_projection_check
    HAS_MUJOCO=True
except ImportError:
    HAS_MUJOCO=False


@unittest.skipUnless(HAS_MUJOCO,'Install optional CP2 MuJoCo dependencies')
class SimSceneTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();cls.work=Path(cls.temp.name)
        cls.repo=Path(__file__).resolve().parents[1]
        root=cls.repo/'samples/droid_one_rpl/cp2_m1_replay_inputs'
        cls.schedule=load_json(root/'control_schedule.json')
        cls.robot=load_json(root/'robot_manifest.json')
        spec=mujoco.MjSpec()
        cls.reference=attach_robot(spec,cls.robot,root,cls.work)
        preserve_robot_geom_defaults(spec,cls.reference)
        spec.compile()
        cls.xml=spec.to_xml()
        cls.model=mujoco.MjModel.from_xml_string(cls.xml)
        cls.mapping=control_mapping(cls.model)

    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()

    def test_robot_fresh_xml_retains_mechanics_names_and_linkage(self):
        result=verify_robot_preserved(self.reference,self.model)
        self.assertEqual(result['equality_constraints'],3)
        self.assertEqual(result['authored_robot_self_exclusions'],6)
        self.assertEqual(self.model.nu,8)
        self.assertEqual(self.model.nkey,0)
        classes=[x.get('class') for x in ET.fromstring(self.xml).findall('.//default') if x.get('class')]
        self.assertEqual(len(classes),len(set(classes)))

    def test_initial_state_is_measured_pose_zero_velocity_and_closed_linkage(self):
        data,policy=initialize(self.model,self.mapping,self.schedule)
        addresses=[x['qpos_address'] for x in self.mapping['arm']]
        np.testing.assert_allclose(data.qpos[addresses],self.schedule['initial_state']['arm_qpos_sim_rad'],atol=1e-12)
        self.assertTrue(np.all(data.qvel==0))
        self.assertEqual(data.time,0)
        self.assertLess(policy['equality_max_abs_after'],1e-7)
        self.assertEqual(policy['observation_offset_ms'],66.5)

    def test_nonzero_gripper_initializes_passive_links_without_moving_arm(self):
        schedule=deepcopy(self.schedule)
        initial=schedule['initial_state'];initial['gripper_target_norm']=.4;initial['gripper_ctrl']=102.
        initial['gripper_qpos_by_joint']={k:.32 for k in initial['gripper_qpos_by_joint']}
        data,policy=initialize(self.model,self.mapping,schedule)
        self.assertTrue(policy['passive_solve_used'])
        self.assertLess(policy['equality_max_abs_after'],1e-7)
        self.assertAlmostEqual(data.qpos[self.model.joint('robot_gripper_right_driver_joint').qposadr[0]],.32)
        np.testing.assert_allclose(data.qpos[[x['qpos_address'] for x in self.mapping['arm']]],initial['arm_qpos_sim_rad'])

    def test_named_mapping_works_after_actuator_order_is_reversed(self):
        tree=ET.fromstring(self.xml);act=tree.find('actuator');act[:]=list(act)[::-1]
        model=mujoco.MjModel.from_xml_string(ET.tostring(tree,encoding='unicode'));mapping=control_mapping(model)
        self.assertEqual(mapping['ordered_actuator_ids'],list(range(7,-1,-1)))
        data,_=initialize(model,mapping,self.schedule)
        before=data.qpos.copy();event=self.schedule['commands'][0]
        row=apply_recorded_targets(model,data,mapping,self.schedule,event['time_s'])
        self.assertEqual(row,event['source_h5_row'])
        np.testing.assert_allclose(data.ctrl[mapping['ordered_actuator_ids']],
                                   [*event['arm_joint_target_sim_rad'],event['gripper_ctrl']])
        np.testing.assert_array_equal(data.qpos,before)
        self.assertEqual(data.time,0)

    def test_target_adapter_holds_initial_then_uses_exact_converted_target(self):
        data,_=initialize(self.model,self.mapping,self.schedule)
        first=self.schedule['commands'][0];before=data.qpos.copy()
        self.assertEqual(apply_recorded_targets(self.model,data,self.mapping,self.schedule,first['time_s']-.001),-1)
        self.assertEqual(apply_recorded_targets(self.model,data,self.mapping,self.schedule,first['time_s']),first['source_h5_row'])
        self.assertAlmostEqual(data.ctrl[self.mapping['arm'][6]['actuator_id']],first['arm_joint_target_sim_rad'][6])
        np.testing.assert_array_equal(data.qpos,before)
        with self.assertRaises(ValueError):apply_recorded_targets(self.model,data,self.mapping,self.schedule,100.)

    def test_out_of_range_targets_rejected_without_silent_clipping(self):
        bad=deepcopy(self.schedule);bad['commands'][0]['arm_joint_target_sim_rad'][0]=100
        with self.assertRaisesRegex(ValueError,'limits'):validate_targets(self.model,self.mapping,bad)
        data,_=initialize(self.model,self.mapping,self.schedule);before=data.ctrl.copy()
        with self.assertRaisesRegex(ValueError,'range'):apply_recorded_targets(self.model,data,self.mapping,bad,bad['commands'][0]['time_s'])
        np.testing.assert_array_equal(data.ctrl,before)

    def test_keyframe_reset_restores_selected_state(self):
        data,_=initialize(self.model,self.mapping,self.schedule)
        tree=ET.fromstring(self.xml);keys=ET.SubElement(tree,'keyframe')
        text=lambda x:' '.join(str(float(v)) for v in x)
        ET.SubElement(keys,'key',name='cp2_initial',qpos=text(data.qpos),qvel=text(data.qvel),ctrl=text(data.ctrl))
        model=mujoco.MjModel.from_xml_string(ET.tostring(tree,encoding='unicode'))
        initial={'keyframe':'cp2_initial','qpos':data.qpos.tolist(),'qvel':data.qvel.tolist(),'ctrl':data.ctrl.tolist()}
        reset=reset_scene(model,initial)
        np.testing.assert_allclose(reset.qpos,data.qpos)
        bad=deepcopy(initial);bad['qpos'][0]+=1
        with self.assertRaisesRegex(ValueError,'keyframe'):reset_scene(model,bad)

    def test_invalid_camera_and_native_principal_conversion(self):
        source={'eye_size':[640,480],'K_left':[[500,0,350],[0,550,220],[0,0,1]],
                'T_left_camera_from_world':np.eye(4).tolist()}
        s=mujoco.MjSpec();record=add_camera(s,'cam',source)
        np.testing.assert_allclose(record['native_principal_pixel'],[-30.5,-19.5])
        bad=deepcopy(source);bad['K_left'][0][1]=4
        with self.assertRaises(ValueError):add_camera(s,'bad',bad)

    @unittest.skipUnless(os.environ.get('MUJOCO_GL') in ('egl','osmesa'),'Run with explicit headless rendering backend')
    def test_actual_raster_handles_anisotropic_focal_and_offcenter_principal(self):
        source={'eye_size':[640,480],'K_left':[[500,0,350],[0,550,220],[0,0,1]],
                'T_left_camera_from_world':np.eye(4).tolist()}
        result=raster_projection_check({'test':source},self.work)
        self.assertLessEqual(result['test']['max_error_px'],1.)


if __name__=='__main__':unittest.main()
