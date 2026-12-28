"""Offline Panda controls and agent loop. Optionally test a real exported scene with M7."""
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock

import numpy as np

try:
    import mujoco as mj
except ModuleNotFoundError:
    mj = None

if mj:
    from ar2s.astra63.sim_robot import attach_robot, control_mapping, initialize
    from ar2s.mujoco_control import Simulation
    from ar2s.mujoco_control.agent import AgentRun
    from ar2s.mujoco_control.render import Viewer, find_background
    from ar2s.mujoco_control.tools import TOOLS, call_tool
    from ar2s.mujoco_control.web import Console, Server


def reply(name='move_ee', args='{"dx":0,"dy":0,"dz":20}', cid='one'):
    return dict(status='completed', output=[
        dict(type='function_call', call_id=cid, name=name, arguments=args)
    ])


@unittest.skipUnless(mj, 'Requires CP2 MuJoCo dependencies')
class ControlTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # No cached CP2 outputs, display, network model or recorded trajectory replay.
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        root = Path(__file__).resolve().parents[1]/'samples/droid_one_rpl/cp2_m1_replay_inputs'
        spec = mj.MjSpec()
        spec.option.timestep = .0005
        spec.worldbody.add_body(name='block', pos=[.7, 0, 0])
        attach_robot(spec, json.loads((root/'robot_manifest.json').read_text()), root, Path(tmp.name))
        model = spec.compile()
        data, _ = initialize(model, control_mapping(model), json.loads((root/'control_schedule.json').read_text()))
        spec.add_key(name='cp2_initial', qpos=data.qpos, ctrl=data.ctrl)
        path = Path(tmp.name)/'scene.mjb'
        mj.mj_saveModel(spec.compile(), str(path))
        cls.sim = Simulation(path)

    def setUp(self):
        self.initial = self.sim.reset()

    def test_seven_tools_move_actuators_and_measure_results(self):
        self.assertEqual(len(TOOLS), 7)
        self.assertTrue(all(tool['strict'] for tool in TOOLS))
        sim = self.sim
        pose = call_tool(sim, 'get_object_pose', dict(object_id='block'))
        self.assertEqual(pose['position_mm'], [700., 0., 0.])
        self.assertEqual(call_tool(sim, 'observe', {}), self.initial)
        up = call_tool(sim, 'move_ee', dict(dx=0, dy=0, dz=20))
        self.assertAlmostEqual(up['tcp_mm'][2]-self.initial['tcp_mm'][2], 20, delta=2)
        self.assertEqual(up['time_s'], 1.)
        turn = call_tool(sim, 'rotate_joint', dict(joint_id=1, angle=5))
        self.assertAlmostEqual(turn['joints_deg'][0]-up['joints_deg'][0], 5, delta=.5)
        self.assertLess(call_tool(sim, 'close_gripper', {})['pad_distance_mm'], 25)
        self.assertGreater(call_tool(sim, 'open_gripper', {})['pad_distance_mm'], 95)
        self.assertEqual(call_tool(sim, 'reset', {}), self.initial)

    def test_invalid_action_never_advances_or_changes_controls(self):
        controls = self.sim.data.ctrl.copy()
        for name, args in [
            ('_advance', dict(seconds=1)), ('reset', dict(extra=1)), ('get_object_pose', dict(object_id='robot')),
            ('move_ee', dict(dx=40, dy=40, dz=0)), ('move_ee', dict(dx=float('nan'), dy=0, dz=0)),
            ('rotate_joint', dict(joint_id=True, angle=5)), ('rotate_joint', dict(joint_id=2, angle=16)),
            ('rotate_joint', dict(joint_id=8, angle=0)), ('rotate_joint', dict(joint_id=2, angle=True))
        ]:
            with self.subTest(name=name, args=args), self.assertRaises(ValueError):
                call_tool(self.sim, name, args)
        np.testing.assert_array_equal(self.sim.data.ctrl, controls)
        self.assertEqual(self.sim.observe(), self.initial)

    def test_agent_uses_measured_feedback_and_finishes_on_text(self):
        run = AgentRun('lift', self.initial, model='offline', max_calls=3)
        first = run.payload('data:image/jpeg;base64,AA==')
        self.assertFalse(first['parallel_tool_calls'])
        self.assertEqual(first['input'][-1]['content'][0]['type'], 'input_image')
        run.accept(self.sim, reply())
        followup = run.payload()['input']
        self.assertEqual(len(followup), 3)  # image is not resent
        self.assertEqual(followup[-1]['call_id'], 'one')
        self.assertEqual(json.loads(followup[-1]['output']), self.sim.observe())
        self.assertEqual(run.events[0]['observation'], self.sim.observe())
        run.accept(self.sim, dict(status='completed', output=[dict(type='message', content=[dict(text='done')])]))
        self.assertEqual((run.status, run.calls, run.message), ('finished', 2, 'done'))
        with self.assertRaises(RuntimeError):
            run.payload()

    def test_no_parallel_incomplete_invalid_or_duplicate_calls(self):
        batch = reply()
        batch['output'] *= 2
        for response in (batch, dict(status='incomplete', output=reply()['output']),
                         reply(args='{"dx":0,"dy":0,"dz":1e999}'), reply(args='[]'), dict(status='completed')):
            run = AgentRun('test', self.initial, model='offline', max_calls=3)
            run.payload()
            with self.assertRaises(ValueError):
                run.accept(self.sim, response)
            self.assertEqual(self.sim.observe(), self.initial)
        run = AgentRun('test', self.initial, model='offline', max_calls=3)
        run.payload()
        run.accept(self.sim, reply('observe', '{}'))
        run.payload()
        with self.assertRaises(ValueError):
            run.accept(self.sim, reply())  # same call ID
        self.assertEqual(self.sim.observe(), self.initial)

    def test_budget_allows_100_requests_and_stops_before_101(self):
        app = Console(self.sim, Mock(has_background=False), model='offline')
        self.addCleanup(app.close)
        self.assertEqual(app.state()['max_calls'], 100)
        with self.assertRaises(ValueError):
            app.start('test', 101)
        with self.assertRaises(ValueError):
            AgentRun('test', self.initial, model='offline', max_calls=101)
        run = AgentRun('test', self.initial, model='offline', max_calls=100)
        for i in range(100):
            run.payload()
            run.accept(self.sim, reply('observe', '{}', cid=str(i)))
        self.assertEqual((run.calls, len(run.events), run.status), (100, 100, 'limit'))
        with self.assertRaises(RuntimeError):
            run.payload()

    def test_rejected_step_returns_observation_and_spends_budget(self):
        run = AgentRun('test', self.initial, model='offline', max_calls=2)
        run.payload()
        run.accept(self.sim, reply(args='{"dx":0,"dy":0,"dz":51}'))
        rejected = json.loads(run.payload()['input'][-1]['output'])
        self.assertTrue(rejected['error'])
        self.assertEqual(rejected['observation'], self.initial)
        run.accept(self.sim, reply(cid='two'))
        self.assertEqual(run.status, 'limit')
        with self.assertRaises(RuntimeError):
            run.payload()

    def test_stop_discards_inflight_motion(self):
        started, release = threading.Event(), threading.Event()

        def delayed(payload):
            started.set()
            release.wait(5)
            return reply()

        app = Console(self.sim, Mock(), model='offline', request=delayed)
        self.addCleanup(app.close)
        self.addCleanup(release.set)
        app.start('lift', 2)
        self.assertTrue(started.wait(2))
        pending = app.pending
        with self.assertRaises(ValueError):
            app.manual('close_gripper', {})
        app.stop()
        release.set()
        pending.result(timeout=2)
        app.tick()
        self.assertEqual(app.agent.status, 'stopped')
        self.assertEqual(app.manual('observe', {}), self.initial)

    def test_localhost_and_bad_requests_return_json(self):
        app = Console(self.sim, Mock(has_background=False))
        self.addCleanup(app.close)
        with Server(app, 0) as server:
            worker = threading.Thread(target=server.serve_forever, args=(.05,))
            worker.start()
            try:
                for path, args, status in [('/step', dict(name='observe'), 200), ('/step', dict(name='bad'), 400),
                                           ('/agent', dict(goal='disabled'), 400), ('/bad', {}, 404)]:
                    conn = HTTPConnection('127.0.0.1', server.server_port, timeout=3)
                    host = f'localhost:{server.server_port}'
                    conn.request('POST', path, json.dumps(args),
                                 {'Content-Type': 'application/json', 'Host': host, 'Origin': 'http://'+host})
                    response = conn.getresponse()
                    self.assertEqual(response.status, status)
                    self.assertEqual(response.getheader('Content-Type'), 'application/json')
                    self.assertIn('error' if status != 200 else 'observation', json.loads(response.read()))
                    conn.close()
            finally:
                server.shutdown()
                worker.join()


@unittest.skipUnless(mj and os.getenv('MUJOCO_CONTROL_SCENE'), 'Set MUJOCO_CONTROL_SCENE to a run with M7')
class BackgroundTest(unittest.TestCase):
    def test_both_cameras_follow_live_motion_without_changing_physics(self):
        source = Path(os.environ['MUJOCO_CONTROL_SCENE'])
        sim = Simulation(source)
        bg = find_background(source)
        self.assertIsNotNone(bg)
        viewer = Viewer(sim, bg)
        self.addCleanup(viewer.close)
        initial = sim.observe()
        for camera in ('ext1', 'ext2'):
            on = viewer.jpeg(camera, True)
            self.assertNotEqual(on, viewer.jpeg(camera, False))
            self.assertEqual(on, viewer.jpeg(camera, True))
            self.assertEqual(sim.observe(), initial)
        sim.move_ee(0, 0, 20)
        self.assertNotEqual(on, viewer.jpeg('ext2'))
        np.testing.assert_allclose(sim.data.xpos, viewer.data.xpos, atol=1e-6)
