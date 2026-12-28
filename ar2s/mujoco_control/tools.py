"""Single allowlist for Responses function calls and browser control."""
from .simulation import MAX_ANGLE_DEG, MAX_MOVE_MM


def function(name, description, **parameters):
    return dict(type='function', name=name, description=description, strict=True,
                parameters=dict(type='object', properties=parameters,
                                required=list(parameters), additionalProperties=False))


TOOLS = [
    function('observe', 'Read actual TCP, joint angles, pad distance and object poses without stepping time.'),
    function('move_ee', f'Offset the TCP target in world millimetres, max length {MAX_MOVE_MM} mm. '
             'Keep target orientation. Positive Z is up. The measured movement may differ.',
             dx={'type': 'number'}, dy={'type': 'number'}, dz={'type': 'number'}),
    function('rotate_joint', f'Increment a joint target by signed degrees, at most {MAX_ANGLE_DEG} degrees.',
             joint_id={'type': 'integer', 'enum': list(range(1, 8))}, angle={'type': 'number'}),
    function('open_gripper', 'Command both fingers to open.'),
    function('close_gripper', 'Command both fingers to close. Contact can limit closure.'),
    function('get_object_pose', 'Read a named body origin in world mm and quaternion wxyz. Use IDs from objects.',
             object_id={'type': 'string'}),
    function('reset', 'Restore the initial keyframe, then settle 0.5 s. Only when requested.'),
]
_FIELDS = {tool['name']: set(tool['parameters']['required']) for tool in TOOLS}


def call_tool(sim, name, arguments):
    if not isinstance(name, str) or name not in _FIELDS:
        raise ValueError('未知工具')
    if not isinstance(arguments, dict) or set(arguments) != _FIELDS[name]:
        raise ValueError(f'{name} 需要参数 {sorted(_FIELDS[name])}')
    return getattr(sim, name)(**arguments)
