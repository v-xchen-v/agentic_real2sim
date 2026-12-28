"""One offline DROID regression case. Run with the CP2 Python environment."""
import argparse
from dataclasses import dataclass, replace
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))

from ar2s.astra63.checkpoint_contract import load_json as read
from ar2s.astra63.pipeline_inputs import PipelineInputs, SAMPLE
from ar2s.astra63.pipeline_sources import checked
from ar2s.astra63.scene_spec import require
from scripts import astra_pipeline
from scripts.astra_case_checks import evidence_table, measure
from scripts.astra_case_review import write_page


@dataclass(frozen=True)
class Stage:
    key: str
    title: str
    inputs: tuple[Path, ...]
    output: Path
    question: str
    image: Path | None = None
    viewer: Path | None = None


def stages(s, run=None):
    demo = ROOT/'docs/astra-real2sim-demo/assets'
    prep = s/'prepared_episode'
    obs = s/'cp1_m1_observations/manifest.json'
    spec = s/'cp1_m2_scene_spec/scene_spec.json'
    dims = s/'cp1_m3_measurements/measurements.json'
    candidate = s/'cp1_m4_scene/appearance_dense_2mm/scene_candidate.json'
    refine = s/'cp1_m5_refinement/refinement_report.json'
    cp1 = s/'cp1_m6_checkpoint/scene_package.json'
    yield Stage('observations', 'M1 · 选择观测', (prep/'preparation_provenance.json', prep/'trajectory.h5'), obs,
                '两路相机拍到的是同一时刻吗？查看八组实拍，尤其是手开始移动时。', obs.parent/'contact_sheet.jpg')
    yield Stage('scene_spec', 'M2 · 场景理解', (obs, spec.parent/'scene_understanding.json'), spec,
                '检查物体身份。夹爪、背景和台面是否被误选为要重建的物体？', demo/'01_observations.jpg')
    yield Stage('measurements', 'M3 · 尺寸估计', (spec, dims.parent/'inputs.json'), dims,
                '检查单位和尺度依据。透明碗的高度缺少可靠测量，后续只能标为假设。', demo/'02_measurements.jpg')
    yield Stage('modeling', 'M4 · 建模', (dims, candidate.parent/'build_plan.json'), candidate,
                '看罐身和碗口。碗有开口吗？台面有没有穿过物体？', demo/'03_modeling.jpg')
    yield Stage('refinement', 'M5 · 局部修形', (candidate,), refine,
                '对照两个视角的轮廓，检查改善一个视角时另一个是否变差。')
    yield Stage('checkpoint', 'M6 · 导出场景', (refine, refine.parent/'selected/scene_candidate.json'), cp1,
                '查看资产清单和仍未验证的尺寸。技术交付通过后，真实几何仍待验收。')

    def folder(name, archived):
        return run/'cp2'/name if run else s/('cp2_'+archived)

    m1 = folder('m1', 'm1_replay_inputs')/'replay_inputs.json'
    m2 = folder('m2', 'm2_physics_assets')/'physics_assets.json'
    m3 = folder('m3', 'm3_sim_scene')/'sim_scene.json'
    m4 = folder('m4', 'm4_preflight')/'preflight.json'
    m5 = folder('m5', 'm5_dynamic_replay')/'replay_run.json'
    m6 = folder('m6', 'm6_replay_review')/'replay_review.json'
    color = folder('colored', 'm6_textured_review')/'textured_review.json'
    coarse = s/'cp2_m7_static_background'
    labels = coarse/'annotations/annotations.json'
    m7 = folder('m7', 'm7_static_background')/'background_package.json'
    ra = run/'cp2/robot_alignment' if run else s/'regression'
    yield Stage('cp2/m1', 'M1 · 控制时钟', (cp1, prep/'trajectory.h5'), m1,
                '核对跳过的动作行。跳过时应保持上一目标，时间继续前进。')
    yield Stage('cp2/m2', 'M2 · 碰撞资产', (m1, cp1), m2, '碰撞片是否堵住碗口？哪些物理参数仍为假设？',
                viewer=m2.parent/'collision_review.html' if run else None)
    yield Stage('cp2/m3', 'M3 · 装配机器人', (m2, m1, cp1), m3,
                '检查机器人初姿、相机朝向和罐子相对台面的位置。',
                m3.parent/'preview/ext1_sim.png' if run else None, m3.parent/'preview/index.html' if run else None)
    yield Stage('cp2/m4', 'M4 · 回放预检', (m3,), m4, '检查夹爪开闭和静置漂移。数值通过后仍需看轮廓。',
                m4.parent/'alignment/ext1_000094_overlay.png' if run else None, m4.parent/'index.html' if run else None)
    yield Stage('robot_alignment', 'R14 · 机器人投影对齐', (m4, labels),
                ra/'robot_alignment.json' if run else ra/'projections.png',
                'ext2 第 40 帧偏差最大。青色是实拍粗标注，黄色是投影。检查夹爪、线缆与遮挡。',
                ra/'ext2_000040.png' if run else ROOT/'docs/pipeline-refactoring/changes/R14-ext2-000040.jpg',
                ra/'index.html' if run else None)
    yield Stage('cp2/m5', 'M5 · 原动作回放', (m4, m3, m1), m5, '是否跑到原始终点？检查数值警告和接触过程。',
                viewer=m5.parent/'index.html' if run else None)
    yield Stage('cp2/m6', 'M6 · 失败诊断', (m5, m3, m1, m2), m6,
                '看抓取和末帧。原动作会让罐子侧倒，未进碗是这个基线的预期结果。',
                m6.parent/'stills/ext1_000615.png' if run else demo/'04_replay.jpg', m6.parent/'index.html' if run else None)
    yield Stage('cp2/colored', 'M6 · 彩色外观', (m6, cp1), color, '比较着色前后罐子的位置和时序。',
                color.parent/'stills/ext1_appearance_comparison.png' if run else None, color.parent/'index.html' if run else None)
    yield Stage('cp2', 'M7 · 粗背景', (color, dims.parent/'rectified_stereo.json', labels), m7,
                '看台面、透明碗和机械臂经过处，有无残影或错位？',
                m7.parent/'stills/ext1_filled_000242.png' if run else demo/'05_background.jpg',
                m7.parent/'index.html' if run else None)

    # Frozen annotations are tied to the original background, including its versioned manifest.
    fine = s/'cp2_m7_static_background_fine_masks'
    masks = fine/'annotations/annotations.json'
    m8 = s/'cp2_m8_parameter_identification'
    motion = m8/'real_observations/observations.json'
    scan = m8/'identification.json'
    work = m8/'working_friction.json'
    m9 = s/'cp2_m9_grasp_alignment'
    choice = m9/'selected_alignment.json'
    yield Stage('masks', 'M7 · 精细标注', (coarse/'background_package.json',), masks,
                '第 200 帧，左列实拍、右列橙色排除区，上下为 ext1 和 ext2。对照透明碗与夹爪边缘。')
    yield Stage('fine', 'M7 · 精细背景', (coarse/'background_package.json', masks), fine/'background_package.json',
                '对照遮罩变化和背景填充，尤其检查透明边缘与细小缝隙。', demo/'05_background.jpg')
    yield Stage('motion', 'M8 · 运动观测', (fine/'background_package.json', s/'cp2_m1_replay_inputs/time_alignment.json'),
                motion, '青圈为罐顶，黄圈为罐底。对照抓取时和结束时的实拍，罐底被遮挡后是否留空？')
    yield Stage('scan', 'M8 · 摩擦扫描', (s/'cp2_m5_dynamic_replay/replay_run.json', fine/'background_package.json', motion),
                scan, '对比五档拟合损失，是否有多档几乎等价？')
    yield Stage('publish', 'M8 · 工作倍率', (scan, m8/'identification_report.json'), work,
                '检查交给搜索的倍率。它只在本次拟合条件下适用。')
    yield Stage('search', 'M9 · 任务优先选择', (work, m9/'search_history.json'), choice,
                '检查持续夹持、释放和静止入碗。历史 c009 的保留验证不能转给 c008。', demo/'06_feedback.jpg')
    if run:
        yield Stage('fixed', 'M9 · 固定 c008 复演', (work, choice), run/'fixed/alignment_report.json',
                    '对照两路视频的稳定夹持、入碗和释放。此处复用历史输入，没有重新搜索。',
                    run/'fixed/candidates/c008/cache/evidence.jpg', run/'fixed/index.html')


