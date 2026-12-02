from release_paths import release_root
from collections import OrderedDict
from dataclasses import asdict, replace
import functools, sys
from clone_backend import clone

class RepairedPrimitiveCache:

    def __init__(self, adapter, max_entries=32768):
        self.adapter = adapter
        self.original = adapter.options
        self.entries = OrderedDict()
        self.limit = max_entries
        self.hits = 0
        self.misses = 0

    def __call__(self, inputs):
        from reference_scale_search_v6 import fingerprint
        numeric = tuple(((k, v.hex() if type(v) is float else v) for k, v in asdict(inputs).items() if k != 'route_identity_hash'))
        key = (self.adapter.dependency_hash, numeric)
        if key in self.entries:
            self.hits += 1
            self.entries.move_to_end(key)
            base = self.entries[key]
        else:
            self.misses += 1
            base = self.original(replace(inputs, route_identity_hash='0' * 64))
            self.entries[key] = base
            while len(self.entries) > self.limit:
                self.entries.popitem(last=False)
        result = clone(base)
        original_key = 'NATIVE-' + fingerprint({'inputs': asdict(inputs), 'dependencies': self.adapter.base.dependency_hash, 'heat_case': 'ELECTRIC', 'fuel': 'SOURCE_NATIVE', 'WACC': 0.076})
        repaired_key = 'REPAIRED-' + fingerprint({'original_key': original_key, 'dependencies': self.adapter.dependency_hash})
        result['inputs'] = asdict(inputs)
        result['native_input_key'] = repaired_key
        result['native_predecessor_input_key'] = original_key
        for option in result['options']:
            if option['status'] != 'cost_method_unresolved':
                option['option_key'] = repaired_key + ':' + option['option_id']
        return result

def install(raw, max_entries=32768):
    caches = []
    for a in (raw.sea.native, raw.carrier.native):
        c = RepairedPrimitiveCache(a, max_entries)
        a.options = c
        caches.append(c)
    return caches
