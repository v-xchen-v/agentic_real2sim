"""Minimal prior candidates for the offline M9 resume tests."""
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

from ar2s.astra63.astra_client import write_json
from ar2s.astra63.checkpoint_contract import load_json


def seed_history(output, rows):
    sample = Path(__file__).resolve().parents[1] / 'samples/droid_one_rpl/cp2_m9_grasp_alignment'
    friction = load_json(sample / 'candidates/c004/override.json')['friction']
    working = {}
    for row in rows:
        folder = output / 'candidates' / row['id']
        folder.mkdir(parents=True)
        write_json(folder / 'evaluation.json', row)
        write_json(folder / 'override.json', dict(translation_world_m=row['translation_world_m'], friction=friction))
        if row['id'] == 'c000':
            (folder / 'cache').mkdir()
            for key in ('states', 'contacts'):
                (folder / 'cache' / f'{key}.npz').write_bytes(key.encode())
                working[key] = {'sha256': sha256(key.encode()).hexdigest()}
    # The R1 comparison also loads the historical implementation, which calls freeze separately.
    return SimpleNamespace(override=friction, working=working, freeze=lambda output: None)
