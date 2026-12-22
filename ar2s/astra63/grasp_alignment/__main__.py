from pathlib import Path
import argparse
from .experiment import DEFAULT_OUTPUT
from .search import run
parser=argparse.ArgumentParser(description='Run/resume bounded history-aware Astra alignment')
parser.add_argument('--output',type=Path,default=DEFAULT_OUTPUT)
parser.add_argument('--m8', type=Path, help='Published M8 directory containing working_friction.json')
args=parser.parse_args()
run(args.output, m8=args.m8)
