"""One main-thread MuJoCo scene shared by the browser and one bounded agent task."""
import base64
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import re
from urllib.parse import parse_qs, urlsplit

import requests

from .agent import MAX_CALLS, AgentRun, request_response
from .render import CAMERAS
from .tools import call_tool


class Console:
    def __init__(self, sim, viewer, *, model=None, vision=False, max_calls=MAX_CALLS,
                 base_url='http://127.0.0.1:4142/v1', request=None):
        self.sim, self.viewer = sim, viewer
        self.model, self.vision, self.max_calls = model, vision, max_calls
        self.request = request or partial(request_response, base_url=base_url)
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.agent = self.pending = None

    @property
    def running(self):
        return self.agent is not None and self.agent.status == 'running'

    def state(self):
        return dict(scene=self.sim.label, revision=self.sim.revision, observation=self.sim.observe(),
                    background=self.viewer.has_background, model=self.model, vision=self.vision,
                    max_calls=self.max_calls, agent=self.agent.summary() if self.agent else None)

    def start(self, goal, max_calls, camera='ext1', background=None):
        if not self.model:
            raise ValueError('启动时未启用 GPT，请设置 --model')
        if self.running:
            raise ValueError('当前任务仍在运行')
        if type(max_calls) is not int or not 1 <= max_calls <= self.max_calls:
            raise ValueError('调用次数超出启动时的预算')
        if camera not in CAMERAS or (background is not None and type(background) is not bool):
            raise ValueError('无效的视图参数')
        self.view = (camera, background)
        self.agent = AgentRun(goal, self.sim.observe(), model=self.model, max_calls=max_calls)
        self.tick()

    def tick(self):
        # No worker can mutate the scene. Discarding a late response cancels the action too.
        if not self.running:
            return
        try:
            if self.pending:
                if not self.pending.done():
                    return
                future, self.pending = self.pending, None
                self.agent.accept(self.sim, future.result())
            if self.running:
                image = None
                if self.vision:
                    image = 'data:image/jpeg;base64,' + base64.b64encode(self.viewer.jpeg(*self.view)).decode()
                self.pending = self.worker.submit(self.request, self.agent.payload(image))
        except requests.RequestException:
            self.agent.finish('error', '模型服务不可用或超时，已停止')
        except (RuntimeError, ValueError, TypeError, KeyError, IndexError) as exc:
            self.agent.finish('error', str(exc)[:240])

    def stop(self):
        if self.running:
            if self.pending:
                self.pending.cancel()
                self.pending = None
            self.agent.finish('stopped', '已停止，未完成的模型回复将被丢弃。')

    def manual(self, name, arguments):
        if self.running and name not in ('observe', 'get_object_pose'):
            raise ValueError('请先停止 GPT 任务再手动控制')
        if name == 'hold' and arguments == {}:
            return self.sim.hold()
        return call_tool(self.sim, name, arguments)

    def close(self):
        self.stop()
        self.worker.shutdown(wait=False, cancel_futures=True)
        self.viewer.close()


class Handler(BaseHTTPRequestHandler):
    timeout = 2

    def log_request(self, code='-', size='-'):
        if isinstance(code, int) and code >= 400:
            super().log_request(code, size)

    def send_data(self, data, kind='application/json', status=200):
        self.send_response(status)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Security-Policy', "frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(data)

    def reply(self, data, status=200):
        self.send_data(json.dumps(data, allow_nan=False).encode(), status=status)

    def local(self):
        # Local port forwarding may rewrite Host. Reject cross-site browser requests.
        host = self.headers.get('Host', '').lower()
        origin = self.headers.get('Origin')
        pattern = r'(?:localhost|127\.0\.0\.1|\[::1\])(?::[0-9]{1,5})?'
        if not re.fullmatch(pattern, host):
            return False
        return origin is None or (re.fullmatch(r'https?://' + pattern, origin.lower())
                                  and (origin.lower() in ('http://'+host, 'https://'+host)
                                       or self.headers.get('Sec-Fetch-Site') == 'same-origin'))

    def do_GET(self):
        if not self.local():
            return self.reply({'error': '请使用 localhost 或 127.0.0.1'}, 403)
        app = self.server.app
        url = urlsplit(self.path)
        if url.path in ('/', '/index.html'):
            return self.send_data(Path(__file__).with_name('index.html').read_bytes(), 'text/html; charset=utf-8')
        if url.path == '/state':
            return self.reply(app.state())
        if url.path == '/frame.jpg':
            query = parse_qs(url.query)
            camera = query.get('camera', ['ext1'])[0]
            bg = query.get('background', [None])[0]
            try:
                if bg not in (None, '0', '1'):
                    raise ValueError('background 只能是 0 或 1')
                data = app.viewer.jpeg(camera, None if bg is None else bg == '1')
            except (ValueError, RuntimeError) as exc:
                return self.reply({'error': str(exc)}, 400)
            return self.send_data(data, 'image/jpeg')
        return self.reply({'error': '未找到页面'}, 404)

    def do_POST(self):
        if not self.local():
            return self.reply({'error': '请使用同一台机器上打开的控制台'}, 403)
        if self.headers.get_content_type() != 'application/json':
            return self.reply({'error': '请使用 application/json'}, 415)
        app = self.server.app
        try:
            n = int(self.headers.get('Content-Length', '0'))
            if not 0 < n <= 8192:
                raise ValueError('请求长度无效')
            command = json.loads(self.rfile.read(n))
            if not isinstance(command, dict):
                raise ValueError('请求必须是 JSON 对象')
            if self.path == '/step':
                result = app.manual(command.get('name'), command.get('arguments', {}))
                return self.reply(dict(result=result, **app.state()))
            if self.path == '/agent':
                app.start(command.get('goal'), command.get('max_calls', app.max_calls),
                          command.get('camera', 'ext1'), command.get('background'))
            elif self.path == '/stop':
                app.stop()
            else:
                return self.reply({'error': '未找到接口'}, 404)
            self.reply(app.state())
        except (ValueError, RuntimeError) as exc:
            self.reply({'error': str(exc)}, 400)


class Server(HTTPServer):
    def __init__(self, app, port):
        self.app = app
        super().__init__(('127.0.0.1', port), Handler)

    def service_actions(self):
        self.app.tick()
