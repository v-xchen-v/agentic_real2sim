"""CP2-M8: freeze real observations, execute parameter grid, publish comparison, or restore."""
import argparse
from pathlib import Path
from .observations import annotate,finalize,CONFIG
from .bundle import build
from .artifacts import publish,restore_cache,validate


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--baseline',type=Path,default=Path('samples/droid_one_rpl/cp2_m5_dynamic_replay/replay_run.json'))
    p.add_argument('--background',type=Path,default=Path('samples/droid_one_rpl/cp2_m7_static_background_fine_masks/background_package.json'))
    p.add_argument('--observations',type=Path);p.add_argument('--config',type=Path,default=CONFIG);p.add_argument('--publish-from',type=Path)
    g=p.add_mutually_exclusive_group(required=True);g.add_argument('--annotate-output',type=Path);g.add_argument('--finalize-observations',type=Path);g.add_argument('--output',type=Path);g.add_argument('--restore-cache',type=Path);g.add_argument('--validate',type=Path)
    a=p.parse_args()
    if a.annotate_output:
        r=Path('samples/droid_one_rpl');annotate(r/'prepared_episode',r/'cp2_m1_replay_inputs/time_alignment.json',a.background,a.annotate_output,a.config)
    elif a.finalize_observations:finalize(a.finalize_observations)
    elif a.validate:print(validate(a.validate)['status'])
    elif a.restore_cache:print('Restored',restore_cache(a.restore_cache),'M8 files (frozen physics rerun; zero model calls)')
    elif a.publish_from:print(publish(a.publish_from,a.output,a.background)['status'])
    else:
        if a.observations is None:p.error('--output requires --observations or --publish-from')
        print(build(a.baseline,a.observations,a.output,a.config)['status'])


if __name__=='__main__':main()
