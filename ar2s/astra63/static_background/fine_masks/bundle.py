"""Independent fine-mask candidate; frozen coarse package and physics remain intact."""
import platform
import shutil
import tempfile
from pathlib import Path
import cv2
import mujoco
import numpy as np
from ...astra_client import write_json
from ...checkpoint_contract import load_json, local_file
from ...replay_inputs import check_reference, reference
from ...replay_review.bundle import sources
from ...replay_review.render import check_video
from ...textured_review.bundle import load_colored_review
from ...scene_spec import require, sha256
from ..bundle import validate as validate_baseline, save_camera
from ..observations import extract_frames
from ..reconstruction import cross_view_check
from ..model import make_model
from ..render import render_videos
from .masks import raster_masks
from .observations import saved_frame, sent_images
from .pipeline import reconstruct
from .page import write_pages

SCHEMA = 'ar2s.astra63.static_background_fine_masks.v1'


def overlay(image, mask, color):
    out = image.copy()
    out[mask] = (out[mask] * .55 + np.asarray(color) * .45).astype(np.uint8)
    return out


def png(path, data):
    require(cv2.imwrite(str(path), data), 'Cannot write ' + str(path))


def build(baseline_path, annotations_path, output, progress=print):
    baseline_path, annotations_path, output = map(lambda p: p.resolve(), (baseline_path, annotations_path, output))
    require(not output.exists(), 'Use a new candidate output directory')
    baseline = validate_baseline(baseline_path)
    coarse_root = baseline_path.parent
    ann = load_json(annotations_path); mask_config = load_json(annotations_path.parent / 'config.json')
    require(ann['schema_version'] == 'ar2s.astra63.fine_background_annotations.v1', 'Unsupported fine annotations')
    require(ann['baseline_sha256'] == sha256(baseline_path) and ann['episode_uuid'] == baseline['episode_uuid'], 'Wrong baseline/episode')
    colored_path = check_reference(baseline['sources']['colored_review'], coarse_root)
    stereo_path = check_reference(baseline['sources']['stereo_calibration'], coarse_root)
    colored = load_colored_review(colored_path)
    review_path = check_reference(colored['sources']['baseline_review'], colored_path.parent)
    review = load_json(review_path)
    run_path = check_reference(review['sources']['replay_run'], review_path.parent)
    run, execution, diagnostics, scene, payload, replay, original, physics, paths, forbidden = sources(run_path)
    require(not any(output.is_relative_to(p) for p in [*forbidden, coarse_root, colored_path.parent, annotations_path.parent]), 'Output inside input bundle')
    config = load_json(coarse_root / 'config.json')
    require(ann['frame_indices'] == config['frame_indices'], 'Changed comparison frames')
    require(set(ann['cameras']) == set(payload['cameras']) == {'ext1', 'ext2'}, 'Camera mismatch')
    stereo = load_json(stereo_path)
    timeline, events, traces = [load_json(coarse_root / name) for name in ('timeline.json', 'events.json', 'evidence_traces.json')]
    with np.load(local_file(run_path.parent, run['states']), allow_pickle=False) as f:
        states = {k: f[k] for k in f.files}
    catalogue = load_json(local_file(run_path.parent, run['contact_catalogue']))
    old_report = load_json(coarse_root / 'background_report.json')
    output.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(prefix='.cp2-m7-fine-', dir=output.parent) as tmp:
        work = Path(tmp) / 'bundle'; work.mkdir(); (work / 'annotations').mkdir(); (work / 'comparison').mkdir(); (work / 'masks').mkdir()
        for name in ('annotations.json', 'config.json'):
            shutil.copyfile(annotations_path.parent / name, work / 'annotations' / name)
        camera_data, reports, comparisons = {}, {}, {}
        for role, camera in payload['cameras'].items():
            a = ann['cameras'][role]; calibration = stereo['cameras'][role]
            require(a['serial'] == calibration['serial'], 'Changed camera identity')
            require([f['frame_index'] for f in a['frames']] == config['frame_indices'], 'Missing/reordered frame annotations')
            source_key = original['time_alignment.json']['cameras'][role]['video_source_key']
            video = check_reference(replay['sources']['prepared'][source_key], paths['replay_inputs'].parent)
            require(sha256(video) == a['video_sha256'] == calibration['source_video_sha256'], 'Changed video')
            native = extract_frames(video, config['frame_indices'], 1280)
            frames = {i: tuple(cv2.resize(x, (640, 360), interpolation=cv2.INTER_AREA) for x in pair) for i, pair in native.items()}
            with np.load(coarse_root / 'background' / f'{role}_evidence.npz', allow_pickle=False) as data:
                old_masks = data['exclusion_masks'].copy()
            masks, frame_reports = [], []
            for j, record in enumerate(a['frames']):
                index = record['frame_index']; directory = local_file(annotations_path.parent, record['directory'] + '/polygons.json').parent
                require(record['directory'] == f'{role}/{index:06d}', 'Wrong fine-mask frame directory')
                records = load_json(directory / 'images.json')
                dest = work / 'annotations' / role / f'{index:06d}'; dest.mkdir(parents=True)
                specs = [{k: r[k] for k in ('id', 'crop_xywh', 'sent_size')} for r in records]
                regenerated, images = sent_images(native[index][0], specs, dest / 'images', mask_config)
                require(regenerated == records, 'Detailed image regeneration differs')
                reply, _ = saved_frame(annotations_path.parent, record['directory'], ann['model'], records,
                                       record, images=images)
                for name in ('polygons.json', 'response.json', 'request.json', 'request_transport.json', 'images.json'):
                    shutil.copyfile(directory / name, dest / name)
                if (directory / 'repair_context.json').exists():
                    shutil.copyfile(directory / 'repair_context.json', dest / 'repair_context.json')
                layers = raster_masks(reply, records, mask_config); masks.append(layers['reconstruction'])
                prefix = f'{role}_{index:06d}'
                for kind in ('tight', 'shadows', 'exclusion'):
                    png(work / 'masks' / f'{prefix}_{kind}.png', layers[kind].astype(np.uint8) * 255)
                old = cv2.resize(old_masks[j].astype(np.uint8), (1280, 720), interpolation=cv2.INTER_NEAREST) > 0
                images = {'source': f'annotations/{role}/{index:06d}/images/full.jpg'}
                views = [('old', old, [180, 35, 180]), ('exclusion', layers['exclusion'], [180, 35, 180]),
                         ('tight', layers['tight'], [180, 190, 25]), ('shadows', layers['shadows'], [20, 200, 220])]
                for kind, mask, color in views:
                    path = f'comparison/{prefix}_{kind}.png'; png(work / path, overlay(native[index][0], mask, color)); images[kind] = path
                difference = overlay(native[index][0], old & ~layers['exclusion'], [200, 190, 25])
                difference = overlay(difference, layers['exclusion'] & ~old, [20, 130, 240])
                images['difference'] = f'comparison/{prefix}_difference.png'
                png(work / images['difference'], difference)
                new = layers['reconstruction']; old_small = old_masks[j]
                frame_reports.append({'frame_index': index, 'images': images, 'polygon_count': len(reply['polygons']),
                                      'old_excluded_fraction': float(old_small.mean()), 'new_excluded_fraction': float(new.mean()),
                                      'released_fraction': float((old_small & ~new).mean()), 'newly_excluded_fraction': float((new & ~old_small).mean())})
            if progress: progress('Reconstructing fine-mask background: ' + role)
            data = reconstruct(frames, np.stack(masks), calibration, config, progress)
            camera_data[role] = data; reports[role] = save_camera(work, role, data, camera, config, physics['support'])
            old = old_report['cameras'][role]
            comparisons[role] = {'frames': frame_reports, 'old_observed_fraction': old['observed_fraction'],
                                 'new_observed_fraction': reports[role]['observed_fraction'],
                                 'old_metric_depth_fraction': old['metric_depth_fraction'], 'new_metric_depth_fraction': reports[role]['metric_depth_fraction']}
            for kind in ('filled', 'audit'):
                shutil.copyfile(coarse_root / 'background' / f'{role}_{kind}.png', work / 'comparison' / f'{role}_old_{kind}.png')
        rejected_calls = 0
        history_root = annotations_path.parent / 'repair_history'
        if history_root.exists():
            for previous in sorted(history_root.iterdir()):
                require(previous.is_dir() and not previous.is_symlink(), 'Invalid repair history')
                role, frame_string = previous.name.split('_', 1)
                require(role in ann['cameras'] and int(frame_string) in config['frame_indices'], 'Invalid repaired frame')
                dest = work / 'annotations' / 'repair_history' / previous.name
                dest.mkdir(parents=True)
                for source in sorted(previous.glob('*.json')):
                    require(not source.is_symlink(), 'Symlink in repair history')
                    shutil.copyfile(source, dest / source.name)
                records = load_json(dest / 'images.json')
                active = work / 'annotations' / role / frame_string
                require(records == load_json(active / 'images.json'), 'Repair did not reuse identical images')
                (dest / 'images').mkdir()
                for record in records:
                    source = local_file(active, record['path'])
                    require(sha256(source) == record['sha256'], 'Changed historical repair input')
                    shutil.copyfile(source, dest / 'images' / source.name)
                rejected_calls += 1
        comparison = {'schema_version': 'ar2s.astra63.background_mask_comparison.v1', 'frame_indices': config['frame_indices'],
                      'cameras': comparisons, 'accuracy_ground_truth_available': False,
                      'policy': 'Only mask source and exclusion margin change; original stereo, temporal aggregation, inpaint, physics and timeline retained.'}
        report = {**old_report, 'cameras': reports, 'supplemental_exclusion_applied': False,
                  'mask_backend': 'astra_native_frame_and_magnified_crops', 'mask_config': 'mask_config.json',
                  'independent_mask_acceptance': False, 'independent_visual_acceptance': False,
                  'cross_view': {a + '_to_' + b: cross_view_check(camera_data[a], camera_data[b], payload['cameras'][a], payload['cameras'][b]) for a, b in [('ext1', 'ext2'), ('ext2', 'ext1')]},
                  'color_method': 'Pure Astra fine polygons with native-pixel uncertainty margins; same temporal median/MAD as coarse baseline.'}
        write_json(work / 'config.json', {**config, 'mask_dilation_px': None, 'mask_policy': 'See mask_config.json; coarse global dilation is not applied'})
        write_json(work / 'mask_config.json', mask_config); write_json(work / 'background_report.json', report); write_json(work / 'comparison.json', comparison)
        for name in ('timeline.json', 'events.json', 'evidence_traces.json', 'rectified_stereo.json'):
            shutil.copyfile(coarse_root / name, work / name)
        model, invariants = make_model(local_file(paths['sim_scene'].parent, scene['scene']), colored_path.parent / 'visual', load_json(colored_path.parent / 'appearance.json'), work, payload['cameras'])
        write_json(work / 'physics_invariants.json', invariants)
        render = render_videos(model, states, catalogue, payload['cameras'], replay, paths['replay_inputs'].parent,
                               original['time_alignment.json'], timeline, events, work, config, colored_path.parent,
                               load_json(colored_path.parent / 'render.json'), model.body(physics['support']['object_id']).id, progress)
        write_json(work / 'render.json', render); write_pages(work, timeline, events, traces, render, run, report, comparison)
        source_root = Path(__file__).parent
        shutil.copyfile(source_root / 'package.md.in', work / 'README.md')
        source_files = sorted([*source_root.glob('*.py'), *source_root.glob('*.json'), *source_root.parent.glob('*.py')])
        write_json(work / 'run.json', {'python': platform.python_version(), 'numpy': np.__version__, 'opencv': cv2.__version__, 'mujoco': mujoco.__version__,
                                     'source_code': {str(p.relative_to(source_root.parent)): sha256(p) for p in source_files},
                                     'new_model_calls_during_build': 0, 'retained_annotation_calls': 16 + rejected_calls,
                                     'retained_valid_annotation_calls': 16, 'retained_rejected_annotation_calls': rejected_calls, 'physics_rollouts': 0,
                                     'mask_backend': 'Astra only; no SAM or automatic segmentation', 'ground_truth_accuracy_evaluated': False})
        assets = [{'path': str(p.relative_to(work)), 'bytes': p.stat().st_size, 'sha256': sha256(p)} for p in sorted(work.rglob('*')) if p.is_file()]
        manifest = {'schema_version': SCHEMA, 'module': 'CP2-M7', 'episode_uuid': baseline['episode_uuid'],
                    'status': 'fine_mask_candidate_review_ready', 'visual_acceptance': 'pending', 'physical_fidelity_accepted': False,
                    'physics_steps': 0, 'sources': {'coarse_background': reference(baseline_path, output)},
                    'annotation_manifest': 'annotations/annotations.json', 'viewer': 'index.html', 'comparison_viewer': 'mask_comparison.html',
                    'simulated_task_outcome': baseline['simulated_task_outcome'], 'assets': assets}
        write_json(work / 'background_package.json', manifest)
        validate(work / 'background_package.json', verify_sources=False)
        validate_baseline(baseline_path); work.rename(output)
    return manifest


