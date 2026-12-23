"""Paths selected once per experiment. Keep the CP2 dry run standard-library only."""
from dataclasses import dataclass, fields
import json
from pathlib import Path

SAMPLE = Path(__file__).resolve().parents[2] / 'samples/droid_one_rpl'


@dataclass(frozen=True)
class PipelineInputs:
    root: Path
    cp1_package: Path
    prepared: Path
    stereo: Path
    coarse_annotations: Path
    baseline: Path
    background: Path

    @classmethod
    def load(cls, path):
        root = path.resolve().parent
        data = json.loads(path.read_text())
        names = {field.name for field in fields(cls)} - {'root'}
        if (not isinstance(data, dict) or data.keys() != names
                or not all(isinstance(v, str) and v.strip() for v in data.values())):
            raise ValueError('Expected paths in inputs.json: ' + ', '.join(sorted(names)))
        selection = cls(root, **{k: (root / v).resolve() for k, v in data.items()})
        selection.product(selection.baseline)
        selection.product(selection.background)
        return selection

    @classmethod
    def sample(cls, root):
        return cls(root, root/'cp1_m6_checkpoint/scene_package.json', root/'prepared_episode',
                   root/'cp1_m3_measurements/rectified_stereo.json', root/'cp2_m7_static_background/annotations',
                   root/'cp2_m5_dynamic_replay/replay_run.json',
                   root/'cp2_m7_static_background_fine_masks/background_package.json')

    def product(self, path):
        """Check ownership before following a reference, even if its digest matches."""
        path = path.resolve()
        if self.root not in path.parents or path.is_relative_to(SAMPLE.resolve()):
            raise ValueError(f'Outside experiment {self.root}: {path}')
        return path

    def output(self, path, *other_inputs, building_background=False):
        path = self.product(path)
        if not building_background and path.is_relative_to(self.background.parent):
            raise ValueError('Output inside fine background')
        for folder in (self.cp1_package.parent, self.prepared, self.stereo,
                       self.coarse_annotations, self.baseline.parent, *other_inputs):
            if path.is_relative_to(folder.resolve()):
                raise ValueError(f'Output inside input bundle: {folder}')
        return path
