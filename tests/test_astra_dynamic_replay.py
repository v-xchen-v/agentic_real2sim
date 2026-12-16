"""A replay must evolve objects physically, retain failures, and respect causal time."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import numpy as np

try:
    import mujoco
    from ar2s.astra63.dynamic_replay.engine import run_once,causal_targets,state_failure,validate_config
    from ar2s.astra63.dynamic_replay.diagnostics import summarize,intervals,observed_robot_comparison
    from ar2s.astra63.dynamic_replay.bundle import build,load_replay_run,source_paths
    from ar2s.astra63.scene_spec import sha256
    import h5py
    HAS_MUJOCO=True
except ImportError:
    HAS_MUJOCO=False


@unittest.skipUnless(HAS_MUJOCO,'Install optional CP2 physics dependencies')
class DynamicReplayTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.config=json.loads((Path(__file__).resolve().parents[1]/'ar2s/astra63/dynamic_replay/config.json').read_text())
        bodies=''.join(f'<body name="robot_link{i}" pos="{i+1} 0 1"><joint name="j{i}"/><geom size=".1" mass="1"/>'+('<site name="robot_tcp"/>' if i==7 else '')+'</body>' for i in range(8))
        acts=''.join(f'<position joint="j{i}" kp="10"/>' for i in range(8))
        xml=f'<mujoco><option timestep=".0005"/><worldbody>{bodies}<body name="can" pos="0 0 1"><freejoint name="can_free"/><geom name="can_geom" type="sphere" size=".02"/></body><body name="countertop" pos="0 0 -1"><geom name="support" type="plane" size="1 1 .1"/></body></worldbody><actuator>{acts}</actuator><keyframe><key name="cp2_initial"/></keyframe></mujoco>'
        self.xml=xml;self.model=mujoco.MjModel.from_xml_string(xml);m=self.model
        self.payload={'initial_state':{'keyframe':'cp2_initial','qpos':m.key_qpos[0].tolist(),'qvel':m.key_qvel[0].tolist(),'ctrl':m.key_ctrl[0].tolist()},
                      'control_mapping':{'ordered_actuator_ids':list(range(8)),
                        'arm':[{'joint_name':f'j{i}','qpos_address':i,'actuator_id':i} for i in range(7)],'gripper':{'actuator_id':7}},
                      'control_schedule':{'replay_interval_s':[0.,.03],'initial_state':{'arm_joint_target_sim_rad':[0.]*7,'gripper_ctrl':0.},
                        'commands':[{'source_h5_row':1,'time_s':.00125,'arm_joint_target_sim_rad':[.1]*7,'gripper_ctrl':.2}],
                        'conversion':{'arm_zero_offsets_subtracted_once':[0.]*7,'gripper_ctrl_scale':255}}}
        self.objects=[{'object_id':'can'}]

    def tearDown(self):self.temp.cleanup()

    def run_replay(self):return run_once(self.model,self.payload,self.objects,'countertop',self.root,self.config)

    def test_free_body_falls_and_robot_responds_without_teleport_or_source_changes(self):
        before=deepcopy(self.payload);key=self.model.key_qpos.copy();opt=self.model.opt.gravity.copy()
        result,states,contacts,cat,dispatch=self.run_replay()
        self.assertTrue(result['baseline_complete']);self.assertEqual(result['steps_executed'],60)
        self.assertEqual(len(states['time_s']),61);self.assertEqual(states['source_h5_row'][:4].tolist(),[-1,-1,-1,1])
        np.testing.assert_array_equal(states['ctrl'][:3],0)
        self.assertEqual(dispatch[0]['dispatch_tick'],3)
        self.assertLess(states['qpos'][-1,0],.1);self.assertGreater(states['qpos'][-1,0],0)
        expected_drop=9.81*.0005**2*60*61/2
        self.assertAlmostEqual(states['object_pose_world_xyz_wxyz'][-1,0,2],1-expected_drop,places=10)
        self.assertEqual(self.payload,before);np.testing.assert_array_equal(self.model.key_qpos,key);np.testing.assert_array_equal(self.model.opt.gravity,opt)
        self.assertEqual(contacts['geom_ids'].shape,(0,2));self.assertTrue((self.root/'terminal_state.npz').exists())
        diag=summarize(result,states,contacts,cat,self.payload['control_mapping'],self.config)
        self.assertEqual(diag['task_outcome'],'unclassified_pending_M6_review')

    def test_velocity_guard_saves_partial_run_and_untrusted_terminal(self):
        self.config['absolute_qvel_guard']=.01
        result,states,*_=self.run_replay()
        self.assertFalse(result['baseline_complete']);self.assertEqual(result['failure']['kind'],'qvel_guard')
        self.assertFalse(result['terminal_state_trusted']);self.assertGreater(len(states['time_s']),0)
        self.assertLess(result['last_valid_time_s'],.03)
        with np.load(self.root/'terminal_state.npz') as raw:self.assertGreater(abs(raw['qvel']).max(),.01)

    def test_runtime_exception_preserves_valid_prefix(self):
        original=mujoco.mj_step;calls=0
        def fail(m,d):
            nonlocal calls
            calls+=1
            if calls==5:raise RuntimeError('injected solver failure')
            original(m,d)
        with patch('ar2s.astra63.dynamic_replay.engine.mujoco.mj_step',side_effect=fail):result,states,*_=self.run_replay()
        self.assertFalse(result['baseline_complete']);self.assertEqual(result['failure']['kind'],'runtime_error')
        self.assertEqual(result['steps_executed'],4);self.assertEqual(len(states['time_s']),5)

    def test_engine_time_reset_and_nonfinite_never_pass(self):
        d=mujoco.MjData(self.model)
        self.assertEqual(state_failure(self.model,d,.01,30)['kind'],'time_discontinuity')
        d.qpos[0]=np.nan;self.assertEqual(state_failure(self.model,d,0,30)['kind'],'nonfinite')

    def test_contact_details_store_frame_force_and_valid_ragged_offsets(self):
        self.model.key_qpos[0,10]=-1+.019
        self.payload['initial_state']['qpos']=self.model.key_qpos[0].tolist()
        result,states,raw,cat,_=self.run_replay()
        self.assertTrue(result['baseline_complete']);self.assertGreater(len(raw['geom_ids']),0)
        self.assertTrue(np.isfinite(raw['wrench_contact_frame']).all())
        self.assertGreater(raw['wrench_contact_frame'][:,0].max(),0)
        with np.load(self.root/'contacts.npz') as values:
            self.assertEqual(values['offsets'][-1],len(values['geom_ids']))
            self.assertEqual(len(values['offsets']),len(values['sample_state_index'])+1)
        diag=summarize(result,states,raw,cat,self.payload['control_mapping'],self.config)
        self.assertTrue(any(x['roles']==['can','countertop'] for x in diag['contacts']))

    def test_invalid_budget_or_end_and_commands_lost_on_grid_rejected(self):
        bad=deepcopy(self.config);bad['diagnostic_limits']['penetration_m']=float('nan')
        with self.assertRaises(ValueError):validate_config(bad,.0005,self.payload['control_schedule'])
        bad=deepcopy(self.payload['control_schedule']);bad['replay_interval_s'][1]=.0301
        with self.assertRaises(ValueError):validate_config(self.config,.0005,bad)
        bad=deepcopy(self.payload['control_schedule']);bad['commands'].append({**bad['commands'][0],'source_h5_row':2,'time_s':.0013})
        with self.assertRaises(ValueError):causal_targets(bad,.0005,60)

    def test_intervals_do_not_add_fake_duration_beyond_final_sample(self):
        result=intervals([False,True,True],[0,.5,1.],.5)
        self.assertEqual(result,[{'start_s':.5,'end_s':1.,'duration_s':.5}])
        self.assertEqual(intervals([False,False,True],[0,.5,1.],.5)[0]['duration_s'],0)

    def test_real_state_comparison_does_not_extrapolate_or_compare_to_commands(self):
        _,states,*_=self.run_replay();joints=np.ones((3,7))*.3
        alignment={'h5_rows':[{'h5_row':i,'state_read_midpoint_time_s':t} for i,t in enumerate([-.1,.00225,.1])]}
        r=observed_robot_comparison(states,alignment,joints,np.zeros(3),self.payload['control_mapping'],self.payload['control_schedule'])
        self.assertEqual(r['paired_rows'],1);self.assertFalse(r['rows'][0]['paired']);self.assertFalse(r['rows'][2]['paired'])
        row=r['rows'][1];self.assertLessEqual(abs(row['pair_error_ms']),.25+1e-10)
        np.testing.assert_allclose(row['sim_minus_observed_arm_rad'],states['qpos'][row['simulation_state_index'],:7]-.3)


    def test_upstream_preflight_block_is_not_ignored(self):
        fake={'execution_checks_passed':False,'handoff':{'M5_allowed_under_recorded_assumptions':False}}
        with patch('ar2s.astra63.dynamic_replay.bundle.load_preflight',return_value=(fake,{})):
            with self.assertRaises(ValueError):source_paths(self.root/'preflight.json')

    def test_bundle_reproducibility_and_structural_integrity(self):
        source=self.root/'inputs';source.mkdir();(source/'scene.xml').write_text(self.xml)
        for name in ('preflight','sim_scene','replay_inputs'):(source/(name+'.json')).write_text('{}')
        with h5py.File(source/'trajectory.h5','w') as f:
            f.create_dataset('observation/robot_state/joint_positions',data=np.zeros((1,7)))
            f.create_dataset('observation/robot_state/gripper_position',data=np.zeros(1))
        config=self.root/'config.json';config.write_text(json.dumps(self.config))
        preflight={'handoff':{'initial_state_sha256':'test','control_schedule_sha256':'test'},'fidelity':{'physical_parameters':'assumed'}}
        source_result=(preflight,{'scene':'scene.xml','episode_uuid':'toy'},self.payload,{'objects':self.objects,'support':{'object_id':'countertop'}},
                       {'time_alignment.json':{'h5_rows':[{'h5_row':0,'state_read_midpoint_time_s':.001}]}},source/'trajectory.h5',
                       {name:source/(name+'.json') for name in ('preflight','sim_scene','replay_inputs')},[source])
        with patch('ar2s.astra63.dynamic_replay.bundle.source_paths',return_value=source_result),patch('ar2s.astra63.dynamic_replay.bundle.load_preflight',return_value=(preflight,{})):
            one=build(source/'preflight.json',self.root/'run1',config,progress=None)
            two=build(source/'preflight.json',self.root/'run2',config,progress=None)
            with self.assertRaises(ValueError):build(source/'preflight.json',self.root/'run1',config,progress=None)
        self.assertEqual(one['assets'],two['assets'])
        path=self.root/'run1/replay_run.json';load_replay_run(path,verify_sources=False)
        bad=deepcopy(one);bad['baseline_complete']=False;path.write_text(json.dumps(bad))
        with self.assertRaises(ValueError):load_replay_run(path,verify_sources=False)
        path.write_text(json.dumps(one))
        # Even with updated file hashes, impossible ragged offsets cannot be loaded.
        contact_path=self.root/'run1/cache/contacts.npz'
        with np.load(contact_path) as f:arrays={k:f[k] for k in f.files}
        arrays['offsets'][-1]=123;np.savez_compressed(contact_path,**arrays)
        for item in one['assets']:
            if item['path']=='cache/contacts.npz':item.update(bytes=contact_path.stat().st_size,sha256=sha256(contact_path))
        path.write_text(json.dumps(one))
        with self.assertRaises(ValueError):load_replay_run(path,verify_sources=False)


if __name__=='__main__':unittest.main()
