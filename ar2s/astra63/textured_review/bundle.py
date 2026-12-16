"""Optional, reproducible appearance review. Never advances dynamics or changes baseline bundles."""
from pathlib import Path
import html
import json
import os
import platform
import shutil
import tempfile
import cv2
import mujoco
import numpy as np
import scipy
from ..astra_client import write_json
from ..checkpoint_contract import load_json, local_file, verify_inventory
from ..replay_inputs import check_reference, reference
from ..replay_review.bundle import load_review, sources
from ..replay_review.page import write_page
from ..replay_review.render import check_video
from ..scene_spec import require, sha256
from .bake import bake_can, read_colored_obj
from .model import build_model
from .render import render_videos

SCHEMA = 'ar2s.astra63.textured_review.v1'
DEFAULT_CONFIG = Path(__file__).with_name('config.json')


def write_colored_page(output, timeline, events, traces, render, run, appearance):
    write_page(output, timeline, events, traces, render, run)
    path = output / 'index.html'
    page = path.read_text().replace('原始场景与物理参数', '原物理参数与保存状态，视觉层接入 CP1 彩色资产')
    page = page.replace('href="replay_review.json"', 'href="textured_review.json"')
    insertion = '<section class="card"><h2>彩色外观：real / 原版 sim / 彩色 sim</h2><p>罐身与罐盖使用 CP1 实拍投影顶点色，经 UV 烘焙接入 MuJoCo；两版使用同一次 M5 状态。碗使用有色 alpha 透明显示近似，不等价于 Blender 透射与折射。</p><p>罐子约 51% 表面积有观测颜色，罐盖约 86%；其余保留原底色。贴图包含实拍光照，旋转后的反光不会随新视角真实变化。没有补造背面标签或真实背景。</p><p><a href="appearance.json">外观来源与限制</a> · <a href="physics_invariants.json">物理不变量检查</a></p>'
    for record in render['comparisons']:
        insertion += '<p>' + html.escape(record['camera']) + '：实拍 / 原统一配色 / CP1 彩色外观；下图为相同像素区域裁剪。</p>'
        for key in ('path', 'can_detail'):
            src = html.escape(record[key], quote=True)
            insertion += f'<a href="{src}" target="_blank"><img src="{src}" style="max-width:100%;display:block" alt="实拍、原版、彩色版对比"></a>'
    insertion += '</section>'
    page = page.replace('<section class="card"><h2>关键画面</h2>', insertion + '<section class="card"><h2>关键画面</h2>')
    path.write_text(page)


