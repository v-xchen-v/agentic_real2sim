"""Pure-Astra native-resolution/crop refinement; separate annotation, build and restore."""
import argparse
from pathlib import Path
from .observations import annotate, CONFIG
from .bundle import build, restore_cache
from .review import review, restore_review_images


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', type=Path, default=Path('samples/droid_one_rpl/cp2_m7_static_background/background_package.json'))
    parser.add_argument('--prepared', type=Path, default=Path('samples/droid_one_rpl/prepared_episode'))
    parser.add_argument('--annotations', type=Path)
    parser.add_argument('--package', type=Path)
    parser.add_argument('--config', type=Path, default=CONFIG)
    parser.add_argument('--workers', type=int, default=2)
    parser.add_argument('--base-url', default='http://127.0.0.1:4142/v1')
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--annotate-output', type=Path); group.add_argument('--output', type=Path); group.add_argument('--restore-cache', type=Path); group.add_argument('--review-output', type=Path)
    args = parser.parse_args()
    if args.annotate_output: annotate(args.baseline, args.prepared, args.annotate_output, args.config, args.base_url, args.workers)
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
