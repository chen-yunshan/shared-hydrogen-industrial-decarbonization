from release_paths import release_root
from fractions import Fraction as F
import math, time, heapq, resource
import numpy as np
from scipy.optimize import linprog
from scipy.sparse import coo_matrix

def rational_lower(domains, pairs, target, beta, S, lambdas, mus, zero_cost=False):
    Q = F(math.fsum(target.values()))
    lam = {ij: F(float(lambdas[j])) for j, ij in enumerate(target)}
    mu = {i: min(F(0), F(float(mus[j]))) for j, i in enumerate(S)}
    lower = sum(lam.values()) + sum(mu.values())
    terms = {}
    for k, d in domains.items():
        ij = pairs[k]
        i = ij[0]
        values = [F(0)] if d['zero'] else []
        for c in d['cells']:
            slope = F(0) if zero_cost else F(c['slope']) / Q
            intercept = F(0) if zero_cost else F(c['intercept']) / Q
            a = slope - lam[ij] / F(target[ij]) - mu[i] * F(beta[k]) / F(S[i])
            values.append(intercept + min(a * F(c['lo']), a * F(c['hi'])))
        if not values:
            return (math.inf, dict(empty_domain=k))
        terms[k] = min(values)
        lower += terms[k]
    v = float(lower)
    if F(v) > lower:
        v = math.nextafter(v, -math.inf)
    return (v, dict(lambdas=[float(lam[k]) for k in target], mus=[float(mu[k]) for k in S], zero_cost=zero_cost, exact_lower_numerator=str(lower.numerator), exact_lower_denominator=str(lower.denominator)))

def propose(domains, pairs, target, beta, S, phase1=False):
    cells = [dict(c, key=k) for k, d in domains.items() for c in d['cells']]
    n = len(cells)
    ods = list(target)
    sources = list(S)
    Q = math.fsum(target.values())
    nv = 2 * n + (2 * len(ods) + len(sources) if phase1 else 0)
    cvec = np.zeros(nv)
    ur = []
    uc = []
    uv = []
    br = []
    er = []
    ec = []
    ev = []
    be = []

    def row(values, b, equality=False):
        rr, cc, vv, bb = (er, ec, ev, be) if equality else (ur, uc, uv, br)
        idx = len(bb)
        bb.append(b)
        for j, v in values:
            rr.append(idx)
            cc.append(j)
            vv.append(v)
    for j, c in enumerate(cells):
        t = target[pairs[c['key']]]
        if not phase1:
            cvec[2 * j] = c['slope'] * t / Q
            cvec[2 * j + 1] = c['intercept'] / Q
        row([(2 * j, 1.0), (2 * j + 1, -c['hi'] / t)], 0.0)
        row([(2 * j, -1.0), (2 * j + 1, c['lo'] / t)], 0.0)
    for k, d in domains.items():
        row([(2 * j + 1, 1.0) for j, c in enumerate(cells) if c['key'] == k], 1.0, not d['zero'])
    demand_rows = []
    for oi, ij in enumerate(ods):
        values = [(2 * j, 1.0) for j, c in enumerate(cells) if pairs[c['key']] == ij]
        if phase1:
            values.extend([(2 * n + 2 * oi, 1.0), (2 * n + 2 * oi + 1, -1.0)])
            cvec[2 * n + 2 * oi:2 * n + 2 * oi + 2] = 1.0
        demand_rows.append(len(be))
        row(values, 1.0, True)
    supply_rows = []
    for si, i in enumerate(sources):
        values = [(2 * j, beta[c['key']] * target[pairs[c['key']]] / S[i]) for j, c in enumerate(cells) if pairs[c['key']][0] == i]
        if phase1:
            h = 2 * n + 2 * len(ods) + si
            values.append((h, -1.0))
            cvec[h] = 1.0
        supply_rows.append(len(br))
        row(values, 1.0)
    au = coo_matrix((uv, (ur, uc)), shape=(len(br), nv)).tocsc()
    ae = coo_matrix((ev, (er, ec)), shape=(len(be), nv)).tocsc()
    z = linprog(cvec, A_ub=au, b_ub=br, A_eq=ae, b_eq=be, bounds=(0, None), method='highs', options={'presolve': False, 'primal_feasibility_tolerance': 1e-09, 'dual_feasibility_tolerance': 1e-09, 'time_limit': 5.0})
    if z.x is None:
        return dict(status=z.status, cells=cells)
    lam = z.eqlin.marginals[demand_rows]
    mu = z.ineqlin.marginals[supply_rows]
    lower, cert = rational_lower(domains, pairs, target, beta, S, lam, mu, phase1)
    return dict(status=z.status, x=z.x[:2 * n], lower=lower, certificate=cert, cells=cells)

