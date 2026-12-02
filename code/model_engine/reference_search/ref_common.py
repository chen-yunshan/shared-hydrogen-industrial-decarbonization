from release_paths import release_root
import hashlib, json, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = release_root()
E1 = HERE.parent / 'facility_domain'
FRONT = HERE.parent / 'production'
T2 = ROOT / 'data/reference_model'
RUN2 = T2
for d in (E1, FRONT):
    sys.path.append(str(d))
sys.dont_write_bytecode = True
import common as old
import bootstrap
sha, load, digest, record, check = (old.sha, old.load, old.digest, old.record, old.check)
RELEASE = 'STAGE1_REFERENCE_RESOURCE_V1_20260922'

def write(p, v):
    with Path(p).open('x', encoding='utf-8') as f:
        json.dump(v, f, ensure_ascii=False, indent=2, allow_nan=False)

def code_hashes():
    return {p.name: sha(p) for p in sorted(HERE.glob('*.py'))}

def verify_inputs():
    from transport_integrity import verify_files
    return verify_files()

class FrozenProduction:

    def __init__(self, path=None):
        from types import SimpleNamespace
        path = Path(path) if path is not None else ROOT / 'data/reference_model/production_evidence.json'
        b = load(path)
        self.outputs = {(r['kernel_output']['supply_id'], r['kernel_output']['scenario']): r['kernel_output'] for r in b['production_evidence']}
        records = {(r['input']['source_id'], r['input']['scenario']): r['input'] for r in b['production_evidence']}
        from reference_scale_search_v6 import fingerprint
        self.inputs = SimpleNamespace(records=records, catalog_hash=b['production_identity']['input_catalog_sha256'])
        if fingerprint([records[k] for k in sorted(records)]) != self.inputs.catalog_hash:
            raise ValueError('PRODUCTION_CATALOG_BINDING')
        self.identity = dict(production_identity=b['production_identity'], bundle_sha256=sha(path))
        self.identity_hash = fingerprint(self.identity)
        self.lookups = 0

    def evaluate(self, sid, sc):
        from copy import deepcopy
        self.lookups += 1
        return deepcopy(self.outputs[sid, sc])