# Match input names explicitly. Old and new pipelines store the same data under different directories.
SOURCES = {
    'cp2/m1': ('cp1_package',),
    'cp2/m2': ('replay_inputs', 'cp1_package'),
    'cp2/m3': ('physics_assets', 'replay_inputs', 'cp1_package'),
    'cp2/m4': ('sim_scene',),
    'robot_alignment': ('preflight', 'annotations'),
    'cp2/m5': ('preflight', 'sim_scene', 'replay_inputs'),
    'cp2/m6': ('replay_run', 'sim_scene', 'replay_inputs', 'physics_assets'),
    'cp2/colored': ('baseline_review', 'cp1_package'),
    'cp2': ('colored_review', 'stereo_calibration'),
    'fine': ('coarse_background',),
    'scan': ('baseline_run', 'background_review'),
}


def check_plan(sample, run, expected):
    # Build the real plan but never dispatch any paid stage.
    root = run or ROOT/'outputs/case-preview'
    inputs = replace(PipelineInputs.sample(sample), root=root, baseline=root/'cp2/m5/replay_run.json',
                     background=root/'fine/background_package.json')
    plan = astra_pipeline.steps(inputs, root/'inputs.json', 'rebuild', 0)
    keys = list(expected)
    planned = keys[keys.index('cp2/m1'):keys.index('search')+1]
    require([name for name, _, _ in plan] == planned, 'Pipeline order differs from case')
    if run:
        progress = read(root/'pipeline.json')
        require(PipelineInputs.load(root/'inputs.json') == inputs, 'Unexpected sample inputs')
        config = progress['config']
        require(config['mode'] == 'rebuild' and config['robot_alignment'] is True
                and config['inputs'] == {k: str(v) for k, v in vars(inputs).items()}, 'Progress belongs to another run')
        require(progress['completed'] == planned[:planned.index('cp2')+1] and progress['current'] is None
                and progress['until'] == 'cp2', 'Expected completed offline CP2 run')


