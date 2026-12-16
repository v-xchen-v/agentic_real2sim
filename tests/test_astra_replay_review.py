"""M6 must not confuse tipping with lifting or video container time with capture time."""
from copy import deepcopy
from itertools import combinations_with_replacement,product
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
import numpy as np

try:
    import mujoco
    from scipy.spatial.transform import Rotation
    from ar2s.astra63.replay_review.timeline import build_timeline,nearest_index,validate_config
    from ar2s.astra63.replay_review.events import mesh_clearance,outside_container,analyze
    from ar2s.astra63.replay_review.render import set_recorded_state,Encoder,check_video,composite
    from ar2s.astra63.replay_review.page import write_page
    from ar2s.astra63.replay_review.bundle import load_review
    from ar2s.astra63.scene_spec import sha256
    HAS_MUJOCO=True
except ImportError:
    HAS_MUJOCO=False


@unittest.skipUnless(HAS_MUJOCO,'Install optional CP2 dependencies')
class ReplayReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.config=json.loads((Path(__file__).resolve().parents[1]/'ar2s/astra63/replay_review/config.json').read_text())
        self.config.update(target_object='can',container_object='bowl')
        self.vertices=np.array(list(product([-.0285,.0285],[-.0285,.0285],[0,.104])))
        self.support={'object_id':'table','T_world_from_object':np.eye(4).tolist(),'local_center_m':[0,0,-.01],'extent_xyz_m':[1,1,.02]}

    def tearDown(self):self.temp.cleanup()

    def test_timeline_preserves_gaps_end_coverage_and_terminal_anchor(self):
        states={'time_s':np.arange(0,.271,.001)}
        alignment={'cameras':{'ext1':{'frames':[{'frame_index':i,'capture_time_s':t} for i,t in enumerate([.005,.071,.210])]},
                              'ext2':{'frames':[{'frame_index':i,'capture_time_s':t} for i,t in enumerate([0,.080,.220])]}}}
        config=deepcopy(self.config);config['fps']=20
        result=build_timeline(states,alignment,config);frames=result['frames']
        self.assertFalse(frames[0]['cameras']['ext1']['available'])
        self.assertFalse(frames[-1]['cameras']['ext1']['available'])
        self.assertEqual(frames[-1]['review_time_s'],.27)
        self.assertAlmostEqual(frames[-1]['presentation_time_s'],.3)
        self.assertFalse(frames[3]['cameras']['ext1']['available'])
        self.assertEqual(frames[1]['cameras']['ext1']['frame_index'],1)
        self.assertAlmostEqual(frames[1]['cameras']['ext1']['real_minus_sim_ms'],21)
        self.assertEqual(nearest_index(np.array([.2,.4]),.3),0)
        with self.assertRaises(ValueError):nearest_index(np.array([.2,.4]),.1)

    def test_tipping_raises_origin_without_raising_mesh_bottom(self):
        q=Rotation.from_euler('y',90,degrees=True).as_quat()[[3,0,1,2]]
        pose=np.array([[0,0,0,1,0,0,0],[0,0,.0285,*q]])
        clearance,overlap=mesh_clearance(pose,self.vertices,self.support)
        np.testing.assert_allclose(clearance,0,atol=1e-12);self.assertTrue(overlap.all())
        self.assertGreater(pose[-1,2]-pose[0,2],self.config['lift_clearance_m'])
        pose[-1,0]=2;self.assertFalse(mesh_clearance(pose,self.vertices,self.support)[1][-1])

    def test_outside_test_is_conservative_for_rotated_container(self):
        q=Rotation.from_euler('z',70,degrees=True).as_quat()[[3,0,1,2]]
        bowl=np.array([.2,.3,0,*q]);can=np.array([.2,.3,0,1,0,0,0])
        self.assertEqual(outside_container(can,self.vertices,bowl,.1)['status'],'undetermined')
        can[0]+=.5;self.assertEqual(outside_container(can,self.vertices,bowl,.1)['status'],'outside_outer_envelope')

    def fake_run(self,carry=False):
        t=np.arange(101)*.01;n=len(t);pose=np.zeros((n,2,7));pose[:,:,3]=1;pose[:,1,0]=.5
        if carry:pose[30:,0,2]=.02
        else:
            pose[30:,0,2]=.0285;pose[30:,0,3:]=Rotation.from_euler('y',90,degrees=True).as_quat()[[3,0,1,2]]
        roles=['gripper_left','gripper_right','can','bowl','table'];pairs=[{'index':i,'roles':[a,b]} for i,(a,b) in enumerate(combinations_with_replacement(roles,2))]
        pair=lambda a,b:next(p['index'] for p in pairs if sorted(p['roles'])==sorted([a,b]))
        active=np.zeros((n,len(pairs)),int);active[:,pair('can','table')]=1
        if carry:active[30:,pair('can','table')]=0
        active[30:,pair('can','gripper_left')]=1;active[30:,pair('can','gripper_right')]=1
        tcp=np.zeros((n,7));tcp[:,3]=1;tcp[:,:3]=pose[:,0,:3]+[0,0,.05]
        ctrl=np.zeros((n,8));ctrl[20:90,3]=.6*255
        states={'time_s':t,'object_pose_world_xyz_wxyz':pose,'object_free_qvel':np.zeros((n,2,6)),
                'pair_active_count':active,'tcp_pose_world_xyz_wxyz':tcp,'ctrl':ctrl}
        indices=np.arange(0,n,5);wrenches=np.zeros((2*len(indices),6));wrenches[:,0]=1
        raw={'sample_state_index':indices,'offsets':np.arange(len(indices)+1)*2,'pair_index':np.tile([pair('can','gripper_left'),pair('can','gripper_right')],len(indices)), 'wrench_contact_frame':wrenches}
        physics={'support':self.support,'objects':[{'object_id':'can','inertia':{'center_of_mass_local_m':[0,0,.052]}},
                    {'object_id':'bowl','parameters':{'outer_diameter':{'value_m':.2}}}]}
        return states,raw,{'objects':['can','bowl'],'pairs':pairs},physics

    def analyze_fake(self,values,complete=True):
        return analyze(*values,self.vertices,self.config,{'dt_s':.01,'baseline_complete':complete},{},
                       {'gripper':{'actuator_id':3}},{'conversion':{'gripper_ctrl_scale':255}})

    def test_tipped_can_not_labeled_lifted_even_with_bilateral_force(self):
        events,traces=self.analyze_fake(self.fake_run())
        self.assertEqual(events['task_outcome'],'can_tipped_and_not_in_bowl')
        self.assertEqual(events['simulated_evidence']['lift_and_hold_candidates'],[])
        self.assertTrue(events['simulated_evidence']['final_rest_on_support'])
        self.assertEqual(events['real_events']['status'],'unannotated')
        close=next(e for e in events['events'] if e['id']=='close_command');self.assertEqual(close['time_s'],.2)
        self.assertEqual(self.analyze_fake(self.fake_run(),False)[0]['task_outcome'],'incomplete_replay')

    def test_lift_candidate_needs_clearance_force_and_relative_hold(self):
        values=self.fake_run(True);events,_=self.analyze_fake(values)
        self.assertTrue(events['simulated_evidence']['lift_and_hold_candidates'])
        values[1]['wrench_contact_frame'][:]=0
        self.assertFalse(self.analyze_fake(values)[0]['simulated_evidence']['lift_and_hold_candidates'])
        values=self.fake_run(True);values[0]['tcp_pose_world_xyz_wxyz'][:,0]=np.arange(101)*.002
        self.assertFalse(self.analyze_fake(values)[0]['simulated_evidence']['lift_and_hold_candidates'])

    def test_render_state_is_read_only_and_requires_logged_pose_agreement(self):
        model=mujoco.MjModel.from_xml_string('<mujoco><worldbody><site name="robot_tcp"/><body name="can"><freejoint/><geom size=".02"/></body></worldbody></mujoco>')
        data=mujoco.MjData(model);data.qpos[2]=.2;mujoco.mj_forward(model,data)
        states={'time_s':np.array([.25]),'qpos':data.qpos[None].copy(),'qvel':data.qvel[None].copy(),'act':data.act[None].copy(),'ctrl':data.ctrl[None].copy(),
                'object_pose_world_xyz_wxyz':np.array([[np.r_[data.body('can').xpos,data.body('can').xquat]]]),'tcp_pose_world_xyz_wxyz':np.array([[0,0,0,1,0,0,0]])}
        before=deepcopy(states)
        with patch('ar2s.astra63.replay_review.render.mujoco.mj_step',side_effect=AssertionError('Must never integrate')):
            set_recorded_state(model,data,states,0,['can'])
        self.assertEqual(data.time,.25)
        for k in states:np.testing.assert_array_equal(states[k],before[k])
        states['object_pose_world_xyz_wxyz'][0,0,0]+=.1
        with self.assertRaises(ValueError):set_recorded_state(model,data,states,0,['can'])

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'ffmpeg needed for video test')
    def test_encoder_keeps_both_panels_in_one_decodable_timeline(self):
        path=self.root/'test.mp4';enc=Encoder(path,128,64,10,18)
        for i in range(5):
            frame=np.zeros((64,128,3),np.uint8);frame[:,:64]=[0,0,20*i];frame[:,64:]=[20*i,0,0];enc.write(frame)
        enc.close();probe=check_video(path,5,128,64,10);self.assertEqual(probe['codec_name'],'h264')
        with self.assertRaises(ValueError):check_video(path,6,128,64,10)

    def test_invalid_config_and_missing_real_panel(self):
        c=deepcopy(self.config);c['fps']=0
        with self.assertRaises(ValueError):validate_config(c)
        c=deepcopy(self.config);c['lift_clearance_m']=float('nan')
        with self.assertRaises(ValueError):validate_config(c)
        f={'cameras':{'ext1':{'available':False,'reason':'outside_real_coverage'}},'review_time_s':1.,'state_index':2,'sim_time_s':1.}
        sim=np.full((720,1280,3),100,np.uint8);out=composite(None,sim,f,'ext1',self.config)
        self.assertEqual(out.shape,(424,1280,3));np.testing.assert_array_equal(out[100,700],100)
        np.testing.assert_array_equal(out[100,50],24)


    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'ffmpeg needed for contract test')
    def test_review_loader_rejects_bad_frame_mapping_and_false_fidelity_claim(self):
        path=self.root/'review.mp4';enc=Encoder(path,128,64,10,18)
        for i in range(2):enc.write(np.zeros((64,128,3),np.uint8))
        enc.close();probe=check_video(path,2,128,64,10)
        timeline={'fps':10,'frames':[{'frame_index':i,'presentation_time_s':i/10,'sim_time_s':i/10,'state_index':i,'review_time_s':i/10} for i in range(2)]}
        payloads={'config':{},'timeline':timeline,'events':{'baseline_complete':True,'task_outcome':'not_in_bowl'},'evidence_traces':{},'run':{},
                  'render':{'videos':{'ext1':{'path':'review.mp4','poster':'poster.png','probe':probe}},'physics_steps':0,'rendered_frames':2}}
        for key,value in payloads.items():(self.root/(key+'.json')).write_text(json.dumps(value))
        (self.root/'poster.png').write_bytes(b'poster');(self.root/'index.html').write_text('viewer')
        assets=[{'path':p.name,'sha256':sha256(p),'bytes':p.stat().st_size} for p in sorted(self.root.iterdir())]
        manifest={'schema_version':'ar2s.astra63.replay_review.v1','assets':assets,
                  **{k:k+'.json' for k in payloads},'viewer':'index.html','baseline_complete':True,'CP2_baseline_review_complete':True,
                  'simulated_task_outcome':'not_in_bowl','real_task_outcome':'unannotated','physical_fidelity_accepted':False}
        root=self.root/'replay_review.json';root.write_text(json.dumps(manifest));load_review(root,verify_sources=False)
        bad=deepcopy(manifest);bad['physical_fidelity_accepted']=True;root.write_text(json.dumps(bad))
        with self.assertRaises(ValueError):load_review(root,verify_sources=False)
        timeline['frames'][1]['frame_index']=8;file=self.root/'timeline.json';file.write_text(json.dumps(timeline))
        for item in manifest['assets']:
            if item['path']==file.name:item.update(sha256=sha256(file),bytes=file.stat().st_size)
        root.write_text(json.dumps(manifest))
        with self.assertRaises(ValueError):load_review(root,verify_sources=False)


if __name__=='__main__':unittest.main()
