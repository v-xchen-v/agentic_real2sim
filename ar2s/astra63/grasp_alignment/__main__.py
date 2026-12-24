from pathlib import Path
import argparse
from ..pipeline_inputs import PipelineInputs
from .experiment import DEFAULT_OUTPUT
from .search import run
parser=argparse.ArgumentParser(description='Run/resume bounded history-aware Astra alignment')
parser.add_argument('--output',type=Path,default=DEFAULT_OUTPUT)
parser.add_argument('--inputs', type=Path, help='Experiment inputs.json')
parser.add_argument('--m8', type=Path, help='Published M8 directory containing working_friction.json')
parser.add_argument('--friction-sweep', type=int, default=0, metavar='N',
                    help='After an unsuccessful search, try up to N alternative M8 multipliers at one fixed translation')
args=parser.parse_args()
if args.inputs and (not args.m8 or args.output == DEFAULT_OUTPUT):
    parser.error('--inputs requires --m8 and a separate --output')
if args.friction_sweep < 0 or (args.friction_sweep and args.output == DEFAULT_OUTPUT):
    parser.error('--friction-sweep needs a nonnegative budget and a separate --output')
run(args.output, m8=args.m8, inputs=PipelineInputs.load(args.inputs) if args.inputs else None,
    friction_sweep=args.friction_sweep)
