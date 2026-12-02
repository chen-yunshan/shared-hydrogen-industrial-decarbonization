from release_paths import release_root
from copy import deepcopy
import math

def construct(raw, problem, max_roundoff_steps=64):
    from actual_raw import digest
    from selection_interface import SelectionInterface
    api = SelectionInterface(raw)
    initial = api.compile(problem)
    if initial['status'] != 'READY_FOR_RAW_CONDITIONAL_SOLVER':
        return dict(status='BLOCKED_DOMAIN_OR_SUPPORT', blockers=initial['blockers'], cost_optimality_certified=False, result_scope='feasible_flow_witness')
    requests = {r['candidate']['candidate_id']: r for r in problem['candidate_requests']}
    chosen = {}
    rows = []
    for od in sorted(problem['frozen_od'], key=lambda x: (x['supply_id'], x['demand_id'])):
        pair = (od['supply_id'], od['demand_id'])
        eligible = []
        for k, r in requests.items():
            ri = r['candidate']['route_inputs']
            dc = initial['domains'][k]
            if (ri['supply_id'], ri['demand_id']) == pair and dc['status'] == 'CERTIFIED_STANDARDIZED_MODEL_DOMAIN':
                eligible.append((dc['beta_gross_per_net'], k))
        beta, key = min(eligible)
        chosen[pair] = key
        rows.append(dict(supply_id=pair[0], demand_id=pair[1], witness_candidate_id=key, min_beta=beta, proxy_net_kg_y=od['proxy_net_kg_y']))
    p = deepcopy(problem)
    upper = initial['analytic_rho_upper']
    p['rho_by_supply'] = dict(upper)
    steps = {i: 0 for i in upper}
    while True:
        flows = {k: 0.0 for k in requests}
        for od in p['frozen_od']:
            i, j = (od['supply_id'], od['demand_id'])
            flows[chosen[i, j]] = p['rho_by_supply'][i] * od['proxy_net_kg_y']
        bad = set()
        for k, q in flows.items():
            if q > 0 and q > initial['domains'][k]['certified_net_capacity_kg_y']:
                bad.add(requests[k]['candidate']['supply_id'])
        account = raw.assess_allocation(p, flows)
        if account.get('feasible') is None:
            return dict(status='BLOCKED_RECOURSE_ACCOUNTING', accounting=account, cost_optimality_certified=False, result_scope='feasible_flow_witness')
        for v in account['violations']:
            if v['kind'] == 'SUPPLY_CAPACITY':
                bad.add(v['id'])
            elif v['kind'] == 'DEMAND_UPPER':
                for od in p['frozen_od']:
                    if od['demand_id'] == v['id']:
                        bad.add(od['supply_id'])
            else:
                return dict(status='BLOCKED_RECOURSE_NONROUNDOFF', accounting=account, cost_optimality_certified=False, result_scope='feasible_flow_witness')
        if not bad:
            break
        for i in sorted(bad):
            steps[i] += 1
            if steps[i] > max_roundoff_steps:
                return dict(status='UNRESOLVED_RECOURSE_ROUNDOFF_LIMIT', steps=steps, cost_optimality_certified=False, result_scope='feasible_flow_witness')
            p['rho_by_supply'][i] = math.nextafter(p['rho_by_supply'][i], 0.0)
    compiled = api.compile(p)
    checked = api.evaluate_vector(compiled, flows)
    if not checked['feasible']:
        raise ValueError('RECOURSE_WITNESS_RECHECK_FAILED')
    return dict(schema='I7_RHO_FEASIBILITY_WITNESS_1', status='FEASIBLE_RECOURSE_WITNESS_NOT_COST_SOLUTION', input_problem_key=initial['problem_key'], adjusted_problem_key=compiled['problem_key'], dependency_hash=raw.dependency_hash, problem=p, flows=flows, accounting=checked, rho_analytic_upper=upper, rho_feasible=dict(p['rho_by_supply']), rho_roundoff_steps=steps, rho_roundoff_gap={i: upper[i] - p['rho_by_supply'][i] for i in upper}, proof_rows=rows, proof_scope='Analytic physical bound plus strict RAW feasible realization at machine rounding; no conditional cost bound', selection_role='PHYSICAL_WITNESS_ONLY_MIN_BETA_NOT_COST_PRIORITY_SELECTION', cost_optimality_certified=False, result_scope='feasible_flow_witness', witness_key=digest(dict(problem_key=compiled['problem_key'], flows=flows)))
