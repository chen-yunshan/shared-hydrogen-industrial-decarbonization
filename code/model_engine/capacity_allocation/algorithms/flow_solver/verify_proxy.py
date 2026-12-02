from release_paths import release_root
from fractions import Fraction as F
import math

def verify(columns, supplies, demands, result, *, epsilon_G=1.0, epsilon_AC=1e-08):
    if not result['coverage']['complete'] or result['coverage'].get('unresolved_count', 0):
        raise ValueError('DOMAIN')
    cols = sorted(columns, key=lambda x: x['key'])
    keys = {c['key']: c for c in cols}
    si = {k: i for i, k in enumerate(sorted(supplies))}
    dj = {k: i for i, k in enumerate(sorted(demands))}
    scale = 10 ** 6
    S = [F(supplies[k]) / scale for k in si]
    D = [F(demands[k]) / scale for k in dj]

    def account(flows):
        if not set(flows) <= set(keys):
            raise ValueError('UNKNOWN_FLOW')
        gross = {i: F(0) for i in si}
        net = {j: F(0) for j in dj}
        cost = F(0)
        for k, v in flows.items():
            c = keys[k]
            q = F(v)
            if not 0 < q <= F(c['cap']):
                raise ValueError('COLUMN_CAPACITY')
            gross[c['supply_id']] += q * F(c['beta'])
            net[c['demand_id']] += q
            cost += q * F(c['cost'])
        if any((v > F(supplies[i]) for i, v in gross.items())):
            raise ValueError('SUPPLY_CAPACITY')
        if any((v > F(demands[j]) for j, v in net.items())):
            raise ValueError('DEMAND_CAPACITY')
        return (sum(gross.values(), F(0)), sum(net.values(), F(0)), cost, net)
    if not cols:
        if result['flows'] or result['status'] != 'PASS_ZERO_CONFIGURABLE_COMPLETE_DOMAIN':
            raise ValueError('EMPTY_DOMAIN_RESULT')
        return dict(status='PASS_INDEPENDENT_EXACT_RATIONAL_P', proof_count=0, positive_columns=0)
    witness = account(result.get('max_gross_witness', {}))
    gmin = witness[0]
    independent = []
    for proof in result['proofs']:
        kind = proof['kind']
        p = proof['certificate']
        y = list(map(F, p['inequality_duals']))
        z = list(map(F, p['equality_duals']))
        if any((v > 0 for v in y)):
            raise ValueError('DUAL_SIGN')
        bs = S if kind == 'FULL_COST' else S + D
        be = D if kind == 'FULL_COST' else []
        if kind == 'FRACTIONAL_COST':
            bs = bs + [-(gmin - F(epsilon_G)) / scale]
        if len(y) != len(bs) or len(z) != len(be):
            raise ValueError('DUAL_DIMENSIONS')
        value = sum((a * b for a, b in zip(y, bs)), F(0)) + sum((a * b for a, b in zip(z, be)), F(0))
        for c in cols:
            beta = F(c['beta'])
            s, j = (si[c['supply_id']], dj[c['demand_id']])
            if kind == 'MAX_DELIVERY':
                objective = -F(1)
            elif kind == 'MAX_GROSS':
                objective = -beta
            elif kind == 'FULL_COST':
                objective = F(c['cost'])
            elif kind == 'FRACTIONAL_COST':
                objective = F(c['cost']) - F(proof['lambda_value'])
            else:
                raise ValueError('UNKNOWN_OBJECTIVE')
            reduced = objective - y[s] * beta
            if kind == 'FULL_COST':
                reduced -= z[j]
            else:
                reduced -= y[len(si) + j]
            if kind == 'FRACTIONAL_COST':
                reduced += y[-1] * beta
            value += min(F(0), reduced) * F(c['cap']) / scale
        if value != F(*p['lower_fraction']):
            raise ValueError('RATIONAL_LOWER_REPLAY_MISMATCH')
        independent.append((kind, value, proof.get('lambda_value')))
    if result['status'] == 'PASS_ZERO_CONFIGURABLE_COMPLETE_DOMAIN':
        upper = -next((v for k, v, _ in independent if k == 'MAX_GROSS')) * scale
        if upper > F(epsilon_G) or result['flows']:
            raise ValueError('UNCERTIFIED_ZERO_SERVICE')
        return dict(status='PASS_INDEPENDENT_EXACT_RATIONAL_P', proof_count=len(independent), positive_columns=0)
    gross, q, annual, net = account(result['flows'])
    if q <= 0:
        raise ValueError('NO_POSITIVE_SERVICE')
    if result['branch'] == 'FULL_DEMAND_COST_MIN':
        if any((abs(v - F(demands[j])) > F(1) for j, v in net.items())):
            raise ValueError('FULL_DEMAND_WITNESS')
        lower = independent[-1][1] / sum(D, F(0))
    else:
        upper = -next((v for k, v, _ in independent if k == 'MAX_GROSS')) * scale
        if not 0 <= upper - gmin <= F(epsilon_G) or gross < upper - F(epsilon_G):
            raise ValueError('GROSS_SATURATION')
        nu = -next((v for k, v, _ in independent if k == 'MAX_DELIVERY')) * scale
        if nu >= sum(D, F(0)) * scale - F(1):
            raise ValueError('SHORTAGE_BRANCH_NOT_CERTIFIED')
        _, lb, lam = independent[-1]
        fmin = (gmin - F(epsilon_G)) / scale / max((F(c['beta']) for c in cols))
        lower = F(lam) + min(F(0), lb) / fmin
    if lower != F(*result['lower_average_fraction']):
        raise ValueError('FINAL_LOWER_REPLAY')
    gap = annual / q - lower
    if not 0 <= gap <= F(epsilon_AC):
        raise ValueError('OBJECTIVE_GAP')
    if float(annual / q) != result['average_usd2024_kg']:
        raise ValueError('ANNUAL_ACCOUNTING')
    return dict(status='PASS_INDEPENDENT_EXACT_RATIONAL_P', proof_count=len(independent), positive_columns=len(result['flows']), gap_usd2024_kg=float(gap), no_solver_invoked=True)