def build(review_path, output, config_path=DEFAULT_CONFIG, progress=print):
    review_path, output, config_path = review_path.resolve(), output.resolve(), config_path.resolve()
    require(not output.exists(), 'Output already exists; choose a fresh directory')
    review, events, timeline = load_review(review_path)
    run_path = check_reference(review['sources']['replay_run'], review_path.parent)
    run, execution, diagnostics, scene, payload, replay, original, physics, paths, forbidden = sources(run_path)
    cp1_path = check_reference(scene['sources']['cp1_package'], paths['sim_scene'].parent)
    forbidden += [review_path.parent, cp1_path.parent]
    require(not any(output.is_relative_to(p) for p in forbidden), 'Output inside source bundle')
    cp1 = load_json(cp1_path); verify_inventory(cp1, cp1_path.parent)
    config = load_json(config_path)
    require(config['schema_version'] == 'ar2s.astra63.textured_review_config.v1', 'Unsupported appearance config')
    require(config['offscreen_samples'] == 0, 'Unsupported multisampling setting')
    alpha = config['bowl_preview_alpha']
    require(isinstance(alpha, (int, float)) and 0 < alpha <= 1, 'Invalid bowl preview alpha')
    require(config['can_texture'] == {'width': 1024, 'side_height': 1024, 'cap_size': 512}, 'Unsupported atlas config')
    mesh_sources = {name: local_file(cp1_path.parent, cp1['scenes']['appearance']['meshes'][name]) for name in ('beverage_can', 'receiving_bowl')}
    bowl_v, bowl_c, bowl_f = read_colored_obj(mesh_sources['receiving_bowl'])
    require(np.max(np.ptp(bowl_c, axis=0)) < 1e-8, 'Bowl has varying vertex colors; uniform tint preview cannot preserve them')
    with np.load(local_file(run_path.parent, run['states']), allow_pickle=False) as data:
        states = {k: data[k] for k in data.files}
    catalogue = load_json(local_file(run_path.parent, run['contact_catalogue']))
    render_config = load_json(local_file(review_path.parent, review['config']))
    traces = load_json(local_file(review_path.parent, review['evidence_traces']))
    output.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(prefix='.cp2-colored-', dir=output.parent) as temp:
        work = Path(temp) / 'bundle'; work.mkdir()
        visual = work / 'visual'; visual.mkdir()
        if progress: progress('Baking final CP1 can vertex colors (body, lid, bottom)...')
        bake = bake_can(mesh_sources['beverage_can'], visual, **config['can_texture'])
        # Portable source mesh copy; no added scaling or transform.
        shutil.copyfile(mesh_sources['receiving_bowl'], visual / 'receiving_bowl.obj')
        baseline, model, invariants = build_model(local_file(paths['sim_scene'].parent, scene['scene']), visual,
                                                  visual / 'receiving_bowl.obj', bowl_c[0].tolist(), alpha, config['offscreen_samples'])
        appearance = {'source': reference(cp1_path, output),
                      'source_meshes': {k: reference(v, output) for k, v in mesh_sources.items()},
                      'beverage_can': {'bake': bake, 'cp1_coverage': cp1['appearance']['coverage']['beverage_can'],
                                       'mesh': 'visual/beverage_can.obj', 'texture': 'visual/beverage_can.png'},
                      'receiving_bowl': {'vertices': len(bowl_v), 'triangles': len(bowl_f), 'mesh': 'visual/receiving_bowl.obj',
                                         'tint_srgb': bowl_c[0].tolist(), 'preview_alpha': alpha,
                                         'cp1_material': cp1['appearance']['coverage']['receiving_bowl']['material'],
                                         'interpretation': 'Display-only tinted alpha approximation. Alpha=0.35 is a chosen preview value, not a physical conversion of transmission=0.65; no refraction, Fresnel or recovered background texture.'},
                      'limitations': ['CP1 partial image colors, including baked illumination; unseen surfaces keep base color.',
                                      'Can lid image includes highlights/tab appearance, not recovered relief or metallic BRDF.',
                                      'Dense appearance meshes only; original collision representation remains unchanged.',
                                      'MuJoCo transparency is approximate and can have surface-sorting artifacts; Blender optics are not reproduced.',
                                      'No reconstructed background, independent visual acceptance, or new geometric/physical accuracy claim.']}
        write_json(work / 'appearance_config.json', config)
        write_json(work / 'appearance.json', appearance)
        write_json(work / 'physics_invariants.json', invariants)
        for name in ('config', 'timeline', 'events', 'evidence_traces'):
            shutil.copyfile(local_file(review_path.parent, review[name]), work / (name + '.json'))
        render = render_videos(model, baseline, states, catalogue, payload['cameras'], replay,
                               paths['replay_inputs'].parent, original['time_alignment.json'], timeline, events, work, render_config, progress)
        write_json(work / 'render.json', render)
        write_colored_page(work, timeline, events, traces, render, run, appearance)
        # Rendering must leave original M6, M5 and CP1 assets intact.
        load_review(review_path); verify_inventory(cp1, cp1_path.parent)
        parent = Path(__file__).parent.parent
        files = sorted(parent.glob('*.py')) + sorted(p for directory in ('dynamic_replay', 'replay_review', 'textured_review')
                      for p in (parent / directory).iterdir() if p.suffix in ('.py', '.html', '.json'))
        write_json(work / 'run.json', {'python': platform.python_version(), 'numpy': np.__version__, 'mujoco': mujoco.__version__,
                   'opencv': cv2.__version__, 'scipy': scipy.__version__, 'MUJOCO_GL': os.environ.get('MUJOCO_GL', 'default'),
                   'source_code': {str(p.relative_to(parent)): sha256(p) for p in files}, 'physics_rollouts': 0, 'model_calls': 0,
                   'baseline_policy': 'Replay exact M5 states and original M6 timeline/events; change only visual meshes/materials.'})
        assets = [{'path': str(p.relative_to(work)), 'bytes': p.stat().st_size, 'sha256': sha256(p)} for p in sorted(work.rglob('*')) if p.is_file()]
        manifest = {'schema_version': SCHEMA, 'module': 'CP2-M6 optional colored appearance', 'episode_uuid': review['episode_uuid'],
                    'status': 'colored_review_complete', 'sources': {'baseline_review': reference(review_path, output), 'cp1_package': reference(cp1_path, output)},
                    'assets': assets, 'simulated_task_outcome': events['task_outcome'], 'physical_fidelity_accepted': False,
                    'physics_steps': 0, 'viewer': 'index.html', 'appearance': 'appearance.json', 'physics_invariants': 'physics_invariants.json'}
        write_json(work / 'textured_review.json', manifest)
        load_colored_review(work / 'textured_review.json', verify_sources=False)
        work.rename(output)
    load_colored_review(output / 'textured_review.json')
    return manifest


