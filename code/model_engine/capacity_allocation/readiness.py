from release_paths import release_root
from pathlib import Path
import csv, hashlib, json, os, sys, time, resource
from datetime import datetime, timezone

def sha(p):
    with Path(p).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()

def load(p):
    return json.loads(Path(p).read_text())

def save(p, obj):
    with Path(p).open('x') as f:
        json.dump(obj, f, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
        f.write('\n')
        f.flush()
        os.fsync(f.fileno())

def record(p):
    p = Path(p).resolve()
    return dict(path=str(p), bytes=p.stat().st_size, sha256=sha(p))

def host():
    mem = {l.split(':')[0]: int(l.split()[1]) * 1024 for l in Path('/proc/meminfo').read_text().splitlines() if len(l.split()) == 3}
    stat = {l.split(':')[0]: int(l.split()[1]) * 1024 for l in Path('/proc/self/status').read_text().splitlines() if l.startswith(('VmRSS:', 'VmSwap:', 'VmHWM:'))}
    v = os.statvfs(ROOT)
    return dict(available_bytes=mem['MemAvailable'], total_bytes=mem['MemTotal'], system_swap_used_bytes=mem['SwapTotal'] - mem['SwapFree'], task=stat, disk_free_bytes=v.f_bavail * v.f_frsize, psi=Path('/proc/pressure/memory').read_text())
HERE = Path(__file__).resolve().parent
ROOT = release_root()
PACK = HERE.parent
T3 = PACK / 'conditional_allocation'
REF = ROOT / 'data/reference_model'
E1 = PACK / 'facility_domain'

def initialize():
    from allocation_model import initialize
    return initialize()
