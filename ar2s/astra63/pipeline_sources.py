"""Follow the selected replay and background before the existing bundle loaders run."""
import base64
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path

from .astra_client import json_text
from .checkpoint_contract import load_json, local_file
from .replay_inputs import check_reference
from .scene_spec import require, sha256

REPO = Path(__file__).resolve().parents[2]


def checked(root, ref, expected):
    # check_reference hashes its target immediately. Compare paths first.
    actual = (root / ref['path']).resolve()
    require(actual == expected, f'Unexpected source {actual}, expected {expected}')
    return check_reference(ref, root)


def asset(root, manifest, name):
    path = local_file(root, name)
    records = [a for a in manifest['assets'] if a['path'] == name]
    require(len(records) == 1, f'Missing or duplicate asset: {path}')
    return check_reference(records[0], root)


def saved_response(root, name, model, *, allow_failed=False):
    """Match a reply to its request. M9 also counts a matched failed request once."""
    response = load_json(local_file(root, f'{name}/response.json'))
    transport = load_json(local_file(root, f'{name}/request_transport.json'))
    require(isinstance(response, dict) and type(response.get('success')) is bool
            and isinstance(transport, dict), f'Invalid saved call: {name}')
    # Older responses recorded the request size but not its payload digest.
    require(type(response.get('request_bytes')) is int and response['request_bytes'] == transport.get('bytes') and
            ('request_payload_sha256' not in response or
             (isinstance(response['request_payload_sha256'], str)
              and response['request_payload_sha256'] == transport.get('payload_sha256'))),
            f'Response belongs to a different request: {name}')
    require(response.get('requested_model', model) == model, f'Wrong requested model: {name}')
    if allow_failed and not response['success']:
        return None
    require(response['success'] and response.get('model') == model, f'Failed or wrong model call: {name}')
    reply = json.loads(response['text'])
    require(isinstance(reply, dict), f'Expected a response object: {name}')
    return reply


def checked_result(root, name, filename, recorded, reply):
    relative = f'{name}/{filename}'
    if (root/relative).exists():
        path = local_file(root, relative)
        require(load_json(path) == reply, f'Saved reply differs from response: {name}')
        digest = sha256(path)
    else:
        digest = hashlib.sha256(json_text(reply).encode('utf-8')).hexdigest()
    if recorded is not None:
        require(recorded['reply_sha256'] == digest, f'Recorded reply changed: {name}')
    return reply, digest


def saved_reply(root, name, model, filename, recorded):
    return checked_result(root, name, filename, recorded, saved_response(root, name, model))


def recording(baseline):
    """Also honor an explicit --baseline in the original M8 annotation command."""
    run = load_json(baseline)
    m1 = check_reference(run['sources']['replay_inputs'], baseline.parent)
    return _recording(m1, load_json(m1))


def _recording(m1, replay):
    alignment = checked(m1.parent, replay['payloads']['time_alignment.json'], m1.parent/'time_alignment.json')
    videos = [check_reference(replay['sources']['prepared'][cam['video_source_key']], m1.parent)
              for cam in load_json(alignment)['cameras'].values()]
    require(len({p.parent for p in videos}) == 1, 'Expected one prepared video directory')
    return videos[0].parent, alignment


@dataclass(frozen=True)
class ReviewSources:
    alignment: Path
    colored: Path
    bowl_plan: Path
    timeline: Path
    cp2_dirs: tuple[Path, ...]


