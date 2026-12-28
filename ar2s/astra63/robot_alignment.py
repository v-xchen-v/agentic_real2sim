"""Compare observed-state MuJoCo silhouettes with saved real-image annotations before replay."""
import argparse
import hashlib
from pathlib import Path
import tempfile

import cv2
import h5py
import numpy as np

from .astra_client import write_json
from .checkpoint_contract import load_json, local_file
from .pipeline_sources import saved_reply
from .preflight import load_preflight
from .preflight_review import observed_projections
from .replay_inputs import check_reference, reference
from .robot_alignment_review import write_frame, write_page
from .scene_spec import require
from .static_background.observations import DEFAULT_CONFIG, validate_reply


SCHEMA = 'ar2s.astra63.robot_alignment.v1'
SIZE = (640, 360)  # Pixel grid on which the saved real-image polygons were drawn.


def boundary(mask):
    # Ignore edges created solely by the image border (arm entering the frame).
    inner = cv2.erode(mask.astype(np.uint8), np.ones((3, 3), np.uint8), borderValue=1)
    return mask & ~inner.astype(bool)


def compare(reference_mask, projected):
    """IoU, centroid offset and symmetric mean distance between visible boundaries."""
    a, b = reference_mask, projected
    result = dict(reference_pixels=int(a.sum()), projected_pixels=int(b.sum()))
    if not a.any() or not b.any():
        return dict(result, iou=0.0 if a.any() or b.any() else None,
                    boundary_px=None, centroid_px=None)
    result['iou'] = int((a & b).sum()) / int((a | b).sum())
    result['centroid_px'] = float(np.linalg.norm(np.argwhere(a).mean(0) - np.argwhere(b).mean(0)))

    def directed(src, dst):
        distances = cv2.distanceTransform((~dst).astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
        return float(distances[src].mean())

    ea, eb = boundary(a), boundary(b)
    result['boundary_px'] = (directed(ea, eb) + directed(eb, ea)) / 2 if ea.any() and eb.any() else None
    return result


def reference_masks(frame):
    arm, grip = (np.zeros(SIZE[::-1], np.uint8) for _ in range(2))
    for polygon in frame['polygons']:
        if polygon['label'] in ('robot', 'gripper'):
            canvas = grip if polygon['label'] == 'gripper' else arm
            cv2.fillPoly(canvas, [np.rint(polygon['points']).astype(np.int32)], 1)
    return (arm | grip).astype(bool), grip.astype(bool)


def load_labels(path, episode, replay, alignment):
    root = path.parent
    annotations = load_json(path)
    config = load_json(local_file(root, 'config.json'))
    require(annotations['schema_version'] == 'ar2s.astra63.background_annotations.v1'
            and annotations['episode_uuid'] == episode and config['width'] == SIZE[0]
            and config == load_json(DEFAULT_CONFIG), 'Wrong annotation source')
    indices = config['frame_indices']
    require(indices and all(type(i) is int and i >= 0 for i in indices)
            and indices == sorted(set(indices)), 'Invalid annotation frame order')
    cameras = annotations['cameras']
    require(set(cameras) == set(alignment['cameras']) == {'ext1', 'ext2'}, 'Expected ext1 and ext2')
    labels = {}
    for role, camera in cameras.items():
        source = alignment['cameras'][role]
        video = replay['sources']['prepared'][source['video_source_key']]
        require(camera['serial'] == source['serial'] and camera['video_sha256'] == video['sha256']
                and camera['frames'] == indices and camera['reply'] == f'{role}/annotations.json',
                f'Wrong camera, video or frame selection for {role}')
        reply, digest = saved_reply(root, role, annotations['model'], 'annotations.json', None)
        require(digest == camera['annotation_sha256'], f'Changed annotation for {role}')
        validate_reply(reply, indices, *SIZE)
        sent = load_json(local_file(root, f'{role}/request.json'))['input'][0]['content']
        images = camera['images']
        require(len(images) == len(indices) and len(sent) == 1 + 2 * len(indices),
                f'Incomplete annotation inputs for {role}')
        require(indices[-1] < len(source['frames']), f'Annotation exceeds video coverage for {role}')
        for i, (index, frame, image) in enumerate(zip(indices, reply['frames'], images)):
            require(image['frame_index'] == index == source['frames'][index]['frame_index']
                    and sent[2*i+1]['text'] == f'{role} frame_index={index}; 640x360 pixels.'
                    and sent[2*i+2]['image_url']['sha256'] == image['sha256'],
                    f'Wrong annotation image for {role} frame {index}')
            labels[role, index] = (frame, image['sha256'])
    return indices, labels


def summarize(views):
    result = {}
    for part in ('robot', 'gripper'):
        stats = {}
        for key in ('iou', 'boundary_px', 'centroid_px'):
            values = [v[part][key] for v in views if v[part] is not None and v[part][key] is not None]
            stats[key] = dict(count=len(values), mean=sum(values)/len(values) if values else None)
        result[part] = stats
    return result


def measure(scene_path, annotations, work):
    # load_preflight has already verified the full M3 -> M2 -> M1 source chain.
    scene = load_json(scene_path)
    root = scene_path.parent
    physics = load_json(check_reference(scene['sources']['physics_assets'], root))
    m1 = check_reference(scene['sources']['replay_inputs'], root)
    replay = load_json(m1)
    alignment = load_json(check_reference(replay['payloads']['time_alignment.json'], m1.parent))
    payload = {k: load_json(local_file(root, scene[k])) for k in ('control_schedule', 'cameras')}
    indices, labels = load_labels(annotations, scene['episode_uuid'], replay, alignment)
    with h5py.File(check_reference(replay['sources']['prepared']['trajectory.h5'], m1.parent), 'r') as h5:
        states = h5['observation/robot_state']
        joints = states['joint_positions'][:]
        gripper = states['gripper_position'][:].reshape(-1)

    views = []
    for item, real, _, robot, grip in observed_projections(
            local_file(root, scene['scene']), payload, physics, replay, m1.parent, alignment, joints, gripper, indices):
        frame, digest = labels.pop((item['camera'], item['video_frame']))
        image = cv2.resize(real, SIZE, interpolation=cv2.INTER_AREA)
        ok, jpg = cv2.imencode('.jpg', image, [cv2.IMWRITE_JPEG_QUALITY, 92])
        require(ok and hashlib.sha256(jpg).hexdigest() == digest, 'Frame differs from annotation input')
        ref, ref_grip = reference_masks(frame)
        sim, sim_grip = [cv2.resize(m.astype(np.float32), SIZE, interpolation=cv2.INTER_AREA) >= .5
                         for m in (robot, grip)]
        require(ref.any() and sim.any(), 'Missing robot silhouette')
        item.update(robot=compare(ref, sim),
                    gripper=compare(ref_grip, sim_grip) if ref_grip.any() else None,
                    image_sha256=digest)
        item['image'] = write_frame(work, item, image, ref, sim, ref_grip, sim_grip)
        views.append(item)
    require(not labels, 'Missing projected views')
    return views


def build(preflight, annotations, output):
    preflight, annotations, output = (p.resolve() for p in (preflight, annotations, output))
    require(not output.exists() and not output.is_relative_to(preflight.parent)
            and not output.is_relative_to(annotations.parent), 'Choose a fresh non-input output directory')
    m4, reports = load_preflight(preflight)
    require(m4['execution_checks_passed'], 'M4 blocked')
    scene = check_reference(m4['sources']['sim_scene'], preflight.parent)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix='.robot-alignment-') as tmp:
        work = Path(tmp)/'result'
        work.mkdir()
        views = measure(scene, annotations, work)
        report = dict(schema_version=SCHEMA, episode_uuid=m4['episode_uuid'], status='diagnostic_only',
                      independent_alignment_status='unverified', model_calls=0, pixel_grid=list(SIZE),
                      reference='Undilated coarse real-image polygons. Not independent ground truth.',
                      projection='Measured joint observations and isolated robot. No dynamic replay or scene occlusion.',
                      sources=dict(preflight=reference(preflight, output), annotations=reference(annotations, output)),
                      views=views, summary=summarize(views), viewer='index.html')
        write_page(work, report, reports['projection_evidence']['views'], preflight.parent)
        report['assets'] = [reference(p, work) for p in sorted(work.iterdir())]
        write_json(work/'robot_alignment.json', report)
        work.rename(output)
    return report


