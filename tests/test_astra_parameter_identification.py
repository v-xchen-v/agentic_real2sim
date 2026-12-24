"""M8 contact mechanics, narrow overrides and leakage-free candidate selection."""
import copy
import json
from pathlib import Path
import unittest
import numpy as np
import mujoco
from ar2s.astra63.parameter_identification.contacts import utilization,relative_contact_velocity,longest_interval
from ar2s.astra63.parameter_identification.parameters import apply_friction
from ar2s.astra63.parameter_identification.scoring import select,project,score
from ar2s.astra63.parameter_identification.observations import PROMPT, schema, validate_reply

CONFIG=json.loads(Path('ar2s/astra63/parameter_identification/config.json').read_text())


class ParameterIdentificationTests(unittest.TestCase):
    def test_pyramidal_and_elliptic_cones_are_not_interchangeable(self):
        wrench=np.array([10,3,3,0,0,0]);mu=np.array([.6,.6,.005,.0001,.0001])
        self.assertAlmostEqual(utilization(wrench,mu,3,mujoco.mjtCone.mjCONE_PYRAMIDAL,.1),1)
        self.assertAlmostEqual(utilization(wrench,mu,3,mujoco.mjtCone.mjCONE_ELLIPTIC,.1),2**-.5)
        self.assertIsNone(utilization(np.zeros(6),mu,3,0,.1))
        # Torsional component is irrelevant at condim=3.
        wrench[3]=100;self.assertAlmostEqual(utilization(wrench,mu,3,0,.1),1)

    def test_contact_point_velocity_includes_rotation(self):
        model=mujoco.MjModel.from_xml_string('<mujoco><worldbody><geom name="fixed" type="sphere" size=".1" pos="3 0 0"/><body name="moving"><freejoint/><geom name="moving" type="sphere" size=".1"/></body></worldbody></mujoco>')
        data=mujoco.MjData(model);data.qvel[5]=2;mujoco.mj_fwdPosition(model,data)
        value=relative_contact_velocity(model,data,[model.geom('fixed').id,model.geom('moving').id],[1,0,0],np.eye(3))
        np.testing.assert_allclose(value,[0,2,0],atol=1e-12)

    def test_friction_only_override_changes_actual_priority_mixed_contact(self):
        pads=''.join(f'<geom name="{name}" type="sphere" pos="{x} {y} 0" size=".02" friction=".6 .005 .0001" priority="1" condim="3"/>' for name,(x,y) in zip(CONFIG['pad_geom_names'],[(.1,0),(-.1,0),(0,.1),(0,-.1)]))
        xml='<mujoco><worldbody>'+pads+'<body name="can"><freejoint/><geom name="can" type="sphere" size=".1" friction="1 .005 .0001"/></body></worldbody></mujoco>'
        baseline=mujoco.MjModel.from_xml_string(xml);model=mujoco.MjModel.from_xml_string(xml)
        apply_friction(model,baseline,CONFIG,.5);data=mujoco.MjData(model);mujoco.mj_forward(model,data)
        self.assertGreater(data.ncon,0)
        for c in data.contact[:data.ncon]:np.testing.assert_allclose(c.friction[:2],[.3,.3]);self.assertEqual(c.dim,3)
        model=mujoco.MjModel.from_xml_string(xml);model.body('can').mass[0]*=2
        with self.assertRaises(ValueError):apply_friction(model,baseline,CONFIG,.5)
        with self.assertRaises(ValueError):apply_friction(baseline,baseline,CONFIG,99)

    def test_holdout_cannot_choose_candidate(self):
        def result(name,multiplier,fit,hold):
            return {'id':name,'multiplier':multiplier,'execution_complete':True,'numerically_accepted':True,
                    'score':{'fit':{'loss':fit,'count':30},'holdout':{'loss':hold,'count':30},'precontact_can_median_px':1}}
        results=[result('base',1,10,10),result('fit_winner',2,5,20),result('holdout_winner',.5,6,1)]
        choice=select(results,CONFIG,.01)
        self.assertEqual(choice['selected_by_fit_only'],'fit_winner');self.assertEqual(choice['status'],'not_identifiable')
        results[0]['score']['precontact_can_median_px']=30
        self.assertEqual(select(results,CONFIG,.01)['status'],'blocked_by_geometry_or_control')

    def test_unobservable_points_are_not_zero_uncertainty_measurements(self):
        missing={'xy':None,'sigma_px':0,'visibility':'unobservable','notes':'hidden'}
        reply={'frames':[{'time_index':0,'can_top':copy.deepcopy(missing),'can_bottom':copy.deepcopy(missing),'bowl_opening':copy.deepcopy(missing)}]}
        validate_reply(reply,[0]);reply['frames'][0]['can_top'].update(xy=[5,5],visibility='visible')
        with self.assertRaises(ValueError):validate_reply(reply,[0])

    def test_motion_request_separates_missing_points_from_measurements(self):
        self.assertIn('sigma_px=0', PROMPT)
        fields = schema()['properties']['frames']['items']['properties']
        for key in ('can_top', 'can_bottom', 'bowl_opening'):
            branches = {s['properties']['xy']['type']: s['properties'] for s in fields[key]['anyOf']}
            self.assertEqual(branches['null']['visibility']['enum'], ['unobservable'])
            self.assertEqual(branches['null']['sigma_px']['enum'], [0])
            self.assertEqual(branches['array']['visibility']['enum'], ['visible', 'partly_visible'])
            self.assertEqual(branches['array']['sigma_px']['exclusiveMinimum'], 0)

    def test_motion_negative_placeholder_is_only_for_archived_unobservable_points(self):
        hidden = dict(xy=None, visibility='unobservable', sigma_px=0, notes='hidden')
        visible = dict(xy=[80, 60], visibility='partly_visible', sigma_px=3, notes='visible')
        frame = dict(time_index=0, can_top=visible, can_bottom=hidden, bowl_opening=hidden)
        validate_reply({'frames': [frame]}, [0])
        bad = [dict(hidden, visibility='visible'), dict(hidden, sigma_px=1), dict(hidden, sigma_px=-2),
               dict(hidden, sigma_px=False), dict(visible, visibility='unobservable'),
               dict(visible, visibility='unknown'), dict(visible, sigma_px=-1), dict(visible, sigma_px=0),
               dict(visible, sigma_px=float('inf')), dict(visible, sigma_px=True)]
        for legacy in (False, True):
            for point in bad + ([] if legacy else [dict(hidden, sigma_px=-1)]):
                with self.subTest(point=point, legacy=legacy), self.assertRaises(ValueError):
                    validate_reply({'frames': [dict(frame, can_bottom=point)]}, [0], legacy=legacy)

    def test_motion_hidden_bottom_does_not_change_the_score(self):
        missing = dict(xy=None, visibility='unobservable', sigma_px=0, notes='hidden')
        top = dict(xy=[10, 10], visibility='visible', sigma_px=2, notes='cap')
        frame = dict(time_index=0, camera='ext1', capture_time_s=0, frame_index=0, split='holdout',
                     can_top=top, can_bottom=missing, bowl_opening=missing)
        states = dict(time_s=np.array([0.]), object_pose_world_xyz_wxyz=np.array([[[0, 0, 1, 1, 0, 0, 0]]]))
        camera = dict(T_left_camera_from_world=np.eye(4), K_left=np.eye(3))
        def evaluate(sigma):
            row = dict(frame, can_bottom=dict(missing, sigma_px=sigma))
            validate_reply({'frames': [row]}, [0], legacy=True)
            return score(states, {'objects': [CONFIG['target'], 'receiving_bowl']}, {'ext1': camera},
                         {'can_top': [0, 0, 0]}, [row], CONFIG)

        result = evaluate(-1)
        self.assertEqual(result, evaluate(0))
        self.assertEqual(result['summary']['holdout']['count'], 1)
        self.assertEqual([p['feature'] for p in result['points'] if p['usable']], ['can_top'])
        self.assertNotIn('loss', result['points'][1])

    def test_saved_contact_index_is_loaded_for_diagnostics(self):
        from test_astra_dynamic_replay import DynamicReplayTests
        from ar2s.astra63.parameter_identification.bundle import arrays
        from ar2s.astra63.parameter_identification.contacts import diagnose
        fixture=DynamicReplayTests();fixture.setUp()
        try:
            _,states,returned,catalogue,_=fixture.run_replay()
            self.assertNotIn('sample_state_index',returned)
            saved=arrays(fixture.root/'contacts.npz')
            config={**CONFIG,'target':'can'}
            report=diagnose(fixture.model,states,saved,catalogue,config)
            self.assertEqual(report['summary']['sampled_target_gripper_contact_rows'],0)
        finally:fixture.tearDown()

    def test_projection_and_contact_intervals_preserve_units_and_gaps(self):
        camera={'T_left_camera_from_world':np.eye(4),'K_left':[[100,0,50],[0,100,60],[0,0,1]]}
        np.testing.assert_allclose(project([.2,.1,0],np.array([0,0,2,1,0,0,0]),camera),[60,65])
        self.assertAlmostEqual(longest_interval([0,.005,.01,.1,.105],[True]*5,.0051),.01)


if __name__=='__main__':unittest.main()
