from release_paths import release_root
from pathlib import Path
import sys, time, json, traceback
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
from multiprocessing import get_context
HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
OLD = BASE / 'algorithms/flow_solver'
PREV = BASE / 'algorithms/component_cache'
sys.path[:0] = [str(HERE), str(PREV), str(OLD), str(BASE)]
from readiness import load, save, record, initialize, REF
from live_guard import LiveGuard
STATE = None

def init():
    global STATE
    d, p, a = initialize()
    from sea_matrix import Stage1SeaMatrix
    from exact_memo import install
    from component_reuse import install as component_install
    from group_bounds import GroupBounds
    install(a)
    component_install(a)
    STATE = (d, p, a, Stage1SeaMatrix(release_root() / 'data/reference_model/sea_distances'), GroupBounds(a))

def science(b):
    return {k: b[k] for k in ('columns', 'requests', 'prices', 'gateways', 'supplies', 'demands')}

def work(case):
    from hierarchy import price_od
    d, p, a, s, b = STATE
    r = case['row']
    start = time.monotonic()
    cpu = time.process_time()
    bank = price_od(d, p, a, s, r['supply_id'], r['demand_id'], case['scenario'], r['boundary'], bounds=b)
    elapsed = time.monotonic() - start
    cpu = time.process_time() - cpu
    baseline = load(case['baseline'])
    old = baseline['bank']
    if science(bank) != science(old):
        mismatched = [k for k in science(bank) if science(bank)[k] != science(old)[k]]
        raise ValueError('SEALED_SCIENTIFIC_ORACLE_MISMATCH:' + str(mismatched))
    old_cert = {c['branch_id']: c for c in old['coverage']['branch_certificates']}
    for c in bank['coverage']['branch_certificates']:
        orig = old_cert[c['branch_id']]
        if any((c[k] != orig[k] for k in ('logical_count', 'winner_cost', 'winner_key'))):
            raise ValueError('PORT_MINIMUM_OR_COUNT')
        if c['minimum_remaining_lower'] is not None and (not c['minimum_remaining_lower'] > c['winner_cost']):
            raise ValueError('STOP_BOUND')
    return dict(id=case['id'], bank=bank, cpu_seconds=cpu, wall_seconds=elapsed, baseline_cpu_seconds=baseline['cpu_seconds'], baseline_wall_seconds=baseline['wall_seconds'], old_raw_evaluations=old['coverage']['raw_evaluated_leaves'], new_raw_evaluations=bank['coverage']['raw_evaluated_leaves'], scientific_fields_exact=True, baseline=record(case['baseline']))
