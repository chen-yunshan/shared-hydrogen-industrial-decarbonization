from release_paths import release_root
from pathlib import Path
import hashlib, json, math
import numpy as np
from native_transport_adapter_v6 import OPTIONS
LAYOUT = tuple(((mode.split('_')[0], vessel) for mode in ('LH2_SEA_CHAIN', 'LOHC_SEA_CHAIN', 'NH3_SEA_CHAIN') for vessel in sorted(OPTIONS[mode])))
SCALES = (10000000, 30000000, 100000000)

def sha(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()

class CoreBoundTable:

    def __init__(self, directory, *, expected_raw_dependency_hash):
        self.directory = Path(directory)
        self.metadata = json.loads((self.directory / 'metadata.json').read_text())
        if self.metadata['layout'] != [list(x) for x in LAYOUT] or tuple(self.metadata['scales']) != SCALES:
            raise ValueError('CORE_TABLE_LAYOUT')
        if self.metadata['raw_dependency_hash'] != expected_raw_dependency_hash:
            compatibility = json.loads((release_root() / 'config/reference_array_compatibility.json').read_text())
            binding = {
                'runtime_raw_dependency_hash': expected_raw_dependency_hash,
                'archived_raw_dependency_hash': self.metadata['raw_dependency_hash'],
                'table_identity_sha256': self.metadata['table_identity_sha256'],
                'files': self.metadata['files'],
            }
            if binding != compatibility['binding']:
                raise ValueError('CORE_TABLE_RAW_DEPENDENCY')
        for name in ('annual_core_cost.npy', 'upstream_floor.npy'):
            if sha(self.directory / name) != self.metadata['files'][name]:
                raise ValueError('CORE_TABLE_HASH:' + name)
        self.cost = np.load(self.directory / 'annual_core_cost.npy', mmap_mode='r')
        self.upstream = np.load(self.directory / 'upstream_floor.npy', mmap_mode='r')
        self.ports = tuple(self.metadata['ports'])
        self.port_index = {p: i for i, p in enumerate(self.ports)}
        self.option_index = {x: i for i, x in enumerate(LAYOUT)}
        self.scale_index = {q: i for i, q in enumerate(SCALES)}
        expected = (len(SCALES), len(self.ports), len(self.ports), len(LAYOUT))
        if self.cost.shape != expected or self.upstream.shape != expected:
            raise ValueError('CORE_TABLE_SHAPE')
        self.hits = 0

    def vessel_pair(self, carrier, q, origin, destination, vessel, cp, indicator):
        try:
            qi = self.scale_index[int(q)]
            i = self.port_index[origin]
            j = self.port_index[destination]
            k = self.option_index[carrier, vessel]
        except KeyError as exc:
            raise ValueError('CORE_TABLE_KEY') from exc
        cost = float(self.cost[qi, i, j, k])
        up = float(self.upstream[qi, i, j, k])
        self.hits += 1
        if not math.isfinite(cost) or not math.isfinite(up):
            return {'status': 'UNRESOLVED_BOUND', 'lower_bound': 0.0}
        lower = cost / float(q) if indicator == 'I3' else cost / float(q) + float(cp) * up / float(q)
        return {'status': 'PASS_ADMISSIBLE_RELAXED_ACCESS_CORE_TABLE', 'lower_bound': lower, 'annual_core_cost': cost, 'upstream_floor': up, 'carrier': carrier, 'vessel': vessel, 'q': q, 'origin_port': origin, 'destination_port': destination, 'indicator': indicator}

    def cache_stats(self):
        return {'backend': 'MMAP_EXACT_CORE_TABLE', 'hits': self.hits, 'bytes': self.cost.nbytes + self.upstream.nbytes, 'table_sha256': self.metadata['table_identity_sha256']}
