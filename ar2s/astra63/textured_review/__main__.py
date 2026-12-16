"""Optional colored replay review from the same M5 states and M6 timing."""
import argparse
from pathlib import Path
from .bundle import build, restore_cache, DEFAULT_CONFIG


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--review', type=Path, default=Path('samples/droid_one_rpl/cp2_m6_replay_review/replay_review.json'))
    parser.add_argument('--config', type=Path, default=DEFAULT_CONFIG)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--output', type=Path)
    group.add_argument('--restore-cache', type=Path)
    args = parser.parse_args()
    if args.restore_cache:
        print(f'Restored {restore_cache(args.restore_cache)} appearance cache files')
    else:
        result = build(args.review, args.output, args.config, lambda s: print(s, flush=True))
        print(result['status'], args.output)


if __name__ == '__main__':
    main()
