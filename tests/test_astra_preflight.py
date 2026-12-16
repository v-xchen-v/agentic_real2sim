"""M4 must reject missing checks, bad conventions, instability and modified evidence."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
import numpy as np

try:
    import mujoco
    from scipy.spatial.transform import Rotation
    from ar2s.astra63.preflight_checks import execution_gate,REQUIRED_CHECKS,pose_errors,timing_check,validate_config
    from ar2s.astra63.preflight_dynamics import simulate,quaternion_angles,fixture_root,standstill
    from ar2s.astra63.preflight import load_preflight
    from ar2s.astra63.scene_spec import sha256
    HAS_MUJOCO=True
except ImportError:
    HAS_MUJOCO=False


@unittest.skipUnless(HAS_MUJOCO,'Install optional CP2 dependencies')
class PreflightTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.config=json.loads((Path(__file__).resolve().parents[1]/'ar2s/astra63/preflight_config.json').read_text())

    def tearDown(self):self.temp.cleanup()

    def test_gate_requires_every_explicit_boolean_pass(self):
        reports={k:{'passed':True} for k in REQUIRED_CHECKS}
        self.assertTrue(execution_gate(reports))
        for value in (False,None,'unverified',1):
            bad=deepcopy(reports);bad['controls']['passed']=value;self.assertFalse(execution_gate(bad))
        del reports['fk'];self.assertFalse(execution_gate(reports))

    def test_pose_convention_and_quaternion_double_cover(self):
        pose=np.array([.4,-.1,.5,-2.9,.2,.1]);base=Rotation.from_euler('xyz',pose[3:]).as_matrix()
        correct=base@Rotation.from_euler('z',np.pi/2).as_matrix()
        p,r=pose_errors(pose,pose[:3],correct,np.pi/2)
        self.assertLess(p,1e-12);self.assertLess(r,1e-12)
        self.assertGreater(pose_errors(pose,pose[:3],base,np.pi/2)[1],1.)
        self.assertGreater(pose_errors(pose,pose[:3]+[0,0,.167],correct,np.pi/2)[0],.1)
        np.testing.assert_allclose(quaternion_angles(np.array([[1.,0,0,0],[-1.,0,0,0]]),np.array([1.,0,0,0])),0)

    def test_config_rejects_nonfinite_and_nonintegral_duration(self):
        validate_config(self.config,.0005)
        for key,value in [('standstill_s',float('nan')),('joint_step_s',.7501),('trace_stride_steps',0),('gripper_closed_norm',2.)]:
            bad=deepcopy(self.config);bad[key]=value
            with self.assertRaises(ValueError):validate_config(bad,.0005)

    def test_fixture_removes_robot_inside_frame(self):
        path=self.root/'source.xml'
        path.write_text('<mujoco><worldbody><body name="can"/><body name="bowl"/><frame name="robot_base"><body name="robot"/></frame></worldbody><actuator/><keyframe/><equality/></mujoco>')
        root=fixture_root(path,['can'])
        self.assertEqual([x.get('name') for x in root.findall('.//body')],['can'])
        self.assertIsNone(root.find('keyframe'));self.assertIsNone(root.find('actuator'))

    def test_simulation_guard_and_penetration_cannot_pass(self):
        model=mujoco.MjModel.from_xml_string('<mujoco><option timestep=".0005" gravity="0 0 0"/><worldbody><body><freejoint/><geom type="sphere" size=".02"/></body></worldbody></mujoco>')
        data=mujoco.MjData(model)
        report,_=simulate(model,data,.01,lambda t,d:None,self.root/'good.npz',self.config)
        self.assertTrue(report['numerical_passed'])
        data=mujoco.MjData(model);data.qvel[0]=31
        report,_=simulate(model,data,.01,lambda t,d:None,self.root/'bad.npz',self.config)
        self.assertFalse(report['completed']);self.assertFalse(report['numerical_passed'])
        model=mujoco.MjModel.from_xml_string('<mujoco><option timestep=".0005"/><worldbody><geom type="plane" size="1 1 .1"/><body><freejoint/><geom type="sphere" size=".02"/></body></worldbody></mujoco>')
        data=mujoco.MjData(model)
        report,_=simulate(model,data,.01,lambda t,d:None,self.root/'penetration.npz',self.config)
        self.assertFalse(report['numerical_passed']);self.assertLess(report['minimum_sampled_contact_distance_m'],-.01)

    def test_tick_audit_is_causal_at_between_tick_event(self):
        bodies=''.join(f'<body pos="{i} 0 0"><joint name="j{i}"/><geom size=".01" mass="1"/></body>' for i in range(8))
        acts=''.join(f'<position joint="j{i}"/>' for i in range(8))
        model=mujoco.MjModel.from_xml_string(f'<mujoco><option timestep=".0005"/><worldbody>{bodies}</worldbody><actuator>{acts}</actuator><keyframe><key name="cp2_initial"/></keyframe></mujoco>')
        initial={'arm_joint_target_sim_rad':[0.]*7,'gripper_ctrl':0.}
        schedule={'replay_interval_s':[0.,.004],'initial_state':initial,'commands':[{'source_h5_row':1,'time_s':.00125,'arm_joint_target_sim_rad':[.1]*7,'gripper_ctrl':.2}],
                  'recorded_rows':3,'skipped_source_rows':[0,2]}
        payload={'initial_state':{'keyframe':'cp2_initial','qpos':[0.]*8,'qvel':[0.]*8,'ctrl':[0.]*8},'control_mapping':{'ordered_actuator_ids':list(range(8))},'control_schedule':schedule}
        before=deepcopy(payload);r=timing_check(model,payload)
        self.assertTrue(r['passed']);self.assertAlmostEqual(r['max_dispatch_lag_s'],.00025)
        self.assertEqual(r['commands'][0]['dispatch_tick'],3);self.assertEqual(payload,before)

    def test_free_falling_object_fails_standstill_without_mutating_initial(self):
        model=mujoco.MjModel.from_xml_string('<mujoco><option timestep=".0005"/><worldbody><body pos="0 0 1"><freejoint name="can_free"/><geom type="sphere" size=".02"/></body><body pos="1 0 1"><joint name="arm"/><geom size=".01"/></body></worldbody><actuator><position joint="arm"/></actuator><keyframe><key name="cp2_initial"/></keyframe></mujoco>')
        initial={'keyframe':'cp2_initial','qpos':model.key_qpos[0].tolist(),'qvel':model.key_qvel[0].tolist(),'ctrl':model.key_ctrl[0].tolist()}
        payload={'initial_state':initial,'control_mapping':{'arm':[{'qpos_address':7}]}}
        before=deepcopy(payload);self.config['standstill_s']=.1
        report=standstill(model,payload,[{'object_id':'can'}],self.root/'fall.npz',self.config)
        self.assertTrue(report['numerical_passed']);self.assertFalse(report['passed'])
        self.assertGreater(report['objects'][0]['max_sampled_translation_m'],.04);self.assertEqual(payload,before)

    def test_loader_rejects_tampering_and_false_handoff(self):
        assets=[];checks={}
        for key in REQUIRED_CHECKS:
            p=self.root/(key+'.json');p.write_text(json.dumps({'passed':True}))
            assets.append({'path':p.name,'bytes':p.stat().st_size,'sha256':sha256(p)});checks[key]={'path':p.name,'passed':True}
        manifest={'schema_version':'ar2s.astra63.preflight.v1','assets':assets,'checks':checks,'execution_checks_passed':True,
                  'config':'initial.json','semantics':'fk.json','viewer':'controls.json',
                  'handoff':{'M5_allowed_under_recorded_assumptions':True},'status':'passed_for_assumption_labeled_baseline'}
        p=self.root/'preflight.json';p.write_text(json.dumps(manifest));load_preflight(p,verify_sources=False)
        manifest['handoff']['M5_allowed_under_recorded_assumptions']=False;p.write_text(json.dumps(manifest))
        with self.assertRaises(ValueError):load_preflight(p,verify_sources=False)
        manifest['handoff']['M5_allowed_under_recorded_assumptions']=True;p.write_text(json.dumps(manifest))
        (self.root/'controls.json').write_text(json.dumps({'passed':False}))
        with self.assertRaises(ValueError):load_preflight(p,verify_sources=False)


if __name__=='__main__':unittest.main()
