"""CP2-M1 recorded-clock control and video alignment, without simulation imports."""
from __future__ import annotations

import numpy as np

from .scene_spec import require


DATASETS = {
    'action_joint_rad': 'action/joint_position',
    'action_gripper_norm': 'action/gripper_position',
    'observed_joint_rad': 'observation/robot_state/joint_positions',
    'observed_gripper_norm': 'observation/robot_state/gripper_position',
    'step_start_ms': 'observation/timestamp/control/step_start',
    'dispatch_start_ms': 'observation/timestamp/control/control_start',
    'step_end_ms': 'observation/timestamp/control/step_end',
    'state_read_start_ms': 'observation/timestamp/robot_state/read_start',
    'state_read_end_ms': 'observation/timestamp/robot_state/read_end',
    'skip_action': 'observation/timestamp/skip_action',
}


def load_streams(h5, arm_dof):
    require(all(path in h5 for path in DATASETS.values()), 'Missing replay H5 dataset')
    streams = {key: np.asarray(h5[path][:]) for key, path in DATASETS.items()}
    n = len(streams['action_joint_rad'])
    require(n > 0 and all(len(x) == n for x in streams.values()), 'H5 stream lengths differ or are empty')
    for key in ('action_joint_rad', 'observed_joint_rad'):
        require(streams[key].shape == (n, arm_dof) and np.isfinite(streams[key]).all(), 'Bad joint stream: ' + key)
    for key in ('action_gripper_norm', 'observed_gripper_norm'):
        x = streams[key]
        require(x.shape in {(n,), (n, 1)} and np.isfinite(x).all(), 'Bad gripper stream: ' + key)
        x = x.reshape(n)
        require(np.all((x >= 0) & (x <= 1)), 'Gripper values outside profile normalization; do not silently rescale')
        streams[key] = x
    require(streams['skip_action'].shape == (n,) and streams['skip_action'].dtype.kind == 'b', 'skip_action must be boolean')
    for key in ('step_start_ms', 'dispatch_start_ms', 'step_end_ms', 'state_read_start_ms', 'state_read_end_ms'):
        x = streams[key]
        require(x.shape == (n,) and x.dtype.kind in 'iu' and np.all(x[1:] > x[:-1]), 'Non-monotonic/integer host clock: ' + key)
    require(np.all(streams['step_start_ms'] <= streams['state_read_start_ms'])
            and np.all(streams['state_read_start_ms'] <= streams['state_read_end_ms'])
            and np.all(streams['state_read_end_ms'] <= streams['dispatch_start_ms'])
            and np.all(streams['dispatch_start_ms'] <= streams['step_end_ms']), 'Invalid read/dispatch ordering')
    return streams


