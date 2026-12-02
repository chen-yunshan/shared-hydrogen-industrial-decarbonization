#!/usr/bin/env python3
"""Build the road-query executable without computing or querying road routes."""
from pathlib import Path
import argparse
import os
import shutil
import subprocess


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cargo', default='cargo', help='Cargo executable from Rust 1.97 or later.')
    parser.add_argument('--offline', action='store_true', help='Use the local Cargo dependency cache.')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    project = root / 'code/road_router'
    target = root / 'build/road_router'
    environment = os.environ.copy()
    environment['CARGO_TARGET_DIR'] = str(target)
    remap = f'--remap-path-prefix={root}=/hydrogen-study'
    if environment.get('CARGO_HOME'):
        remap += f" --remap-path-prefix={environment['CARGO_HOME']}=/cargo-registry"
    environment['RUSTFLAGS'] = (environment.get('RUSTFLAGS', '') + ' ' + remap).strip()
    command = [args.cargo, 'build', '--release', '--locked', '--jobs', '1', '--manifest-path', str(project / 'Cargo.toml')]
    if args.offline:
        command.append('--offline')
    subprocess.run(command, env=environment, check=True)
    source = target / 'release/hydrogen-road-router'
    destination = root / 'bin/hydrogen-road-router'
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)
    print(f'Built {destination.relative_to(root)}')


if __name__ == '__main__':
    main()