def validate(path, verify_sources=True):
    path = path.resolve(); root = path.parent; m = load_json(path)
    require(m['schema_version'] == SCHEMA, 'Unsupported fine-mask package')
    names = [a['path'] for a in m['assets']]; require(len(names) == len(set(names)), 'Duplicate assets')
    for name in ('annotations/annotations.json', 'mask_config.json', 'comparison.json', 'mask_comparison.html', 'background_report.json', 'physics_invariants.json', 'render.json', 'index.html', 'timeline.json', 'events.json', 'run.json'):
        require(name in names, 'Missing fine-mask artifact: ' + name)
    for item in m['assets']:
        p = local_file(root, item['path']); require(p.stat().st_size == item['bytes'] and sha256(p) == item['sha256'], 'Changed fine-mask asset: ' + item['path'])
    require(m['physics_steps'] == 0 and not m['physical_fidelity_accepted'] and m['visual_acceptance'] == 'pending', 'Unsupported fidelity claim')
    require(load_json(root / 'physics_invariants.json')['passed'], 'Physical invariants failed')
    timeline = load_json(root / 'timeline.json'); render = load_json(root / 'render.json')
    for mode, variant in render['variants'].items():
        require(variant.keys() == {'ext1', 'ext2'}, f'Wrong fine-mask video cameras for {mode}')
        for role, record in variant.items():
            require(record['path'] == f'videos/{role}_{mode}.mp4', f'Wrong fine-mask video for {role} ({mode})')
            p = record['probe']; check_video(local_file(root, record['path']), len(timeline['frames']), p['width'], p['height'], timeline['fps'])
    require(render['videos'] == render['variants'].get('filled'), 'Fine-mask viewer and baseline videos differ')
    if verify_sources:
        source = check_reference(m['sources']['coarse_background'], root); old = validate_baseline(source)
        require(old['episode_uuid'] == m['episode_uuid'] and old['simulated_task_outcome'] == m['simulated_task_outcome'], 'Changed baseline identity')
        for name in ('timeline.json', 'events.json'):
            require(load_json(root / name) == load_json(source.parent / name), 'Changed timeline or outcome')
    return m