def make_schedule(streams, origin_ms, profile):
    """Native timestamps, skip=no new target, zero-order hold; never future interpolation."""
    dispatch = streams['dispatch_start_ms']
    state_mid = (streams['state_read_start_ms'].astype(float) + streams['state_read_end_ms']) / 2
    # This one initialization is an explicit nearest-state approximation. It is
    # not the causal observation lookup used by subsequent timeline diagnostics.
    initial_row = int(np.argmin(np.abs(state_mid-origin_ms)))
    offsets = np.asarray(profile.arm_zero_offsets)
    max_ctrl = profile.gripper_ctrl_scale * profile.gripper_close_cap_frac
    def target(joints, grip):
        return {'arm_joint_target_sim_rad': (np.asarray(joints)-offsets).tolist(),
                'gripper_target_norm': float(grip),
                'gripper_ctrl': float(min(grip*profile.gripper_ctrl_scale, max_ctrl))}
    initial = target(streams['observed_joint_rad'][initial_row], streams['observed_gripper_norm'][initial_row])
    initial.update({'source_h5_row': initial_row, 'source_read_interval_ms': [int(streams['state_read_start_ms'][initial_row]), int(streams['state_read_end_ms'][initial_row])],
                    'source_midpoint_offset_ms': float(state_mid[initial_row]-origin_ms),
                    'selection': 'nearest observed state read-interval midpoint; initialization approximation, not an observation at t=0',
                    'arm_qpos_sim_rad': initial['arm_joint_target_sim_rad'],
                    'gripper_qpos_by_joint': {name: float(scale*streams['observed_gripper_norm'][initial_row]) for name, scale in profile.gripper_seed_joints},
                    'velocity_initialization': 'not_assigned; M3/M4 must declare qvel policy'})
    # CP1 init must precede all dispatched targets; do not silently discard a
    # task prefix if a different initial frame is selected.
    require(origin_ms <= int(dispatch[0]), 'CP1 begins after recorded command stream; explicit slicing policy required')
    valid = np.flatnonzero(~streams['skip_action'])
    require(len(valid) > 0, 'No dispatched commands in this episode')
    events = [{'source_h5_row': int(i), 'dispatch_start_ms': int(dispatch[i]),
               'time_s': float((dispatch[i]-origin_ms)/1000),
               **target(streams['action_joint_rad'][i],streams['action_gripper_norm'][i])} for i in valid]
    return {'schema_version': 'ar2s.astra63.control_schedule.v1', 'origin_estimated_capture_ms': int(origin_ms),
            'replay_interval_s': [0., float((streams['step_end_ms'][-1]-origin_ms)/1000)],
            'command_source': 'action targets; observed state is initialization/diagnostic evidence only',
            'clock': 'host control_start ms, a command dispatch-start proxy, not hardware actuation time',
            'sampling': 'causal zero_order_hold; no interpolation between future target events',
            'skip_policy': 'skip_action=true emits no new command; keep time, hold previous target or initial observed pose',
            'pre_first_command': 'hold declared initial observed pose', 'post_last_command': 'hold last target through final recorded step_end',
            'conversion': {'arm_zero_offsets_subtracted_once': list(profile.arm_zero_offsets),
                           'gripper_ctrl_scale': profile.gripper_ctrl_scale, 'gripper_ctrl_cap': max_ctrl,
                           'gripper_norm_one_is_closed': profile.gripper_norm_one_is_closed,
                           'five_point_smoothing_applied': False,
                           'legacy_15hz_resampling_applied': False,
                           'warning': 'Do not feed these converted targets to the legacy loader that subtracts offsets and smooths again.'},
            'initial_state': initial, 'recorded_rows': len(dispatch),
            'skipped_source_rows': np.flatnonzero(streams['skip_action']).tolist(), 'commands': events}


def command_targets_at(schedule, times_s):
    """For future M3/M5 consumers; -1 denotes initial-state hold, not a H5 action."""
    times = np.asarray(times_s, float)
    lo, hi = schedule['replay_interval_s']
    require(times.ndim == 1 and np.isfinite(times).all() and np.all((times >= lo) & (times <= hi)),
            'Query outside declared replay interval')
    events = schedule['commands']
    indices = np.searchsorted([e['time_s'] for e in events], times, side='right')-1
    values, rows = [], []
    for i in indices:
        entry = schedule['initial_state'] if i < 0 else events[i]
        values.append([*entry['arm_joint_target_sim_rad'], entry['gripper_ctrl']])
        rows.append(-1 if i < 0 else entry['source_h5_row'])
    width = len(schedule['initial_state']['arm_joint_target_sim_rad']) + 1
    return np.asarray(values, float).reshape(len(times), width), np.asarray(rows, int)


def video_frame_at(rows, time_s, max_error_ms=50.):
    """Offline nearest-frame matching. No endpoint extrapolation or long-gap fill."""
    require(np.isfinite(time_s) and np.isfinite(max_error_ms) and max_error_ms >= 0, 'Invalid video matching query')
    times = np.array([r['capture_time_s'] for r in rows])
    if len(times) == 0 or time_s < times[0] or time_s > times[-1]:
        return None
    index = int(np.argmin(np.abs(times-time_s)))
    error = float((times[index]-time_s)*1000)
    if abs(error) > max_error_ms:
        return None
    return {'frame_index': rows[index]['frame_index'], 'capture_time_s': float(times[index]), 'match_error_ms': error}


def align_frames(rows, schedule, streams):
    origin = schedule['origin_estimated_capture_ms']
    events = schedule['commands']
    dispatch = np.array([e['dispatch_start_ms'] for e in events], np.int64)
    result = []
    for source in rows:
        capture = source['h5_estimated_capture_ms']
        command = int(np.searchsorted(dispatch, capture, side='right')-1)
        observed = int(np.searchsorted(streams['state_read_end_ms'], capture, side='right')-1)
        result.append({'frame_index': source['frame_index'], 'source_h5_row': source['h5_row'],
                       'estimated_capture_ms': capture, 'capture_time_s': (capture-origin)/1000,
                       'container_time_s': source['video_time_seconds'], 'svo_timestamp_ns': str(source['svo_timestamp_ns']),
                       'last_dispatched_command_h5_row': None if command < 0 else events[command]['source_h5_row'],
                       'last_available_observed_state_h5_row': None if observed < 0 else observed,
                       'same_h5_row_is_not_simultaneous': True})
    return result
