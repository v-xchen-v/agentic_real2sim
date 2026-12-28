"""Offline behavior checks for the frozen DROID can-to-bowl case."""
import json
from pathlib import Path
import subprocess
import sys

import cv2
import h5py
import numpy as np

from ar2s.astra63 import observations, robot_alignment as alignment, scene_spec
from ar2s.astra63.checkpoint_contract import load_json as read, local_file, validate_candidate, verify_inventory
from ar2s.astra63.dimension_consensus import aggregate_dimensions
from ar2s.astra63.grasp_alignment_review.selection import accepted, select
from ar2s.astra63.parameter_identification import scoring
from ar2s.astra63.parameter_identification.observations import frozen_batches
from ar2s.astra63.pipeline_sources import asset
from ar2s.astra63.preflight_checks import execution_gate
from ar2s.astra63.refinement_contract import compare_scores
from ar2s.astra63.replay_inputs import FRANKA_PANDA, load_streams, make_schedule
from ar2s.astra63.replay_review.timeline import build_timeline
from ar2s.astra63.scene_spec import require, sha256
from ar2s.astra63.static_background.fine_masks.masks import raster_masks
from ar2s.astra63.static_background.fine_masks.observations import _encode_images, saved_frame
from ar2s.astra63.static_background.observations import extract_frames

ROOT = Path(__file__).resolve().parents[1]


def check_alignment(sample, report):
    """Re-score the two-camera projection sheet even on a checkout without the M4 cache."""
    m1 = sample/'cp2_m1_replay_inputs'
    replay = read(m1/'replay_inputs.json')
    source = sample/'cp2_m7_static_background/annotations/annotations.json'
    indices, labels = alignment.load_labels(source, replay['episode_uuid'], replay, read(m1/'time_alignment.json'))
    sheet = cv2.imread(str(sample/'regression/projections.png'), cv2.IMREAD_GRAYSCALE)
    require(sheet is not None and sheet.shape == (360*len(indices), 1280)
            and np.isin(sheet, [0, 127, 255]).all(), 'Invalid projection sheet')
    actual = {}
    if report:
        alignment.validate_checkpoint(report, report.parent.parent/'m4/preflight.json', source)
        actual = {(v['camera'], v['video_frame']): v for v in read(report)['views']}
    rows = []
    for j, role in enumerate(('ext1', 'ext2')):
        for i, index in enumerate(indices):
            arm, grip = alignment.reference_masks(labels[role, index][0])
            mask = sheet[360*i:360*(i+1), 640*j:640*(j+1)]
            row = dict(camera=role, video_frame=index, robot=alignment.compare(arm, mask > 0),
                       gripper=alignment.compare(grip, mask == 255))
            if report:
                live = actual[role, index]
                for part in ('robot', 'gripper'):
                    for metric, value in row[part].items():
                        measured = live[part][metric]
                        require(np.isclose(measured, value, atol=1e-5, rtol=0),
                                f'{role}/{index} {part}.{metric} expected {value}, got {measured}')
                row = live
            rows.append(row)
    stats = alignment.summarize(rows)
    worst = max(rows, key=lambda row: row['gripper']['centroid_px'])
    return {'视图数': len(rows), '整体 IoU': round(stats['robot']['iou']['mean'], 4),
            '夹爪 IoU': round(stats['gripper']['iou']['mean'], 4),
            '夹爪中心偏差 px': round(stats['gripper']['centroid_px']['mean'], 2),
            '最大偏差位置': f"{worst['camera']}/{worst['video_frame']}"}


