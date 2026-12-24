#!/usr/bin/env python3
"""Replay the sample's already selected c008; reuse existing physics and rendering."""
import argparse
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / 'samples/droid_one_rpl'
sys.path.insert(0, str(ROOT))
os.environ.setdefault('MUJOCO_GL', 'egl')

from ar2s.astra63.checkpoint_contract import load_json as read, local_file
from ar2s.astra63.scene_spec import sha256 as digest, require
from ar2s.astra63.astra_client import write_json as write


def label_fixed_page(text):
    old_title = '<title>CP2-M9 Astra 抓取对齐</title>'
    old_heading = '<h1>CP2-M9：历史驱动的 Astra 场景对齐</h1>'
    if old_title not in text or old_heading not in text:
        raise ValueError('Alignment viewer template changed; review its fixed-replay labeling')
    return (text.replace(old_title, '<title>CP3-M2 · 固定 c008 重放</title>')
            .replace(old_heading, '<h1>CP3-M2：固定 c008 的物理重放</h1><p>复用历史选定的偏移，仅重新执行一次物理回放；本次没有 Astra 调用、候选搜索或新增保留验证。</p>')
            .replace('尝试历史</a>', '本次固定重放记录</a>')
            .replace('锁定后的复查</a>', '验证状态（未新增）</a>'))

def alignment(output):
    from ar2s.astra63.grasp_alignment.experiment import Experiment
    from ar2s.astra63.grasp_alignment.executor import execute
    from ar2s.astra63.grasp_alignment.evaluator import evaluate
    from ar2s.astra63.grasp_alignment.review import Review
    from ar2s.astra63.grasp_alignment_review.selection import accepted
    source = SAMPLE / 'cp2_m9_grasp_alignment'
    for item in read(source/'alignment_package.json')['assets']:
        require(digest(local_file(source, item['path'])) == item['sha256'], 'Changed historical artifact: '+item['path'])
    selected = read(source / 'selected_alignment.json')
    cid = selected['candidate_id']
    if cid != 'c008':
        raise ValueError('The fixed sample recipe expects c008; review the recipe before changing it')
    exp = Experiment()
    require(exp.working['multiplier'] == 0.75, 'The fixed c008 replay requires 0.75 working friction')
    output.mkdir(parents=True)
    history = []
    for name, delta, reuse in [('c000', [0., 0., 0.], True), (cid, selected['translation_world_m'], False)]:
        folder = output / 'candidates' / name
        result = execute(exp, folder, delta, reuse)
        history.append(evaluate(exp, folder, delta, result))
    chosen = history[-1]
    result = {'schema_version': 'ar2s.astra63.fixed_alignment_replay.v1',
              'selected_candidate': cid, 'translation_world_m': selected['translation_world_m'],
              'selection': 'Fixed historical choice, not a new search', 'new_model_calls': 0,
              'physics_rollouts': 1, 'zero_reused': True, 'task_accepted': accepted(chosen),
              'original_selection_sha256': digest(source / 'selected_alignment.json'),
              'original_states_sha256': digest(source / f'candidates/{cid}/cache/states.npz'),
              'replayed_states_sha256': digest(output / f'candidates/{cid}/cache/states.npz')}
    result['states_byte_identical'] = result['original_states_sha256'] == result['replayed_states_sha256']
    write(output / 'alignment_report.json', result)
    write(output / 'search_memory.json', {'mode': 'fixed_replay', 'new_search': False, 'candidates': history})
    write(output / 'validation.json', {'status': 'not_performed', 'note': 'No new holdout validation; fixed replay only'})
    review = Review(exp)
    for candidate in history:
        review.sheet(output / 'candidates' / candidate['id'], candidate['translation_world_m'])
    review.real_sheet(output)
    review.publish(output, history, chosen)
    page = output / 'index.html'
    page.write_text(label_fixed_page(page.read_text()))
    # A reproducibility regression is a failed run, even if rendering completed.
    if not result['states_byte_identical'] or not result['task_accepted']:
        raise ValueError('Fixed c008 replay differs from saved states or fails current task acceptance; inspect the retained report')



if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    output = (ROOT / args.output).resolve()
    require(not output.exists() and not output.is_relative_to(SAMPLE.resolve()),
            'Use a new output directory outside the frozen sample')
    alignment(output)
