from release_paths import release_root
import math, time, warnings, itertools
from fractions import Fraction as F
import numpy as np
from scipy.optimize import linprog, OptimizeWarning
from scipy.sparse import coo_matrix, csr_matrix, vstack
SCALE = 10 ** 6

def lower_certificate(c, A, b, E, e, U, y, z):
    y = [F(min(0.0, float(v))) for v in y]
    z = [F(float(v)) for v in z]
    red = list(c)
    for matrix, dual in ((A, y), (E, z)):
        m = matrix.tocoo()
        for i, j, a in zip(m.row, m.col, m.data):
            red[int(j)] -= dual[int(i)] * F(float(a))
    low = sum((v * r for v, r in zip(y, b)), F(0)) + sum((v * r for v, r in zip(z, e)), F(0))
    low += sum((min(F(0), r) * u for r, u in zip(red, U)), F(0))
    return (low, dict(lower_fraction=[low.numerator, low.denominator], inequality_duals=[float(v) for v in y], equality_duals=[float(v) for v in z], certificate_basis='EXACT_RATIONAL_ORIGINAL_INPUTS_FINITE_BOX_DUAL_CORRECTION'))

def solve(columns, supplies, demands, *, coverage, epsilon_G=1.0, epsilon_AC=1e-08, max_iterations=100):
    start = time.monotonic()
    if not coverage.get('complete') or coverage.get('unresolved_count', 0):
        raise ValueError('COMPLETE_RESOLVED_DOMAIN_REQUIRED')
    cols = sorted(columns, key=lambda r: r['key'])
    n = len(cols)
    if len({r['key'] for r in cols}) != n:
        raise ValueError('DUPLICATE_COLUMN')
    si = {k: i for i, k in enumerate(sorted(supplies))}
    dj = {k: i for i, k in enumerate(sorted(demands))}
    if any((not math.isfinite(v) or v < 0 for v in (*supplies.values(), *demands.values()))):
        raise ValueError('INVALID_CAPACITY')
    S = [F(supplies[k]) / SCALE for k in si]
    D = [F(demands[k]) / SCALE for k in dj]
    for c in cols:
        if c['supply_id'] not in si or c['demand_id'] not in dj:
            raise ValueError('COLUMN_ENDPOINT')
        if not all((math.isfinite(c[k]) for k in ('beta', 'cost', 'cap'))) or c['beta'] < 1 or c['cap'] <= 0 or (c['cost'] < 0):
            raise ValueError('COLUMN_NUMERICS')
    if not cols:
        return dict(status='PASS_ZERO_CONFIGURABLE_COMPLETE_DOMAIN', flows={}, average=None, coverage=coverage, formal_result=False)
    beta = np.array([c['beta'] for c in cols])
    cost = np.array([c['cost'] for c in cols])
    U = [F(c['cap']) / SCALE for c in cols]
    As = coo_matrix((beta, ([si[c['supply_id']] for c in cols], range(n))), shape=(len(si), n)).tocsr()
    Ad = coo_matrix((np.ones(n), ([dj[c['demand_id']] for c in cols], range(n))), shape=(len(dj), n)).tocsr()
    A = vstack([As, Ad], format='csr')
    b = S + D
    empty = csr_matrix((0, n))
    proofs = []
    bounds = list(zip(np.zeros(n), map(float, U)))

    def lp(kind, c, aa, bb, ee=empty, be=(), proof_rhs=None, lambda_value=None):
        with warnings.catch_warnings():
            warnings.filterwarnings('ignore', category=OptimizeWarning, message='Unrecognized options detected')
            r = linprog(np.array(list(map(float, c))), A_ub=aa, b_ub=list(map(float, bb)), A_eq=ee if ee.shape[0] else None, b_eq=list(map(float, be)) if len(be) else None, bounds=bounds, method='highs-ds', options={'threads': 1, 'primal_feasibility_tolerance': 1e-09, 'dual_feasibility_tolerance': 1e-09})
        if not r.success:
            raise RuntimeError('LP_NOT_CERTIFIED:' + str(r.message))
        lb, cert = lower_certificate(c, aa, bb if proof_rhs is None else proof_rhs, ee, be, U, r.ineqlin.marginals, r.eqlin.marginals if len(be) else [])
        proofs.append(dict(kind=kind, certificate=cert, lambda_value=lambda_value))
        return (r, lb)

    def inward(x):
        x = np.asarray(x, dtype=float).copy() * SCALE
        changes = []
        for k in range(n):
            if x[k] < 0:
                raise RuntimeError('NEGATIVE_FLOW')
            if x[k] > cols[k]['cap']:
                if x[k] - cols[k]['cap'] > max(1e-07, cols[k]['cap'] * 1e-12):
                    raise RuntimeError('NONNUMERICAL_CAP_VIOLATION')
                changes.append([cols[k]['key'], float(x[k]), cols[k]['cap']])
                x[k] = cols[k]['cap']
        source_rows = ((i, supplies[i], As.indices[As.indptr[row]:As.indptr[row + 1]], True) for i, row in si.items())
        demand_rows = ((j, demands[j], Ad.indices[Ad.indptr[row]:Ad.indptr[row + 1]], False) for j, row in dj.items())
        for key, limit, ids, is_source in itertools.chain(source_rows, demand_rows):
            used = sum(((F(float(beta[k])) if is_source else F(1)) * F(float(x[k])) for k in ids if x[k]), F(0))
            if used > F(limit):
                if float(used - F(limit)) > max(1e-07, limit * 1e-12):
                    raise RuntimeError('NONNUMERICAL_PHYSICAL_VIOLATION')
                factor = math.nextafter(float(F(limit) / used), 0.0)
                for k in ids:
                    old = float(x[k])
                    x[k] *= factor
                    if old != x[k]:
                        changes.append([cols[k]['key'], old, float(x[k])])
        return (x, changes)
    feasibility, flb = lp('MAX_DELIVERY', [-F(1)] * n, A, b)
    Dtotal = sum(D, F(0))
    net_upper = -flb * SCALE
    if net_upper < Dtotal * SCALE - F(1):
        full = False
        branch_proof = dict(kind='CERTIFIED_MAX_DELIVERY_BELOW_FULL_DEMAND', net_upper_fraction=[net_upper.numerator, net_upper.denominator], demand_kg_y=float(Dtotal * SCALE))
    else:
        if np.max(np.abs(Ad @ feasibility.x - np.array(list(map(float, D))))) > 1.0 / SCALE:
            raise RuntimeError('UNRESOLVED_BRANCH_FEASIBILITY')
        full = True
        branch_proof = dict(kind='FULL_DEMAND_FEASIBLE_WITNESS')
    gmin = gmax = None
    gross_witness = {}
    if full:
        result, lb = lp('FULL_COST', [F(float(v)) for v in cost], As, S, Ad, D)
        lower = lb / Dtotal
        branch = 'FULL_DEMAND_COST_MIN'
    else:
        gr, glb = lp('MAX_GROSS', [-F(float(v)) for v in beta], A, b)
        gx, gchanges = inward(gr.x)
        gross_witness = {c['key']: float(v) for c, v in zip(cols, gx) if v > 0}
        gmin = sum((F(float(bi)) * F(float(xi)) for bi, xi in zip(beta, gx)), F(0))
        gmax = -glb * SCALE
        if not 0 <= gmax - gmin <= F(epsilon_G):
            raise RuntimeError('MAX_GROSS_BOUND_GAP')
        if gmax <= F(epsilon_G):
            return dict(status='PASS_ZERO_CONFIGURABLE_COMPLETE_DOMAIN', flows={}, average=None, coverage=coverage, max_gross_upper_kg_y=float(gmax), proofs=proofs, formal_result=False)
        if gmin <= F(epsilon_G):
            raise RuntimeError('UNRESOLVED_ZERO_SERVICE_BRANCH')
        interior = F(min(epsilon_G / 4, max(1e-07, float(gmax) * 1e-13)))
        gt = (gmax - F(epsilon_G) + interior) / SCALE
        relaxed_gt = (gmin - F(epsilon_G)) / SCALE
        aa = vstack([A, csr_matrix(-beta.reshape(1, -1))], format='csr')
        bb = b + [-gt]
        proof_b = b + [-relaxed_gt]
        lam = float(np.dot(cost, gx) / np.sum(gx))
        branch = 'SUPPLY_SATURATED_COST_FIRST'
        fmin = relaxed_gt / F(float(max(beta)))
        for iteration in range(max_iterations):
            objective = [F(float(v)) - F(lam) for v in cost]
            result, lb = lp('FRACTIONAL_COST', objective, aa, bb, proof_rhs=proof_b, lambda_value=lam)
            x, changes = inward(result.x)
            actual = sum((F(float(v)) * F(float(q)) for v, q in zip(cost, x)), F(0)) / sum(map(lambda v: F(float(v)), x), F(0))
            lower = F(lam) + min(F(0), lb) / fmin
            if 0 <= actual - lower <= F(epsilon_AC):
                break
            lam = float(actual)
        else:
            raise RuntimeError('DINKELBACH_RESOURCE_LIMIT')
    x, changes = inward(result.x)
    gross = sum((F(float(v)) * F(float(q)) for v, q in zip(beta, x)), F(0))
    q = sum((F(float(v)) for v in x), F(0))
    annual = sum((F(float(v)) * F(float(q)) for v, q in zip(cost, x)), F(0))
    if full and max((abs(float(v)) for v in Ad @ x - np.array([demands[j] for j in dj]))) > 1.0:
        raise RuntimeError('FULL_DEMAND_NUMERICAL_CLOSURE')
    if not full and gross < gmax - F(epsilon_G):
        raise RuntimeError('SATURATION_POST_REPAIR_CLOSURE')
    average = annual / q
    gap = average - lower
    if not 0 <= gap <= F(epsilon_AC):
        raise RuntimeError('POST_REPAIR_OBJECTIVE_CERTIFICATE')
    return dict(status='PASS_EXACT_PROXY_COMPLETE_DOMAIN', branch=branch, branch_proof=branch_proof, flows={c['key']: float(v) for c, v in zip(cols, x) if v > 0}, total_net_kg_y=float(q), total_gross_kg_y=float(gross), annual_usd2024=float(annual), average_usd2024_kg=float(average), lower_average=math.nextafter(float(lower), -math.inf), lower_average_fraction=[lower.numerator, lower.denominator], gap=float(gap), max_gross_kg_y=float(gmin) if gmin is not None else None, max_gross_upper_kg_y=float(gmax) if gmax is not None else None, max_gross_witness=gross_witness, proofs=proofs, roundoff_repairs=changes, coverage=coverage, stable_column_keys=[c['key'] for c in cols], selection='stable columns / deterministic HiGHS dual simplex; no price perturbation', wall_seconds=time.monotonic() - start, formal_result=False)
