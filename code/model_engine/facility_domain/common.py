from release_paths import release_root
import csv
import hashlib
import json
import sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = release_root()
BASE = HERE.parent / 'cost_components'
PROD = ROOT / 'code/models'
COST = HERE.parent / 'delivery_cost'
METHOD = 'GLOBAL_ACCESSIBILITY_REFERENCE_SCALE_RAW_PROXY_ROAD_V6_20260918'
DOCS = ROOT / 'docs'
REGISTRY = ROOT / 'config/transport_files.json'
DEMAND_ROOT = ROOT / 'data/reference_model'
DEMAND = DEMAND_ROOT / 'industrial_facilities.csv'

def sha(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()

def load(path):
    return json.loads(Path(path).read_text())

def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()

def record(path, **extra):
    p = Path(path).resolve()
    return dict(path=str(p), bytes=p.stat().st_size, sha256=sha(p), **extra)

def check(r):
    p = Path(r['path'])
    if p.stat().st_size != r['bytes'] or sha(p) != r['sha256']:
        raise ValueError('DEPENDENCY_HASH_CHANGED:' + str(p))

def write_new(path, value):
    with Path(path).open('x') as f:
        json.dump(value, f, ensure_ascii=False, indent=2, allow_nan=False)

def csv_rows(path):
    with Path(path).open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))

def verify_dependencies():
    from transport_integrity import verify_files
    return verify_files()

def verify_release():
    return verify_dependencies()
