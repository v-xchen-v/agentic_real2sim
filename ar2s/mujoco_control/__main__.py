"""Start the local MuJoCo console. Only --model enables agent requests."""
import argparse
from pathlib import Path

from .agent import MAX_CALLS
from .render import Viewer, find_background
from .simulation import Simulation
from .web import Console, Server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scene', type=Path, required=True,
                        help='Experiment folder, scene.mjb, scene.xml, sim_scene.json or alignment_package.json')
    parser.add_argument('--background', default='auto', help='auto, off or path to an M7 background_package.json')
    parser.add_argument('--port', type=int, default=35556)
    parser.add_argument('--model', help='Enable GPT tasks for this model, e.g. gpt-6.3-astra')
    parser.add_argument('--base-url', default='http://127.0.0.1:4142/v1', help='Responses API base URL')
    parser.add_argument('--vision', action='store_true', help='Include a current rendered image in every GPT turn')
    parser.add_argument('--max-calls', type=int, default=MAX_CALLS,
                        help=f'Model requests per task (1–{MAX_CALLS}, default {MAX_CALLS})')
    args = parser.parse_args()
    if not 1 <= args.max_calls <= MAX_CALLS or not 0 <= args.port <= 65535:
        parser.error(f'Expected 1–{MAX_CALLS} calls and port 0–65535')
    if args.vision and not args.model:
        parser.error('--vision requires --model')
    background = (find_background(args.scene) if args.background == 'auto'
                  else None if args.background == 'off' else Path(args.background))
    sim = Simulation(args.scene)
    print('Scene:', sim.path, '\nBackground:', background or 'off', flush=True)
    app = Console(sim, Viewer(sim, background), model=args.model, base_url=args.base_url,
                  vision=args.vision, max_calls=args.max_calls)
    try:
        with Server(app, args.port) as server:
            print(f'http://127.0.0.1:{server.server_port}/', flush=True)
            server.serve_forever(poll_interval=.1)
    except KeyboardInterrupt:
        pass
    finally:
        app.close()


if __name__ == '__main__':
    main()
