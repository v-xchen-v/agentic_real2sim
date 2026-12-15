"""M6 must catch broken handoffs without promoting model self-review to acceptance."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

import numpy as np

from ar2s.astra63.checkpoint_contract import (acceptance, load_json, local_file, rigid_transform,
                                             validate_candidate, validate_observations, verify_inventory)
from ar2s.astra63.scene_spec import sha256


def fixture():
    param = lambda v,s: {'value_m':v,'source':s,'explanation':'synthetic'}
    camera = {'K_left':[[100,0,50],[0,100,50],[0,0,1]], 'T_left_camera_from_world':np.eye(4).tolist(),
              'T_world_from_blender_camera':np.diag([1,-1,-1,1]).tolist(), 'eye_size':[100,100], 'serial':'test'}
    target = {'pair_id':'pair_000','t_init_estimated_capture_ms':123,'reference_observation_id':'ext1_0'}
    obj = {'object_id':'bowl','geometry':'open_bowl','parameters':{
        'height':param(.1,'modeling_assumption'),'outer_diameter':param(.2,'m3_estimate'),
        'inner_opening_diameter':param(.19,'modeling_assumption'),'cavity_depth':param(.09,'modeling_assumption')},
        'placement':{'T_world_from_object':np.eye(4).tolist()}}
    candidate = {'schema_version':'ar2s.astra63.scene_candidate.v1','units':'metres','episode_uuid':'test','target':target,
        'world_frame':'test calibration world','objects':[obj],'cameras':{'ext1':camera},
        'support':{'object_id':'table','T_world_from_object':np.eye(4).tolist()}}
    spec = {'episode':{'uuid':'test'},'target':target,'cameras':{'ext1':camera},
        'objects':[{'id':'bowl','scope':'reconstruct'},{'id':'table','scope':'support_geometry'}]}
    measurements = {'units':'metres','episode_uuid':'test','target':target,
        'objects':[{'object_id':'bowl','dimensions_m':{'height_m':None,'outer_diameter_m':.2,'inner_opening_diameter_m':None,'cavity_depth_m':None}}],
        'support_plane':{'normal_world':[0,0,1],'offset_m':0}}
    return candidate, deepcopy(candidate), spec, measurements


class CheckpointTests(unittest.TestCase):
    def test_locked_sizes_and_unknown_sources_preserved(self):
        c,g,s,m = fixture()
        self.assertEqual(len(validate_candidate(c,g,s,m)),3)
        for value in (c,g):value['objects'][0]['parameters']['outer_diameter']['value_m'] = .21
        with self.assertRaisesRegex(ValueError,'M3 dimension'):
            validate_candidate(c,g,s,m)
        c,g,s,m = fixture()
        for value in (c,g):value['objects'][0]['parameters']['height']['source'] = 'm3_estimate'
        with self.assertRaisesRegex(ValueError,'Unknown dimension'):
            validate_candidate(c,g,s,m)

    def test_camera_support_time_and_companion_mismatch_rejected(self):
        for mutate, error in (
            (lambda x:x['target'].update(pair_id='later'),'Initial time'),
            (lambda x:x['support']['T_world_from_object'][2].__setitem__(3,.01),'support plane'),
            (lambda x:x['cameras']['ext1']['T_world_from_blender_camera'][1].__setitem__(1,1),'camera conversion')):
            c,g,s,m = fixture()
            # Fixture shares source target/cameras; break that sharing before mutation.
            c,g = deepcopy(c),deepcopy(g)
            mutate(c);mutate(g)
            with self.assertRaisesRegex(ValueError,error):validate_candidate(c,g,s,m)
        c,g,s,m=fixture();g['objects']=[]
        with self.assertRaisesRegex(ValueError,'companion'):validate_candidate(c,g,s,m)

    def test_scale_reflection_and_nonfinite_data_rejected(self):
        for x in (2.,-1.,float('nan')):
            t=np.eye(4);t[0,0]=x
            with self.assertRaises(ValueError):rigid_transform(t)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'data.json';p.write_text('{"value":NaN}')
            with self.assertRaisesRegex(ValueError,'Non-finite'):load_json(p)

    def test_inventory_detects_corruption_missing_refs_and_path_escape(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);p=root/'asset';p.write_text('data')
            package={'schema_version':'ar2s.astra63.checkpoint_scene.v1',
                'assets':[{'path':'asset','sha256':sha256(p),'bytes':4}],
                'scenes':{},'observations':[],'evidence':{k:'asset' for k in
                ('scene_spec','measurements','source_candidate','source_geometry','m5_report','m5_review','build_plan')}}
            verify_inventory(package,root)
            bad=deepcopy(package);bad['evidence']['source_geometry']='missing'
            with self.assertRaisesRegex(ValueError,'inventory'):verify_inventory(bad,root)
            p.write_text('oops')
            with self.assertRaisesRegex(ValueError,'checksum'):verify_inventory(package,root)
            for name in ('../outside',str(p.resolve())):
                with self.assertRaisesRegex(ValueError,'relative'):local_file(root,name)
            (root/'escape').symlink_to(root.parent)
            with self.assertRaisesRegex(ValueError,'escaping'):local_file(root,'escape/asset')

    def test_model_satisfaction_and_technical_success_never_auto_accept(self):
        review={'decision':'visually_satisfactory','unresolved':[]}
        result=acceptance(True,review,[])
        self.assertTrue(result['package_ready'])
        self.assertEqual(result['checkpoint1'],'not_accepted')
        self.assertFalse(result['mujoco_physics_ready'])
        self.assertFalse(acceptance(False,review,[])['package_ready'])

    def test_comparisons_require_both_initial_views_without_duplicates(self):
        observations = [{'camera_role':role,'observation_id':role+'_0','frame_index':0,'timing':{'ms':123},
                         'eye':'left','width':100,'height':100} for role in ('ext1','ext2')]
        spec = {'target':{'initial_frames':deepcopy(observations)},
                'cameras':{role:{'eye_size':[100,100]} for role in ('ext1','ext2')}}
        validate_observations(observations,spec)
        with self.assertRaisesRegex(ValueError,'coverage'):
            validate_observations([observations[0],observations[0]],spec)
        observations[1]['timing']['ms']=456
        with self.assertRaisesRegex(ValueError,'time'):
            validate_observations(observations,spec)


if __name__ == '__main__':
    unittest.main()