def check_masks(folder, manifest, sample, preview):
    fine = folder.parent
    config = read(fine/'mask_config.json')
    comparison = read(fine/'comparison.json')
    count = 0
    panels = []
    for role in ('ext1', 'ext2'):
        camera = manifest['cameras'][role]
        frames = camera['frames']
        video = sample/'prepared_episode'/(camera['serial']+'-stereo.mp4')
        require(sha256(video) == camera['video_sha256'], f'{role} wrong video')
        native = extract_frames(video, manifest['frame_indices'], 1280)
        require([f['frame_index'] for f in frames] == manifest['frame_indices'], f'{role} frame coverage')
        for frame, prior in zip(frames, comparison['cameras'][role]['frames'], strict=True):
            name = frame['directory']
            require(name == f"{role}/{prior['frame_index']:06d}" and prior['frame_index'] == frame['frame_index'],
                    f'Mismatched frame {name}')
            records = read(folder/name/'images.json')
            image = native[frame['frame_index']][0]
            specs = [{k: r[k] for k in ('id','crop_xywh','sent_size')} for r in records]
            generated, images, _ = _encode_images(image, specs, config)
            require(generated == records, f'{name} annotated images differ')
            reply, _ = saved_frame(folder, name, manifest['model'], records, frame, images=images)
            mask = raster_masks(reply, records, config)['reconstruction']
            require(mask.mean() == prior['new_excluded_fraction'], f'Changed mask area {name}')
            if preview and frame['frame_index'] == 200:
                real = cv2.resize(image, (640, 360), interpolation=cv2.INTER_AREA)
                overlay = real.copy()
                overlay[mask] = .48*real[mask] + .52*np.array([53, 158, 255])
                panels.append(np.hstack([real, overlay]))
            count += 1
    if preview:
        require(cv2.imwrite(str(preview), np.vstack(panels)), 'Cannot save mask comparison')
    return {'双机位标注': count, '通过几何检查': count}


def motion_preview(sample, cameras, batches, preview):
    """Show two requested instants across both cameras, leaving unobservable points blank."""
    panels = []
    for role in ('ext1', 'ext2'):
        records = [r for batch in batches.values() for r in batch
                   if r['camera'] == role and r['time_index'] in (9, 15)]
        video = sample/'prepared_episode'/(cameras[role]['serial']+'-stereo.mp4')
        frames = extract_frames(video, [r['frame_index'] for r in records], 1280)
        views = []
        for row in records:
            image = frames[row['frame_index']][0].copy()
            for part, color in [('can_top', (255, 240, 10)), ('can_bottom', (0, 210, 255))]:
                if row[part]['xy'] is not None:
                    xy = tuple(round(x) for x in row[part]['xy'])
                    cv2.circle(image, xy, 10, (0, 0, 0), 5)
                    cv2.circle(image, xy, 10, color, 3)
            cv2.putText(image, f"{role}  {row['capture_time_s']:.2f} s", (24, 58),
                        cv2.FONT_HERSHEY_SIMPLEX, 1.4, (255, 255, 255), 3, cv2.LINE_AA)
            views.append(image)
        panels.append(np.hstack(views))
    require(cv2.imwrite(str(preview), np.vstack(panels)), 'Cannot save motion review')


def check_videos(folder, live):
    videos = read(folder/'render.json')['videos']
    require(set(videos) == {'ext1', 'ext2'}, 'Missing camera')
    lengths = []
    for camera, video in videos.items():
        count = int(video['probe']['nb_read_frames'])
        if live:
            capture = cv2.VideoCapture(str(local_file(folder, video['path'])))
            try:
                require(int(capture.get(cv2.CAP_PROP_FRAME_COUNT)) == count, f'{camera} video length')
                for frame in (0, 240, count-1):
                    capture.set(cv2.CAP_PROP_POS_FRAMES, frame)
                    require(capture.read()[0], f'{camera} cannot decode frame {frame}')
            finally:
                capture.release()
        lengths.append(count)
    require(lengths[0] == lengths[1], 'Camera video lengths differ')
    return lengths[0]


