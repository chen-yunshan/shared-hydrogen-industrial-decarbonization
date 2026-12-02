from release_paths import release_root
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
from multiprocessing import get_context
from controls import digest, fsyncdir
from packed_store import PackedAtomStore
from pricing_workers import initialize_worker, price_worker

class ShardedStore(PackedAtomStore):

    def target(self, key):
        plain = super().target(key)
        return self.path / digest(key)[:2] / plain.name

    def commit(self, key, payload, **kwargs):
        folder = self.target(key).parent
        folder.mkdir(exist_ok=True)
        fsyncdir(self.path)
        value = super().commit(key, payload, **kwargs)
        fsyncdir(folder)
        return value

def price_scope_parallel(domain, sids, dids, scenario, boundary, *, store, workers=8, global_scope=False, seconds_per_od=600, guard=lambda **kw: None):
    sids = sorted(sids)
    dids = sorted(dids)
    if not 1 <= workers <= 8:
        raise ValueError('UNMEASURED_WORKER_CONFIGURATION')
    if len(sids) != len(set(sids)) or len(dids) != len(set(dids)):
        raise ValueError('DUPLICATE_SCOPE')
    if global_scope and (sids != sorted(domain.supply_ids) or dids != sorted(domain.demand_ids)):
        raise ValueError('INCOMPLETE_GLOBAL_ENDPOINT_SCOPE')
    if not store.locked:
        raise ValueError('SINGLE_PARENT_WRITER_REQUIRED')
    refs = {}
    counts = dict(logical_leaves=0, raw_evaluated_leaves=0, certified_unreachable_leaves=0, columns=0)

    def accept(i, j, key, bank):
        if not bank['coverage']['complete'] or bank['coverage']['unresolved_count'] or set(bank['supplies']) != {i} or (set(bank['demands']) != {j}):
            raise ValueError('INVALID_COMPLETE_OD_ATOM')
        refs[i, j] = dict(supply_id=i, demand_id=j, key=key, payload_sha256=digest(bank))
        for k in ('logical_leaves', 'raw_evaluated_leaves', 'certified_unreachable_leaves'):
            counts[k] += bank['coverage'][k]
        counts['columns'] += len(bank['columns'])
    pending = ((i, j, 'PRICE_' + digest([boundary, scenario, i, j])) for i in sids for j in dids)
    jobs = {}
    exhausted = False
    with ProcessPoolExecutor(max_workers=workers, mp_context=get_context('spawn'), initializer=initialize_worker) as pool:
        while jobs or not exhausted:
            guard(atomic_boundary=True)
            while len(jobs) < workers and (not exhausted):
                try:
                    i, j, key = next(pending)
                except StopIteration:
                    exhausted = True
                    break
                old = store.read(key)
                if old is not None:
                    accept(i, j, key, old)
                    continue
                jobs[pool.submit(price_worker, (i, j, scenario, boundary, seconds_per_od))] = (i, j, key)
            if not jobs:
                continue
            done, _ = wait(jobs, timeout=0.5, return_when=FIRST_COMPLETED)
            guard()
            for future in sorted(done, key=lambda f: jobs[f]):
                i, j, key = jobs.pop(future)
                bank = future.result()
                store.commit(key, bank)
                accept(i, j, key, bank)
    return dict(schema='I7_COMPLETE_SCOPE_PRICE_INDEX_1', domain_identity=domain.identity, scenario=scenario, boundary=boundary, supply_ids=sids, demand_ids=dids, global_scope=global_scope, atoms=[refs[p] for p in sorted(refs)], counts=counts, coverage=dict(complete=True, unresolved_count=0, endpoint_scope_complete=True, all_marine_branches_priced=True, no_I5_I6_threshold=True, no_I4_winner_import=True), formal_global_result=False)
