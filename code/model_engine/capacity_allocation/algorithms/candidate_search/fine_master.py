from release_paths import release_root
from fractions import Fraction as F
from copy import deepcopy
import math, time
from proxy_lp_v2 import solve
from verify_proxy import verify

def virtual_columns(unit, certificate, S, D):
    i, j, mode, a, b = unit
    cp = F(certificate['production_floor'])
    tc = F(certificate['transport_floor'])
    cols = []
    for n, beta in enumerate(sorted(set((certificate['beta_min'], certificate['beta_max'])))):
        c = cp * F(beta) + tc
        cost = float(c)
        if F(cost) > c:
            cost = math.nextafter(cost, -math.inf)
        cap = math.nextafter(float(min(F(D), F(S) / F(beta))), math.inf)
        cols.append(dict(key='VIRTUAL__' + '__'.join(unit) + f'__{n}', supply_id=i, demand_id=j, cost=cost, beta=beta, cap=cap))
    return cols

def validate_unit(unit, certificate, columns):
    lo = F(certificate['beta_min'])
    hi = F(certificate['beta_max'])
    cp = F(certificate['production_floor'])
    tc = F(certificate['transport_floor'])
    for c in columns:
        beta = F(c['beta'])
        if (c['supply_id'], c['demand_id']) != unit[:2]:
            raise ValueError('UNIT_ENDPOINT')
        if not lo <= beta <= hi:
            raise ValueError('UNIT_MASS_INTERVAL')
        if cp * beta + tc > F(c['cost']):
            raise ValueError('UNIT_COST_BOUND_EXCEEDS_ACTUAL')

def physical_bridge(columns, S, D, p, physical):
    if p.get('branch') != 'SUPPLY_SATURATED_COST_FIRST':
        return None
    if physical.get('branch') != 'SUPPLY_SATURATED_COST_FIRST':
        return None
    keys = {c['key']: c for c in columns}

    def amount(flows):
        return sum((F(keys[k]['beta']) * F(q) for k, q in flows.items()), F())
    witness = physical['max_gross_witness']
    newg = amount(witness)
    oldg = amount(p['max_gross_witness'])
    grossproof = next((x for x in p['proofs'] if x['kind'] == 'MAX_GROSS'))
    upper = -F(*grossproof['certificate']['lower_fraction']) * 10 ** 6
    if not 0 <= upper - newg <= F(1):
        return None
    answer = deepcopy(p)
    answer['max_gross_witness'] = witness
    answer['max_gross_kg_y'] = float(newg)
    for proof in answer['proofs']:
        if proof['kind'] != 'FRACTIONAL_COST':
            continue
        cert = proof['certificate']
        lb = F(*cert['lower_fraction'])
        lb += F(cert['inequality_duals'][-1]) * (oldg - newg) / 10 ** 6
        cert['lower_fraction'] = [lb.numerator, lb.denominator]
    last = answer['proofs'][-1]
    lb = F(*last['certificate']['lower_fraction'])
    fmin = (newg - F(1)) / 10 ** 6 / max((F(c['beta']) for c in columns))
    if fmin <= 0:
        return None
    lower = F(last['lambda_value']) + min(F(), lb) / fmin
    annual = sum((F(keys[k]['cost']) * F(q) for k, q in p['flows'].items()), F())
    net = sum(map(F, p['flows'].values()), F())
    gap = annual / net - lower
    if not 0 <= gap <= F(1e-08):
        return None
    answer.update(lower_average_fraction=[lower.numerator, lower.denominator], lower_average=math.nextafter(float(lower), -math.inf), gap=float(gap))
    verify(columns, S, D, answer)
    return answer

def run(S, D, land_columns, certificates, oracle, *, initial=None, max_rounds=256, guard=lambda: None, receipt=lambda x: None, compress=False):
    priced = dict(initial or {})
    rounds = []
    start = time.monotonic()
    physical = None
    last_real_keys = None
    for unit, cols in priced.items():
        validate_unit(unit, certificates[unit], cols)
    for iteration in range(max_rounds):
        guard()
        real = list(land_columns)
        for u in sorted(priced):
            real.extend(priced[u])
        columns = list(real)
        virtual = {}
        for u, c in sorted(certificates.items()):
            if u in priced:
                continue
            vc = virtual_columns(u, c, S[u[0]], D[u[1]])
            columns.extend(vc)
            virtual.update(((r['key'], u) for r in vc))
        raw_virtual_count = len(virtual)
        if compress:
            from virtual_hull import lower_hull
            relaxed, _ = lower_hull(columns[len(real):], verify=True)
            columns = real + relaxed
            virtual = {c['key']: virtual[c['key']] for c in relaxed}
        coverage = dict(complete=True, unresolved_count=0, kind='BRANCH_INTERVAL_SUPERSET_WITH_EXACT_PORT_ORACLES')
        t = time.monotonic()
        p = solve(columns, S, D, coverage=coverage)
        verify(columns, S, D, p)
        realkeys = tuple((c['key'] for c in real))
        if realkeys and last_real_keys != realkeys:
            physical = solve(real, S, D, coverage=dict(complete=True, unresolved_count=0, kind='RESTRICTED_PHYSICAL_WITNESS_ONLY'))
            verify(real, S, D, physical)
            last_real_keys = realkeys
        bridged = physical_bridge(columns, S, D, p, physical) if physical else None
        if bridged is not None:
            p = bridged
        needed = sorted({virtual[k] for k in set(p['flows']) | set(p.get('max_gross_witness', {})) if k in virtual})
        r = dict(round=iteration, needed=[list(u) for u in needed], priced_branches=len(priced), virtual_columns=len(virtual), uncompressed_virtual_columns=raw_virtual_count, average=p.get('average_usd2024_kg'), branch=p.get('branch'), master_seconds=time.monotonic() - t, physical_saturation_bridge=bridged is not None)
        rounds.append(r)
        receipt(r)
        if not needed:
            if p['status'] == 'PASS_ZERO_CONFIGURABLE_COMPLETE_DOMAIN' and virtual:
                needed = sorted(set(virtual.values()))
            else:
                return (dict(status='PASS_FINE_LAZY_PROXY_REPRESENTATIVE', proxy=p, proof_columns=columns, priced_units=[list(u) for u in sorted(priced)], rounds=rounds, wall_seconds=time.monotonic() - start, formal_global_result=False), priced)
        if hasattr(oracle, 'prefetch'):
            oracle.prefetch(needed)
        for u in needed:
            guard()
            cc = oracle(u)
            validate_unit(u, certificates[u], cc)
            priced[u] = cc
    raise RuntimeError('UNRESOLVED_RESOURCE_FINE_MASTER_LIMIT')
