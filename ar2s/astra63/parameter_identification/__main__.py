"""CP2-M8: freeze real observations, execute parameter grid, publish comparison, or restore."""
import argparse
from pathlib import Path
from ..pipeline_inputs import PipelineInputs
from ..pipeline_sources import recording, review_sources
from .observations import annotate, finalize, CONFIG
from .bundle import build
from .artifacts import publish, restore_cache, validate


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--inputs', type=Path, help='Experiment inputs.json')
    p.add_argument('--baseline', type=Path)
    p.add_argument('--background', type=Path)
    p.add_argument('--observations', type=Path)
    p.add_argument('--config', type=Path)
    p.add_argument('--publish-from', type=Path)
    g = p.add_mutually_exclusive_group(required=True)
    for action in ('annotate-output', 'finalize-observations', 'output', 'restore-cache', 'validate'):
        g.add_argument('--' + action, type=Path)
    a = p.parse_args()
    if (a.observations or a.publish_from) and not a.output:
        p.error('--observations and --publish-from require --output')
    if a.output and bool(a.observations) == bool(a.publish_from):
        p.error('--output requires exactly one of --observations or --publish-from')
    if a.inputs and (a.baseline or a.background or a.restore_cache or a.validate or a.finalize_observations):
        p.error('--inputs selects baseline and background for annotation, scan or publication only')
    if a.publish_from and (a.baseline or a.config):
        p.error('Publication uses the frozen baseline and config. Use --inputs to check the baseline.')
    if a.finalize_observations:
        return finalize(a.finalize_observations)
    if a.validate:
        return print(validate(a.validate)['status'])
    if a.restore_cache:
        return print('Restored', restore_cache(a.restore_cache), 'M8 files (frozen physics rerun; zero model calls)')

    inputs = PipelineInputs.load(a.inputs) if a.inputs else None
    selected = inputs or PipelineInputs.sample(Path('samples/droid_one_rpl'))
    baseline = a.baseline or selected.baseline
    background = a.background or selected.background
    if a.publish_from:
        return print(publish(a.publish_from, a.output, background, inputs=inputs)['status'])
    if inputs:
        upstream = review_sources(inputs)
        inputs.output(a.annotate_output or a.output, *upstream.cp2_dirs)
    if a.annotate_output:
        prepared, alignment = (inputs.prepared, upstream.alignment) if inputs else recording(baseline)
        return annotate(prepared, alignment, background, a.annotate_output, a.config or CONFIG)
    print(build(baseline, a.observations, a.output, a.config or CONFIG, background_path=background)['status'])


if __name__ == '__main__':
    main()
