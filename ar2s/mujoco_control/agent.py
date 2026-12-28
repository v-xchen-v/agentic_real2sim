"""Bounded Responses API loop. Only the HTTP request runs off the simulation thread."""
import json
import os

import requests

from .tools import TOOLS, call_tool

MAX_CALLS = 100

INSTRUCTIONS = """Control only the simulated robot. The goal and initial observation are provided.
Use exactly one tool per turn, or finish with concise text in the user's language.
Use the measured observation after every action to decide the next action. Do not issue parallel calls.
All positions and distances are in mm, angles in degrees, object origins may be at their bases.
Every motion advances simulation time by 0.5 s. Do not assume a command succeeded.
For relative moves compare with the initial observation. A 2 mm position tolerance is usually sufficient.
Stop once the goal is reached or progress is blocked. Never reset unless explicitly requested.
Never claim a grasp or other outcome without evidence. Report what was achieved and any limitations."""


def request_response(payload, base_url, timeout=60):
    """Keep endpoint and credentials on the server, outside browser/model input."""
    url = base_url.rstrip('/')
    key = os.getenv('OPENAI_API_KEY' if url == 'https://api.openai.com/v1' else 'ASTRA_API_KEY')
    headers = {'Authorization': 'Bearer '+key} if key else {}
    with requests.Session() as session:
        session.trust_env = False
        response = session.post(url+'/responses', json=payload, headers=headers,
                                timeout=(5, timeout), allow_redirects=False)
    if response.status_code != 200:
        raise RuntimeError(f'模型服务返回 HTTP {response.status_code}')
    return response.json()


class AgentRun:
    """One task. A caller may stop between turns or discard an in-flight response."""

    def __init__(self, goal, observation, *, model, max_calls):
        if not isinstance(goal, str) or not 0 < len(goal.strip()) <= 1000:
            raise ValueError('请提供 1 到 1000 个字符的任务')
        if type(max_calls) is not int or not 1 <= max_calls <= MAX_CALLS:
            raise ValueError(f'模型调用上限必须在 1 到 {MAX_CALLS} 之间')
        self.model = model
        self.limit = max_calls
        self.calls = 0
        self.events = []
        self.status = 'running'
        self.message = ''
        self.history = [dict(role='user', content=goal+'\nInitial observation:\n'+json.dumps(observation))]
        self._seen = set()

    def payload(self, image_url=None):
        if self.status != 'running' or self.calls >= self.limit:
            raise RuntimeError('任务已经停止')
        self.calls += 1
        inputs = list(self.history)
        if image_url:
            inputs.append(dict(role='user', content=[dict(type='input_image', image_url=image_url)]))
        return dict(model=self.model, instructions=INSTRUCTIONS, input=inputs,
                    tools=TOOLS, parallel_tool_calls=False, store=False,
                    include=['reasoning.encrypted_content'], stream=False, max_output_tokens=2048)

    def finish(self, status, message):
        self.status, self.message = status, message
        self.history.clear()

    def accept(self, sim, response):
        if self.status != 'running':
            return
        if not isinstance(response, dict) or response.get('status') != 'completed':
            raise ValueError('模型未完整返回，本轮未执行')
        output = response.get('output')
        if not isinstance(output, list) or not all(isinstance(i, dict) for i in output):
            raise ValueError('模型未返回有效的输出列表')
        calls = [item for item in output if item.get('type') == 'function_call']
        if not calls:
            text = '\n'.join(p.get('text') or p.get('refusal', '') for item in output
                             if item.get('type') == 'message' for p in item['content']
                             if isinstance(p, dict)).strip()
            if not text:
                raise ValueError('模型未返回工具调用或结论')
            self.finish('finished', text)
            return
        if len(calls) != 1:
            raise ValueError('一次仅允许一个工具调用，本轮未执行')
        item = calls[0]
        name, cid = item['name'], item['call_id']
        if not isinstance(cid, str) or not cid or cid in self._seen:
            raise ValueError('无效或重复的工具调用 ID')
        if not isinstance(name, str) or not isinstance(item.get('arguments'), str):
            raise ValueError('无效工具名称或参数')
        args = json.loads(item['arguments'])
        if not isinstance(args, dict):
            raise ValueError('工具参数必须是 JSON 对象')
        json.dumps(args, allow_nan=False)  # Reject NaN / overflow before acting or logging.
        self._seen.add(cid)
        try:
            result = call_tool(sim, name, args)
            if name == 'get_object_pose':
                result = dict(pose=result, observation=sim.observe())
            error = None
        except ValueError as exc:
            # A rejected target did not move the robot. Allow a smaller next step.
            error = str(exc)
            result = dict(error=error, observation=sim.observe())
        obs = sim.observe()
        self.events.append(dict(name=name, arguments=args, error=error, observation=obs))
        self.history.extend(output)
        self.history.append(dict(type='function_call_output', call_id=cid,
                                 output=json.dumps(result, allow_nan=False)))
        if self.calls >= self.limit:
            self.finish('limit', '达到本次模型调用上限，请查看最后一次观测。')

    def summary(self):
        return dict(status=self.status, message=self.message, calls=self.calls,
                    limit=self.limit, events=self.events)
