"""Minimal prior candidates for the offline M9 resume tests."""
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

from ar2s.astra63.astra_client import write_json
from ar2s.astra63.checkpoint_contract import load_json


def patience_history(sample):
    """Give c001 a better fit so c002 and c003 really are two non-improvements."""
    memory = load_json(sample / 'calls/003/memory.json')
    first = memory['candidates'][1]
    first['fit_loss'] = first['fit_components']['fit']['loss'] = 2.0
    return dict(candidates=memory['candidates'], attempts=memory['attempts'], calls=3, stale=2)


def seed_scene(folder):
    model = folder / 'cache/scene.mjb'
    model.parent.mkdir(exist_ok=True)
    model.write_bytes(b'primary scene')
    write_json(folder / 'run.json', dict(model_sha256=sha256(model.read_bytes()).hexdigest()))


def seed_history(output, rows):
    sample = Path(__file__).resolve().parents[1] / 'samples/droid_one_rpl/cp2_m9_grasp_alignment'
    friction = load_json(sample / 'candidates/c004/override.json')['friction']
    working = {}
    for row in rows:
        folder = output / 'candidates' / row['id']
        folder.mkdir(parents=True)
        write_json(folder / 'evaluation.json', row)
        write_json(folder / 'override.json', dict(translation_world_m=row['translation_world_m'], friction=friction))
        seed_scene(folder)
        if row['id'] == 'c000':
            for key in ('states', 'contacts'):
                (folder / 'cache' / f'{key}.npz').write_bytes(key.encode())
                working[key] = {'sha256': sha256(key.encode()).hexdigest()}
    # The R1 comparison also loads the historical implementation, which calls freeze separately.
    return SimpleNamespace(override=friction, working=working, freeze=lambda output: None)