def measure(key, sample, output, live, preview=None):
    """Read the actual handoff. Only use original inputs for explicitly frozen legs."""
    if key == 'robot_alignment':
        return check_alignment(sample, output if live else None)
    a = read(output)
    p = output.parent
    if key == 'observations':
        observations.verify_sample(sample/'prepared_episode')
        role = a['selection']['reference_camera']
        prepared = sample/'prepared_episode'
        times = {}
        with h5py.File(prepared/'trajectory.h5') as h5:
            for cam in observations.ROLES:
                serial = a['cameras'][cam]['serial']
                rows = observations.load_timestamps(prepared/f'{serial}-timestamps.csv', serial, h5,
                                                     len(h5['action/joint_position']))
                times[cam] = [r['h5_estimated_capture_ms'] for r in rows]
        frames = observations.select_frames(times[role], 8, None)
        require(frames == a['selection']['reference_frames'], f'Selected frames differ: {frames}')
        for index, pair in zip(frames, a['selected_pairs'], strict=True):
            matched = [f"{cam}_{observations.nearest_index(times[cam], times[role][index]):06d}"
                       for cam in observations.ROLES]
            require(matched == pair['observation_ids'], f'Wrong camera pair at {index}')
        for image in [a['contact_sheet'], *a['images']]:
            require(sha256(local_file(p, image['path'])) == image['sha256'], 'Changed '+image['path'])
        return {'双视角时刻': len(a['selected_pairs']), '预览图': len(a['images']), '动作行': a['episode']['action_rows']}
    if key == 'scene_spec':
        inputs = read(p/'inputs.json')
        raw = scene_spec.validate_understanding(read(p/'scene_understanding.json'), inputs)
        spec = scene_spec.build_spec(raw, inputs, read(p/'request.json')['model'])
        require(spec == a, 'Saved interpretation no longer produces the same scene spec')
        return {'初始帧组': spec['target']['pair_id'], '重建对象': spec['scope']['reconstruct_object_ids']}
    if key == 'measurements':
        frames = [json.loads(read(p/f'pair_{i:03d}/model_call/response.json')['text']) for i in range(8)]
        estimates = aggregate_dimensions(frames, 'pair_000')['objects']
        for obj in a['objects']:
            for dim, item in estimates[obj['object_id']].items():
                require(obj['dimensions_m'][dim] == item['value_m'], f"{obj['object_id']} {dim} changed")
        can, bowl = estimates['beverage_can'], estimates['receiving_bowl']
        return {'罐高 mm': can['height_m']['value_m']*1000, '碗外径 mm': bowl['outer_diameter_m']['value_m']*1000,
                '碗高已测得': bowl['height_m']['value_m'] is not None}
    if key == 'modeling':
        objects = {obj['object_id']: obj for obj in a['objects']}
        return {'几何': [obj['geometry'] for obj in objects.values()],
                '碗高来源': objects['receiving_bowl']['parameters']['height']['source']}
    if key == 'refinement':
        decision = compare_scores(a['initial_metrics'], a['selected_metrics'])
        return {'修改被接受': decision['accepted'], '平均 IoU 增益': round(decision['mean_iou_gain'], 6),
                '停止原因': a['stop_reason']}
    if key == 'checkpoint':
        verify_inventory(a, p)
        previous = sample/'cp1_m5_refinement'
        validate_candidate(read(previous/'selected/scene_candidate.json'),
                           read(previous/'selected_geometry/scene_candidate.json'),
                           read(sample/'cp1_m2_scene_spec/scene_spec.json'),
                           read(sample/'cp1_m3_measurements/measurements.json'))
        result = read(p/'validation_report.json')
        require(result['package_manifest_sha256'] == sha256(output), 'CP1 export differs from validation')
        return {'资产数': len(a['assets']), '技术交付': result['acceptance']['technical'],
                '独立验收': result['acceptance']['checkpoint1']}
    if key == 'cp2/m1':
        origin = read(sample/'cp1_m6_checkpoint/scene_package.json')['target']['t_init_estimated_capture_ms']
        with h5py.File(sample/'prepared_episode/trajectory.h5') as h5:
            schedule = make_schedule(load_streams(h5, FRANKA_PANDA.arm_dof), origin, FRANKA_PANDA)
        require(schedule == read(p/'control_schedule.json'), 'Recorded commands or timestamps changed')
        return {'有效指令': len(schedule['commands']), '跳过行': len(schedule['skipped_source_rows']),
                '时长 s': schedule['replay_interval_s'][-1]}
    if key == 'cp2/m2':
        validation = read(p/'validation_report.json')
        probes = validation['contact_probes']
        require(validation['success'] and a['readiness']['M2_asset_checks_passed'], 'Failed physics checks')
        return {'接触检查': len(probes['checks']), '失败数': sum(not row['passed'] for row in probes['checks']),
                '碰撞片': [g['convex_pieces'] for g in validation['geometry']]}
    if key == 'cp2/m3':
        validation = read(p/'validation_report.json')
        require(validation['success'] and a['readiness']['M3_assembly_passed'], 'Failed scene checks')
        compiled = validation['compiled']
        return {'关节位置维数': compiled['nq'], '执行器': compiled['nu'], '相机': compiled['ncam']}
    if key == 'cp2/m4':
        reports = {k: read(local_file(p, v['path'])) for k, v in a['checks'].items()}
        passed = execution_gate(reports)
        require(passed == a['execution_checks_passed'] == a['handoff']['M5_allowed_under_recorded_assumptions'],
                'M4 decision differs from evidence')
        return {'允许回放': passed, '投影视图': len(reports['projection_evidence']['views']),
                '独立对齐': a['fidelity']['independent_real_image_alignment']}
    if key == 'cp2/m5':
        execution = read(p/'execution.json')
        require(a['baseline_complete'] and execution['baseline_complete'], 'Incomplete replay')
        if live:
            baseline = read(sample/'cp2_m5_dynamic_replay/replay_run.json')
            hashes = {x['path']: x['sha256'] for x in baseline['assets']}
            for name in ('states', 'contacts'):
                require(sha256(asset(p, a, a[name])) == hashes[a[name]], f'{name} differs from frozen replay')
        return {'物理步': execution['steps_executed'], '状态数': execution['valid_state_samples'],
                '终点 s': execution['last_valid_time_s'], '警告数': len(execution['warnings'])}
    if key == 'cp2/m6':
        m1 = p.parent/'m1' if live else sample/'cp2_m1_replay_inputs'
        m5 = p.parent/'m5' if live else sample/'cp2_m5_dynamic_replay'
        run = read(m5/'execution.json')
        times = np.arange(run['valid_state_samples'])*run['dt_s']
        timeline = build_timeline({'time_s': times}, read(m1/'time_alignment.json'), read(p/'config.json'))
        events = read(p/'events.json')
        require(timeline == read(p/'timeline.json'), 'Real/sim clock mapping changed')
        require(events['task_outcome'] == a['simulated_task_outcome'], 'Contradictory task outcome')
        return {'任务结果': events['task_outcome'],
                '最大离地 mm': round(events['simulated_evidence']['max_mesh_bottom_clearance_m']*1000, 3),
                '每路展示帧': check_videos(p, live),
                '有效实拍帧 ext1 / ext2': [timeline['camera_summary'][cam]['paired_display_frames'] for cam in ('ext1','ext2')]}
    if key in ('cp2/colored', 'cp2', 'fine'):
        require(a['physics_steps'] == 0 and a['simulated_task_outcome'] == 'can_tipped_and_not_in_bowl',
                'Display stage changed the replay')
        result = {'物理不变': read(p/'physics_invariants.json')['passed'], '每路展示帧': check_videos(p, live)}
        if key == 'cp2/colored':
            result['新增物理步'] = a['physics_steps']
        else:
            result['视觉验收'] = a['visual_acceptance']
        return result
    if key == 'masks':
        require(a['baseline_sha256'] == sha256(sample/'cp2_m7_static_background/background_package.json'),
                'Masks belong to another coarse run')
        return check_masks(p, a, sample, preview)
    if key == 'motion':
        _, batches = frozen_batches(output, read(p.parent/'config.json'),
                                    sample/'cp2_m1_replay_inputs/time_alignment.json',
                                    sample/'cp2_m7_static_background_fine_masks/background_package.json', a['episode_uuid'])
        if preview:
            motion_preview(sample, a['cameras'], batches, preview)
        invisible = sum(r['can_bottom']['xy'] is None for b in batches.values() for r in b)
        return {'批次': len(batches), '运动观测': sum(map(len, batches.values())),
                '罐底不可见': invisible, '独立验收': a['independent_acceptance']}
    if key == 'scan':
        report = read(p/'identification_report.json')
        rms = read(p/'pre_search.json')['baseline_max_precontact_joint_rms_rad']
        decision = scoring.select(report['candidates'], read(p/'config.json'), rms)
        require(decision == report['selection'] and decision['status'] == a['status'], 'M8 selection changed')
        return {'五档倍率': sorted(row['multiplier'] for row in report['candidates']),
                '拟合选择': decision['selected_multiplier'], '辨识结论': decision['status']}
    if key == 'publish':
        for name, file in [('report', 'identification_report.json'), ('identification', 'identification.json')]:
            ref = a['sources'][name]
            require(ref['path'] == file and ref['sha256'] == sha256(p/file), 'Changed M8 '+name)
        decision = read(p/'identification_report.json')['selection']
        require(a['selected_candidate_id'] == decision['selected_by_fit_only']
                and a['selected_multiplier'] == decision['selected_multiplier'], 'M8 handoff mismatch')
        return {'工作倍率': a['selected_multiplier'], '已辨识真实摩擦': a['real_material_coefficient_identified']}
    if key == 'search':
        candidates = read(p/'search_history.json')['candidates']
        for row in candidates:
            evidence = read(p/'candidates'/row['id']/'evaluation.json')
            require(evidence == {k: v for k, v in row.items() if k != 'proposal'},
                    f"Candidate evidence differs for {row['id']}")
        decision = select(candidates)
        cid = decision['selected_candidate']
        evaluation = read(p/'candidates'/cid/'evaluation.json')
        validation = read(p/'validation.json')
        require(cid == a['candidate_id'] == validation['selected_candidate'] and decision['status'] == a['status'],
                f'M9 chose {cid}, saved selection or validation differs')
        require(evaluation['translation_world_m'] == a['translation_world_m'], 'Selected offset changed')
        override = read(p/'candidates'/cid/'override.json')
        friction = read(sample/'cp2_m8_parameter_identification/working_friction.json')
        require(override['friction']['multiplier'] == friction['selected_multiplier'], 'Wrong working friction')
        return {'候选数': len(candidates), '选择': cid, '位移 mm': [round(x*1000, 6) for x in a['translation_world_m']],
                '仿真任务通过': accepted(evaluation), '保留验证': validation['status']}
    if key == 'fixed':
        selected = sample/'cp2_m9_grasp_alignment/selected_alignment.json'
        require(a['original_selection_sha256'] == sha256(selected)
                and a['translation_world_m'] == read(selected)['translation_world_m'], 'Fixed input mismatch')
        subprocess.run([sys.executable, 'docs/pipeline-refactoring/verify_c008.py', str(p)],
                       check=True, cwd=ROOT, stdout=subprocess.DEVNULL)
        return {'选择': a['selected_candidate'], '状态逐字节相同': a['states_byte_identical'],
                '仿真任务通过': a['task_accepted'], '新增模型请求': a['new_model_calls']}
    raise ValueError('Unknown stage '+key)


def evidence_table(key, output):
    """Short comparisons for decisions that cannot be reviewed from a winner alone."""
    if key == 'refinement':
        report = read(output)
        return [['机位 / 对象', '原始 IoU', '修形后 IoU']] + [
            [name, round(before['iou'], 4), round(report['selected_metrics'][name]['iou'], 4)]
            for name, before in report['initial_metrics'].items()]
    if key == 'scan':
        rows = read(output.parent/'identification_report.json')['candidates']
        return [['摩擦倍率', '拟合损失', '保留集损失']] + [
            [row['multiplier'], round(row['score']['fit']['loss'], 3), round(row['score']['holdout']['loss'], 3)]
            for row in sorted(rows, key=lambda r: r['multiplier'])]
    if key == 'search':
        rows = read(output.parent/'search_history.json')['candidates']
        return [['候选', '拟合损失', '稳定夹持', '任务通过']] + [
            [r['id'], round(r['fit_loss'], 3), r['task']['lift_and_hold'], accepted(r)] for r in rows]
    return []
