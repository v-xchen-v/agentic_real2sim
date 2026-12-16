"""Run CP2-M5 once, publish its snapshot, or restore its exact cache."""
import argparse
from pathlib import Path

from .bundle import build,DEFAULT_CONFIG,publish_snapshot,restore_cache


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--preflight',type=Path,default=Path('samples/droid_one_rpl/cp2_m4_preflight/preflight.json'))
    parser.add_argument('--config',type=Path,default=DEFAULT_CONFIG)
    parser.add_argument('--publish-from',type=Path,help='Existing replay_run.json to copy; no simulation')
    operation=parser.add_mutually_exclusive_group(required=True)
    operation.add_argument('--output',type=Path);operation.add_argument('--restore-cache',type=Path)
    args=parser.parse_args()
    if args.restore_cache:
        if args.publish_from:parser.error('--publish-from requires --output')
        print(f'Restored {restore_cache(args.restore_cache)} M5 assets');return
    result=publish_snapshot(args.publish_from,args.output) if args.publish_from else build(args.preflight,args.output,args.config,lambda s:print(s,flush=True))
    print(f"CP2-M5: {result['status']}; numerical diagnostics={result['numerical_budget_status']}; {args.output}")
    if not result['baseline_complete']:raise SystemExit(2)


if __name__=='__main__':main()
