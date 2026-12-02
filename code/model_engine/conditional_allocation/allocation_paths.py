from pathlib import Path
import hashlib
import json
HERE = Path(__file__).resolve().parent
T2 = HERE.parent / 'actual_delivery'

def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()
V2 = HERE

def save(p, data):
    with Path(p).open('x', encoding='utf8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write('\n')