def evaluate(sample=SAMPLE, run=None, out=None):
    baseline = read(sample/'regression/expected.json')
    steps = list(stages(sample, run))
    expected = baseline['stages']
    require([step.key for step in steps] == [k for k in expected if run or k != 'fixed'], 'Unexpected case stages')
    cp2_keys = {k for k in expected if k.startswith('cp2') or k == 'robot_alignment'}
    rows = []
    for step in steps:
        live = bool(run and (step.key in cp2_keys or step.key == 'fixed'))
        row = dict(key=step.key, title=step.title, source='rebuild' if live else 'fixture',
                   expected=expected[step.key], actual={}, errors=[], question=step.question)
        for name, paths in [('inputs', step.inputs), ('output', [step.output]), ('image', [step.image]), ('viewer', [step.viewer])]:
            row[name] = [os.path.relpath(path, ROOT) for path in paths if path]
            for path in paths:
                if path and (not path.is_file() or not path.stat().st_size):
                    row['errors'].append(f'缺少 {name} · {path}')
        try:
            if step.key == 'cp2/m1':
                check_plan(sample, run, expected)
            if step.output.suffix == '.json':
                record = read(step.output)
                if step.key not in ('refinement', 'search', 'fixed'):
                    episode = record['episode']['uuid'] if step.key in ('observations', 'scene_spec') else record['episode_uuid']
                    require(episode == baseline['episode_uuid'], 'Wrong episode')
                # In a rebuilt case identical-looking handoffs from a different run are still wrong.
                for name, source in zip(SOURCES.get(step.key, ()), step.inputs):
                    checked(step.output.parent, record['sources'][name], source)
            preview = out/(step.key+'.jpg') if out and step.key in ('masks', 'motion') else None
            row['actual'] = measure(step.key, sample, step.output, live, preview)
            row['comparison'] = evidence_table(step.key, step.output)
            if preview:
                require(preview.is_file() and preview.stat().st_size, f'Missing review artifact {preview}')
                row['image'] = [os.path.relpath(preview, ROOT)]
            if row['actual'] != row['expected']:
                row['errors'].append('与基线不同')
        except Exception as exc:
            row['errors'].append(f'{type(exc).__name__} · {exc}')
        rows.append(row)
    return rows


def rebuild(run):
    inputs = PipelineInputs.sample(SAMPLE)
    manifest = {k: os.path.relpath(getattr(inputs, k), run)
                for k in ('cp1_package', 'prepared', 'stereo', 'coarse_annotations')}
    manifest.update(baseline='cp2/m5/replay_run.json', background='fine/background_package.json')
    path = run/'inputs.json'
    path.write_text(json.dumps(manifest, indent=2)+'\n')
    for name, command in [('cp2', ['scripts/astra_pipeline.py', '--mode', 'rebuild', '--inputs', path, '--until', 'cp2']),
                          ('fixed', ['scripts/astra_sample.py', 'c008', run/'fixed'])]:
        print(f'{name} → {run/name}.log', flush=True)
        with (run/(name+'.log')).open('w') as log:
            subprocess.run([sys.executable, *command], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=True)


def revision():
    try:
        commit = subprocess.check_output(['git', 'rev-parse', '--short', 'HEAD'], cwd=ROOT,
                                         text=True, stderr=subprocess.DEVNULL).strip()
        dirty = subprocess.check_output(['git', 'status', '--porcelain'], cwd=ROOT)
        return commit + (' + working tree' if dirty else '')
    except (OSError, subprocess.CalledProcessError):
        return 'unknown'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument('--rebuild', action='store_true', help='Also rebuild CP2 and separately replay fixed c008')
    options.add_argument('--inspect', type=Path, help='Recheck a prior --rebuild directory without running physics')
    args = parser.parse_args(argv)
    (ROOT/'outputs').mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix='droid-case-', dir=ROOT/'outputs'))
    run = (ROOT/args.inspect).resolve() if args.inspect else None
    if args.rebuild:
        run = out
    version = revision()
    print('Case:', out, flush=True)
    errors = []
    if args.rebuild:
        try:
            rebuild(run)
        except subprocess.CalledProcessError as exc:
            errors.append(f'{exc} · 查看本次日志')
    rows = evaluate(run=run, out=out)
    for row in rows:
        if row['errors']:
            print(row['key'], *row['errors'], file=sys.stderr)
    report = dict(mode='rebuild' if args.rebuild else 'inspect' if run else 'quick',
                  run=os.path.relpath(run, ROOT) if run else None,
                  check_revision=version, episode=read(SAMPLE/'regression/expected.json')['episode_uuid'],
                  human_review='not_assessed', stages=rows, errors=errors,
                  passed=not errors and not any(r['errors'] for r in rows))
    (out/'result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)+'\n')
    write_page(out, report)
    print('PASS' if report['passed'] else 'FAIL', out/'index.html')
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
