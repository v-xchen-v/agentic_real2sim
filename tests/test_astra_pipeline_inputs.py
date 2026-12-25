"""R6.2. Real motion evidence, small CP2 bundles and stand-ins at expensive boundaries."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import shutil
import sys
import unittest
from unittest.mock import Mock, patch

from ar2s.astra63 import pipeline_sources
from ar2s.astra63.astra_client import write_json
from ar2s.astra63.checkpoint_contract import load_json
from ar2s.astra63.grasp_alignment import experiment, review, search
from ar2s.astra63.parameter_identification import __main__ as identify, artifacts, observations, bundle
from ar2s.astra63.pipeline_inputs import PipelineInputs
from ar2s.astra63.replay_inputs import reference, check_reference
from ar2s.astra63.scene_spec import sha256
from ar2s.astra63.static_background.fine_masks import __main__ as refine, bundle as fine
from ar2s.astra63.static_background.fine_masks import observations as detail
from test_astra_input_sources import InputFixture, SAMPLE, FINE, COARSE, M8, ALIGNMENT


class SelectedInputs(InputFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.make_search_inputs()
        self.config = self.b/'inputs.json'
        write_json(self.config, dict(cp1_package='cp1/scene_package.json', prepared='../shared',
                                     stereo='../shared/stereo.json', coarse_annotations='../shared/labels',
                                     baseline='cp2/m5/replay_run.json', background='fine/background_package.json'))
        self.inputs = paths = PipelineInputs.load(self.config)
        self.m8 = self.b/M8
        self.path = self.m8/'identification.json'
        self.scene = self.b/'cp2/m3/sim_scene.json'
        self.coarse = self.b/'cp2/m7/background_package.json'
        self.colored = self.b/'cp2/colored/textured_review.json'
        self.alignment = self.b/'cp2/m1/time_alignment.json'
        self.episode = load_json(SAMPLE/M8/'identification.json')['episode_uuid']
        self.timeline = SAMPLE/'cp2_m6_replay_review/timeline.json'
        for folder in [paths.prepared, paths.cp1_package.parent, paths.background.parent,
                       *(self.b/'cp2'/f'm{i}' for i in range(1, 8)), self.colored.parent]:
            folder.mkdir(parents=True)
        shutil.copyfile(SAMPLE/'cp1_m3_measurements/rectified_stereo.json', paths.stereo)
        shutil.copytree(SAMPLE/COARSE/'annotations', paths.coarse_annotations, ignore=shutil.ignore_patterns('images'))
        shutil.copyfile(SAMPLE/ALIGNMENT, self.alignment)
        cameras = load_json(self.alignment)['cameras']
        videos = [c['video_source_key'] for c in cameras.values()]
        for name in videos:
            shutil.copyfile(SAMPLE/'prepared_episode'/name, paths.prepared/name)

        def package(path, sources, **fields):
            if path in (self.coarse, self.colored, paths.background) or path.name == 'replay_review.json':
                shutil.copyfile(self.timeline, path.parent/'timeline.json')
            write_json(path, dict(episode_uuid=self.episode, sources={k: reference(v, path.parent)
                       for k, v in sources.items()}, assets=[reference(f, path.parent)
                       for f in sorted(path.parent.rglob('*')) if f.is_file()], **fields))

        cp1 = paths.cp1_package
        self.plan = cp1.parent/'bowl.json'
        write_json(self.plan, {'objects': [{'object_id': 'receiving_bowl', 'source': 'B'}]})
        report = cp1.parent/'validation_report.json'
        write_json(report, {})
        package(cp1, {}, cameras=load_json(SAMPLE/'cp1_m6_checkpoint/scene_package.json')['cameras'],
                evidence={'build_plan': self.plan.name})
        replay = self.alignment.parent/'replay_inputs.json'
        robot = replay.parent/'robot_manifest.json'
        write_json(robot, {'assets': []})
        write_json(replay, dict(episode_uuid=self.episode,
                   sources=dict(cp1_package=reference(cp1, replay.parent), cp1_validation=reference(report, replay.parent),
                                prepared={k: reference(paths.prepared/k, replay.parent) for k in videos}),
                   payloads={f.name: reference(f, replay.parent) for f in (self.alignment, robot)}))
        physics = self.b/'cp2/m2/physics_assets.json'
        package(physics, dict(cp1_package=cp1, replay_inputs=replay), objects=[])
        scene_cameras = load_json(SAMPLE/'cp2_m3_sim_scene/cameras.json')
        write_json(self.scene.parent/'cameras.json', scene_cameras)
        (self.scene.parent/'scene.xml').touch()
        package(self.scene, dict(cp1_package=cp1, replay_inputs=replay, physics_assets=physics),
                cameras='cameras.json', scene='scene.xml')
        m4 = self.b/'cp2/m4/preflight.json'
        package(m4, dict(sim_scene=self.scene), handoff={'sim_scene': reference(self.scene, m4.parent)})
        write_json(paths.baseline.parent/'config.json', {})
        package(paths.baseline, dict(sim_scene=self.scene, replay_inputs=replay, preflight=m4))
        m6 = self.b/'cp2/m6/replay_review.json'
        package(m6, dict(replay_run=paths.baseline, sim_scene=self.scene, replay_inputs=replay, physics_assets=physics))
        write_json(self.colored.parent/'appearance.json', dict(source=reference(cp1, self.colored.parent), source_meshes={}))
        (self.colored.parent/'visual').mkdir()
        for name in ('beverage_can.obj', 'beverage_can.png', 'receiving_bowl.obj'):
            (self.colored.parent/'visual'/name).touch()
        package(self.colored, dict(cp1_package=cp1, baseline_review=m6))
        shutil.copytree(paths.coarse_annotations, self.coarse.parent/'annotations')
        shutil.copyfile(paths.coarse_annotations/'config.json', self.coarse.parent/'config.json')
        package(self.coarse, dict(colored_review=self.colored, stereo_calibration=paths.stereo),
                annotation_manifest='annotations/annotations.json', supplemental_masks='annotations/supplemental/supplemental.json')
        shutil.copytree(SAMPLE/FINE/'annotations', paths.background.parent/'annotations', ignore=shutil.ignore_patterns('images'))
        seeds = paths.background.parent/'annotations/annotations.json'
        write_json(seeds, {**load_json(seeds), 'baseline_sha256': sha256(self.coarse)})
        (paths.background.parent/'background').mkdir()
        for role in cameras:
            for name in ('filled.png', 'audit.png', 'surface.obj', 'backdrop.obj'):
                (paths.background.parent/'background'/f'{role}_{name}').touch()
        package(paths.background, dict(coarse_background=self.coarse), annotation_manifest='annotations/annotations.json')

        shutil.copytree(SAMPLE/M8/'real_observations', self.m8/'real_observations', dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns('images'))
        self.labels = self.m8/'real_observations/observations.json'
        write_json(self.labels, {**load_json(self.labels), 'crop_source_sha256': sha256(paths.background)})
        shutil.copyfile(self.timeline, self.m8/'timeline.json')
        shutil.copyfile(SAMPLE/M8/'real_motion.json', self.m8/'real_motion.json')
        for row in load_json(self.m8/'real_motion.json')['observations']:
            directory = self.m8/row['evidence_directory']/'images'
            directory.mkdir(exist_ok=True)
            (directory/f"{row['time_index']:02d}_full.jpg").touch()
        videos = {r: {'path': f'videos/{r}_real_baseline_candidate.mp4'} for r in cameras}
        write_json(self.m8/'render.json', dict(display_candidate='mu_0p75', videos=videos))
        (self.m8/'videos').mkdir()
        for role, video in videos.items():
            (self.m8/video['path']).write_text(role)
        self.manifest = {**load_json(self.path), 'episode_uuid': self.episode,
                         'sources': dict(baseline_run=reference(paths.baseline, self.m8),
                                         background_review=reference(paths.background, self.m8))}
        self.seal_scan(self.m8, self.manifest)
        self.upstream = (load_json(paths.baseline), None, None, load_json(self.scene), {'cameras': scene_cameras},
                         load_json(replay), {'time_alignment.json': load_json(self.alignment)},
                         {'objects': [], 'support': {'object_id': 'table'}},
                         dict(replay_run=paths.baseline, sim_scene=self.scene, replay_inputs=replay, physics_assets=physics), [])

    def test_fine_motion_and_scan_share_the_selected_replay(self):
        flags = ['--inputs', self.config]
        call = self.cli(refine, 'annotate', *flags, '--annotate-output', self.b/'masks')
        self.assertEqual(call.args[:2], (self.coarse, self.inputs.prepared))
        call = self.cli(refine, 'build', *flags, '--annotations', self.b/'masks/annotations.json',
                        '--output', self.inputs.background.parent)
        self.assertEqual(call.args[0], self.coarse)
        call = self.cli(identify, 'annotate', *flags, '--annotate-output', self.b/'motion')
        self.assertEqual(call.args[:3], (self.inputs.prepared, self.alignment, self.inputs.background))
        call = self.cli(identify, 'build', *flags, '--observations', self.labels, '--output', self.b/'scan')
        self.assertEqual(call.args[:2], (self.inputs.baseline, self.labels))
        self.assertEqual(call.kwargs['background_path'], self.inputs.background)

    def test_ambiguous_or_escaping_sources_are_refused(self):
        for module, flag in ((identify, '--baseline'), (identify, '--background'), (refine, '--prepared')):
            with (self.subTest(flag=flag), redirect_stderr(StringIO()), self.assertRaises(SystemExit)):
                self.cli(module, 'annotate', '--inputs', self.config, flag, self.a, '--annotate-output', self.b/'obs')
        outside = self.b/'elsewhere'
        outside.symlink_to(self.a, target_is_directory=True)
        write_json(self.config, {**load_json(self.config), 'background': 'elsewhere/bg.json'})
        with self.assertRaisesRegex(ValueError, 'Outside experiment'):
            PipelineInputs.load(self.config)

    def test_annotation_recreates_the_frozen_batches_with_saved_replies(self):
        out = self.b/'new-motion'
        def recorded(**kwargs):
            folder = kwargs['output'].relative_to(out)
            return load_json(self.labels.parent/folder/'observations.json')

        with (patch.object(observations, 'request_json', side_effect=recorded) as model,
              patch.object(sys, 'argv', ['m8', '--inputs', str(self.config), '--annotate-output', str(out)]),
              redirect_stdout(StringIO())):
            identify.main()
        self.assertEqual(model.call_count, 8)
        self.assertEqual(load_json(out/'observations.json'), load_json(self.labels))
        for path in out.glob('*/batch_*/mapping.json'):
            self.assertEqual(load_json(path), load_json(self.labels.parent/path.relative_to(out)))

    def test_broken_batch_stops_the_scan_before_physics(self):
        folder = self.labels.parent/'ext2'
        shutil.copyfile(folder/'batch_00/mapping.json', folder/'batch_03/mapping.json')
        with (patch.object(bundle, 'sources', return_value=self.upstream), patch.object(bundle, 'run_once') as run,
              patch.object(sys, 'argv', ['m8', '--inputs', str(self.config), '--observations', str(self.labels),
                                         '--output', str(self.b/'scan')]), self.assertRaisesRegex(ValueError, 'Batch')):
            identify.main()
        run.assert_not_called()
        self.assertFalse((self.b/'scan').exists())

    def test_fine_annotation_refuses_a_foreign_colored_review(self):
        data = load_json(self.coarse)
        other = self.a/'colored.json'
        shutil.copyfile(self.colored, other)
        data['sources']['colored_review'] = reference(other, self.coarse.parent)
        write_json(self.coarse, data)
        with (patch.object(refine, 'annotate') as call, patch.object(sys, 'argv',
              ['fine', '--inputs', str(self.config), '--annotate-output', str(self.b/'detail')]),
              self.assertRaisesRegex(ValueError, 'Outside experiment')):
            refine.main()
        call.assert_not_called()

    def test_bad_crop_evidence_stops_before_first_model_call(self):
        seed = self.inputs.background.parent/'annotations/ext2/000000/images.json'
        seed.write_bytes(seed.read_bytes() + b' ')
        with (patch.object(observations, 'request_json') as model, patch.object(sys, 'argv',
              ['m8', '--inputs', str(self.config), '--annotate-output', str(self.b/'obs')]),
              self.assertRaisesRegex(ValueError, 'images.json')):
            identify.main()
        model.assert_not_called()
        self.assertFalse((self.b/'obs').exists())

    def test_publish_and_search_check_paths_before_reading_an_identical_foreign_run(self):
        other = self.a/'foreign.json'
        shutil.copyfile(self.inputs.baseline, other)
        self.manifest['sources']['baseline_run'] = reference(other, self.m8)
        self.seal_scan(self.m8, self.manifest)
        other.rename(self.a/'withheld')
        with (patch.object(artifacts, 'validate') as validate, patch.object(artifacts, 'render') as render,
              patch.object(search, 'execute') as execute, patch.object(search, 'propose') as propose):
            with self.assertRaisesRegex(ValueError, 'Unexpected source.*foreign'):
                artifacts.publish(self.path, self.b/'published', self.inputs.background, inputs=self.inputs)
            with self.assertRaisesRegex(ValueError, 'Unexpected source.*foreign'):
                search.run(self.b/'search', m8=self.m8, inputs=self.inputs)
            for action in (validate, render, execute, propose):
                action.assert_not_called()

    def test_same_background_bytes_in_another_directory_do_not_authorize_reuse(self):
        other = self.a/'copy.json'
        shutil.copyfile(self.inputs.background, other)
        self.manifest['sources']['background_review'] = reference(other, self.m8)
        self.seal_scan(self.m8, self.manifest)
        with (patch.object(search, 'execute') as execute, self.assertRaisesRegex(ValueError, 'Unexpected source')):
            search.run(self.b/'search', m8=self.m8, inputs=self.inputs)
        execute.assert_not_called()

    def test_search_rejects_a_link_to_an_external_handoff(self):
        handoff = self.m8/'working_friction.json'
        other = self.a/'copy.json'
        handoff.rename(other)
        handoff.symlink_to(other)
        with (patch.object(experiment, 'read_handoff') as read, self.assertRaisesRegex(ValueError, 'escaping')):
            search.run(self.b/'search', m8=self.m8, inputs=self.inputs)
        read.assert_not_called()

    def test_bad_crop_and_final_motion_never_reach_render_or_c000(self):
        for path, key in [(self.labels, 'crop_source_sha256'), (self.m8/'real_motion.json', 'observations')]:
            original = path.read_bytes()
            value = load_json(path)
            value[key] = '0'*64 if path == self.labels else value[key][:-1] + value[key][:1]
            write_json(path, value)
            self.seal_scan(self.m8, self.manifest)
            with (self.subTest(key=key), patch.object(artifacts, 'render') as render,
                  patch.object(search, 'execute') as execute, patch.object(search, 'propose') as propose):
                with self.assertRaisesRegex(ValueError, 'crop source|Frozen motion'):
                    artifacts.publish(self.path, self.b/'published', self.inputs.background, inputs=self.inputs)
                with self.assertRaisesRegex(ValueError, 'crop source|Frozen motion'):
                    search.run(self.b/'search', m8=self.m8, inputs=self.inputs)
                render.assert_not_called()
                execute.assert_not_called()
                propose.assert_not_called()
            path.write_bytes(original)
        self.assertFalse((self.b/'search').exists())

    def test_search_freezes_bowl_and_displays_selected_appearance_and_m8_timeline(self):
        out = self.b/'search'
        with (patch.object(experiment, 'sources', return_value=self.upstream) as load,
              patch.object(search, 'execute', side_effect=InterruptedError) as execute,
              self.assertRaises(InterruptedError)):
            search.run(out, m8=self.m8, inputs=self.inputs)
        load.assert_called_once_with(self.inputs.baseline)
        exp = execute.call_args.args[0]
        self.assertEqual(exp.bowl_plan['source'], 'B')
        paths = [check_reference(r, out) for r in load_json(out/'experiment.json')['sources']]
        for path in (self.plan, self.inputs.background, self.colored, self.alignment, self.m8/'timeline.json'):
            self.assertIn(path, paths)
        self.assertTrue(all(path.is_relative_to(self.b) for path in paths))
        with patch.object(review, 'make_model', return_value=(Mock(), {})) as model:
            viewer = review.Review(exp)
        self.assertEqual(viewer.timeline, load_json(self.timeline))
        self.assertEqual(model.call_args.args[1], self.colored.parent/'visual')
        self.assertEqual(model.call_args.args[3], self.inputs.background.parent)

    def test_publication_preserves_both_references_across_directory_depths(self):
        published = self.b/'results/published'
        render = load_json(self.m8/'render.json')
        (self.m8/'render.json').unlink()
        self.manifest.pop('viewer')
        self.seal_scan(self.m8, self.manifest)
        def draw(path, background, output):
            self.assertEqual(background, self.inputs.background)
            write_json(output/'render.json', render)

        with (patch.object(artifacts, 'load_replay_run', return_value=self.upstream[:3]),
              patch.object(artifacts, 'check_video'), patch.object(artifacts, 'observation_page'),
              patch.object(artifacts, 'render', side_effect=draw),
              patch.object(sys, 'argv', ['m8', '--inputs', str(self.config), '--publish-from', str(self.path),
                                         '--output', str(published)]), redirect_stdout(StringIO())):
            identify.main()
        result = published/'identification.json'
        refs = load_json(result)['sources']
        self.assertEqual(check_reference(refs['baseline_run'], published), self.inputs.baseline)
        self.assertEqual(check_reference(refs['background_review'], published), self.inputs.background)
        self.assertEqual(bundle.check_scan(self.inputs, result, published=True).bowl_plan, self.plan)

    def test_fine_restore_preserves_original_run_and_rejects_changed_algorithms(self):
        root = self.inputs.background.parent
        original = load_json(SAMPLE/FINE/'run.json')
        write_json(root/'run.json', original)
        manifest = load_json(self.inputs.background)
        manifest.update(schema_version=fine.SCHEMA, assets=[reference(root/'run.json', root)])
        write_json(self.inputs.background, manifest)
        changes = {'fine_masks/__main__.py': 'new', 'fine_masks/bundle.py': 'new',
                   'fine_masks/observations.py': 'new'}

        def rebuild(baseline, labels, output):
            output.mkdir()
            write_json(output/'run.json', {**original, 'source_code': {**original['source_code'], **changes}})

        with patch.object(fine, 'build', side_effect=rebuild), patch.object(fine, 'validate'):
            self.assertEqual(fine.restore_cache(self.inputs.background), 0)
            changes['fine_masks/masks.py'] = sha256(detail.CONFIG.with_name('masks.py'))
            self.assertEqual(fine.restore_cache(self.inputs.background), 0)
            self.assertEqual(load_json(root/'run.json'), original)
            changes['fine_masks/masks.py'] = 'unexpected'
            with self.assertRaisesRegex(ValueError, 'metadata differs'):
                fine.restore_cache(self.inputs.background)

    def test_search_refuses_unbound_history_or_candidates_without_writing(self):
        for name in ('search_history.json', 'candidates'):
            with self.subTest(name=name):
                out = self.b/('old-' + name)
                out.mkdir()
                if name == 'search_history.json':
                    history = load_json(SAMPLE/'cp2_m9_grasp_alignment/search_history.json')
                    write_json(out/name, dict(candidates=history['candidates'][:1], attempts=[], calls=0, stale=0))
                else:
                    (out/name/'c000').mkdir(parents=True)
                before = set(out.rglob('*'))
                with (patch.object(experiment, 'sources', return_value=self.upstream), patch.object(search, 'Review'),
                      patch.object(search, 'execute', side_effect=InterruptedError) as execute,
                      patch.object(search, 'propose', side_effect=InterruptedError) as propose,
                      self.assertRaisesRegex(ValueError, 'experiment.json')):
                    search.run(out, m8=self.m8, inputs=self.inputs)
                self.assertEqual(set(out.rglob('*')), before)
                execute.assert_not_called()
                propose.assert_not_called()

    def test_search_can_initialize_empty_directory_and_resume_matching_sources(self):
        out = self.b/'empty'
        out.mkdir()
        with patch.object(experiment, 'sources', return_value=self.upstream):
            experiment.Experiment(m8=self.m8, output=out, inputs=self.inputs)
            saved = (out/'experiment.json').read_bytes()
            (out/'candidates').mkdir()
            experiment.Experiment(m8=self.m8, output=out, inputs=self.inputs)
            self.assertEqual((out/'experiment.json').read_bytes(), saved)

    def test_search_refuses_upstream_directories_and_their_children(self):
        targets = [self.alignment.parent, self.b/'cp2/m2/search', self.scene.parent/'search',
                   self.b/'cp2/m4/search', self.b/'cp2/m6/search', self.colored.parent/'search',
                   self.coarse.parent/'search']
        with (patch.object(experiment, 'sources', return_value=self.upstream),
              patch.object(search, 'execute', side_effect=InterruptedError) as execute):
            for target in targets:
                with self.subTest(target=target):
                    with self.assertRaisesRegex(ValueError, 'inside input bundle'):
                        search.run(target, m8=self.m8, inputs=self.inputs)
                    self.assertFalse((target/'experiment.json').exists())
                    self.assertFalse((target/'candidates').exists())
        execute.assert_not_called()

    def test_upstream_directory_is_also_protected_during_labeling_scan_and_publication(self):
        output = self.scene.parent/'new'
        for module, action, args in (
            (refine, 'annotate', ['--annotate-output', output]),
            (identify, 'annotate', ['--annotate-output', output]),
            (identify, 'build', ['--observations', self.labels, '--output', output]),
        ):
            with self.subTest(action=action, module=module.__name__), self.assertRaisesRegex(ValueError, 'inside input bundle'):
                self.cli(module, action, '--inputs', self.config, *args)
        with (patch.object(artifacts, 'validate', side_effect=InterruptedError),
              self.assertRaisesRegex(ValueError, 'inside input bundle')):
            artifacts.publish(self.path, output, self.inputs.background, inputs=self.inputs)
        self.assertFalse(output.exists())

    def test_fine_resume_rejects_changed_or_missing_origin_before_writes_and_requests(self):
        for state in ('complete', 'partial', 'missing', 'episode', 'config'):
            with self.subTest(state=state):
                out = self.b/state
                shutil.copytree(SAMPLE/FINE/'annotations', out, ignore=shutil.ignore_patterns('images'))
                if state == 'partial':
                    (out/'ext2/000283/response.json').rename(out/'held.json')
                if state == 'missing':
                    (out/'annotations.json').rename(out/'old.json')
                if state in ('episode', 'config'):
                    saved = load_json(self.inputs.background.parent/'annotations/annotations.json')
                    if state == 'episode':
                        saved['episode_uuid'] = 'other'
                    else:
                        write_json(out/'config.json', {})
                    write_json(out/'annotations.json', saved)
                before = {p: sha256(p) for p in out.rglob('*') if p.is_file()}
                with (patch.object(detail, 'request_json', side_effect=InterruptedError) as request,
                      patch.object(detail, 'write_json', wraps=write_json) as write,
                      patch.object(sys, 'argv', ['fine', '--inputs', str(self.config), '--annotate-output', str(out)]),
                      redirect_stdout(StringIO()), self.assertRaisesRegex(ValueError, 'annotations.json|baseline|configuration')):
                    refine.main()
                request.assert_not_called()
                write.assert_not_called()
                self.assertEqual({p: sha256(p) for p in out.rglob('*') if p.is_file()}, before)

    def test_fine_records_source_before_first_request_and_can_restart(self):
        out = self.b/'masks'
        with (patch.object(detail, 'extract_frames', side_effect=InterruptedError) as extract,
              patch.object(detail, 'request_json') as request):
            for _ in range(2):
                with self.assertRaises(InterruptedError):
                    detail.annotate(self.coarse, self.inputs.prepared, out)
                saved = load_json(out/'annotations.json')
                self.assertEqual(saved['baseline_sha256'], sha256(self.coarse))
                self.assertEqual(saved['episode_uuid'], self.episode)
                self.assertEqual(saved['cameras'], {})
            self.assertEqual(extract.call_count, 2)
            request.assert_not_called()

    def test_fine_resume_reuses_matching_replies_and_requests_only_missing_frame(self):
        out = self.b/'masks'
        shutil.copytree(self.inputs.background.parent/'annotations', out)
        original = load_json(out/'annotations.json')
        frame = out/'ext2/000283'
        (frame/'response.json').rename(out/'held.json')
        with (patch.object(detail, 'request_json', return_value=load_json(frame/'polygons.json')) as request,
              redirect_stdout(StringIO())):
            result = detail.annotate(self.coarse, self.inputs.prepared, out)
        request.assert_called_once()
        self.assertEqual(request.call_args.kwargs['output'], frame)
        self.assertEqual(result, original)

    def test_swapped_fine_videos_are_rejected_before_m8_can_use_them(self):
        root = self.inputs.background.parent
        manifest = load_json(SAMPLE/FINE/'background_package.json')
        render = load_json(SAMPLE/FINE/'render.json')
        (root/'videos').mkdir()
        for variant in render['variants'].values():
            for video in variant.values():
                (root/video['path']).touch()
        for name in ('mask_config.json', 'comparison.json', 'mask_comparison.html',
                     'background_report.json', 'index.html', 'events.json', 'run.json'):
            (root/name).touch()
        write_json(root/'physics_invariants.json', {'passed': True})

        def validate():
            write_json(root/'render.json', render)
            manifest['assets'] = [reference(p, root) for p in root.rglob('*')
                                  if p.is_file() and p != self.inputs.background]
            write_json(self.inputs.background, manifest)
            fine.validate(self.inputs.background, verify_sources=False)

        with patch.object(fine, 'check_video'):
            validate()
            videos = render['variants']['filled']
            videos['ext1'], videos['ext2'] = videos['ext2'], videos['ext1']
            with self.assertRaisesRegex(ValueError, 'video.*ext1'):
                validate()

    def test_swapped_m8_video_roles_stop_before_c000_even_with_matching_inventory(self):
        render = load_json(self.m8/'render.json')
        videos = render['videos']
        videos['ext1'], videos['ext2'] = videos['ext2'], videos['ext1']
        write_json(self.m8/'render.json', render)
        self.seal_scan(self.m8, self.manifest)
        with (patch.object(experiment, 'sources', return_value=self.upstream),
              patch.object(search, 'execute', side_effect=InterruptedError) as execute,
              self.assertRaisesRegex(ValueError, 'video.*ext1')):
            search.run(self.b/'search', m8=self.m8, inputs=self.inputs)
        execute.assert_not_called()
        self.assertFalse((self.b/'search').exists())

    def test_changed_published_timeline_stops_before_search(self):
        write_json(self.m8/'timeline.json', {'frames': []})
        self.seal_scan(self.m8, self.manifest)
        with (patch.object(search, 'execute') as execute, self.assertRaisesRegex(ValueError, 'timeline')):
            search.run(self.b/'search', m8=self.m8, inputs=self.inputs)
        execute.assert_not_called()

    def test_finalize_rejects_wrong_camera_before_filling_an_earlier_gap(self):
        root = self.labels.parent
        missing = root/'ext1/batch_00/observations.json'
        missing.unlink()
        target = root/'ext2/batch_03/response.json'
        shutil.copyfile(root/'ext1/batch_03/response.json', target)
        before = {p: sha256(p) for p in root.rglob('*.json')}
        with (patch.object(observations, 'write_json', wraps=write_json) as write,
              self.assertRaisesRegex(ValueError, 'ext2/batch_03')):
            observations.finalize(root)
        write.assert_not_called()
        self.assertEqual({p: sha256(p) for p in root.rglob('*.json')}, before)

    def test_finalize_honors_existing_reply_digest_even_if_payload_matches(self):
        folder = self.labels.parent/'ext1/batch_00'
        other = self.labels.parent/'ext2/batch_00'
        for name in ('response.json', 'observations.json', 'request_transport.json'):
            shutil.copyfile(other/name, folder/name)
        with self.assertRaisesRegex(ValueError, 'ext1/batch_00'):
            observations.finalize(self.labels.parent)

    def test_finalize_recovers_interrupted_batch_without_rewriting_completed_batches(self):
        root = self.labels.parent
        original = load_json(self.labels)
        partial = load_json(self.labels)
        partial['cameras']['ext1']['batches'].pop(1)
        write_json(self.labels, partial)
        lost = root/'ext1/batch_01/observations.json'
        lost.unlink()
        with (patch.object(observations, 'request_json') as request,
              patch.object(observations, 'write_json', wraps=write_json) as write):
            self.assertEqual(observations.finalize(root), original)
            self.assertEqual([c.args[0] for c in write.call_args_list], [lost, self.labels])
            write.reset_mock()
            self.assertEqual(observations.finalize(root), original)
            write.assert_not_called()
            request.assert_not_called()
        self.assertEqual(sha256(lost), original['cameras']['ext1']['batches'][1]['reply_sha256'])

    def test_fine_resume_checks_all_replies_before_writing_or_requesting(self):
        out = self.b/'masks'
        shutil.copytree(self.inputs.background.parent/'annotations', out)
        (out/'ext1/000040/response.json').unlink()
        shutil.copyfile(out/'ext1/000000/response.json', out/'ext2/000040/response.json')
        before = {p: sha256(p) for p in out.rglob('*') if p.is_file()}
        with (patch.object(detail, 'request_json', side_effect=InterruptedError) as request,
              patch.object(detail, 'write_json', wraps=write_json) as write,
              redirect_stdout(StringIO()), self.assertRaisesRegex(ValueError, 'ext2/000040')):
            detail.annotate(self.coarse, self.inputs.prepared, out)
        request.assert_not_called()
        write.assert_not_called()
        self.assertEqual({p: sha256(p) for p in out.rglob('*') if p.is_file()}, before)

    def test_fine_resume_rejects_replaced_polygons_and_response_against_recorded_digest(self):
        out = self.b/'masks'
        shutil.copytree(self.inputs.background.parent/'annotations', out)
        for name in ('polygons.json', 'response.json', 'request_transport.json'):
            shutil.copyfile(out/'ext1/000000'/name, out/'ext2/000040'/name)
        with (patch.object(detail, 'request_json') as request,
              redirect_stdout(StringIO()), self.assertRaisesRegex(ValueError, 'ext2/000040')):
            detail.annotate(self.coarse, self.inputs.prepared, out)
        request.assert_not_called()

    def test_scene_calibration_must_match_cp1_before_annotation_and_c000(self):
        # Substitute the decoded calibration after the M3 inventory check.
        def read(path):
            data = load_json(path)
            if path == self.scene.parent/'cameras.json':
                data['ext1'][field] = data['ext2'][field] if field != 'eye_size' else [640, 360]
            return data

        for field in ('K_left', 'T_left_camera_from_world', 'eye_size'):
            with (self.subTest(field=field), patch.object(pipeline_sources, 'load_json', side_effect=read),
                  patch.object(experiment, 'sources', return_value=self.upstream),
                  patch.object(search, 'execute', side_effect=InterruptedError) as execute):
                with self.assertRaisesRegex(ValueError, 'calibration.*ext1'):
                    self.cli(identify, 'annotate', '--inputs', self.config, '--annotate-output', self.b/'obs')
                with self.assertRaisesRegex(ValueError, 'calibration.*ext1'):
                    search.run(self.b/'search', m8=self.m8, inputs=self.inputs)
                execute.assert_not_called()
                self.assertFalse((self.b/'search').exists())

    def test_finalize_rejects_wrong_request_even_with_same_size_before_reply_is_indexed(self):
        root = self.labels.parent
        manifest = load_json(self.labels)
        batch = manifest['cameras']['ext1']['batches'].pop()
        write_json(self.labels, manifest)
        folder = root/batch['directory']
        (folder/'observations.json').unlink()
        response = load_json(folder/'response.json')
        self.assertEqual(response['request_bytes'], load_json(folder/'request_transport.json')['bytes'])
        response['request_payload_sha256'] = load_json(root/'ext2/batch_03/request_transport.json')['payload_sha256']
        write_json(folder/'response.json', response)
        with self.assertRaisesRegex(ValueError, 'different request.*ext1/batch_03'):
            observations.finalize(root)
        self.assertFalse((folder/'observations.json').exists())
        self.assertEqual(load_json(self.labels), manifest)

    def test_fine_recovers_unindexed_response_and_missing_polygons_without_calls(self):
        out = self.b/'masks'
        shutil.copytree(self.inputs.background.parent/'annotations', out)
        path = out/'annotations.json'
        original, partial = load_json(path), load_json(path)
        partial['cameras']['ext1']['frames'].pop(0)
        write_json(path, partial)
        lost = out/'ext1/000000/polygons.json'
        lost.unlink()
        with (patch.object(detail, 'request_json') as request,
              patch.object(detail, 'write_json', wraps=write_json) as write):
            self.assertEqual(detail.annotate(self.coarse, self.inputs.prepared, out), original)
            self.assertEqual([c.args[0] for c in write.call_args_list], [lost, path])
            request.assert_not_called()
        self.assertEqual(sha256(lost), original['cameras']['ext1']['frames'][0]['reply_sha256'])

    def test_search_resumes_only_from_history_in_its_own_directory(self):
        first = load_json(SAMPLE/'cp2_m9_grasp_alignment/search_history.json')['candidates'][0]
        state = dict(candidates=[first], attempts=[], calls=0, stale=0)
        for case in ('local', 'local-link', 'foreign', 'dangling'):
            with (self.subTest(case=case), redirect_stdout(StringIO()),
                  patch.object(experiment, 'sources', return_value=self.upstream),
                  patch.object(search, 'Review'),
                  patch.object(search, 'execute', side_effect=InterruptedError) as execute,
                  patch.object(search, 'propose', side_effect=InterruptedError) as propose,
                  patch.object(search, '_read_record', wraps=search._read_record) as read,
                  patch.object(search, 'write_json', wraps=write_json) as write):
                out = self.b/case
                experiment.Experiment(m8=self.m8, output=out, inputs=self.inputs)
                history = out/'search_history.json'
                if case == 'local':
                    write_json(history, state)
                else:
                    target = (self.a if case == 'foreign' else out)/'partial-history.json'
                    if case != 'dangling':
                        write_json(target, state)
                    history.symlink_to(target)

                if case in ('local', 'local-link'):
                    zero = out / 'candidates/c000'
                    source = self.m8 / 'candidates/mu_0p75'
                    shutil.copytree(source / 'cache', zero / 'cache')
                    write_json(zero / 'override.json', dict(translation_world_m=first['translation_world_m'],
                                                           friction=load_json(source / 'override.json')))
                    write_json(zero / 'evaluation.json', first)
                    with self.assertRaises(InterruptedError):
                        search.run(out, m8=self.m8, inputs=self.inputs)
                    propose.assert_called_once()
                    self.assertEqual(propose.call_args.args[-1], 0)
                    self.assertEqual(load_json(history), state)
                else:
                    with self.assertRaisesRegex(ValueError, 'search_history.json'):
                        search.run(out, m8=self.m8, inputs=self.inputs)
                    read.assert_not_called()
                    propose.assert_not_called()
                    self.assertEqual(history.readlink(), target)
                    self.assertFalse((out/'candidates').exists())
                execute.assert_not_called()
                write.assert_not_called()

    def rejected_masks(self):
        """Restore the rejected Git reply and the empty index seen after R10 stopped."""
        out = self.b/'masks'
        shutil.copytree(self.inputs.background.parent/'annotations', out)
        frame = out/'ext2/000200'
        shutil.rmtree(frame)
        (out/'repair_history/ext2_000200').rename(frame)
        (out/'repair_history').rmdir()
        write_json(out/'annotations.json', {**load_json(out/'annotations.json'), 'cameras': {}})
        return out, frame

    @staticmethod
    def hole_response(points):
        response = Mock(status_code=200)
        edit = dict(polygon_index=6, hole_index=0, points=points, reason='Review the open gap')
        part = dict(type='output_text', text=json.dumps(dict(corrections=[edit])))
        response.json.return_value = dict(model=load_json(detail.CONFIG)['model'], status='completed',
                                          output=[dict(type='message', content=[part])])
        return response

    def test_auto_repair_finishes_new_batch_then_only_patches_rejected_frame(self):
        originals, rejected = self.rejected_masks()
        out = self.b/'new_masks'

        def respond(url, *, data, **kwargs):
            body = json.loads(data)
            prompt = body['input'][0]['content'][0]['text']
            role, index = prompt.rsplit('Camera ', 1)[1].rstrip('.').split(', original frame ')
            source = originals/role/f'{int(index):06d}'
            if body['text']['format']['name'] == 'cp2_fine_mask_hole_patch':
                self.assertEqual(source, rejected)
                self.assertEqual(len(list(out.glob('ext?/*/response.json'))), 15)
                self.assertTrue((out/'repair_history/ext2_000200/response.json').is_file())
                return self.hole_response([])
            answer = load_json(source/'response.json')['text']
            response = Mock(status_code=200)
            part = dict(type='output_text', text=answer)
            response.json.return_value = dict(model=body['model'], status='completed',
                                              output=[dict(type='message', content=[part])])
            return response

        with (patch('ar2s.astra63.astra_client.requests.Session.post', side_effect=respond) as post,
              patch.object(sys, 'argv', ['fine', '--inputs', str(self.config), '--annotate-output', str(out),
                                         '--mask-repair-budget', '1']), redirect_stdout(StringIO())):
            refine.main()
            expected = json.loads(load_json(rejected/'response.json')['text'])
            del expected['polygons'][6]['holes'][0]
            self.assertEqual(load_json(out/'ext2/000200/polygons.json'), expected)
            manifest = load_json(out/'annotations.json')
            self.assertEqual([len(c['frames']) for c in manifest['cameras'].values()], [8, 8])
            refine.main()
            self.assertEqual(post.call_count, 17)

    def test_auto_repair_skips_valid_batch_and_does_not_retry_other_errors(self):
        out, frame = self.rejected_masks()
        raw = load_json(frame/'response.json')
        reply = json.loads(raw['text'])
        del reply['polygons'][6]['holes'][0]
        with (patch.object(detail, 'request_json') as request, redirect_stdout(StringIO())):
            invalid = dict(reply, polygons=[])
            write_json(frame/'response.json', {**raw, 'text': json.dumps(invalid)})
            with self.assertRaisesRegex(ValueError, 'Robot and stationary transparent bowl'):
                detail.annotate(self.coarse, self.inputs.prepared, out, mask_repair_budget=3)
            write_json(frame/'response.json', {**raw, 'text': json.dumps(reply)})
            manifest = detail.annotate(self.coarse, self.inputs.prepared, out, mask_repair_budget=3)
            self.assertEqual([len(c['frames']) for c in manifest['cameras'].values()], [8, 8])
            self.assertFalse((out/'repair_history').exists())
            request.assert_not_called()

    @staticmethod
    def reject_later_frame(out):
        later = out/'ext2/000283'
        raw = load_json(later/'response.json')
        reply = json.loads(raw['text'])
        reply['polygons'][6]['holes'][0] = [[0, 0], [0, 8], [8, 0]]
        write_json(later/'response.json', {**raw, 'text': json.dumps(reply)})
        (later/'polygons.json').unlink()
        return later

    def test_auto_repair_requires_complete_batch_and_budget_before_any_patch(self):
        out, frame = self.rejected_masks()
        later = self.reject_later_frame(out)
        with (patch.object(detail, 'request_json') as request, patch.object(detail, 'write_json') as write,
              redirect_stdout(StringIO())):
            with self.assertRaisesRegex(ValueError, 'budget 1 insufficient for 2 frames'):
                detail.annotate(self.coarse, self.inputs.prepared, out, mask_repair_budget=1)
            (later/'response.json').unlink()
            with self.assertRaisesRegex(ValueError, 'missing original response'):
                detail.annotate(self.coarse, self.inputs.prepared, out, mask_repair_budget=2)
            self.assertTrue((frame/'response.json').is_file())
            request.assert_not_called()
            write.assert_not_called()

    def test_auto_repair_resume_counts_earlier_patch_and_never_repeats_uncertain_call(self):
        out, frame = self.rejected_masks()
        with (patch('ar2s.astra63.astra_client.requests.Session.post', return_value=self.hole_response([])) as post,
              redirect_stdout(StringIO())):
            detail.annotate(self.coarse, self.inputs.prepared, out, mask_repair_budget=1)
            # Simulate a completed first patch and an unstarted second one.
            later = self.reject_later_frame(out)
            write_json(out/'annotations.json', {**load_json(out/'annotations.json'), 'cameras': {}})
            with self.assertRaisesRegex(ValueError, 'budget 0 insufficient'):
                detail.annotate(self.coarse, self.inputs.prepared, out, mask_repair_budget=1)
            self.assertTrue((frame/'polygons.json').is_file())
            with patch.object(detail, 'request_json', side_effect=InterruptedError) as interrupted:
                with self.assertRaisesRegex(ValueError, 'manual review required'):
                    detail.annotate(self.coarse, self.inputs.prepared, out, mask_repair_budget=2)
                self.assertFalse((later/'response.json').exists())
                with self.assertRaisesRegex(ValueError, 'repair already started'):
                    detail.annotate(self.coarse, self.inputs.prepared, out, mask_repair_budget=2)
                interrupted.assert_called_once()
            post.assert_called_once()

    def test_fine_repair_only_changes_rejected_hole_and_replays_without_new_calls(self):
        out, frame = self.rejected_masks()
        prior = (frame/'response.json').read_bytes()
        original = json.loads(json.loads(prior)['text'])
        good = {p: sha256(p) for p in out.glob('ext*/*/*.json') if p.parent != frame}
        with (patch('ar2s.astra63.astra_client.requests.Session.post', return_value=self.hole_response([])) as post,
              patch.object(sys, 'argv', ['fine', '--inputs', str(self.config), '--annotate-output', str(out),
                                         '--repair-holes', '1']), redirect_stdout(StringIO())):
            refine.main()
            post.assert_called_once()
            history = out/'repair_history/ext2_000200'
            self.assertEqual((history/'response.json').read_bytes(), prior)
            self.assertEqual(load_json(frame/'images.json'), load_json(history/'images.json'))
            self.assertEqual({p: sha256(p) for p in good}, good)
            prompt = json.loads(post.call_args.kwargs['data'])['input'][0]['content'][-1]['text']
            self.assertIn('"outside_vertices": [1, 2, 3, 4]', prompt)
            self.assertIn(json.dumps(original, ensure_ascii=False), prompt)
            del original['polygons'][6]['holes'][0]
            self.assertEqual(load_json(frame/'polygons.json'), original)
            self.assertIn('corrections', json.loads(load_json(frame/'response.json')['text']))
            manifest = load_json(out/'annotations.json')
            self.assertEqual([len(c['frames']) for c in manifest['cameras'].values()], [8, 8])
            (frame/'polygons.json').unlink()
            self.assertEqual(detail.annotate(self.coarse, self.inputs.prepared, out), manifest)
            self.assertEqual(load_json(frame/'polygons.json'), original)
            self.assertEqual(detail.annotate(self.coarse, self.inputs.prepared, out, repair_holes=0), manifest)
            # An equal-length change to either prompt must be detected even though the
            # original images, response and transport metadata still agree.
            for folder in (frame, history):
                path = folder/'request.json'
                saved = path.read_bytes()
                changed = saved.replace(b'original frame 200', b'original frame 160', 1)
                self.assertNotEqual(saved, changed)
                path.write_bytes(changed)
                with self.subTest(folder=folder), self.assertRaisesRegex(ValueError, 'Request payload differs'):
                    detail.annotate(self.coarse, self.inputs.prepared, out, repair_holes=1)
                path.write_bytes(saved)
            (history/'response.json').write_bytes(prior + b' ')
            with self.assertRaisesRegex(ValueError, 'Changed original annotation'):
                detail.annotate(self.coarse, self.inputs.prepared, out, repair_holes=1)
            post.assert_called_once()

    def test_fine_repair_preflight_rejects_insufficient_budget_or_missing_evidence(self):
        out, frame = self.rejected_masks()
        with patch.object(detail, 'request_json') as request, patch.object(detail, 'write_json') as write:
            with self.assertRaisesRegex(ValueError, 'Hole outside outer polygon'):
                detail.annotate(self.coarse, self.inputs.prepared, out)
            with self.assertRaisesRegex(ValueError, 'budget 0 insufficient.*ext2/000200'):
                detail.annotate(self.coarse, self.inputs.prepared, out, repair_holes=0)
            (out/'ext2/000283/response.json').unlink()
            with self.assertRaisesRegex(ValueError, 'missing original response'):
                detail.annotate(self.coarse, self.inputs.prepared, out, repair_holes=1)
            self.assertTrue((frame/'response.json').exists())
            write.assert_not_called()
            request.assert_not_called()

    def test_fine_repair_rejects_foreign_response_and_transport_before_reindexing(self):
        out, frame = self.rejected_masks()
        # No index or polygons exist for frame 200. The two foreign files agree with
        # each other but belong to the images and prompt of frame 160.
        for name in ('response.json', 'request_transport.json'):
            shutil.copyfile(out/'ext2/000160'/name, frame/name)
        with (patch.object(detail, 'request_json') as request, patch.object(detail, 'write_json') as write,
              self.assertRaisesRegex(ValueError, 'payload.*ext2/000200')):
            detail.annotate(self.coarse, self.inputs.prepared, out, repair_holes=1)
        write.assert_not_called()
        request.assert_not_called()
        self.assertEqual(load_json(out/'annotations.json')['cameras'], {})
        self.assertFalse((frame/'polygons.json').exists())

    def test_fine_repair_rejects_other_geometry_errors_in_either_order(self):
        out, frame = self.rejected_masks()
        raw = load_json(frame/'response.json')
        reply = json.loads(raw['text'])
        bowl = next(p for p in reply['polygons'] if p['label'] == 'bowl')
        bowl['holes'] = [[[1, 1], [6, 1], [6, 6]]]
        with patch.object(detail, 'request_json') as request, patch.object(detail, 'write_json') as write:
            for first in (False, True):
                if first:
                    reply['polygons'].remove(bowl)
                    reply['polygons'].insert(0, bowl)
                write_json(frame/'response.json', {**raw, 'text': json.dumps(reply)})
                with self.subTest(bowl_first=first), self.assertRaisesRegex(ValueError, 'Transparent bowl'):
                    detail.annotate(self.coarse, self.inputs.prepared, out, repair_holes=0)
            write.assert_not_called()
            request.assert_not_called()
        self.assertFalse((out/'repair_history/ext2_000200').exists())

    def test_fine_failed_repair_stops_for_manual_review_even_on_restart(self):
        out, frame = self.rejected_masks()
        bad = json.loads(load_json(frame/'response.json')['text'])['polygons'][6]['holes'][0]
        # A second rejected frame succeeds after the first fails. It must still reach the index.
        later = self.reject_later_frame(out)
        with (patch('ar2s.astra63.astra_client.requests.Session.post',
                    side_effect=[self.hole_response(bad), self.hole_response([])]) as post,
              redirect_stdout(StringIO())):
            for budget in (2, 3, None):
                with self.assertRaisesRegex(ValueError, 'manual review required'):
                    detail.annotate(self.coarse, self.inputs.prepared, out, workers=1, repair_holes=budget)
            with self.assertRaisesRegex(ValueError, 'manual review required'):
                detail.annotate(self.coarse, self.inputs.prepared, out, mask_repair_budget=3)
            self.assertFalse((frame/'polygons.json').exists())
            self.assertTrue((frame/'repair_context.json').exists())
            cameras = load_json(out/'annotations.json')['cameras']
            self.assertEqual(sum(len(c['frames']) for c in cameras.values()), 15)
            self.assertEqual(cameras['ext2']['frames'][-1]['reply_sha256'], sha256(later/'polygons.json'))
            (frame/'response.json').unlink()
            with self.assertRaisesRegex(ValueError, 'repair already started'):
                detail.annotate(self.coarse, self.inputs.prepared, out, repair_holes=1)
            self.assertEqual(post.call_count, 2)

    def test_fine_patch_cannot_replace_a_valid_sibling_hole_or_outer_ring(self):
        good = [[1, 1], [1, 4], [4, 4]]
        bad = [[8, 9], [8, 14], [14, 14]]
        outer = [[0, 0], [0, 10], [10, 10], [10, 0]]
        robot = dict(label='robot', image_id='full', uncertainty='low', points=outer, holes=[bad, good, bad])
        bowl = dict(robot, label='bowl', holes=[])
        original = dict(polygons=[robot, bowl])
        errors = detail.hole_errors(original, [dict(id='full', sent_size=[20, 20])])
        edit = dict(polygon_index=0, hole_index=0, points=[], reason='open')
        inner = [[6, 6], [6, 8], [8, 8]]
        other = dict(edit, hole_index=2, points=inner)
        repaired = detail._apply_corrections(original, errors, dict(corrections=[edit, other]))
        self.assertEqual(repaired, dict(polygons=[dict(robot, holes=[good, inner]), bowl]))
        self.assertEqual(original['polygons'][0]['holes'], [bad, good, bad])
        for changed in (dict(edit, hole_index=1), dict(edit, outer=[]), dict(edit, points=None),
                        dict(edit, polygon_index=1), dict(edit, reason='')):
            with self.subTest(changed=changed), self.assertRaisesRegex(ValueError, 'Expected correction'):
                detail._apply_corrections(original, errors, dict(corrections=[changed, other]))

    def test_fine_repair_rejects_another_answer_to_the_same_request(self):
        out, frame = self.rejected_masks()
        with (patch('ar2s.astra63.astra_client.requests.Session.post', return_value=self.hole_response([])),
              redirect_stdout(StringIO())):
            manifest = detail.annotate(self.coarse, self.inputs.prepared, out, repair_holes=1)
        # Same request and bad hole, different original answer. Keep the correction
        # request, transport and response together, as in a mix-up between runs.
        history = out/'repair_history/ext2_000200/response.json'
        raw = load_json(history)
        original = json.loads(raw['text'])
        original['polygons'][0]['notes'] += ' (another run)'
        write_json(history, {**raw, 'text': json.dumps(original)})
        context = frame/'repair_context.json'
        write_json(context, {**load_json(context), 'prior_response_sha256': sha256(history)})
        (frame/'polygons.json').unlink()
        manifest['cameras']['ext2']['frames'] = [
            row for row in manifest['cameras']['ext2']['frames'] if row['directory'] != 'ext2/000200']
        write_json(out/'annotations.json', manifest)
        with (patch.object(detail, 'request_json') as request, patch.object(detail, 'write_json') as write,
              patch.object(detail, '_apply_corrections', wraps=detail._apply_corrections) as merge):
            with self.assertRaisesRegex(ValueError, 'ext2/000200: manual review required: Repair prior'):
                detail.annotate(self.coarse, self.inputs.prepared, out, repair_holes=0)
            merge.assert_not_called()
            write.assert_not_called()
            request.assert_not_called()

    def test_fine_repair_prior_allows_formatting_but_requires_complete_json(self):
        original = dict(polygons=[], notes='Prior JSON: inside a note')
        def check(text):
            request = {'input': [{'content': [{'text': text}]}]}
            detail.check_repair_prior(request, original, 'ext2/000200')

        data = json.dumps(original, sort_keys=True, indent=2)
        check('Instructions. Prior JSON:\n' + data)
        for text in (data, 'No original', 'Prior JSON: {', 'Prior JSON: {"polygons": []}'):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, 'Repair prior .*ext2/000200'):
                check(text)

    def test_finalize_preserves_legacy_motion_reply_and_reindexes_both_cameras(self):
        root = self.labels.parent
        manifest = load_json(self.labels)
        batch = manifest['cameras']['ext1']['batches'].pop()
        manifest['cameras']['ext2']['batches'] = []
        write_json(self.labels, manifest)
        folder = root/batch['directory']
        self.motion_images(folder)
        raw = load_json(folder/'response.json')
        reply = json.loads(raw['text'])
        for frame in reply['frames'][-2:]:
            self.assertIsNone(frame['can_bottom']['xy'])
            frame['can_bottom']['sigma_px'] = -1
        write_json(folder/'response.json', {**raw, 'text': json.dumps(reply)})
        missing = folder/'observations.json'
        missing.unlink()
        before = {p: sha256(p) for p in root.rglob('*.json') if p != self.labels}

        with (patch.object(observations, 'request_json') as request,
              patch.object(observations, 'write_json', wraps=write_json) as write):
            recovered = observations.finalize(root)
            self.assertEqual([c.args[0] for c in write.call_args_list], [missing, self.labels])
            self.assertEqual(load_json(missing), reply)
            self.assertEqual({p: sha256(p) for p in before}, before)
            self.assertEqual([len(c['batches']) for c in recovered['cameras'].values()], [4, 4])
            write.reset_mock()
            self.assertEqual(observations.finalize(root), recovered)
            _, batches = observations.frozen_batches(self.labels, load_json(observations.CONFIG),
                                                     self.alignment, self.inputs.background, self.episode)
            self.assertEqual(sum(map(len, batches.values())), 32)
            self.assertEqual(batches[batch['directory']][-1]['can_bottom']['sigma_px'], -1)
            # An invalid reply from a new request must stay invalid on restart.
            current = load_json(folder/'request.json')
            current['text']['format']['schema'] = observations.schema()
            write_json(folder/'request.json', current)
            with self.assertRaisesRegex(ValueError, 'Invalid pixel uncertainty'):
                observations.finalize(root)
            request.assert_not_called()
            write.assert_not_called()

    def motion_images(self, folder):
        # These JPEGs are reproducible from the tracked recording, but not tracked themselves.
        mapping = load_json(folder/'mapping.json')
        video = load_json(self.alignment)['cameras'][folder.parent.name]['video_source_key']
        indices = sorted({r['frame_index'] for r in mapping})
        frames = observations.extract_frames(self.inputs.prepared/video, indices, 1280)
        inventory, images = observations.make_images(frames, mapping, folder)
        self.assertEqual(inventory, load_json(folder/'images.json'))
        return images

    def test_motion_swapped_legacy_request_stops_finalize_and_scan(self):
        import hashlib
        root = self.labels.parent
        manifest = load_json(self.labels)
        batch = manifest['cameras']['ext1']['batches'][-1]
        folder = root/batch['directory']
        images = self.motion_images(folder)
        raw = load_json(folder/'response.json')
        original = load_json(folder/'request_transport.json')
        reply = json.loads(raw['text'])
        reply['frames'][-1]['can_bottom']['sigma_px'] = -1
        write_json(folder/'observations.json', reply)
        batch['reply_sha256'] = sha256(folder/'observations.json')
        write_json(self.labels, manifest)

        # Keep the old request.json on disk, but the wire record and reply belong
        # to the same images sent with the new schema or a same-length changed prompt.
        for change in ('schema', 'prompt'):
            with self.subTest(change=change):
                sent = load_json(folder/'request.json')
                parts = sent['input'][0]['content']
                parts[1:] = images
                if change == 'schema':
                    sent['text']['format']['schema'] = observations.schema()
                else:
                    parts[0]['text'] = 'X' + parts[0]['text'][1:]
                payload = json.dumps(sent).encode()
                digest = hashlib.sha256(payload).hexdigest()
                if change == 'prompt':
                    self.assertEqual(len(payload), original['bytes'])
                self.assertNotEqual(digest, original['payload_sha256'])
                write_json(folder/'request_transport.json', dict(original, bytes=len(payload), payload_sha256=digest))
                write_json(folder/'response.json', dict(raw, text=json.dumps(reply),
                           request_bytes=len(payload), request_payload_sha256=digest))
                missing = root/'ext1/batch_00/observations.json'
                before = missing.read_bytes()
                missing.unlink()
                with patch.object(observations, 'write_json') as write:
                    with self.assertRaisesRegex(ValueError, 'Request payload differs.*ext1/batch_03'):
                        observations.finalize(root)
                    write.assert_not_called()
                missing.write_bytes(before)
                with (patch.object(bundle, 'sources', return_value=self.upstream),
                      patch.object(bundle, 'run_once', side_effect=AssertionError) as run,
                      self.assertRaisesRegex(ValueError, 'Request payload differs.*ext1/batch_03')):
                    bundle.build(self.inputs.baseline, self.labels, self.b/'scan', background_path=self.inputs.background)
                run.assert_not_called()
                self.assertFalse((self.b/'scan').exists())
