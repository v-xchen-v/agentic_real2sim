"""M9 contracts that can change the experiment's conclusion."""
import copy
import unittest
import numpy as np
import mujoco
from ar2s.astra63.grasp_alignment.executor import translate
from ar2s.astra63.grasp_alignment.proposer import validate,best,memory
from ar2s.astra63.sim_runtime import reset_scene

class AlignmentContracts(unittest.TestCase):
    def history(self):
        return [{'id':'c000','valid':True,'eligible':True,'fit_loss':10.,'translation_world_m':[0.,0.,0.]},
                {'id':'c001','valid':True,'eligible':True,'fit_loss':8.,'translation_world_m':[.005,0.,0.]},
                {'id':'c002','valid':True,'eligible':False,'fit_loss':1.,'translation_world_m':[.015,0.,0.]}]
    def proposal(self):
        return {'decision':'propose','parent_candidate_id':'c001','delta_world_mm':[2.,-3.,1.],'comparison_candidate_ids':['c000','c002']}
    def test_best_requires_alignment_and_can_branch_to_older_parent(self):
        h=self.history();h[0]['proposal']=None;self.assertEqual(best(h)['id'],'c001')
        np.testing.assert_allclose(validate(self.proposal(),h),[.007,-.003,.001])
        m=memory(h,[],2);self.assertEqual(m['latest'],'c002');self.assertEqual(m['current_best'],'c001')
        self.assertFalse(m['holdout_visible']);self.assertEqual(m['candidates'][1]['loss_differences']['zero'],-2.)
    def test_reject_nonfinite_out_of_bounds_duplicates_unknown_parent(self):
        for change in ({'delta_world_mm':[float('nan'),0,0]}, {'delta_world_mm':[11,0,0]}, {'delta_world_mm':[0,0,0]}, {'parent_candidate_id':'missing'}):
            with self.subTest(change=change),self.assertRaises((ValueError,AssertionError)):
                validate({**self.proposal(),**change},self.history())
    def test_placement_requires_lift_release_containment_and_rest(self):
        from ar2s.astra63.grasp_alignment.evaluator import containment_evidence
        cat={'objects':['beverage_can','receiving_bowl'],'pairs':[{'index':0,'roles':['beverage_can','receiving_bowl']}]}
        plan={'height':{'value_m':.1},'outer_diameter':{'value_m':.2},'inner_opening_diameter':{'value_m':.18},'cavity_depth':{'value_m':.09},'outer_profile_zr':[[0,1],[1,1]]}
        poses=np.zeros((101,2,7));poses[:,:,3]=1;poses[:,0,2]=.0101
        states={'time_s':np.linspace(0,1,101),'object_pose_world_xyz_wxyz':poses,'object_free_qvel':np.zeros((101,2,6)),'pair_active_count':np.ones((101,1))}
        vertices=np.array([[x,y,z] for x in [-.02,.02] for y in [-.02,.02] for z in [0,.08]])
        contact={'contacts':[]};lift=[{'start_s':.1,'end_s':.3}]
        self.assertTrue(containment_evidence(states,cat,vertices,plan,contact,lift)['task_success'])
        self.assertFalse(containment_evidence(states,cat,vertices,plan,contact,[])['task_success'])
        contact['contacts']=[{'positive_force':True,'time_s':.8}]
        self.assertFalse(containment_evidence(states,cat,vertices,plan,contact,lift)['task_success'])
        contact['contacts']=[];states['object_pose_world_xyz_wxyz'][:,0,0]=.2
        self.assertFalse(containment_evidence(states,cat,vertices,plan,contact,lift)['task_success'])

    def test_task_gate_beats_lower_image_loss_without_changing_alignment_gate(self):
        from ar2s.astra63.grasp_alignment_review.selection import select,rank
        good={'id':'stable','valid':True,'eligible':True,'fit_loss':2.048,'translation_world_m':[-.007,-.007,.003],
              'task':{'lift_and_hold':True,'placement_success':True,'containment':{
                  k:True for k in ('final_settled_in_assumed_bowl','contained_all_tail_samples','rest_all_tail_samples','bowl_contact_all_tail_samples','gripper_released')}}}
        slip=copy.deepcopy(good);slip.update(id='slipping',fit_loss=2.036)
        slip['task'].update(lift_and_hold=False,placement_success=False)
        self.assertEqual(select([slip,good])['selected_candidate'],'stable')
        self.assertLess(rank(good),rank(slip))
        # Arbitrary holdout scores never influence this selection.
        slip['holdout_loss']=0;good['holdout_loss']=1e9
        self.assertEqual(select([slip,good])['selected_candidate'],'stable')
        good['eligible']=False
        result=select([slip,good]);self.assertEqual(result['selected_candidate'],'slipping')
        self.assertEqual(result['status'],'diagnostic_only_no_task_success')

    def test_placement_boolean_alone_cannot_bypass_release_or_rest(self):
        from ar2s.astra63.grasp_alignment_review.selection import accepted,select
        r=self.history()[0];r['task']={'placement_success':True,'lift_and_hold':True,'containment':{}}
        self.assertFalse(accepted(r));self.assertEqual(select([r])['status'],'diagnostic_only_no_task_success')

    def test_translation_keeps_robot_support_relation_and_commands(self):
        xml='''<mujoco><worldbody><body name="beverage_can" pos=".1 0 .1"><freejoint name="beverage_can_free"/><geom type="sphere" size=".02"/></body><body name="receiving_bowl" pos=".2 0 .1"><freejoint name="receiving_bowl_free"/><geom type="sphere" size=".03"/></body><body name="countertop"><geom type="box" size="1 1 .01"/></body><body name="robot"><joint/><geom type="capsule" size=".01 .1"/><site name="robot_tcp"/></body></worldbody><keyframe><key name="cp2_initial"/></keyframe></mujoco>'''
        model=mujoco.MjModel.from_xml_string(xml);payload={'initial_state':{'keyframe':'cp2_initial','qpos':model.key_qpos[0].tolist(),'qvel':model.key_qvel[0].tolist(),'ctrl':[]},'commands':[[1,2,3]]}
        original=copy.deepcopy(payload);physics={'support':{'object_id':'countertop','T_world_from_object':np.eye(4).tolist()}}
        a=reset_scene(model,payload['initial_state']);positions={n:a.body(n).xpos.copy() for n in ('beverage_can','receiving_bowl','countertop','robot')}
        moved,support=translate(model,payload,physics,[.005,-.004,.003]);b=reset_scene(model,moved['initial_state'])
        for n in ('beverage_can','receiving_bowl','countertop'):np.testing.assert_allclose(b.body(n).xpos-positions[n],[.005,-.004,.003])
        np.testing.assert_array_equal(b.body('robot').xpos,positions['robot']);self.assertEqual(payload,original)
        self.assertEqual(moved['commands'],original['commands']);np.testing.assert_array_equal(physics['support']['T_world_from_object'],np.eye(4))

if __name__=='__main__':unittest.main()
