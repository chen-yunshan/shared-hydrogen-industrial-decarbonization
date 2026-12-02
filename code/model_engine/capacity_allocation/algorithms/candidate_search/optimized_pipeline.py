from release_paths import release_root
from pathlib import Path
import sys, os, time, json, importlib.util
HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
OLD = BASE / 'algorithms/flow_solver'
PREV = BASE / 'algorithms/component_cache'
sys.path[:0] = [str(HERE), str(PREV), str(OLD), str(BASE)]
from readiness import load, save, record, initialize, sha
from controls import digest, AtomStore
from packed_store import PackedAtomStore
from parallel_scope import ShardedStore
from coordinator import verify_bindings
from live_guard import LiveGuard
from certified_network import CertifiedNetwork
from hybrid_sourcewise import solve_sources as selected_solve
from i10_diagnostics import gross, strata, audit
from i10_interface import account, apply_reviews
from certified_diagnostics import diagnose
ROOT_CACHE = HERE / 'runs/root_census_001'

def contract():
    from allocation_model import execution_contract
    return execution_contract()

def current_code():
    from allocation_model import source_identity
    return source_identity()

def load_state(run):
    from allocation_model import load_state as reader
    return reader(run)

def baseline_driver():
    name = '_immutable_stage1_route_and_assembly'
    spec = importlib.util.spec_from_file_location(name, OLD / 'pipeline_driver.py')
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    m.load_state = load_state
    from verified_route_cache import prepare
    original_actual_problem = m.actual_problem
    m.actual_problem = lambda bank, P, roads, sea: prepare(original_actual_problem, bank, P, roads, sea)

    def solve(api, problem, **kw):
        c = contract()
        kw['rss_gib'] = c['phase_resources']['A']['worker_rss_hard_gib']
        source = kw['store']
        run = source.path.parent
        launch = load(run / 'launch_contract.json')
        diagnostic = ShardedStore(run / 'A_unresolved' / ('attempt_' + str(time.time_ns())), source.identity)
        with diagnostic.writer():
            return selected_solve(api, problem, regime=c['optimality_regime'], workers=c['phase_resources']['A']['workers'], max_nodes=c['A_max_search_nodes_per_source'], diagnostic_store=diagnostic, allow_previous=launch['mode'] == 'ENGINEERING_REPRESENTATIVE', **kw)
    m.solve_A = solve
    return m

def execute_phase(run, phase, *, existing_road_stores=(), existing_sea_stores=()):
    run, launch, c, identity = load_state(run)
    if phase in ('routes', 'A', 'assemble'):
        return baseline_driver().execute_phase(run, phase, existing_road_stores=existing_road_stores, existing_sea_stores=existing_sea_stores)
    if phase not in ('P', 'I10'):
        raise ValueError('UNREGISTERED_PHASE')
    state = PackedAtomStore(run / 'state', identity)
    prices = PackedAtomStore(run / 'lazy_prices', identity)
    owner = AtomStore(run / 'worker_control', identity)
    policy = dict(c['resource_base'], **c['phase_resources'][phase])
    formal = launch['mode'] == 'FORMAL_STAGE1_I7_I10'
    log = run / f'resources_{phase}_{os.getpid()}_{time.time_ns()}.jsonl'
    with owner.writer(), state.writer(), prices.writer(), LiveGuard(policy, log, seconds=policy['worker_session_seconds']) as guard:
        if state.read(phase) is not None:
            return dict(status='PASS_ALREADY_COMMITTED_NO_RECOMPUTE', phase=phase)
        for prior in c['phase_order'][:c['phase_order'].index(phase)]:
            if state.read(prior) is None:
                raise ValueError('PREREQUISITE_NOT_COMMITTED:' + prior)
        d, prod, api = initialize()
        sids = launch['supply_ids']
        dids = launch['demand_ids']
        sc = launch['scenario']
        boundary = launch['boundary']
        if formal and (sorted(sids) != sorted(d.supply_ids) or sorted(dids) != sorted(d.demand_ids)):
            raise ValueError('FORMAL_FULL_SCOPE')
        if not set(sids) <= set(d.supply_ids) or not set(dids) <= set(d.demand_ids):
            raise ValueError('UNFROZEN_ENDPOINT')
        if d.identity != load(ROOT_CACHE / 'registration.json')['domain_identity']:
            raise ValueError('BOUND_DOMAIN_IDENTITY')
        S = {i: prod.evaluate(i, sc)['model_available_kg_y'] for i in sorted(sids)}
        D = {j: float(d.compatibility.rows[j]['model_demand_kg_y']) for j in sorted(dids)}
        if phase == 'P':
            network = CertifiedNetwork(ROOT_CACHE, sc, boundary, S, D, prices, workers=policy['workers'], guard=guard.check)
            try:
                network.prepare_land()
                result, priced = network.solve(receipt=lambda r: print(json.dumps(dict(event='LAZY_MASTER', **r)), flush=True))
                bank = network.positive_bank(result)
                P = result['proxy']
                P['gross_by_supply_kg_y'] = gross(result['proof_columns'], P['flows'])
                result = dict(P=P, positive_bank=bank, lazy_certificate=result, source_domain=network.catalog.source_domain(), priced_units=[list(u) for u in sorted(network.real)], pricing_metrics=network.metrics, created_atoms=network.created, reused_atoms=network.reused, formal_global_result=False)
            finally:
                network.close()
        else:
            central = state.read('P')
            P = central['P']
            A = state.read('A')
            if A.get('zero_service_certified'):
                A = None
            result = account(S, D, P, A, central['source_domain'], scenario=sc, boundary=boundary, scope='GLOBAL_STAGE1' if formal else 'ENGINEERING_REPRESENTATIVE')
            rows = [r for r in result['supply_rows'] if r['supply_id'] in result['mixed_supply_ids']]
            groups, policy_i10 = strata(rows, {i: d.catalog.nodes[i] for i in S}, S, scenario=sc, boundary=boundary)
            network = None
            diagnostics = PackedAtomStore(run / 'I10_diagnostics', identity)
            try:
                if groups:
                    network = CertifiedNetwork(ROOT_CACHE, sc, boundary, S, D, prices, workers=policy['workers'], guard=guard.check)
                    network.prepare_land()
                    network.prepare_bound_cache()
                    network.prefetch([tuple(u) for u in central['priced_units']])

                def callback(row):
                    guard.check(atomic_boundary=True)
                    i = row['supply_id']
                    old = diagnostics.read(i)
                    if old is not None:
                        return old
                    answer = diagnose(i, network, P, guard=guard.check)
                    diagnostics.commit(i, answer)
                    return answer
                with diagnostics.writer():
                    reviews = audit(groups, callback)
                if any((v['status'] != 'PASS_REGISTERED_I10_STRATUM_AUDIT' for v in reviews.values())):
                    raise ValueError('UNCERTIFIED_I10_REVIEW')
                apply_reviews(result, reviews)
                result.update(diagnostic_policy=policy_i10, stratum_reviews=reviews, status='PASS_I10_ACTUAL_ACCOUNT_AND_REGISTERED_DIAGNOSTICS')
            finally:
                if network:
                    network.close()
        guard.check()
        state.commit(phase, result)
        guard.check(atomic_boundary=True)
        return dict(status='PASS_ATOMIC_PHASE_COMMITTED', phase=phase, resources=guard.report(), formal_global_result=False)
