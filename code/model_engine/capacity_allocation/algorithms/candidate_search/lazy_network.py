from release_paths import release_root
from collections import defaultdict, OrderedDict
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
from multiprocessing import get_context
import time, math
from controls import digest
from fine_master import validate_unit
from root_catalog import RootCatalog
from stream_master import run as master
import benchmark as shared

def init_worker():
    shared.init()
    from fused_price import install
    install(shared.STATE[2])

def evaluate_job(job):
    kind, scenario, boundary, i, items = job
    d, p, a, sea, bounds = shared.STATE
    from flat_compact import FlatCompactIndex
    start = time.monotonic()
    cpu = time.process_time()
    rows = []
    if kind == 'LAND':
        for j in items:
            idx = FlatCompactIndex(d, p, a, sea, i, j, scenario, boundary, bounds=bounds, seconds=600)
            cc = idx.land_columns()
            keys = [c['key'] for c in cc]
            rows.append(dict(pair=[i, j], columns=cc, requests={k: idx.requests[k] for k in keys}, prices={k: idx.prices[k] for k in keys}))
    else:
        j, branches = items
        idx = FlatCompactIndex(d, p, a, sea, i, j, scenario, boundary, bounds=bounds, seconds=600)
        for branch in branches:
            value = idx.price_branch(tuple(branch))
            keys = [c['key'] for c in value['columns']]
            rows.append(dict(pair=[i, j], branch=branch, value=value, requests={k: idx.requests[k] for k in keys}, prices={k: idx.prices[k] for k in keys}))
    return dict(kind=kind, scenario=scenario, boundary=boundary, rows=rows, wall_seconds=time.monotonic() - start, cpu_seconds=time.process_time() - cpu)

class ScopeCatalog:

    def __init__(self, root, S, D):
        self.root = root
        self.S = S
        self.D = D

    def __getitem__(self, u):
        if u[0] not in self.S or u[1] not in self.D:
            raise KeyError(u)
        return self.root[u]

    def iter_groups(self):
        for i in sorted(self.S):
            for j in sorted(self.D):
                row = self.root.chunk(i, self.root.block[j])[j]
                if row['certificates']:
                    yield ((i, j), [((i, j, *c['branch']), c['certificate']) for c in row['certificates']])

    def source_domain(self):
        result = {i: dict(physical_eligible_leaves=0, unresolved_count=0) for i in self.S}
        for i in sorted(self.S):
            for j in sorted(self.D):
                row = self.root.chunk(i, self.root.block[j])[j]
                result[i]['physical_eligible_leaves'] += row['logical'] - row['unreachable']
        return result