def search(domains, pairs, target, beta, S, bounders, floors, best, account, *, seconds=90, max_nodes=5000, rss_gib=2):
    started = time.monotonic()
    queue = [(-math.inf, 0, domains)]
    serial = 0
    nodes = []
    leaves = []
    status = 'UNRESOLVED_RESOURCE'
    Q = math.fsum(target.values())

    def submit(d, parent, decision):
        nonlocal serial
        serial += 1
        heapq.heappush(queue, (parent['lower'], serial, d))
        return dict(id=serial, decision=decision)
    while queue and len(nodes) < max_nodes and (time.monotonic() - started < seconds):
        if resource.getrusage(resource.RUSAGE_SELF).ru_maxrss > rss_gib * 1024 ** 2:
            break
        prior, nid, d = heapq.heappop(queue)
        z = propose(d, pairs, target, beta, S)
        if 'lower' not in z:
            z = propose(d, pairs, target, beta, S, True)
            if 'lower' not in z or z['lower'] <= 0:
                heapq.heappush(queue, (prior, nid, d))
                status = 'UNRESOLVED_LP_PROPOSAL'
                break
            rec = dict(id=nid, kind='INFEASIBLE_RATIONAL_FARKAS', lower=z['lower'], certificate=z['certificate'])
            nodes.append(rec)
            leaves.append(rec)
            continue
        lower = z['lower']
        rec = dict(id=nid, lower=lower, certificate=z['certificate'])
        nodes.append(rec)
        flows = {k: 0.0 for k in pairs}
        for j, c in enumerate(z['cells']):
            flows[c['key']] += max(0.0, float(z['x'][2 * j])) * target[pairs[c['key']]]
        candidate = account(flows)
        if candidate and candidate['cost'] < best['cost']:
            best = candidate
        if lower > best['cost'] + 1e-08:
            pass
        if lower >= best['cost'] - 1e-08:
            rec['kind'] = 'BOUND_PRUNED'
            leaves.append(rec)
            continue
        fractional = [(abs(float(z['x'][2 * j + 1]) - 0.5), j) for j in range(len(z['cells'])) if 1e-07 < z['x'][2 * j + 1] < 1 - 1e-07]
        if fractional:
            _, j = min(fractional)
            c = z['cells'][j]
            k = c['key']
            cc = {a: b for a, b in c.items() if a != 'key'}
            ix = d[k]['cells'].index(cc)
            yes = dict(d)
            yes[k] = dict(zero=False, cells=[cc])
            no = dict(d)
            no[k] = dict(zero=d[k]['zero'], cells=d[k]['cells'][:ix] + d[k]['cells'][ix + 1:])
            rec.update(kind='SPLIT_DISJUNCTION', key=k, index=ix)
            rec['children'] = [submit(yes, rec, 'CELL_ONLY'), submit(no, rec, 'COMPLEMENT')]
        else:
            active = [j for j in range(len(z['cells'])) if z['x'][2 * j + 1] > 1e-07]
            scores = []
            for j in active:
                c = z['cells'][j]
                k = c['key']
                q = flows[k]
                mid = (c['lo'] + c['hi']) / 2
                if mid in (c['lo'], c['hi']):
                    continue
                point = bounders[k].point(max(min(q, c['hi']), max(c['lo'], 1e-100)))
                deficit = point['annual_transport_usd2024_y'] - c['intercept']
                scores.append((deficit / Q, c['hi'] - c['lo'], j))
            if not scores:
                status = 'UNRESOLVED_FLOAT_DOMAIN'
                heapq.heappush(queue, (lower, nid, d))
                nodes.pop()
                break
            _, _, j = max(scores)
            c = z['cells'][j]
            k = c['key']
            cc = {a: b for a, b in c.items() if a != 'key'}
            ix = d[k]['cells'].index(cc)
            mid = (c['lo'] + c['hi']) / 2
            dc = []
            for lo, hi in ((c['lo'], mid), (mid, c['hi'])):
                a = bounders[k].cell(lo, hi)
                if lo == 0:
                    a['intercept'] = floors[k]
                dc.append(a)
            refined = dict(d)
            refined[k] = dict(zero=d[k]['zero'], cells=d[k]['cells'][:ix] + dc + d[k]['cells'][ix + 1:])
            rec.update(kind='REFINE_ENCLOSURE', key=k, index=ix, mid=mid, new_cells=dc)
            rec['children'] = [submit(refined, rec, 'REFINED_COVER')]
        if len(nodes) % 100 == 0:
            print(__import__('json').dumps(dict(nodes=len(nodes), queue=len(queue), upper=best['cost'], lower=queue[0][0], wall=time.monotonic() - started)), flush=True)
    if not queue:
        status = 'CANDIDATE_PASS_RATIONAL_CONDITIONAL_BOUND_PENDING_INDEPENDENT_AUDIT'
    lows = [x['lower'] for x in leaves if x['kind'] == 'BOUND_PRUNED'] + [x[0] for x in queue]
    lb = min(lows) if lows and math.isfinite(min(lows)) else None
    return dict(status=status, best=best, lower_bound=lb, gap_usd_kg=best['cost'] - lb if lb is not None else None, nodes=nodes, remaining_nodes=len(queue), root_domains=domains, wall_seconds=time.monotonic() - started, proof='Rational Lagrangian interval-domain covering tree; LP is a proposal only', result_scope='conditional_cost_search')
