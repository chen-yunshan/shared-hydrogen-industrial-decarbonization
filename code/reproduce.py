#!/usr/bin/env python3
"""Reproduce the manuscript figures and supplementary tables from archived results."""
import argparse
from pathlib import Path
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tables-only', action='store_true')
    parser.add_argument('--full-exports', action='store_true', help='Also export SVG and high-resolution raster files.')
    parser.add_argument('--font', default='Liberation Sans', help='Installed font family. Arial reproduces the manuscript typography.')
    parser.add_argument('--font-dir', type=Path, help='Optional directory of legally installed TTF files.')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    subprocess.run([sys.executable, str(root/'code/reproduce_supplementary_tables.py')], cwd=root, check=True)
    subprocess.run([sys.executable, str(root/'code/check_result_links.py')], cwd=root, check=True)
    if not args.tables_only:
        command = [sys.executable, str(root/'code/figures/render_all.py'), '--font', args.font]
        if args.font_dir:
            command.extend(['--font-dir', str(args.font_dir.expanduser().resolve())])
        if not args.full_exports:
            command.append('--quick')
        subprocess.run(command, cwd=root, check=True)
        check = [sys.executable, str(root/'code/figures/check_outputs.py')]
        if args.full_exports:
            check.append('--require-full-exports')
        subprocess.run(check, cwd=root, check=True)


if __name__ == '__main__':
    main()
