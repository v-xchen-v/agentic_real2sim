"""CP2-M7 static background: explicit annotation, deterministic build, or offline restoration."""
import argparse
from pathlib import Path
from .observations import annotate,DEFAULT_CONFIG
from .bundle import build,restore_cache


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--config',type=Path,default=DEFAULT_CONFIG)
    p.add_argument('--colored-review',type=Path,default=Path('samples/droid_one_rpl/cp2_m6_textured_review/textured_review.json'))
    p.add_argument('--prepared',type=Path,default=Path('samples/droid_one_rpl/prepared_episode'))
    p.add_argument('--stereo',type=Path,default=Path('samples/droid_one_rpl/cp1_m3_measurements/rectified_stereo.json'))
    p.add_argument('--annotations',type=Path)
    p.add_argument('--supplemental-masks',type=Path)
    p.add_argument('--base-url',default='http://127.0.0.1:4142/v1');p.add_argument('--model',default='gpt-6.3-astra')
    group=p.add_mutually_exclusive_group(required=True);group.add_argument('--annotate-output',type=Path);group.add_argument('--output',type=Path);group.add_argument('--restore-cache',type=Path)
    a=p.parse_args()
    if a.annotate_output:annotate(a.prepared,a.stereo,a.annotate_output,a.config,a.base_url,a.model)
    elif a.restore_cache:print('Restored',restore_cache(a.restore_cache),'M7 cache files')
    else:
        if a.annotations is None:p.error('--output requires --annotations')
        result=build(a.colored_review,a.annotations,a.stereo,a.output,a.config,lambda s:print(s,flush=True),supplemental_path=a.supplemental_masks)
        print(result['status'],a.output)


if __name__=='__main__':main()
