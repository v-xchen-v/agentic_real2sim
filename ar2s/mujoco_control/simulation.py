"""Control the position actuators of an exported Panda + Robotiq simulation."""
import json
import math
from pathlib import Path

import mujoco as mj
import numpy as np
from scipy.spatial.transform import Rotation

from ar2s.droid_sim.scene.robot_profile import FRANKA_PANDA

MAX_MOVE_MM = 50
MAX_ANGLE_DEG = 15


def resolve_scene(source):
    """Accept an experiment directory, an M9/M3 manifest or a standalone model."""
    path = Path(source).expanduser().resolve()
    if path.is_dir():
        candidates = ('search/alignment_package.json', 'alignment_package.json',
                      'cp2/m3/scene.xml', 'm3/scene.xml', 'scene.mjb', 'scene.xml')
        path = next((path/name for name in candidates if (path/name).is_file()), path)
    label = path.name
    if path.suffix == '.json':
        info = json.loads(path.read_text())
        label = info.get('selected_candidate', 'CP2')
        name = info.get('loadable_scene') or info.get('scene')
        if not isinstance(name, str) or not (path.parent/name).resolve().is_relative_to(path.parent):
            raise ValueError('Expected a local scene in alignment_package.json or sim_scene.json')
        path = (path.parent/name).resolve()
    if path.suffix not in ('.xml', '.mjb') or not path.is_file():
        raise ValueError(f'Missing MuJoCo scene (.xml or .mjb): {path}')
    return path, label


def number(value, limit):
    if type(value) not in (int, float) or not -limit <= value <= limit:
        raise ValueError(f'Expected a finite number in [{-limit}, {limit}]')
    return value


