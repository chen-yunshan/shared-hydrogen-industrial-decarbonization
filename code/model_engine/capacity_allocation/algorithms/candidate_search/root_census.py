from release_paths import release_root
from pathlib import Path
import sys, csv, time, json, itertools, traceback, argparse
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
from multiprocessing import get_context
HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
OLD = BASE / 'algorithms/flow_solver'
PREV = BASE / 'algorithms/component_cache'
sys.path[:0] = [str(HERE), str(PREV), str(OLD), str(BASE)]
from readiness import load, save, record, initialize, REF, host
from controls import digest
from packed_store import PackedAtomStore
from live_guard import LiveGuard
import benchmark as shared

def init():
    shared.init()

def work(job):
    scenario, boundary, sid, jids = job
    d, p, a, sea, bounds = shared.STATE
    from compact_index import CompactODIndex
    from actual_raw import MAX_SOURCE_H2
    from fine_master import virtual_columns
    from virtual_hull import lower_hull
    if d.utility['road_diesel_usd2024_l'] != 1.2 or any((x != 0.05 for x in d.utility['electricity_usd2024_per_kwh'].values())):
        raise ValueError('GROUP_BOUND_UTILITY_SCOPE')
    S = p.evaluate(sid, scenario)['model_available_kg_y']
    if not 0 < S <= MAX_SOURCE_H2:
        raise ValueError('CERTIFIED_STAGE1_CAPACITY_SCOPE')
    start = time.monotonic()
    cpu = time.process_time()
    rows = []
    for j in jids:
        idx = CompactODIndex(d, p, a, sea, sid, j, scenario, boundary, bounds=bounds)
        certs = [dict(branch=list(b), certificate=idx.root(b)[4], logical_count=len(idx.branches[b][0]) * len(idx.options[b[0]])) for b in sorted(idx.branches)]
        if len(idx.land) + sum((c['logical_count'] for c in certs)) + idx.unreachable != idx.logical:
            raise ValueError('COMPLETE_BRANCH_PARTITION_COUNT')
        vc = [c for v in certs for c in virtual_columns((sid, j, *v['branch']), v['certificate'], S, idx.D)]
        hull, _ = lower_hull(vc, verify=True)
        rows.append(dict(supply_id=sid, demand_id=j, logical=idx.logical, land_count=len(idx.land), unreachable=idx.unreachable, certificates=certs, virtual_columns=len(vc), hull_columns=len(hull)))
    return dict(scenario=scenario, boundary=boundary, supply_id=sid, rows=rows, cpu_seconds=time.process_time() - cpu, wall_seconds=time.monotonic() - start)
