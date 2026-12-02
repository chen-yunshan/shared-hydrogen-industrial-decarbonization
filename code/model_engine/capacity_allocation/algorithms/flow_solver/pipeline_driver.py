from release_paths import release_root
from pathlib import Path
import sys, json, math, importlib.util
HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
sys.path.insert(0, str(BASE))
from readiness import initialize, REF, load, record
from controls import AtomStore, digest
from parallel_scope import ShardedStore, price_scope_parallel
from packed_store import PackedAtomStore
from scope_interface import solve_priced_scope, materialize_bank, actual_problem
from sourcewise_A import solve as solve_A, combine_verified
from i10_diagnostics import gross, source_components, diagnose, strata, audit
from i10_interface import account, apply_reviews
from live_guard import LiveGuard
from exact_memo import install
from sea_paths import SeaPaths

def compact(index, store):
    cols = []
    S = {}
    D = {}
    source_domain = {i: dict(physical_eligible_leaves=0, unresolved_count=0) for i in index['supply_ids']}
    for ref in index['atoms']:
        b = store.read(ref['key'])
        if b is None or digest(b) != ref['payload_sha256']:
            raise ValueError('PRICING_ATOM_HASH')
        cols.extend(b['columns'])
        for target, rows in ((S, b['supplies']), (D, b['demands'])):
            for key, value in rows.items():
                if key in target and target[key] != value:
                    raise ValueError('SHARED_CAPACITY_CONFLICT')
                target[key] = value
        source_domain[ref['supply_id']]['physical_eligible_leaves'] += b['coverage']['logical_leaves'] - b['coverage']['certified_unreachable_leaves']
    return (cols, S, D, source_domain)

def current_code():
    from allocation_model import source_identity
    return source_identity()

def load_state(run):
    from allocation_model import load_state as reader
    return reader(run)

