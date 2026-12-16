"""Build CP2-M6 videos and event review from an existing M5 replay."""
import argparse
from pathlib import Path
from .bundle import build,restore_cache,publish_snapshot,DEFAULT_CONFIG


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--replay-run',type=Path,default=Path('samples/droid_one_rpl/cp2_m5_dynamic_replay/replay_run.json'))
    parser.add_argument('--config',type=Path,default=DEFAULT_CONFIG)
    parser.add_argument('--publish-from',type=Path,help='Copy an existing review bundle without rendering')
    group=parser.add_mutually_exclusive_group(required=True);group.add_argument('--output',type=Path);group.add_argument('--restore-cache',type=Path)
    args=parser.parse_args()
    if args.restore_cache:
        if args.publish_from:parser.error('--publish-from requires --output')
        print(f'Restored {restore_cache(args.restore_cache)} review cache files');return
    result=publish_snapshot(args.publish_from,args.output) if args.publish_from else build(args.replay_run,args.output,args.config,lambda s:print(s,flush=True))
    print(f"CP2-M6: {result['status']}; {result['simulated_task_outcome']}; {args.output}")


if __name__=='__main__':main()
