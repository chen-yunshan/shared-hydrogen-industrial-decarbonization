from release_paths import release_root
import time
from fine_master import virtual_columns, validate_unit, physical_bridge
from virtual_hull import lower_hull
from proxy_lp_v2 import solve
from verify_proxy import verify

def groups(certificates):
    if hasattr(certificates, 'iter_groups'):
        yield from certificates.iter_groups()
        return
    import itertools
    for pair, items in itertools.groupby(sorted(certificates), key=lambda u: u[:2]):
        yield (pair, [(u, certificates[u]) for u in items])

def run(S, D, land_columns, certificates, oracle, *, initial=None, max_rounds=256, guard=lambda: None, receipt=lambda x: None):
    priced = dict(initial or {})
    rounds = []
    start = time.monotonic()
    physical = None
    last_real_keys = None
    for u, cc in priced.items():
        validate_unit(u, certificates[u], cc)
    for iteration in range(max_rounds):
        guard()
        real = list(land_columns)
        for u in sorted(priced):
            real.extend(priced[u])
        columns = list(real)
        virtual = {}
        raw_count = 0
        for pair, items in groups(certificates):
            guard()
            local = []
            mapping = {}
            for u, c in items:
                if u in priced:
                    continue
                rows = virtual_columns(u, c, S[u[0]], D[u[1]])
                local.extend(rows)
                mapping.update(((r['key'], u) for r in rows))
                raw_count += len(rows)
            reduced, _ = lower_hull(local, verify=True)
            columns.extend(reduced)
            virtual.update(((c['key'], mapping[c['key']]) for c in reduced))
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
        row = dict(round=iteration, needed=[list(u) for u in needed], priced_branches=len(priced), virtual_columns=len(virtual), uncompressed_virtual_columns=raw_count, average=p.get('average_usd2024_kg'), branch=p.get('branch'), master_seconds=time.monotonic() - t, physical_saturation_bridge=bridged is not None)
        rounds.append(row)
        receipt(row)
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
