#!/usr/bin/env python3
"""Reproduce manuscript figures from the packaged plotting tables."""
from pathlib import Path
import argparse
import subprocess
import sys
import os

FIGURES = ['figure_1', 'figure_2', 'figure_3', 'figure_4', 'figure_5',
           'supplementary_figure_1', 'supplementary_figure_2']

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--figures', nargs='+', choices=FIGURES, default=FIGURES)
    parser.add_argument('--quick', action='store_true', help='Export PDF and preview PNG only.')
    parser.add_argument('--font', help='Installed font family. Default prefers Arial.')
    parser.add_argument('--font-dir', type=Path, help='Optional directory of legally installed TTF files.')
    parser.add_argument('--output-dir', type=Path, help='Output folder, relative to the project or absolute.')
    args = parser.parse_args()
    env = os.environ.copy()
    if args.quick: env['FIGURE_QUICK'] = '1'
    if args.font: env['FIGURE_FONT'] = args.font
    if args.font_dir: env['FIGURE_FONT_DIR'] = str(args.font_dir.expanduser().resolve())
    if args.output_dir: env['FIGURE_OUTPUT_DIR'] = str(args.output_dir)
    here = Path(__file__).resolve().parent
    for name in args.figures:
        print(f'Rendering {name}', flush=True)
        subprocess.run([sys.executable, str(here / (name + '.py'))], env=env, check=True)
    print('Figure exports completed.')

if __name__ == '__main__':
    main()
