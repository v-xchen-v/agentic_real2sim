"""M3 runtime interface: deterministic reset and causal target assignment, no replay loop."""
from __future__ import annotations

import mujoco
import numpy as np

from .replay_timing import command_targets_at
from .scene_spec import require


def reset_scene(model, initial):
    data=mujoco.MjData(model)
    key=model.key(initial['keyframe']).id
    mujoco.mj_resetDataKeyframe(model,data,key)
    require(np.allclose(data.qpos,initial['qpos'],atol=2e-6,rtol=0)
            and np.allclose(data.ctrl,initial['ctrl'],atol=2e-6,rtol=0)
            and np.array_equal(data.qvel,initial['qvel']), 'Compiled initial keyframe changed')
    mujoco.mj_forward(model,data)
    return data


def apply_recorded_targets(model,data,mapping,schedule,time_s=None):
    """Assign converted targets at current sim time; never move object/robot qpos."""
    time=float(data.time if time_s is None else time_s)
    values,rows=command_targets_at(schedule,[time])
    ids=mapping['ordered_actuator_ids']
    require(len(ids)==8 and len(set(ids))==8 and model.nu==8,'Unexpected control mapping')
    for column,aid in enumerate(ids):
        if model.actuator_ctrllimited[aid]:
            lo,hi=model.actuator_ctrlrange[aid]
            require(lo<=values[0,column]<=hi,'Target outside actuator range; no implicit clipping')
    data.ctrl[ids]=values[0]
    return int(rows[0])