class Simulation:
    """All public pose values are world millimetres and wxyz unit quaternions."""

    def __init__(self, scene):
        self.path, self.label = resolve_scene(scene)
        load = mj.MjModel.from_binary_path if self.path.suffix == '.mjb' else mj.MjModel.from_xml_path
        self.model = m = load(str(self.path))
        self.data, self._ik = mj.MjData(m), mj.MjData(m)
        try:
            self._arm = [m.actuator(f'robot_actuator{i}').id for i in range(1, 8)]
            self._grip = m.actuator('robot_gripper_fingers_actuator').id
            self._tip = m.site('robot_tcp').id
            self._start = m.key('cp2_initial').id
            self._pads = [m.body('robot_gripper_'+side+'_pad').id for side in ('left', 'right')]
            joints = [m.joint(f'robot_joint{i}').id for i in range(1, 8)]
        except KeyError as exc:
            raise ValueError(f'Expected a Real2Sim Panda scene. Missing {exc.args[0].split(".")[0]}') from exc
        if not np.array_equal(m.actuator_trnid[self._arm, 0], joints):
            raise ValueError('Unexpected Panda joint mapping')
        self._q, self._dof = m.jnt_qposadr[joints], m.jnt_dofadr[joints]
        self._lo, self._hi = m.actuator_ctrlrange[self._arm].T
        self.objects = tuple(m.body(i).name for i in range(1, m.nbody)
                             if m.body_parentid[i] == 0 and not m.body(i).name.startswith('robot_')
                             and m.body(i).name)
        self.revision = 0
        self.reset()

    def get_object_pose(self, object_id):
        if not isinstance(object_id, str) or object_id not in self.objects:
            raise ValueError('Expected object_id in '+', '.join(self.objects))
        obj = self.data.body(object_id)
        return {'object_id': object_id, 'position_mm': (obj.xpos*1000).round(3).tolist(),
                'quaternion_wxyz': obj.xquat.tolist()}

    def observe(self):
        d = self.data
        quat = np.empty(4)
        mj.mju_mat2Quat(quat, d.site_xmat[self._tip])
        pads = d.xpos[self._pads]
        return dict(time_s=round(float(d.time), 6), tcp_mm=(1000*d.site_xpos[self._tip]).round(3).tolist(),
                    tcp_quaternion_wxyz=quat.tolist(), joints_deg=np.rad2deg(d.qpos[self._q]).round(3).tolist(),
                    pad_distance_mm=round(float(np.linalg.norm(pads[0]-pads[1])*1000), 3),
                    gripper_target=float(d.ctrl[self._grip]),
                    objects={name: self.get_object_pose(name) for name in self.objects})

    def _advance(self, seconds):
        mj.mj_step(self.model, self.data, nstep=max(1, round(seconds/self.model.opt.timestep)))

    def _finish(self):
        mj.mj_forward(self.model, self.data)
        self.revision += 1
        if np.any(self.data.warning.number) or not np.isfinite(self.data.qpos).all():
            raise RuntimeError('MuJoCo 数值异常，请重置场景')
        return self.observe()

    def reset(self):
        mj.mj_resetDataKeyframe(self.model, self.data, self._start)
        self._advance(.5)
        return self._finish()

    def _command(self, ids, goal):
        # Only set actuator targets during live interaction. Ramp, then let contacts settle.
        before = self.data.ctrl[ids].copy()
        for i in range(1, 21):
            self.data.ctrl[ids] = before + (goal-before)*(i/20)
            self._advance(.01)
        self._advance(.30)
        return self._finish()

    def hold(self):
        self._advance(.5)
        return self._finish()

    def open_gripper(self):
        return self._command(self._grip, 0.)

    def close_gripper(self):
        return self._command(self._grip, FRANKA_PANDA.gripper_ctrl_scale * FRANKA_PANDA.gripper_close_cap_frac)

    def rotate_joint(self, joint_id, angle):
        """Change one joint target by angle degrees. Joint IDs are 1 through 7."""
        if type(joint_id) is not int or not 1 <= joint_id <= 7:
            raise ValueError('joint_id 必须是 1 到 7 的整数')
        i = joint_id-1
        aid = self._arm[i]
        target = self.data.ctrl[aid] + math.radians(number(angle, MAX_ANGLE_DEG))
        if not self._lo[i] <= target <= self._hi[i]:
            raise ValueError('目标超出关节限位，请减小角度或换方向')
        return self._command(aid, target)

    def move_ee(self, dx, dy, dz):
        """Translate the TCP target in world mm at fixed target orientation using local IK."""
        delta = np.array([number(x, MAX_MOVE_MM) for x in (dx, dy, dz)], dtype=float)
        if np.linalg.norm(delta) > MAX_MOVE_MM:
            raise ValueError(f'单次位移不能超过 {MAX_MOVE_MM} mm')
        # A scratch state keeps rejected IK attempts out of the live simulation.
        m, k = self.model, self._ik
        k.qpos[:] = self.data.qpos
        start = self.data.ctrl[self._arm].copy()
        k.qpos[self._q] = start
        mj.mj_forward(m, k)
        target = k.site_xpos[self._tip] + delta/1000
        rot = k.site_xmat[self._tip].reshape(3, 3).copy()
        jac = np.empty((6, m.nv))
        for _ in range(18):
            pos_err = target - k.site_xpos[self._tip]
            rot_err = Rotation.from_matrix(rot @ k.site_xmat[self._tip].reshape(3, 3).T).as_rotvec()
            if np.linalg.norm(pos_err) < .00025 and np.linalg.norm(rot_err) < .002:
                goal = k.qpos[self._q]
                if np.max(np.abs(goal-start)) <= math.radians(MAX_ANGLE_DEG):
                    return self._command(self._arm, goal)
                break
            mj.mj_jacSite(m, k, jac[:3], jac[3:], self._tip)
            j = jac[:, self._dof]
            dq = j.T @ np.linalg.solve(j @ j.T + .001*np.eye(6), np.r_[pos_err, rot_err])
            k.qpos[self._q] = np.clip(k.qpos[self._q] + np.clip(dq, -.06, .06), self._lo, self._hi)
            mj.mj_forward(m, k)
        raise ValueError('局部逆运动学未找到可用关节目标，请减小步长或换方向')
