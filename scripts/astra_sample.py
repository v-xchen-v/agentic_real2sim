#!/usr/bin/env python3
"""Small recipes for the current DROID sample; algorithms stay in ar2s.astra63."""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import shlex
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / 'samples/droid_one_rpl'


def cp2(output, run):
    """Each command reads the previous command's new output. No model calls."""
    run('replay_inputs', '--cp1-package', SAMPLE/'cp1_m6_checkpoint/scene_package.json',
        '--prepared', SAMPLE/'prepared_episode', '--output', output/'m1')
    run('physics_assets', '--replay-inputs', output/'m1/replay_inputs.json', '--output', output/'m2')
    run('sim_scene', '--physics-assets', output/'m2/physics_assets.json', '--output', output/'m3')
    run('preflight', '--scene', output/'m3/sim_scene.json', '--output', output/'m4')
    run('dynamic_replay', '--preflight', output/'m4/preflight.json', '--output', output/'m5')
    run('replay_review', '--replay-run', output/'m5/replay_run.json', '--output', output/'m6')
    run('textured_review', '--review', output/'m6/replay_review.json', '--output', output/'colored')
    run('static_background', '--colored-review', output/'colored/textured_review.json',
        '--annotations', SAMPLE/'cp2_m7_static_background/annotations/annotations.json',
        '--supplemental-masks', SAMPLE/'cp2_m7_static_background/annotations/supplemental/supplemental.json',
        '--prepared', SAMPLE/'prepared_episode',
        '--stereo', SAMPLE/'cp1_m3_measurements/rectified_stereo.json', '--output', output/'m7')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    for name, help_text in [('cp2', 'Rebuild the CP2 baseline through coarse static background'),
                            ('c008', 'Replay the fixed c008 translation, without a new search')]:
        p = commands.add_parser(name, help=help_text)
        p.add_argument('output', type=Path, help='New directory; relative paths are relative to the repo')
        p.add_argument('--dry-run', action='store_true', help='Print commands without running or creating files')
    p = commands.add_parser('view', help='Serve a result folder or the original cp1/cp2/cp3/demo viewer')
    p.add_argument('folder', nargs='?', default='cp3')
    p.add_argument('--port', type=int, default=8780)
    args = parser.parse_args(argv)
    try:
        if args.command == 'view':
            aliases = {'cp1': SAMPLE/'cp1_m6_checkpoint/viewer',
                       'cp2': SAMPLE/'cp2_m7_static_background_fine_masks',
                       'cp3': SAMPLE/'cp2_m9_grasp_alignment', 'demo': ROOT/'docs/astra-real2sim-demo'}
            folder = aliases.get(args.folder, ROOT/args.folder).resolve()
            if not (folder/'index.html').is_file():
                raise ValueError(f'Missing viewer: {folder}/index.html')
            with ThreadingHTTPServer(('127.0.0.1', args.port), partial(SimpleHTTPRequestHandler, directory=str(folder))) as server:
                print(f'http://127.0.0.1:{server.server_port}/', flush=True)
                server.serve_forever()
            return 0
        output = (ROOT/args.output).resolve()
        if output.exists() or output.is_relative_to(SAMPLE.resolve()):
            raise ValueError('Choose a new directory outside samples/droid_one_rpl')
        env = dict(os.environ)
        env.setdefault('MUJOCO_GL', 'egl')
        env['PYTHONUNBUFFERED'] = '1'

        def launch(command):
            command = [str(a) for a in command]
            print(shlex.join(command), flush=True)
            if not args.dry_run:
                subprocess.run(command, cwd=ROOT, env=env, check=True)

        if not args.dry_run:
            output.parent.mkdir(parents=True, exist_ok=True)
        if args.command == 'cp2':
            if not args.dry_run:
                output.mkdir()
            cp2(output, lambda module, *params: launch([sys.executable, '-m', 'ar2s.astra63.'+module, *params]))
        else:
            launch([sys.executable, ROOT/'scripts/astra_replay_c008.py', output])
        return 0
    except KeyboardInterrupt:
        return 130
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