def review_sources(inputs, *, coarse=None, display=False):
    """Join M7 → colored → M6 to the selected M5. For fine-mask creation stop at coarse."""
    packages = []
    fine = None
    if coarse is None:
        fine = load_json(inputs.background)
        packages.append((inputs.background, fine))
        coarse = _follow(inputs, inputs.background, fine, 'coarse_background')
    else:
        coarse = inputs.product(coarse)
    background = load_json(coarse)
    _expect(coarse, background, 'stereo_calibration', inputs.stereo)
    colored = _follow(inputs, coarse, background, 'colored_review')
    color = load_json(colored)
    _expect(colored, color, 'cp1_package', inputs.cp1_package)
    review = _follow(inputs, colored, color, 'baseline_review')
    m6 = load_json(review)
    _expect(review, m6, 'replay_run', inputs.baseline)
    run = load_json(inputs.baseline)
    packages.extend([(coarse, background), (colored, color)])
    timeline = asset(review.parent, m6, 'timeline.json')
    expected_timeline = timeline.read_bytes()
    require(m6['episode_uuid'] == run['episode_uuid'], 'M6 episode mismatch')
    for path, package in packages:
        require(package['episode_uuid'] == run['episode_uuid'], f'Episode mismatch: {path}')
        require(asset(path.parent, package, 'timeline.json').read_bytes() == expected_timeline,
                f'Display timeline mismatch: {path}')

    plan, alignment, cameras, videos, replay_dirs = _check_replay(inputs, run, review, m6, colored, color)
    _check_labels(inputs, coarse, background, fine, cameras, videos)
    if display:
        # These are the exact meshes and textures make_model opens after c000.
        for name in ('beverage_can.obj', 'beverage_can.png', 'receiving_bowl.obj'):
            asset(colored.parent, color, 'visual/' + name)
        for role in cameras:
            for name in ('filled.png', 'audit.png', 'surface.obj', 'backdrop.obj'):
                asset(inputs.background.parent, fine, f'background/{role}_{name}')
    # Use the referenced packages even when CP2 does not use the default directory layout.
    cp2_dirs = (*replay_dirs, review.parent, colored.parent, coarse.parent)
    return ReviewSources(alignment, colored, plan, timeline, cp2_dirs)


def _follow(inputs, path, manifest, key):
    ref = manifest['sources'][key]
    target = inputs.product(path.parent / ref['path'])
    return checked(path.parent, ref, target)


def _expect(path, manifest, key, target):
    return checked(path.parent, manifest['sources'][key], target)


def _check_replay(inputs, run, review, m6, colored, color):
    # Check aliases before recursive sources() can follow them, including the M4 handoff.
    scene = _follow(inputs, inputs.baseline, run, 'sim_scene')
    replay = _follow(inputs, inputs.baseline, run, 'replay_inputs')
    preflight = _follow(inputs, inputs.baseline, run, 'preflight')
    m4 = load_json(preflight)
    _expect(preflight, m4, 'sim_scene', scene)
    checked(preflight.parent, m4['handoff']['sim_scene'], scene)
    m3, m1 = load_json(scene), load_json(replay)
    physics = _follow(inputs, scene, m3, 'physics_assets')
    m2 = load_json(physics)
    require(m6['sources'].keys() == {'sim_scene', 'replay_inputs', 'physics_assets', 'replay_run'},
            'Unexpected M6 sources')
    for key, target in [('sim_scene', scene), ('replay_inputs', replay), ('physics_assets', physics)]:
        _expect(review, m6, key, target)
    for path, manifest in [(scene, m3), (physics, m2), (replay, m1)]:
        _expect(path, manifest, 'cp1_package', inputs.cp1_package)
        if path != replay:
            _expect(path, manifest, 'replay_inputs', replay)
    _expect(replay, m1, 'cp1_validation', inputs.cp1_package.parent/'validation_report.json')
    for name, ref in m1['sources']['prepared'].items():
        require((inputs.prepared/name).resolve().is_relative_to(inputs.prepared), 'Escaping prepared file')
        require((replay.parent/ref['path']).resolve() == inputs.prepared/name, f'Unexpected recording: {name}')
    robot = checked(replay.parent, m1['payloads']['robot_manifest.json'], replay.parent/'robot_manifest.json')
    for ref in load_json(robot)['assets']:
        require((replay.parent/ref['path']).resolve().is_relative_to(REPO/'assets/robot'), 'Unexpected robot source')

    cp1 = load_json(inputs.cp1_package)
    plan = asset(inputs.cp1_package.parent, cp1, cp1['evidence']['build_plan'])
    appearance = load_json(asset(colored.parent, color, 'appearance.json'))
    checked(colored.parent, appearance['source'], inputs.cp1_package)
    for obj in m2['objects']:
        for key, kind in [('geometry_source', 'geometry'), ('visual_source', 'appearance')]:
            name = cp1['scenes'][kind]['meshes'][obj['object_id']]
            checked(physics.parent, obj[key], local_file(inputs.cp1_package.parent, name))
    if 'events' in m6:
        events = load_json(asset(review.parent, m6, m6['events']))
        geometry = events['geometry_evidence']['source']
        require(any(geometry == obj['geometry_source'] for obj in m2['objects']), 'Unexpected M6 geometry')
    for key, ref in appearance['source_meshes'].items():
        checked(colored.parent, ref, local_file(inputs.cp1_package.parent, cp1['scenes']['appearance']['meshes'][key]))

    prepared, alignment = _recording(replay, m1)
    require(prepared == inputs.prepared, 'Unexpected prepared directory')
    cameras = load_json(alignment)['cameras']
    scene_cameras = load_json(asset(scene.parent, m3, m3['cameras']))
    require(cameras.keys() == cp1['cameras'].keys() == scene_cameras.keys() == {'ext1', 'ext2'},
            'Scene camera mismatch')
    for role, camera in cameras.items():
        require(camera['serial'] == cp1['cameras'][role]['serial'] and
                camera['video_source_key'] == camera['serial'] + '-stereo.mp4', f'Wrong camera: {role}')
        # M3 copies these exact CP1 fields. Scoring uses them for pixel projection.
        for key in ('K_left', 'T_left_camera_from_world', 'eye_size'):
            require(key in cp1['cameras'][role] and scene_cameras[role].get(key) == cp1['cameras'][role][key],
                    f'Scene calibration mismatch for {role}: {key}')
    require(cp1['episode_uuid'] == run['episode_uuid'], 'Scene episode mismatch')
    # PipelineInputs.output already protects the declared M5 and fine background.
    replay_dirs = (replay.parent, physics.parent, scene.parent, preflight.parent)
    return plan, alignment, cameras, m1['sources']['prepared'], replay_dirs