class LazyNetwork:

    def __init__(self, root_path, scenario, boundary, S, D, store, *, workers=8, guard=lambda **kw: None):
        self.S = S
        self.D = D
        self.scenario = scenario
        self.boundary = boundary
        self.store = store
        self.guard = guard
        self.catalog = ScopeCatalog(RootCatalog(root_path, scenario, boundary), S, D)
        self.pool = ProcessPoolExecutor(max_workers=workers, mp_context=get_context('spawn'), initializer=init_worker)
        self.workers = workers
        self.land = []
        self.land_refs = {}
        self.branch_refs = {}
        self.real = {}
        self.metrics = []
        self.hot = OrderedDict()
        self.column_ref = {}
        self.reused = 0
        self.created = 0

    def close(self):
        self.pool.shutdown(wait=True)

    def fetch(self, key):
        if key in self.hot:
            self.hot.move_to_end(key)
            return self.hot[key]
        v = self.store.read(key)
        if v is None:
            raise ValueError('MISSING_LAZY_ATOM')
        self.hot[key] = v
        while len(self.hot) > 8:
            self.hot.popitem(last=False)
        return v

    def collect(self, jobs):
        jobs = iter(jobs)
        futures = {}

        def fill():
            while len(futures) < 2 * self.workers:
                try:
                    key, job = next(jobs)
                except StopIteration:
                    return
                old = self.store.read(key)
                if old is not None:
                    self.reused += 1
                    accept(key, old)
                    continue
                futures[self.pool.submit(evaluate_job, job)] = key

        def accept(key, v):
            self.metrics.append(dict(key=key, kind=v['kind'], cpu_seconds=v['cpu_seconds'], wall_seconds=v['wall_seconds']))
            for row in v['rows']:
                if v['kind'] == 'LAND':
                    pair = tuple(row['pair'])
                    self.land_refs[pair] = key
                    self.land.extend(row['columns'])
                    cc = row['columns']
                else:
                    u = tuple(row['pair']) + tuple(row['branch'])
                    cc = row['value']['columns']
                    validate_unit(u, self.catalog[u], cc)
                    if u in self.real and self.real[u] != cc:
                        raise ValueError('SHARED_BRANCH_FIELD_CONFLICT')
                    self.branch_refs[u] = key
                    self.real[u] = cc
                for c in cc:
                    if c['key'] in self.column_ref and self.column_ref[c['key']] != key:
                        raise ValueError('CANDIDATE_STABLE_KEY_COLLISION')
                    self.column_ref[c['key']] = key
        fill()
        while futures:
            ready, _ = wait(futures, timeout=0.5, return_when=FIRST_COMPLETED)
            self.guard()
            for f in ready:
                key = futures.pop(f)
                v = f.result()
                self.store.commit(key, v)
                self.created += 1
                accept(key, v)
                self.guard(atomic_boundary=True)
            fill()

    def prepare_land(self):
        ids = sorted(self.D)
        jobs = []
        for i in sorted(self.S):
            for offset in range(0, len(ids), 32):
                job = ('LAND', self.scenario, self.boundary, i, ids[offset:offset + 32])
                jobs.append(('LAND_' + digest(job), job))
        self.collect(jobs)
        self.land.sort(key=lambda c: c['key'])
        if set(self.land_refs) != {(i, j) for i in self.S for j in self.D}:
            raise ValueError('LAND_OD_COVERAGE')

    def prefetch(self, units):
        grouped = defaultdict(list)
        for u in sorted(set(units)):
            if u not in self.real:
                grouped[u[:2]].append(list(u[2:]))
        jobs = []
        for (i, j), branches in sorted(grouped.items()):
            for b in branches:
                job = ('BRANCH', self.scenario, self.boundary, i, (j, [b]))
                jobs.append(('BRANCH_' + digest(job), job))
        self.collect(jobs)

    def __call__(self, u):
        if u not in self.real:
            self.prefetch([u])
        return self.real[u]

    def solve(self, receipt=lambda x: None):
        return master(self.S, self.D, self.land, self.catalog, self, initial=self.real, guard=self.guard, receipt=receipt)

    def components(self, k):
        atom = self.fetch(self.column_ref[k])
        matches = [r for r in atom['rows'] if k in r['requests']]
        if len(matches) != 1:
            raise ValueError('COMPONENT_LEDGER_KEY')
        row = matches[0]
        req = row['requests'][k]
        p = row['prices'][k]
        cc = row.get('columns', row.get('value', {}).get('columns', []))
        c = next((c for c in cc if c['key'] == k))
        production = req['candidate']['production_usd2024_per_kg_gate'] * p['upstream_at_reference_kg_y'] / p['reference_net_kg_y']
        transport = c['cost'] - production
        if transport < 0:
            raise ValueError('COMPONENT_COST_NEGATIVE')
        return dict(production=production, transport=transport)

    def positive_bank(self, result):
        cc = {c['key']: c for c in result['proof_columns']}
        positive = sorted({(cc[k]['supply_id'], cc[k]['demand_id']) for k in result['proxy']['flows']})
        needed = []
        for i, j in positive:
            row = self.catalog.root.chunk(i, self.catalog.root.block[j])[j]
            needed.extend(((i, j, *c['branch']) for c in row['certificates']))
        self.prefetch(needed)
        bank = dict(columns=[], requests={}, prices={}, gateways=[], supplies=self.S, demands=self.D, coverage=result['proxy']['coverage'])

        def append(row, sea=False):
            cc = row['value']['columns'] if sea else row['columns']
            bank['columns'].extend(cc)
            if sea:
                bank['gateways'].append(row['value']['gateway'])
            for field in ('requests', 'prices'):
                if set(bank[field]) & set(row[field]):
                    raise ValueError('POSITIVE_BANK_COLLISION')
                bank[field].update(row[field])
        for pair in positive:
            rows = [r for r in self.fetch(self.land_refs[pair])['rows'] if tuple(r['pair']) == pair]
            if len(rows) != 1:
                raise ValueError('POSITIVE_LAND_ATOM')
            append(rows[0])
        for u in sorted(needed):
            rows = [r for r in self.fetch(self.branch_refs[u])['rows'] if tuple(r['pair']) + tuple(r['branch']) == u]
            if len(rows) != 1:
                raise ValueError('POSITIVE_BRANCH_ATOM')
            append(rows[0], True)
        bank['columns'].sort(key=lambda c: c['key'])
        return bank
