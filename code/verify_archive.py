#!/usr/bin/env python3
"""Verify the files distributed with the reproducibility archive."""
import argparse
import csv
import hashlib
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    manifest = args.manifest or root / 'MANIFEST.csv'
    failures, checked, total = [], 0, 0
    with manifest.open(newline='') as f:
        for row in csv.DictReader(f):
            rel = Path(row['file'])
            if rel.is_absolute() or '..' in rel.parts:
                raise ValueError('Manifest paths must remain within the archive.')
            p = root / rel
            if not p.is_file() or p.is_symlink():
                failures.append({'file': row['file'], 'reason': 'missing file or symbolic link'})
                continue
            h = hashlib.sha256()
            with p.open('rb') as source:
                for chunk in iter(lambda: source.read(8 * 1024 * 1024), b''):
                    h.update(chunk)
            if p.stat().st_size != int(row['bytes']) or h.hexdigest() != row['sha256']:
                failures.append({'file': row['file'], 'reason': 'size or checksum mismatch'})
            checked += 1
            total += p.stat().st_size
    report = {'files_checked': checked, 'bytes_checked': total, 'failures': failures}
    print(json.dumps(report, indent=2))
    raise SystemExit(bool(failures))


if __name__ == '__main__':
    main()