def execute_phase(run, phase, *, existing_road_stores=(), existing_sea_stores=()):
    run, launch, contract, identity = load_state(run)
    if phase not in contract['phase_order']:
        raise ValueError('UNREGISTERED_PHASE')
    formal = launch['mode'] == 'FORMAL_STAGE1_I7_I10'
    store = PackedAtomStore(run / 'state', identity)
    price = ShardedStore(run / 'prices', identity)
    owner = AtomStore(run / 'worker_control', identity)
    policy = dict(contract['resource_base'], **contract['phase_resources'][phase])
    import os, time
    log = run / f'resources_{phase}_{os.getpid()}_{time.time_ns()}.jsonl'
    with owner.writer(), store.writer(), LiveGuard(policy, log, seconds=policy['worker_session_seconds']) as guard:
        completed = store.read(phase)
        if completed is not None:
            return dict(status='PASS_ALREADY_COMMITTED_NO_RECOMPUTE', phase=phase)
        n = contract['phase_order'].index(phase)
        for earlier in contract['phase_order'][:n]:
            if store.read(earlier) is None:
                raise ValueError('PREREQUISITE_NOT_COMMITTED:' + earlier)
        d, prod, api = initialize()
        install(api)
        sids = launch['supply_ids']
        dids = launch['demand_ids']
        scenario = launch['scenario']
        boundary = launch['boundary']
        if not set(sids) <= set(d.supply_ids) or not set(dids) <= set(d.demand_ids):
            raise ValueError('UNFROZEN_SCOPE_ENDPOINT')
        if formal and (sorted(sids) != sorted(d.supply_ids) or sorted(dids) != sorted(d.demand_ids)):
            raise ValueError('FORMAL_GLOBAL_SCOPE_INCOMPLETE')
        if phase == 'pricing':
            with price.writer():
                result = price_scope_parallel(d, sids, dids, scenario, boundary, store=price, global_scope=formal, workers=policy['workers'], seconds_per_od=contract['pricing_seconds_per_OD'], guard=guard.check)
        elif phase == 'P':
            index = store.read('pricing')
            P, independent, bank = solve_priced_scope(index, price)
            P['gross_by_supply_kg_y'] = gross(bank['columns'], P['flows'])
            result = dict(P=P, independent=independent, positive_bank=bank)
        elif phase == 'routes':
            p = store.read('P')
            bank = p['positive_bank']
            P = p['P']
            if not P['flows']:
                result = dict(problem=None, paths={}, zero_service_certified=True)
            else:
                source = HERE / 'road_attachment_extension_v1/road_endpoint_extension.py'
                spec = importlib.util.spec_from_file_location('stage1_i7_runtime_road_endpoint_extension', source)
                m = importlib.util.module_from_spec(spec)
                sys.modules[spec.name] = m
                spec.loader.exec_module(m)
                module, rt = m.bind()
                rs = ShardedStore(run / 'road_paths', identity)
                ss = ShardedStore(run / 'sea_paths', identity)
                roads = m.ExtendedFloorPaths(d, rs, rt, module, run / f'road_service_{os.getpid()}.stderr.log', previous_stores=existing_road_stores)
                from sea_matrix import Stage1SeaMatrix
                matrix = Stage1SeaMatrix(release_root() / 'data/reference_model/sea_distances')
                sea = SeaPaths(matrix, ss, previous_stores=existing_sea_stores)
                try:
                    with rs.writer(), ss.writer():
                        problem, paths = actual_problem(bank, P, roads, sea)
                    result = dict(problem=problem, paths=paths, road_queries=roads.queries, road_cache_hits=roads.hits, sea_queries=sea.queries, sea_cache_hits=sea.hits)
                finally:
                    roads.close()
        elif phase == 'A':
            problem = store.read('routes')['problem']
            if problem is None:
                result = dict(status='PASS_ZERO_SERVICE_NO_A_REQUIRED', zero_service_certified=True)
            else:
                source_store = ShardedStore(run / 'source_A', identity)
                with source_store.writer():
                    result = solve_A(api, problem, store=source_store, seconds_per_source=contract['A_seconds_per_source'], rss_gib=12, guard=guard.check, boundary_guard=lambda: guard.check(atomic_boundary=True))
                if result['status'] != 'PASS_SOURCEWISE_CONDITIONAL_RAW':
                    raise RuntimeError('A_NOT_CERTIFIED:' + str(result['status']))
        elif phase == 'I10':
            index = store.read('pricing')
            P = store.read('P')['P']
            A = store.read('A')
            cols, S, D, sd = compact(index, price)
            if A.get('zero_service_certified'):
                A = None
            result = account(S, D, P, A, sd, scenario=scenario, boundary=boundary, scope='GLOBAL_STAGE1' if formal else 'ENGINEERING_REPRESENTATIVE')
            ambiguous = [r for r in result['supply_rows'] if r['supply_id'] in result['mixed_supply_ids']]
            groups, policy_i10 = strata(ambiguous, {i: d.catalog.nodes[i] for i in S}, S, scenario=scenario, boundary=boundary)
            diagnostic = ShardedStore(run / 'I10_diagnostics', identity)

            def callback(row):
                guard.check(atomic_boundary=True)
                i = row['supply_id']
                old = diagnostic.read(i)
                if old is not None:
                    return old
                answer = diagnose(i, cols, S, D, P, source_components(index, price, i))
                diagnostic.commit(i, answer)
                return answer
            with diagnostic.writer():
                reviews = audit(groups, callback)
            if any((v['status'] != 'PASS_REGISTERED_I10_STRATUM_AUDIT' for v in reviews.values())):
                raise RuntimeError('I10_REVIEW_UNRESOLVED')
            apply_reviews(result, reviews)
            result.update(diagnostic_policy=policy_i10, stratum_reviews=reviews, status='PASS_I10_ACTUAL_ACCOUNT_AND_REGISTERED_DIAGNOSTICS')
        else:
            P = store.read('P')['P']
            A = store.read('A')
            I10 = store.read('I10')
            bank = store.read('P')['positive_bank']
            if A.get('zero_service_certified'):
                A = None
            requests = {r['candidate']['candidate_id']: r for r in A['problem']['candidate_requests']} if A else {}
            rows = []
            by_demand = {j: [] for j in bank['demands']}
            if A:
                for x in A['accounting']['results']:
                    if x['status'] == 'INACTIVE_ZERO_FLOW':
                        continue
                    k = x['candidate_id']
                    r = requests[k]['candidate']['route_inputs']
                    q = A['flows'][k]
                    row = dict(stage=1, scenario=scenario, boundary=boundary, candidate_id=k, supply_id=r['supply_id'], demand_id=r['demand_id'], mode=r['mode'], actual_route_identity=r['route_identity_sha256'], actual_net_kg_y=q, upstream_kg_y=x['upstream_h2_kg_y'], annual_complete_usd2024=x['annual_complete_usd2024_y'], annual_transport_usd2024=x['annual_transport_usd2024_y'], annual_production_usd2024=x['annual_production_usd2024_y'], route_inputs=r)
                    rows.append(row)
                    by_demand[r['demand_id']].append(row)
            demands = []
            for j, D in sorted(bank['demands'].items()):
                rr = by_demand[j]
                q = math.fsum((r['actual_net_kg_y'] for r in rr))
                cost = math.fsum((r['annual_complete_usd2024'] for r in rr))
                if q > D:
                    raise ValueError('STRICT_OUTPUT_DEMAND_CAP')
                demands.append(dict(demand_id=j, demand_cap_kg_y=D, actual_net_kg_y=q, unserved_kg_y=D - q, average_delivery_usd2024_kg=cost / q if q else None, annual_complete_usd2024=cost, service_status='UNSERVED' if not q else 'FULL' if q == D else 'PARTIAL'))
            result = dict(status='PASS_CONDITIONAL_STAGE1_I7_I10_SCOPE', schema='I7_STAGE1_CONDITIONAL_RESULT_1', stage=1, scenario=scenario, boundary=boundary, actual_route_rows=sorted(rows, key=lambda r: r['candidate_id']), demand_rows=demands, I10=I10, proxy_summary={k: P.get(k) for k in ('branch', 'total_net_kg_y', 'total_gross_kg_y', 'annual_usd2024', 'average_usd2024_kg')}, formal_global_result=formal, interpretation='alpha1 reference configuration, fixed-support proportional recourse, conditional actual RAW cost; not unrestricted real-network optimum')
        guard.check()
        store.commit(phase, result)
        guard.check(atomic_boundary=True)
        return dict(status='PASS_ATOMIC_PHASE_COMMITTED', phase=phase, resource=guard.report(), formal_global_result=False)
