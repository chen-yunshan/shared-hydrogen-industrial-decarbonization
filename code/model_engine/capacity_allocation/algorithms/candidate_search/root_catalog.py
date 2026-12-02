from release_paths import release_root
from collections import OrderedDict
from readiness import load
from packed_store import PackedAtomStore
from controls import digest

class RootCatalog:

    def __init__(self, path, scenario, boundary, *, cache_chunks=4):
        self.path = path
        self.binding = load(path / 'registration.json')
        self.store = PackedAtomStore(path / 'atoms', self.binding)
        if scenario not in self.binding['scenarios'] or boundary not in self.binding['boundaries']:
            raise ValueError('ROOT_CATALOG_SCOPE')
        self.scenario = scenario
        self.boundary = boundary
        self.cache = OrderedDict()
        self.cache_chunks = cache_chunks
        self.jids = self.binding['demand_ids']
        self.sids = self.binding['supply_ids']
        self.block = {j: n // 128 for n, j in enumerate(self.jids)}
        self.hits = self.misses = 0

    def chunk(self, sid, block):
        ids = self.jids[block * 128:(block + 1) * 128]
        key = 'ROOTCHUNK_' + digest((self.scenario, self.boundary, sid, ids))
        if key in self.cache:
            self.hits += 1
            self.cache.move_to_end(key)
            return self.cache[key]
        value = self.store.read(key)
        if value is None:
            raise ValueError('MISSING_CERTIFIED_ROOT_CHECKPOINT')
        if value['scenario'] != self.scenario or value['boundary'] != self.boundary or value['supply_id'] != sid:
            raise ValueError('ROOT_CHECKPOINT_SCOPE')
        rows = {r['demand_id']: r for r in value['rows']}
        if sorted(rows) != ids:
            raise ValueError('ROOT_CHECKPOINT_ENDPOINT_COVERAGE')
        self.misses += 1
        self.cache[key] = rows
        while len(self.cache) > self.cache_chunks:
            self.cache.popitem(last=False)
        return rows

    def __getitem__(self, unit):
        i, j, *branch = unit
        r = self.chunk(i, self.block[j])[j]
        found = [x['certificate'] for x in r['certificates'] if x['branch'] == branch]
        if len(found) != 1:
            raise KeyError(unit)
        return found[0]

    def iter_groups(self):
        for i in self.sids:
            for block in range((len(self.jids) + 127) // 128):
                for j, r in sorted(self.chunk(i, block).items()):
                    if r['certificates']:
                        yield ((i, j), [((i, j, *x['branch']), x['certificate']) for x in r['certificates']])

    def __iter__(self):
        for pair, rows in self.iter_groups():
            for u, c in rows:
                yield u

    def source_domain(self):
        result = {i: dict(physical_eligible_leaves=0, unresolved_count=0) for i in self.sids}
        for i in self.sids:
            for block in range((len(self.jids) + 127) // 128):
                result[i]['physical_eligible_leaves'] += sum((r['logical'] - r['unreachable'] for r in self.chunk(i, block).values()))
        return result