def restore_cache(path):
    path = path.resolve(); root = path.parent; stored = load_json(path)
    require(stored['schema_version'] == SCHEMA, 'Unsupported fine-mask package')
    baseline = check_reference(stored['sources']['coarse_background'], root)
    with tempfile.TemporaryDirectory(prefix='.cp2-m7-fine-restore-', dir=root.parent) as tmp:
        dest = Path(tmp) / 'bundle'; build(baseline, root / stored['annotation_manifest'], dest); copies = []
        for item in stored['assets']:
            source = local_file(dest, item['path'])
            rel = Path(item['path']); target = (root / rel).resolve()
            require(not rel.is_absolute() and '..' not in rel.parts and target.is_relative_to(root), 'Unsafe restore path')
            if item['path'] == 'run.json' and target.exists():
                # Keep the original provenance across input selection and annotation resume changes.
                original, rebuilt = load_json(target), load_json(source)
                old, new = original['source_code'], rebuilt['source_code']
                changed = {name for name in old.keys() | new.keys() if old.get(name) != new.get(name)}
                # R10.1 only reordered validation. Keep the algorithm lock for every
                # other masks.py revision and still verify each regenerated asset.
                masks = 'fine_masks/masks.py'
                if (old.get(masks), new.get(masks)) == (
                        'ff36aa846e6d0bb136f9e744fd8e9311de259d18bbb86953de4b482651d1912d',
                        'c71280d9cc615d6bd10ee22ede92ceab8c793c0fd93876480b37c8e8215f71c7'):
                    changed.discard(masks)
                require(changed <= {'fine_masks/__main__.py', 'fine_masks/bundle.py', 'fine_masks/observations.py'} and
                        {**rebuilt, 'source_code': old} == original, 'Rebuilt fine-mask run metadata differs')
                source = target
            require(source.stat().st_size == item['bytes'] and sha256(source) == item['sha256'], 'Regenerated fine-mask asset differs: ' + item['path'])
            if target.exists(): require(sha256(target) == item['sha256'], 'Refusing to overwrite modified artifact')
            else: copies.append((source, target))
        for source, target in copies:
            target.parent.mkdir(exist_ok=True, parents=True); shutil.copyfile(source, target)
    validate(path); return len(copies)
