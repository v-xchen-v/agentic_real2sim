"""Robot-to-camera diagnostics, including checks against the small tracked input records."""
from pathlib import Path
import shutil
import tempfile
import unittest

import numpy as np

try:
    import cv2
    import mujoco
except ImportError:
    mujoco = None
else:
    from ar2s.astra63 import robot_alignment as ra
    from ar2s.astra63.pipeline_inputs import SAMPLE


@unittest.skipUnless(mujoco, 'Install CP2 rendering dependencies')
class AlignmentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def test_identical_and_shifted_boundaries(self):
        a = np.zeros((24, 24), bool)
        a[9, 6:16] = True
        same = ra.compare(a, a)
        self.assertEqual((same['iou'], same['boundary_px'], same['centroid_px']), (1., 0., 0.))
        b = np.roll(a, 4, axis=0)
        shifted = ra.compare(a, b)
        self.assertEqual((shifted['iou'], shifted['boundary_px'], shifted['centroid_px']), (0., 4., 4.))
        self.assertAlmostEqual(ra.compare(a, np.roll(a, 2, axis=1))['iou'], 8/12)

    def test_no_false_match_when_projection_or_label_is_absent(self):
        empty = np.zeros((5, 5), bool)
        mask = np.eye(5, dtype=bool)
        self.assertIsNone(ra.compare(empty, empty)['iou'])
        missing = ra.compare(mask, empty)
        self.assertEqual(missing['iou'], 0)
        self.assertIsNone(missing['boundary_px'])
        self.assertIsNone(missing['centroid_px'])
        stats = ra.summarize([dict(robot=missing, gripper=None), dict(robot=missing, gripper=missing)])
        self.assertEqual(stats['gripper']['iou'], dict(count=1, mean=0.))
        self.assertEqual(stats['gripper']['boundary_px'], dict(count=0, mean=None))

    def test_no_background_dilation_or_other_objects_in_robot_mask(self):
        polygons = [dict(label=k, points=[[x,0],[x+2,0],[x+2,2],[x,2]])
                    for k, x in [('robot',0), ('gripper',5), ('can',10), ('moving_shadow',15)]]
        full, grip = ra.reference_masks(dict(polygons=polygons))
        self.assertEqual((full.sum(), grip.sum()), (18, 9))
        self.assertFalse(ra.boundary(full)[0, 0])  # top-left edges lie on the image cut
        self.assertTrue(grip[1, 6] and not grip[1, 1])
        name = ra.write_frame(self.root, dict(camera='ext1', video_frame=0),
                              np.zeros((360,640,3), np.uint8), full, full, grip, grip)
        self.assertEqual(cv2.imread(str(self.root/name)).shape, (360,1640,3))

    def test_saved_labels_match_two_cameras_and_reject_changed_identity(self):
        base = SAMPLE/'cp2_m1_replay_inputs'
        replay = ra.load_json(base/'replay_inputs.json')
        alignment = ra.load_json(base/'time_alignment.json')
        directory = self.root/'annotations'
        shutil.copytree(SAMPLE/'cp2_m7_static_background/annotations', directory,
                        ignore=shutil.ignore_patterns('images', 'supplemental'))
        path = directory/'annotations.json'

        def read():
            return ra.load_labels(path, replay['episode_uuid'], replay, alignment)

        indices, labels = read()
        self.assertEqual(len(labels), 2*len(indices))
        self.assertIn(('ext2',240), labels)
        for key, value in [('serial','wrong'), ('video_sha256','wrong'), ('frames',indices[:-1])]:
            original = path.read_bytes()
            manifest = ra.load_json(path)
            manifest['cameras']['ext1'][key] = value
            ra.write_json(path, manifest)
            with self.assertRaisesRegex(ValueError, 'camera'):
                read()
            path.write_bytes(original)
        frames = alignment['cameras']['ext1']['frames']
        alignment['cameras']['ext1']['frames'] = frames[:indices[-1]]
        with self.assertRaisesRegex(ValueError, 'video coverage'):
            read()
        alignment['cameras']['ext1']['frames'] = frames
        request = directory/'ext1/request.json'
        data = ra.load_json(request)
        content = data['input'][0]['content']
        content[2], content[4] = content[4], content[2]
        ra.write_json(request, data)
        with self.assertRaisesRegex(ValueError, 'annotation image'):
            read()

    def test_checkpoint_rejects_wrong_source_changed_summary_or_missing_image(self):
        m4 = self.root/'preflight.json'
        annotations = self.root/'annotations.json'
        ra.write_json(m4, dict(episode_uuid='episode'))
        ra.write_json(annotations, dict(episode_uuid='episode', cameras={
            'ext1':dict(images=[dict(frame_index=0, sha256='saved-frame')])}))
        folder = self.root/'out'
        folder.mkdir()
        path = folder/'robot_alignment.json'
        stats = ra.compare(np.eye(4, dtype=bool), np.eye(4, dtype=bool))
        views = [dict(camera='ext1', video_frame=0, image_sha256='saved-frame',
                      robot=stats, gripper=None, image='ext1_000000.png')]
        panel = folder/views[0]['image']
        for item in (panel, folder/'index.html'):
            item.write_bytes(b'fixture')
        report = dict(schema_version=ra.SCHEMA, episode_uuid='episode', status='diagnostic_only',
                      independent_alignment_status='unverified', viewer='index.html', pixel_grid=list(ra.SIZE),
                      sources=dict(preflight=ra.reference(m4, folder), annotations=ra.reference(annotations, folder)),
                      summary=ra.summarize(views), views=views, assets=[ra.reference(p, folder) for p in folder.iterdir()])
        ra.write_json(path, report)
        ra.validate_checkpoint(path, m4, annotations)
        copy = self.root/'other.json'
        shutil.copyfile(m4, copy)
        with self.assertRaisesRegex(ValueError, 'Wrong robot alignment source'):
            ra.validate_checkpoint(path, copy, annotations)
        missing = [dict(views[0], robot=None)]
        for change in [dict(views=views*2), dict(summary={}), dict(independent_alignment_status='passed'),
                       dict(pixel_grid=[1280, 720]), dict(views=missing, summary=ra.summarize(missing))]:
            ra.write_json(path, dict(report, **change))
            with self.assertRaises(ValueError):
                ra.validate_checkpoint(path, m4, annotations)
        ra.write_json(path, report)
        panel.unlink()
        with self.assertRaises(ValueError):
            ra.validate_checkpoint(path, m4, annotations)
