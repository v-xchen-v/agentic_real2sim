"""Read and validate frozen upstream inputs; this module never edits them."""
from os.path import relpath
from pathlib import Path
import mujoco
import numpy as np
import trimesh
from scipy.spatial import ConvexHull
from ..checkpoint_contract import load_json, local_file
from ..parameter_identification.bundle import check_scan
from ..parameter_identification.working_friction import FILENAME, FILES, check_assets, read_handoff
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
    def __init__(self, *, m8=None, output=None, inputs=None, friction_sweep=0):
        require(type(friction_sweep) is int and friction_sweep >= 0, 'Expected a nonnegative friction sweep budget')
        self.friction_sweep = friction_sweep
        self.review_sources = None
        if inputs:
            require(m8 is not None and output is not None, 'Select M8 and search output')
            self.review_sources = check_scan(inputs, m8/'identification.json', published=True)
            inputs.output(output, m8, *self.review_sources.cp2_dirs)
            self.background_path = inputs.background
            self.plan_path = self.review_sources.bowl_plan
        else:
            self.plan_path = SAMPLE/'cp1_m6_checkpoint/evidence/build_plan.json'
        self.m8 = (m8 or SAMPLE / 'cp2_m8_parameter_identification').resolve()
        manifest = load_json(self.m8 / 'identification.json')
        self.manifest = manifest
        handoff = read_handoff(self.m8, manifest)
        self.manifest_digest = handoff["sources"]["identification"]["sha256"]
        require(handoff['status'] == 'provisional_working_candidate',
                'No working friction: ' + handoff['original_identification_status'])
        self.working, = handoff['candidate_inputs']
        self.near_multipliers = handoff['near_equivalent_grid_multipliers']
        self.zero = self.m8 / 'candidates' / self.working['id']
        self.working_friction = dict(id=self.working['id'], multiplier=self.working['multiplier'],
                                     identification_status=handoff['original_identification_status'])
        require(manifest.get('viewer') and 'background_review' in manifest['sources'],
                'Use a published M8 directory with comparison videos')
        render = load_json(self.m8 / 'render.json')
        require(render['display_candidate'] == self.working['id'],
                'M8 video does not show the working candidate')
        baseline = manifest['sources']['baseline_run']
        background = manifest['sources']['background_review']
        if inputs:
            self.run_path = inputs.baseline
        else:
            self.run_path = check_reference(baseline, self.m8)
            background_path = check_reference(background, self.m8)
            for path, record, sample in (
                (self.run_path, baseline, SAMPLE / 'cp2_m5_dynamic_replay/replay_run.json'),
                (background_path, background, SAMPLE / 'cp2_m7_static_background_fine_masks/background_package.json'),
            ):
                require(path == sample.resolve() or record['sha256'] == sha256(sample),
                        'M8 baseline or background differs from the fixed alignment recipe')
        self.run,_,_,self.scene,self.payload,self.replay,self.original,self.physics,self.paths,_=sources(self.run_path)
        require(self.run['episode_uuid'] == manifest['episode_uuid'], 'M8 baseline episode mismatch')
        for role in self.payload['cameras']:
            require(role in render['videos'], f'Missing M8 comparison video: {role}')
            require(render['videos'][role]['path'] == f'videos/{role}_real_baseline_candidate.mp4',
                    f'Wrong M8 comparison video for {role}')
        self.scene_path=local_file(self.paths['sim_scene'].parent,self.scene['scene'])
        self.m8config=load_json(self.m8/'config.json')
        self.replay_config=load_json(self.run_path.parent/'config.json')
        self.review_config=load_json(Path(__file__).parents[1]/'replay_review/config.json')
        self.features=load_json(self.m8/'features.json')['local_features_m']
        self.observations=load_json(self.m8/'real_motion.json')['observations']
        self.fit=[r for r in self.observations if r['split']=='fit']
        self.bowl_plan=next(o for o in load_json(self.plan_path)['objects'] if o['object_id']=='receiving_bowl')
        self.vertices={}
        for o in self.physics['objects']:
            mesh=trimesh.load(check_reference(o['geometry_source'],self.paths['physics_assets'].parent),force='mesh',process=False)
            v=np.asarray(mesh.vertices);self.vertices[o['object_id']]=v[ConvexHull(v).vertices]
        self.observed = load_json(local_file(self.m8, f"candidates/{self.working['id']}/observed_robot.json"))
        self.override=load_json(self.zero/'override.json')

        if output is None:  # Fixed c008 replay does not write a search record.
            check_assets(self.m8, manifest)
        else:
            self.freeze(output)

    def freeze(self, output):
        # Check only what M9 consumes, once, immediately before recording this search.
        folder = self.working['id']
        names = ['identification_report.json', 'pre_search.json', 'render.json',
                 'real_motion.json', 'features.json', 'config.json',
                 f'candidates/{folder}/execution.json', f'candidates/{folder}/observed_robot.json',
                 *(self.working[key]['path'] for key in FILES)]
        if self.review_sources is None:  # check_scan already verified the videos with --inputs.
            names.extend(f'videos/{role}_real_baseline_candidate.mp4' for role in self.payload['cameras'])
        assets = check_assets(self.m8, self.manifest, names)

        def checked(name):
            return {**assets[name], 'path': relpath(self.m8 / name, output)}

        manifest = reference(self.m8 / 'identification.json', output)
        require(manifest['sha256'] == self.manifest_digest, 'M8 manifest changed during setup')
        inputs = [reference(self.m8 / FILENAME, output), manifest]
        inputs.extend(checked(name) for name in ('real_motion.json', 'features.json', 'config.json',
                                                  self.working['override']['path']))
        inputs.append(reference(self.plan_path, output))
        if self.review_sources:
            inputs.extend(reference(p, output) for p in (self.background_path, self.review_sources.colored,
                          self.review_sources.alignment, self.m8/'timeline.json'))
        inputs.extend(reference(p, output) for p in self.paths.values())
        value={'schema_version':'ar2s.astra63.grasp_alignment.v1','config':CONFIG,
               'episode_uuid':self.run['episode_uuid'],'sources':inputs,
               'source_code':{p.name:sha256(p) for p in sorted(Path(__file__).parent.glob('*.py'))},
               'selection_source':reference(Path(__file__).parents[1]/'grasp_alignment_review/selection.py',output),
               'mujoco_version':mujoco.__version__,'zero_source':checked(self.working['states']['path']),
               'working_friction':self.working_friction,
               'friction_sweep_budget':self.friction_sweep,
               'moving_bodies':['beverage_can','receiving_bowl',self.physics['support']['object_id']],
               'units':'absolute world metres relative to original M3; proposals incremental world millimetres',
               'fit_observations':self.fit,'holdout_excluded_from_agent':True,
               'friction':self.override,'frozen':'robot commands/base/controller/cameras/geometry/mass/inertia/friction',
               'implementation_scope':'Astra loop trial; surface sweep and extra-view actions not implemented in this first experiment'}
        output.mkdir(parents=True, exist_ok=True)
        path = output/'experiment.json'
        if path.exists():
            require(load_json(local_file(output, path.name)) == value,
                    'Experiment or code changed; use new output or restore frozen code')
        else:
            require(not any(output.iterdir()),
                    'Nonempty search directory without experiment.json; use a new directory')
            write_json(path, value)
        return value
