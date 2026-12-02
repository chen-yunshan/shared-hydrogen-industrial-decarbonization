from release_paths import release_root
from copy import deepcopy
from fractions import Fraction
import math

def split_problem(problem):
    targets = {}
    for od in problem['frozen_od']:
        i, j = (od['supply_id'], od['demand_id'])
        if (i, j) in targets:
            raise ValueError('DUPLICATE_FROZEN_OD')
        if od['proxy_net_kg_y'] <= 0:
            raise ValueError('NONPOSITIVE_FROZEN_SUPPORT')
        targets[i, j] = od['proxy_net_kg_y']
    for j, D in problem['demand_cap_kg_y'].items():
        if math.fsum((q for (i, k), q in targets.items() if k == j)) > D:
            raise ValueError('DECOMPOSITION_PROXY_TARGET_DEMAND_CAP')
    pieces = {}
    for i in sorted({i for i, j in targets}):
        p = deepcopy(problem)
        p['candidate_requests'] = [r for r in p['candidate_requests'] if r['candidate']['supply_id'] == i]
        p['frozen_od'] = [r for r in p['frozen_od'] if r['supply_id'] == i]
        p['supply_capacity_kg_y'] = {i: problem['supply_capacity_kg_y'][i]}
        p['rho_by_supply'] = {i: problem['rho_by_supply'][i]}
        pieces[i] = p
    return pieces

def combine_verified(api, problem, envelopes):
    from actual_raw import digest
    pieces = split_problem(problem)
    if set(pieces) != set(envelopes):
        raise ValueError('SOURCE_CERTIFICATE_COVERAGE')
    p = deepcopy(problem)
    flows = {}
    proof_rows = []
    annual_lower = Fraction(0)
    for i, piece in pieces.items():
        envelope = envelopes[i]
        api.resume_completed(envelope, piece)
        c = envelope['certificate']
        sub = c['problem']
        best = c['best']
        p['rho_by_supply'][i] = sub['rho_by_supply'][i]
        for k, v in best['flows'].items():
            if k in flows:
                raise ValueError('CROSS_SOURCE_CANDIDATE_COLLISION')
            flows[k] = v
        q = math.fsum((r['proxy_net_kg_y'] * sub['rho_by_supply'][i] for r in sub['frozen_od']))
        lower = c.get('lower_bound_usd_kg')
        if lower is None:
            lower = math.nextafter(best['cost'] - c['gap_usd_kg'], -math.inf)
        annual_lower += Fraction(lower) * Fraction(q)
        proof_rows.append(dict(supply_id=i, certificate_sha256=digest(envelope), net_kg_y=q, lower_average_usd2024_kg=lower, gap_usd2024_kg=c['gap_usd_kg']))
    a = api.raw.assess_allocation(p, flows)
    if not a.get('feasible'):
        raise ValueError('JOINT_A_PHYSICAL_LEDGER_FAIL:' + str(a.get('violations')))
    q = math.fsum(a['delivered_by_demand_kg_y'].values())
    if q <= 0:
        raise ValueError('EMPTY_A_NOT_SUPPORTED_BY_POSITIVE_SOLVER')
    lower = math.nextafter(float(annual_lower / Fraction(q)), -math.inf)
    average = a['annual_complete_usd2024_y'] / q
    gap = average - lower
    if not 0 <= gap <= api.contract['A_optimality_epsilon_USD2024_per_kg']:
        raise ValueError('JOINT_A_CERTIFICATE_GAP')
    return dict(schema='I7_SOURCE_DECOMPOSED_CONDITIONAL_A_1', status='PASS_SOURCEWISE_CONDITIONAL_RAW', original_problem_sha256=digest(problem), problem=p, flows=flows, accounting=a, annual_lower_fraction=[annual_lower.numerator, annual_lower.denominator], average_usd2024_kg=average, lower_average_usd2024_kg=lower, gap_usd2024_kg=gap, source_proofs=proof_rows, source_certificates=envelopes, formal_global_result=False)

def solve(api, problem, *, seconds_per_source=180, rss_gib=4, store=None, guard=lambda: None, boundary_guard=lambda: None):
    pieces = split_problem(problem)
    envelopes = {}
    for i, p in pieces.items():
        boundary_guard()
        guard()
        old = store.read(i) if store else None
        if old is not None:
            api.resume_completed(old, p)
            envelopes[i] = old
            continue
        result = api.solve_A(p, seconds=seconds_per_source, rss_gib=rss_gib, max_iterations=160)
        if not result['accepted']:
            return dict(status=result['status'], accepted=False, source_id=i, result=result)
        guard()
        if store:
            store.commit(i, result)
        envelopes[i] = result
    return combine_verified(api, problem, envelopes)