def _check_labels(inputs, coarse, background, fine, cameras, videos):
    stereo = load_json(inputs.stereo)
    annotation_path = asset(coarse.parent, background, background['annotation_manifest'])
    require(sha256(annotation_path) == sha256(inputs.coarse_annotations/'annotations.json'),
            'Unexpected coarse annotations')
    labels = load_json(annotation_path)
    frame_indices = load_json(asset(coarse.parent, background, 'config.json'))['frame_indices']
    require(labels['episode_uuid'] == stereo['episode_uuid'] == background['episode_uuid'],
            'Recording episode mismatch')
    require(cameras.keys() == stereo['cameras'].keys() == labels['cameras'].keys(), 'Recording camera mismatch')
    for role, camera in cameras.items():
        label, calibration = labels['cameras'][role], stereo['cameras'][role]
        require(camera['serial'] == calibration['serial'] == label['serial'], f'Wrong camera: {role}')
        video = videos[camera['video_source_key']]
        require(video['sha256'] == calibration['source_video_sha256'] == label['video_sha256'],
                f'Wrong video: {role}')
        require(label['frames'] == frame_indices and label['reply'] == f'{role}/annotations.json',
                f'Wrong annotation frames or path: {role}')
        reply = asset(coarse.parent, background, 'annotations/' + label['reply'])
        require(sha256(reply) == label['annotation_sha256'] and
                [row['frame_index'] for row in load_json(reply)['frames']] == frame_indices,
                f'Changed coarse annotations: {role}')
    supplement = asset(coarse.parent, background, background['supplemental_masks'])
    require(sha256(supplement) == sha256(inputs.coarse_annotations/'supplemental/supplemental.json'),
            'Unexpected supplemental annotations')
    if fine:
        seeds = load_json(asset(inputs.background.parent, fine, fine['annotation_manifest']))
        for role, camera in labels['cameras'].items():
            require(seeds['cameras'].get(role, {}).get('video_sha256') == camera['video_sha256'],
                    f'Wrong fine camera/video: {role}')


def check_image_request(directory, request, records, images=None):
    """Restore JPEGs in a loaded request and match the original transport record."""
    parts = [p for p in request['input'][0]['content'] if p['type'] == 'input_image']
    require([p['image_url']['sha256'] for p in parts] == [r['sha256'] for r in records],
            f'Actual sent inputs differ: {directory}')
    # Resume and build regenerate these JPEGs from the selected video. A standalone
    # replay can also use the JPEGs retained in a complete annotation directory.
    if images is None:
        urls = []
        for record in records:
            data = local_file(directory, record['path']).read_bytes()
            require(hashlib.sha256(data).hexdigest() == record['sha256'], f'Changed image: {directory}')
            urls.append('data:image/jpeg;base64,' + base64.b64encode(data).decode())
    else:
        urls = [p['image_url'] for p in images if p['type'] == 'input_image']
    for part, url in zip(parts, urls, strict=True):
        part['image_url'] = url
    transport = load_json(local_file(directory, 'request_transport.json'))
    payload = json.dumps(request, allow_nan=False).encode('utf-8')
    require(transport['image_count'] == len(parts) and transport['bytes'] == len(payload)
            and transport['payload_sha256'] == hashlib.sha256(payload).hexdigest(),
            f'Request payload differs: {directory}')