def validate_checkpoint(path, preflight, annotations):
    """Before advancing, bind the diagnostic and its images to this experiment."""
    root = path.parent
    report = load_json(path)
    require(report['schema_version'] == SCHEMA and report['status'] == 'diagnostic_only'
            and report['independent_alignment_status'] == 'unverified', 'Invalid robot alignment status')
    for key, source in [('preflight', preflight), ('annotations', annotations)]:
        require(check_reference(report['sources'][key], root) == source.resolve(),
                f'Wrong robot alignment source: {key}')
    views = report['views']
    manifest = load_json(annotations)
    require(report['episode_uuid'] == manifest['episode_uuid'] == load_json(preflight)['episode_uuid'],
            'Wrong robot alignment episode')
    expected = {(cam, record['frame_index']): record['sha256']
                for cam, data in manifest['cameras'].items() for record in data['images']}
    actual = {(v['camera'], v['video_frame']): v['image_sha256'] for v in views}
    require(report['pixel_grid'] == list(SIZE) and views and len(views) == len(expected) and actual == expected
            and all(v['robot'] and v['robot']['reference_pixels'] > 0 and v['robot']['projected_pixels'] > 0
                    for v in views)
            and report['summary'] == summarize(views), 'Inconsistent alignment metrics or views')
    assets = {a['path']: a for a in report['assets']}
    require(report['viewer'] == 'index.html' and 'index.html' in assets
            and all(v['image'] == f"{v['camera']}_{v['video_frame']:06d}.png" and v['image'] in assets
                    for v in views), 'Missing robot alignment panel')
    for name, asset in assets.items():
        local_file(root, name)
        check_reference(asset, root)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('preflight', 'annotations', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    args = parser.parse_args()
    report = build(args.preflight, args.annotations, args.output)
    print('Robot-to-camera alignment:', len(report['views']), 'views, diagnostic only.', args.output/'index.html')


if __name__ == '__main__':
    main()
