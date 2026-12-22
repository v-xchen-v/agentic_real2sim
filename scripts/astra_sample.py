#!/usr/bin/env python3
"""Small recipes for the current DROID sample; algorithms stay in ar2s.astra63."""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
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
            if args.command == 'cp2':
                check_cp2_inputs()
                output.mkdir(parents=True)
            else:
                output.parent.mkdir(parents=True, exist_ok=True)
        if args.command == 'cp2':
            cp2(output, lambda module, *params: launch([sys.executable, '-m', 'ar2s.astra63.'+module, *params]))
        else:
            launch([sys.executable, ROOT/'scripts/astra_replay_c008.py', output])
        return 0
    except KeyboardInterrupt:
        return 130
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        print(str(exc), file=sys.stderr)
        return 1


def check_cp2_inputs():
    """Check presence before replay. M1 and M7 still validate the actual contents."""
    def need(path, provider):
        if not path.is_file():
            raise FileNotFoundError(f'Missing {path}. {provider} See docs/pipeline-refactoring/03-workflow.md#r5')

    cp1 = SAMPLE / 'cp1_m6_checkpoint'
    provider = 'Get the matching CP1-M6 package from the sample maintainer or rebuild it from M5.'
    manifest = cp1 / 'scene_package.json'
    need(manifest, provider)
    need(cp1 / 'validation_report.json', provider)
    try:
        for item in json.loads(manifest.read_text())['assets']:
            need(cp1 / item['path'], provider)
    except (KeyError, TypeError, json.JSONDecodeError) as exc:
        raise ValueError(f'Invalid CP1-M6 inventory in {manifest}. {provider}') from exc

    need(SAMPLE / 'cp1_m3_measurements/rectified_stereo.json', 'Restore the CP1-M3 calibration from Git.')
    labels = SAMPLE / 'cp2_m7_static_background/annotations'
    provider = 'Restore the CP2-M7 annotations directory from Git, including the saved replies.'
    for name in ('annotations.json', 'config.json', 'supplemental/supplemental.json'):
        need(labels / name, provider)
    for group in ('ext1', 'ext2', 'supplemental'):
        for name in ('request.json', 'request_transport.json', 'response.json'):
            need(labels / group / name, provider)
        if group != 'supplemental':
            need(labels / group / 'annotations.json', provider)
            need(labels / group / 'images.json', provider)


if __name__ == '__main__':
    raise SystemExit(main())
