"""Pure-Astra native-resolution/crop refinement; separate annotation, build and restore."""
import argparse
from pathlib import Path
from ...checkpoint_contract import load_json
from ...pipeline_inputs import PipelineInputs
from ...pipeline_sources import review_sources
from .observations import annotate, CONFIG
from .bundle import build, restore_cache
from .review import review, restore_review_images


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inputs', type=Path, help='Experiment inputs.json')
    parser.add_argument('--baseline', type=Path, help='Coarse M7 background package')
    parser.add_argument('--prepared', type=Path)
    parser.add_argument('--annotations', type=Path)
    parser.add_argument('--package', type=Path)
    parser.add_argument('--config', type=Path)
    parser.add_argument('--workers', type=int, default=2)
    repair = parser.add_mutually_exclusive_group()
    repair.add_argument('--repair-holes', type=int, metavar='MAX_FRAMES',
                       help='Repair saved hole errors only, at most one new call per affected frame')
    repair.add_argument('--mask-repair-budget', type=int, default=0, metavar='N',
                       help='Annotate, then automatically correct rejected holes in up to N frames, once each')
    parser.add_argument('--base-url', default='http://127.0.0.1:4142/v1')
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--annotate-output', type=Path); group.add_argument('--output', type=Path); group.add_argument('--restore-cache', type=Path); group.add_argument('--review-output', type=Path)
    args = parser.parse_args()
    if args.repair_holes is not None and (not args.annotate_output or args.repair_holes < 0):
        parser.error('--repair-holes requires --annotate-output and a nonnegative frame budget')
    if args.mask_repair_budget < 0 or (args.mask_repair_budget and not args.annotate_output):
        parser.error('--mask-repair-budget requires --annotate-output and a nonnegative frame budget')
    if args.inputs:
        if args.prepared or args.restore_cache or args.review_output or args.package:
            parser.error('--inputs selects the prepared videos for fine-mask annotation or build only')
        if bool(args.annotations) != bool(args.output):
            parser.error('Use --annotations with --output only')
        if args.output and args.config and load_json(args.config) != load_json(args.annotations.parent/'config.json'):
            parser.error('--config differs from the frozen fine-mask annotations')
        inputs = PipelineInputs.load(args.inputs)
        args.prepared = inputs.prepared
        args.baseline = args.baseline or inputs.baseline.parent.parent/'m7/background_package.json'
        if args.output and args.output.resolve()/'background_package.json' != inputs.background:
            parser.error('--output must produce the background declared in inputs.json')
        upstream = review_sources(inputs, coarse=args.baseline)
        inputs.output(args.annotate_output or args.output, *upstream.cp2_dirs,
                      building_background=bool(args.output))
    else:
        args.baseline = args.baseline or Path('samples/droid_one_rpl/cp2_m7_static_background/background_package.json')
        args.prepared = args.prepared or Path('samples/droid_one_rpl/prepared_episode')
    if args.annotate_output:
        annotate(args.baseline, args.prepared, args.annotate_output, args.config or CONFIG,
                 args.base_url, args.workers, repair_holes=args.repair_holes, mask_repair_budget=args.mask_repair_budget)
    elif args.restore_cache:
        print('Restored', restore_cache(args.restore_cache), 'fine-mask cache files')
        review_root = args.restore_cache.parent / 'review'
        if (review_root / 'summary.json').exists(): restore_review_images(args.restore_cache.parent, review_root)
    elif args.review_output:
        if args.package is None: parser.error('--review-output requires --package')
        review(args.package, args.review_output, args.base_url)
    else:
        if args.annotations is None: parser.error('--output requires --annotations')
        print(build(args.baseline, args.annotations, args.output)['status'])


if __name__ == '__main__': main()
