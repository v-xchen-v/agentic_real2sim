"""Replay must preserve recorded time, command causality and supplied assets."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

import h5py
import numpy as np

from ar2s.astra63.astra_client import write_json
from ar2s.astra63.replay_inputs import load_replay_inputs, reference, robot_assets, SCHEMA
from ar2s.astra63.replay_timing import (DATASETS, align_frames, command_targets_at,
                                       load_streams, make_schedule, video_frame_at)
from ar2s.droid_sim.scene.robot_profile import FRANKA_PANDA


def streams():
    # Deliberately irregular: skipped middle/tail rows must not compress time.
    start = np.array([1000, 1080, 1200, 1270, 1500], dtype=np.int64)
    return {'action_joint_rad': np.repeat(np.arange(5.)[:, None], 7, axis=1),
            'observed_joint_rad': np.full((5, 7), .2),
            'action_gripper_norm': np.array([0., .6, .9, 1., 0.]),
            'observed_gripper_norm': np.full(5, .3),
            'step_start_ms': start, 'state_read_start_ms': start + 1,
            'state_read_end_ms': start + 4, 'dispatch_start_ms': start + 20,
            'step_end_ms': start + 30,
            'skip_action': np.array([True, False, True, False, True])}


class ReplayTimingTests(unittest.TestCase):
    def test_irregular_clock_skips_hold_and_no_future_interpolation(self):
        schedule = make_schedule(streams(), 990, FRANKA_PANDA)
        self.assertEqual(schedule['replay_interval_s'], [0., .54])
        self.assertEqual([x['source_h5_row'] for x in schedule['commands']], [1, 3])
        targets, rows = command_targets_at(schedule, [0., .109, .11, .23, .299, .30, .54])
        self.assertEqual(rows.tolist(), [-1, -1, 1, 1, 1, 3, 3])
        np.testing.assert_allclose(targets[:, 0], [.2, .2, 1., 1., 1., 3., 3.])
        self.assertEqual(command_targets_at(schedule, [])[0].shape, (0, 8))
        for times in ([-.01], [.541], [np.nan], [[0.]]):
            with self.assertRaises(ValueError):command_targets_at(schedule, times)

    def test_measured_initialization_offsets_and_gripper_not_renormalized(self):
        schedule = make_schedule(streams(), 990, FRANKA_PANDA)
        initial = schedule['initial_state']
        self.assertEqual(initial['source_h5_row'], 0)
        self.assertEqual(initial['source_read_interval_ms'], [1001, 1004])
        self.assertEqual(initial['source_midpoint_offset_ms'], 12.5)
        self.assertAlmostEqual(initial['arm_qpos_sim_rad'][6], .2 - np.pi/4)
        self.assertAlmostEqual(initial['gripper_ctrl'], .3*255)
        self.assertAlmostEqual(initial['gripper_qpos_by_joint']['right_driver_joint'], .3*.8)
        first, last = schedule['commands']
        self.assertAlmostEqual(first['arm_joint_target_sim_rad'][6], 1 - np.pi/4)
        self.assertAlmostEqual(first['gripper_ctrl'], .6*255)
        self.assertAlmostEqual(last['gripper_ctrl'], 255*.78/.8)
        self.assertEqual(last['gripper_target_norm'], 1.)
        self.assertFalse(schedule['conversion']['five_point_smoothing_applied'])

    def test_no_implicit_slicing_or_empty_command_stream(self):
        with self.assertRaisesRegex(ValueError, 'slicing'):make_schedule(streams(), 1100, FRANKA_PANDA)
        s = streams();s['skip_action'][:] = True
        with self.assertRaisesRegex(ValueError, 'No dispatched'):make_schedule(s, 990, FRANKA_PANDA)

    def test_h5_shape_finite_clock_and_normalization_validation(self):
        def read(s):
            with tempfile.TemporaryDirectory() as d:
                with h5py.File(Path(d)/'trajectory.h5', 'w') as h5:
                    for key, path in DATASETS.items():h5.create_dataset(path, data=s[key])
                    return load_streams(h5, 7)
        self.assertEqual(read(streams())['action_joint_rad'].shape, (5, 7))
        invalid = [
            ('action_joint_rad', np.zeros((5, 6))),
            ('observed_joint_rad', np.full((5, 7), np.nan)),
            ('action_gripper_norm', np.full(5, 1.01)),
            ('observed_gripper_norm', np.zeros(4)),
            ('skip_action', np.zeros(5, dtype=int)),
            ('dispatch_start_ms', np.array([1020, 1100, 1090, 1290, 1520], dtype=np.uint64)),
            ('step_start_ms', np.array([1000, 1000, 1200, 1270, 1500])),
            ('state_read_end_ms', streams()['dispatch_start_ms'] + 1),
        ]
        for key, array in invalid:
            with self.subTest(key=key):
                s = streams();s[key] = array
                with self.assertRaises(ValueError):read(s)

    def test_capture_is_not_action_or_observation_from_same_row(self):
        s = streams();schedule = make_schedule(s, 990, FRANKA_PANDA)
        rows = [{'frame_index': i, 'h5_row': i, 'h5_estimated_capture_ms': int(t),
                 'video_time_seconds': i/60, 'svo_timestamp_ns': 1700000000000000000+i}
                for i,t in enumerate(s['step_start_ms'])]
        aligned = align_frames(rows, schedule, s)
        self.assertIsNone(aligned[0]['last_available_observed_state_h5_row'])
        self.assertIsNone(aligned[1]['last_dispatched_command_h5_row'])
        self.assertEqual(aligned[1]['last_available_observed_state_h5_row'], 0)
        self.assertEqual(aligned[3]['last_dispatched_command_h5_row'], 1)
        self.assertEqual(aligned[4]['last_dispatched_command_h5_row'], 3)
        self.assertEqual(aligned[4]['capture_time_s'], .51)
        self.assertNotEqual(aligned[4]['capture_time_s'], aligned[4]['container_time_s'])
        self.assertIsInstance(aligned[0]['svo_timestamp_ns'], str)

    def test_video_coverage_gaps_and_ties(self):
        rows = [{'frame_index': i, 'capture_time_s': t} for i,t in enumerate([0., .0625, 1.])]
        self.assertEqual(video_frame_at(rows, .03125)['frame_index'], 0)
        self.assertEqual(video_frame_at(rows, 1.)['frame_index'], 2)
        for time in (-.001, 1.001, .5):self.assertIsNone(video_frame_at(rows, time))
        self.assertIsNone(video_frame_at([], 0))


class ReplayBundleTests(unittest.TestCase):
    def fixture(self, root):
        values = {'control_schedule.json': {'origin_estimated_capture_ms': 990},
                  'time_alignment.json': {'origin_estimated_capture_ms': 990},
                  'robot_manifest.json': {'profile': {'name':'franka_panda'}, 'assets': []},
                  'collector_semantics.json': {'historical_collection_commit_verified': False}}
        for name, value in values.items():write_json(root/name, value)
        (root/'recorded_streams.npz').write_bytes(b'optional cache')
        names = [*values, 'recorded_streams.npz']
        manifest = {'schema_version': SCHEMA, 'time_policy': 'recorded_dispatch_clock_v1',
                    'target': {'t_init_estimated_capture_ms': 990}, 'robot_profile': 'franka_panda',
                    'sources': {}, 'payloads': {n: reference(root/n, root) for n in names}}
        write_json(root/'replay_inputs.json', manifest)
        return manifest

    def test_cache_optional_but_json_corruption_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d);self.fixture(root);p = root/'replay_inputs.json'
            load_replay_inputs(p, verify_sources=False)
            (root/'recorded_streams.npz').unlink()
            load_replay_inputs(p, verify_sources=False)
            with (root/'time_alignment.json').open('a') as f:f.write(' ')
            with self.assertRaisesRegex(ValueError, 'changed'):load_replay_inputs(p, verify_sources=False)

    def test_required_payloads_sources_and_time_origin(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d);manifest = self.fixture(root);p = root/'replay_inputs.json'
            with self.assertRaisesRegex(ValueError, 'source declaration'):load_replay_inputs(p)
            bad = deepcopy(manifest);del bad['payloads']['control_schedule.json'];write_json(p, bad)
            with self.assertRaisesRegex(ValueError, 'payload declaration'):load_replay_inputs(p, verify_sources=False)
            bad = deepcopy(manifest);bad['target']['t_init_estimated_capture_ms'] = 991;write_json(p, bad)
            with self.assertRaisesRegex(ValueError, 'origin'):load_replay_inputs(p, verify_sources=False)
            write_json(p, manifest);(root/'robot_manifest.json').unlink()
            with self.assertRaises(ValueError):load_replay_inputs(p, verify_sources=False)

    def test_supplied_robot_profile_references_real_xml_and_meshes(self):
        repo = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as d:
            manifest = robot_assets(repo, Path(d))
        self.assertEqual(manifest['profile']['arm_dof'], 7)
        self.assertFalse(manifest['validation']['model_compiled'])
        self.assertEqual(sum(x['path'].endswith('.xml') for x in manifest['assets']), 2)
        self.assertGreater(len(manifest['assets']), 60)


if __name__ == '__main__':
    unittest.main()