def load_colored_review(path, verify_sources=True):
    path = path.resolve(); root = path.parent; value = load_json(path)
    require(value['schema_version'] == SCHEMA, 'Unsupported colored review')
    names = [a['path'] for a in value['assets']]
    require(len(names) == len(set(names)), 'Duplicate assets')
    for name in ('config.json', 'appearance_config.json', 'appearance.json', 'physics_invariants.json', 'timeline.json',
                 'events.json', 'evidence_traces.json', 'render.json', 'run.json', 'index.html'):
        require(name in names, 'Missing artifact: ' + name)
    for item in value['assets']:
        p = local_file(root, item['path'])
        require(p.stat().st_size == item['bytes'] and sha256(p) == item['sha256'], 'Changed colored artifact: ' + item['path'])
    render = load_json(root / 'render.json'); timeline = load_json(root / 'timeline.json')
    require(render['physics_steps'] == value['physics_steps'] == 0 and value['physical_fidelity_accepted'] is False, 'Unsupported fidelity claim')
    require(load_json(root / 'physics_invariants.json')['passed'] is True, 'Physics invariance failed')
    for record in render['videos'].values():
        require(record['path'] in names and record['poster'] in names, 'Missing video/poster')
        probe = record['probe']
        check_video(local_file(root, record['path']), len(timeline['frames']), probe['width'], probe['height'], timeline['fps'])
    if verify_sources:
        original = check_reference(value['sources']['baseline_review'], root)
        review, events, old_timeline = load_review(original)
        require(timeline == old_timeline and load_json(root / 'events.json') == events, 'Changed timing or task diagnosis')
        require(value['episode_uuid'] == review['episode_uuid'] and value['simulated_task_outcome'] == events['task_outcome'], 'Changed review identity/outcome')
        scene_path = check_reference(review['sources']['sim_scene'], original.parent)
        scene = load_json(scene_path)
        expected = check_reference(scene['sources']['cp1_package'], scene_path.parent)
        require(check_reference(value['sources']['cp1_package'], root) == expected, 'Appearance from different CP1 package')
        appearance = load_json(root / 'appearance.json')
        require(check_reference(appearance['source'], root) == expected, 'Appearance source mismatch')
        cp1 = load_json(expected); verify_inventory(cp1, expected.parent)
        for name, item in appearance['source_meshes'].items():
            require(check_reference(item, root) == local_file(expected.parent, cp1['scenes']['appearance']['meshes'][name]), 'Appearance mesh mismatch')
    return value


def restore_cache(path):
    path = path.resolve(); root = path.parent; stored = load_json(path)
    require(stored['schema_version'] == SCHEMA, 'Unsupported colored review')
    source = check_reference(stored['sources']['baseline_review'], root)
    with tempfile.TemporaryDirectory(prefix='.cp2-colored-restore-', dir=root.parent) as temp:
        rebuilt = Path(temp) / 'bundle'
        build(source, rebuilt, root / 'appearance_config.json')
        # Relative references differ in the temporary location; rebase to the published bundle.
        appearance = load_json(rebuilt / 'appearance.json')
        appearance['source'] = reference(check_reference(appearance['source'], rebuilt), root)
        appearance['source_meshes'] = {k: reference(check_reference(v, rebuilt), root) for k, v in appearance['source_meshes'].items()}
        write_json(rebuilt / 'appearance.json', appearance)
        copies = []
        for item in stored['assets']:
            p = local_file(rebuilt, item['path'])
            require(p.stat().st_size == item['bytes'] and sha256(p) == item['sha256'], 'Regenerated artifact differs: ' + item['path'])
            relative = Path(item['path']); dest = (root / relative).resolve()
            require(not relative.is_absolute() and '..' not in relative.parts and dest.is_relative_to(root), 'Unsafe restore path')
            if dest.exists():
                require(dest.is_file() and sha256(dest) == item['sha256'], 'Refusing to overwrite changed file')
            else:
                copies.append((p, dest))
        for p, dest in copies:
            dest.parent.mkdir(exist_ok=True, parents=True); shutil.copyfile(p, dest)
    load_colored_review(path)
    return len(copies)
