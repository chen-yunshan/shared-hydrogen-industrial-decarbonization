from release_paths import release_root
from copy import deepcopy
from fractions import Fraction
import math
from conditional_cost_bounds import RouteBounder

def verify(raw, result):
    from selection_interface import SelectionInterface
    from recourse_feasibility import construct
    F = Fraction
    p = result['problem']
    api = SelectionInterface(raw)
    compiled = api.compile(p)
    assert result['schema'] == 'I7_CONDITIONAL_RAW_RATIONAL_CERTIFICATE_1'
    assert compiled['status'] == 'READY_FOR_RAW_CONDITIONAL_SOLVER'
    assert result['problem_key'] == compiled['problem_key']
    assert result['remaining_nodes'] == 0
    assert result['status'] == 'CANDIDATE_PASS_RATIONAL_CONDITIONAL_BOUND_PENDING_INDEPENDENT_AUDIT'
    reqs = {r['candidate']['candidate_id']: r for r in p['candidate_requests']}
    assert result['full_candidate_keys'] == sorted(reqs)
    witness = construct(raw, result['rho_witness']['problem'])
    assert witness['status'] == 'FEASIBLE_RECOURSE_WITNESS_NOT_COST_SOLUTION'
    assert witness['problem']['rho_by_supply'] == p['rho_by_supply']
    flows = result['best']['flows']
    actual = api.evaluate_vector(compiled, flows)
    assert actual['feasible'] and set(flows) == set(reqs)
    pairs = {k: (r['candidate']['supply_id'], r['candidate']['route_inputs']['demand_id']) for k, r in reqs.items()}
    t = {(r['supply_id'], r['demand_id']): p['rho_by_supply'][r['supply_id']] * r['proxy_net_kg_y'] for r in p['frozen_od']}
    Q = math.fsum(t.values())
    S = p['supply_capacity_kg_y']
    FQ = F(Q)
    for ij, v in t.items():
        assert abs(math.fsum((flows[k] for k in flows if pairs[k] == ij)) - v) <= max(1e-08, 8 * math.ulp(v))
    upper = actual['annual_complete_usd2024_y'] / Q
    assert math.isfinite(upper) and upper == result['best']['cost']
    beta = {k: d['beta_gross_per_net'] for k, d in compiled['domains'].items() if d['status'] == 'CERTIFIED_STANDARDIZED_MODEL_DOMAIN'}
    bounders = {k: RouteBounder(raw, reqs[k]) for k in beta}
    roots = result['root_domains']
    assert set(roots) == set(beta)
    bmin = {ij: min((F(beta[k]) for k in beta if pairs[k] == ij)) for ij in t}
    floors = {}
    checks = 0

    def validcell(k, c):
        nonlocal checks
        fresh = bounders[k].cell(c['lo'], c['hi'])
        if c['lo'] == 0:
            fresh['intercept'] = floors[k]
        assert c == fresh, ('BOUND_CELL_CHANGED', k)
        checks += 1
    for k, d in roots.items():
        assert d['zero'] is True
        U = result['physical_flow_upper'][k]
        ij = pairs[k]
        i = ij[0]
        necessary = min(F(t[ij]), F(compiled['domains'][k]['certified_net_capacity_kg_y']))
        if F(beta[k]) > bmin[ij]:
            margin = F(S[i]) - sum((bmin[z] * F(t[z]) for z in t if z[0] == i))
            necessary = min(necessary, max(F(0), margin) / (F(beta[k]) - bmin[ij]))
        assert F(U) >= necessary or float(necessary) - U <= 8 * math.ulp(U)
        floors[k] = bounders[k].positive_activation_floor(U) if U > 0 else 0.0
        cells = d['cells']
        assert U == 0 and (not cells) or (cells[0]['lo'] == 0 and cells[-1]['hi'] == U)
        for n, c in enumerate(cells):
            assert 0 <= c['lo'] < c['hi'] <= U
            if n:
                assert cells[n - 1]['hi'] == c['lo']
            validcell(k, c)
    pending = {0: roots}
    seen = set()
    leaves = []
    proofs = 0
    for rec in result['nodes']:
        nid = rec['id']
        assert nid in pending and nid not in seen
        d = pending.pop(nid)
        seen.add(nid)
        cert = rec['certificate']
        assert len(cert['lambdas']) == len(t) and len(cert['mus']) == len(S)
        assert all((math.isfinite(v) for v in cert['lambdas'] + cert['mus'])) and all((v <= 0 for v in cert['mus']))
        lam = dict(zip(t, map(F, cert['lambdas'])))
        mu = dict(zip(S, map(F, cert['mus'])))
        total = sum(lam.values()) + sum(mu.values())
        for k, v in d.items():
            ij = pairs[k]
            i = ij[0]
            possibles = [F(0)] if v['zero'] else []
            for c in v['cells']:
                a = (F(0) if cert['zero_cost'] else F(c['slope']) / FQ) - lam[ij] / F(t[ij]) - mu[i] * F(beta[k]) / F(S[i])
                b = F(0) if cert['zero_cost'] else F(c['intercept']) / FQ
                possibles.append(b + min(a * F(c['lo']), a * F(c['hi'])))
            assert possibles
            total += min(possibles)
        assert total == F(int(cert['exact_lower_numerator']), int(cert['exact_lower_denominator']))
        assert F(rec['lower']) <= total
        proofs += 1
        kind = rec['kind']
        if kind == 'INFEASIBLE_RATIONAL_FARKAS':
            assert cert['zero_cost'] and total > 0
            continue
        assert not cert['zero_cost']
        if kind == 'BOUND_PRUNED':
            assert total >= F(upper) - F(1e-08)
            leaves.append(rec['lower'])
            continue
        key, ix = (rec['key'], rec['index'])
        original = d[key]['cells'][ix]
        children = rec['children']
        if kind == 'SPLIT_DISJUNCTION':
            assert len(children) == 2
            a = dict(d)
            a[key] = dict(zero=False, cells=[original])
            b = dict(d)
            b[key] = dict(zero=d[key]['zero'], cells=d[key]['cells'][:ix] + d[key]['cells'][ix + 1:])
            next_domains = [a, b]
        else:
            assert kind == 'REFINE_ENCLOSURE' and len(children) == 1
            mid = rec['mid']
            assert original['lo'] < mid < original['hi']
            new = rec['new_cells']
            assert [(c['lo'], c['hi']) for c in new] == [(original['lo'], mid), (mid, original['hi'])]
            for c in new:
                validcell(key, c)
            a = dict(d)
            a[key] = dict(zero=d[key]['zero'], cells=d[key]['cells'][:ix] + new + d[key]['cells'][ix + 1:])
            next_domains = [a]
        for child, dom in zip(children, next_domains):
            assert child['id'] not in seen and child['id'] not in pending
            pending[child['id']] = dom
    assert not pending and leaves
    lower = min(leaves)
    gap = upper - lower
    assert math.isfinite(gap) and 0 <= gap <= 1e-08
    assert result['lower_bound'] == lower and result['gap_usd_kg'] == gap
    return dict(status='PASS_INDEPENDENT_CONDITIONAL_RAW_CERTIFICATE', upper_usd_kg=upper, lower_usd_kg=lower, gap_usd_kg=gap, rational_node_certificates=proofs, component_cells_recomputed=checks, full_candidate_coverage=True, mode_splits_allowed=True, strict_physics=True, no_unrestricted_optimum_claim=True, formal_global_execution=False)
