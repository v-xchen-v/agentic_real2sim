"""Read and validate frozen upstream inputs; this module never edits them."""
from pathlib import Path
import mujoco
import numpy as np
import trimesh
from scipy.spatial import ConvexHull
from ..checkpoint_contract import load_json, local_file
from ..replay_inputs import check_reference, reference
from ..replay_review.bundle import sources
from ..scene_spec import require, sha256
from ..astra_client import write_json

ROOT = Path(__file__).resolve().parents[3]
SAMPLE = ROOT/'samples/droid_one_rpl'
DEFAULT_OUTPUT = SAMPLE/'cp2_m9_grasp_alignment'
CONFIG = dict(strategy='astra_loop', max_configurations=10, max_model_calls=12,
              max_extra_views=0, patience=3, abs_limit_mm=50., step_limit_mm=10.,
              precontact_limit_px=20., bowl_limit_px=20., max_output_tokens=128000,
              model='gpt-6.3-astra', base_url='http://127.0.0.1:4142/v1',
              fit_loss='M8 can keypoint Huber loss; fit only',
              selection_policy='task_acceptance_then_fit_v2',
              validation='Reuse M8 same-episode holdout once after lock; already inspected in M8, not untouched validation')


def arrays(path):
    with np.load(path,allow_pickle=False) as f:return {k:f[k] for k in f.files}


class Experiment:
    def __init__(self):
        self.m8=SAMPLE/'cp2_m8_parameter_identification'
        self.handoff=load_json(self.m8/'working_friction.json')
        manifest=load_json(self.m8/'identification.json')
        for a in manifest['assets']:
            require(sha256(self.m8/a['path'])==a['sha256'],'Changed M8 asset: '+a['path'])
        for a in self.handoff['sources'].values():require(sha256(local_file(self.m8,a['path']))==a['sha256'],'Changed handoff source')
        self.working=next(c for c in self.handoff['candidate_inputs'] if c['role']=='working_candidate')
        for k in ('override','states','contacts','catalogue','score'):require(sha256(local_file(self.m8,self.working[k]['path']))==self.working[k]['sha256'],'Changed working source '+k)
        self.zero=(self.m8/self.working['states']['path']).parent.parent
        self.run_path=check_reference(manifest['sources']['baseline_run'],self.m8)
        self.run,_,_,self.scene,self.payload,self.replay,self.original,self.physics,self.paths,_=sources(self.run_path)
        self.scene_path=local_file(self.paths['sim_scene'].parent,self.scene['scene'])
        self.m8config=load_json(self.m8/'config.json')
        self.replay_config=load_json(self.run_path.parent/'config.json')
        self.review_config=load_json(Path(__file__).parents[1]/'replay_review/config.json')
        self.features=load_json(self.m8/'features.json')['local_features_m']
        self.observations=load_json(self.m8/'real_motion.json')['observations']
        self.fit=[r for r in self.observations if r['split']=='fit']
        self.bowl_plan=next(o for o in load_json(SAMPLE/'cp1_m6_checkpoint/evidence/build_plan.json')['objects'] if o['object_id']=='receiving_bowl')
        self.vertices={}
        for o in self.physics['objects']:
            mesh=trimesh.load(check_reference(o['geometry_source'],self.paths['physics_assets'].parent),force='mesh',process=False)
            v=np.asarray(mesh.vertices);self.vertices[o['object_id']]=v[ConvexHull(v).vertices]
        self.observed=load_json(self.zero/'observed_robot.json')
        self.override=load_json(self.zero/'override.json')

    def freeze(self,output):
        output.mkdir(parents=True,exist_ok=True)
        files=[self.m8/'working_friction.json',self.m8/'identification.json',self.m8/'real_motion.json',self.m8/'features.json',self.m8/'config.json',SAMPLE/'cp1_m6_checkpoint/evidence/build_plan.json',self.zero/'override.json',*self.paths.values()]
        value={'schema_version':'ar2s.astra63.grasp_alignment.v1','config':CONFIG,
               'episode_uuid':self.run['episode_uuid'],'sources':[reference(p,output) for p in files],
               'source_code':{p.name:sha256(p) for p in sorted(Path(__file__).parent.glob('*.py'))},
               'selection_source':reference(Path(__file__).parents[1]/'grasp_alignment_review/selection.py',output),
               'mujoco_version':mujoco.__version__,'zero_source':reference(self.zero/'cache/states.npz',output),
               'moving_bodies':['beverage_can','receiving_bowl',self.physics['support']['object_id']],
               'units':'absolute world metres relative to original M3; proposals incremental world millimetres',
               'fit_observations':self.fit,'holdout_excluded_from_agent':True,
               'friction':self.override,'frozen':'robot commands/base/controller/cameras/geometry/mass/inertia/friction',
               'implementation_scope':'Astra loop trial; surface sweep and extra-view actions not implemented in this first experiment'}
        p=output/'experiment.json'
        if p.exists():require(load_json(p)==value,'Experiment or code changed; use new output or restore frozen code')
        else:write_json(p,value)
        return value
