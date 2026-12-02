from release_paths import release_root
from copy import deepcopy
import itertools
import math
import time
import resource
from conditional_cost_bounds import RouteBounder
from recourse_feasibility import construct

def solve(raw, problem, *, seconds=90.0, rss_gib=2.0, max_iterations=160, seed=None):
    from selection_interface import SelectionInterface
    began = time.monotonic()
    w = construct(raw, problem)
    if w['status'] != 'FEASIBLE_RECOURSE_WITNESS_NOT_COST_SOLUTION':
        return w
    p = w['problem']
    api = SelectionInterface(raw)
    compiled = api.compile(p)
    reqs = {r['candidate']['candidate_id']: r for r in p['candidate_requests']}
    pairs = {k: (r['candidate']['supply_id'], r['candidate']['route_inputs']['demand_id']) for k, r in reqs.items()}
    target = {(r['supply_id'], r['demand_id']): p['rho_by_supply'][r['supply_id']] * r['proxy_net_kg_y'] for r in p['frozen_od']}
    byod = {ij: sorted((k for k in reqs if pairs[k] == ij and compiled['domains'][k]['status'] == 'CERTIFIED_STANDARDIZED_MODEL_DOMAIN')) for ij in target}
    beta = {k: compiled['domains'][k]['beta_gross_per_net'] for ks in byod.values() for k in ks}
    bmin = {ij: min((beta[k] for k in ks)) for ij, ks in byod.items()}
    Q = math.fsum(target.values())
    S = p['supply_capacity_kg_y']
    if Q <= 0:
        raise ValueError('POSITIVE_FROZEN_TARGET_REQUIRED')
    trace = []
    points = 0

    def account(f):
        nonlocal points
        f = {k: max(0.0, float(f.get(k, 0.0))) for k in reqs}
        for ij, ks in byod.items():
            pivot = max(ks, key=lambda k: (f[k], k))
            others = math.fsum((f[k] for k in ks if k != pivot))
            f[pivot] = target[ij] - others
            if f[pivot] < 0:
                return None
        for _ in range(8):
            a = raw.assess_allocation(p, f)
            points += 1
            if a.get('feasible'):
                if any((f[k] > compiled['domains'][k]['certified_net_capacity_kg_y'] for k in beta)):
                    return None
                return dict(flows=f, accounting=a, cost=a['annual_complete_usd2024_y'] / Q)
            if a.get('feasible') is None:
                return None
            if any((v['kind'] != 'SUPPLY_CAPACITY' for v in a['violations'])):
                return None
            for v in a['violations']:
                i = v['id']
                candidates = [k for k in beta if pairs[k][0] == i and f[k] > 0 and (beta[k] > bmin[pairs[k]])]
                if not candidates:
                    return None
                k = max(candidates, key=lambda k: (beta[k] - bmin[pairs[k]], f[k], k))
                ij = pairs[k]
                to = min(byod[ij], key=lambda z: (beta[z], z))
                delta = v['residual_kg_y'] / (beta[k] - beta[to])
                delta = max(math.nextafter(delta, math.inf), 8 * math.ulp(max(f[k], f[to], 1.0)))
                if delta > f[k]:
                    return None
                f[k] -= delta
                f[to] = target[ij] - math.fsum((f[z] for z in byod[ij] if z != to))
        return None
    best = account(w['flows'])
    assert best
    if seed is not None:
        z = account(seed)
        if z and z['cost'] < best['cost']:
            best = z
    if math.prod((len(x) for x in byod.values())) <= 1024:
        ods = sorted(byod)
        for combo in itertools.product(*(byod[x] for x in ods)):
            f = {k: 0.0 for k in reqs}
            for ij, k in zip(ods, combo):
                f[k] = target[ij]
            if any((math.fsum((beta[k] * f[k] for k in beta if pairs[k][0] == i)) > s + 1e-06 for i, s in S.items())):
                continue
            z = account(f)
            if z and (z['cost'], tuple((z['flows'][k] for k in sorted(reqs)))) < (best['cost'], tuple((best['flows'][k] for k in sorted(reqs)))):
                best = z
    bounders = {k: RouteBounder(raw, reqs[k]) for k in beta}
    cells = []
    limits = {}
    floor = {}
    for k, b in bounders.items():
        ij = pairs[k]
        i = ij[0]
        U = min(target[ij], compiled['domains'][k]['certified_net_capacity_kg_y'])
        if beta[k] > bmin[ij]:
            margin = S[i] - math.fsum((bmin[z] * target[z] for z in target if z[0] == i))
            U = min(U, max(0.0, margin + max(1e-07, S[i] * 1e-12)) / (beta[k] - bmin[ij]))
        limits[k] = U
        if U <= 0:
            continue
        floor[k] = b.positive_activation_floor(U)
        cuts = sorted(set([U * j / 8 for j in range(9)] + [best['flows'][k]]))
        cuts = [q for q in cuts if 0 <= q <= U]
        for lo, hi in zip(cuts, cuts[1:]):
            c = b.cell(lo, hi)
            if lo == 0:
                c['intercept'] = floor[k]
            cells.append(dict(c, key=k))
    from certified_outer_search import search
    domains = {k: dict(zero=True, cells=[]) for k in beta}
    for c in cells:
        domains[c['key']]['cells'].append({a: b for a, b in c.items() if a != 'key'})
    outcome = search(domains, pairs, target, beta, S, bounders, floor, best, account, seconds=max(0.01, seconds - (time.monotonic() - began)), rss_gib=rss_gib, max_nodes=max_iterations * 32)
    outcome.update(schema='I7_CONDITIONAL_RAW_RATIONAL_CERTIFICATE_1', problem=p, problem_key=compiled['problem_key'], full_candidate_keys=sorted(reqs), physical_flow_upper=limits, rho_witness=w, total_wall_seconds=time.monotonic() - began, point_evaluations=points, peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, result_scope='fixed_support_conditional_cost')
    return outcome
