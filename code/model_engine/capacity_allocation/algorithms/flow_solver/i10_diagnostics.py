from release_paths import release_root
from copy import deepcopy
import hashlib, math, statistics
from proxy_lp_v2 import solve
from verify_proxy import verify
from i10_interface import audit_stratum
DECISION = 'zero-cost-source-diagnostics'

def gross(columns, flows):
    grouped = {}
    for c in columns:
        grouped.setdefault(c['supply_id'], []).append(c['beta'] * flows.get(c['key'], 0.0))
    return {i: math.fsum(v) for i, v in grouped.items()}

def cost_components(bank):
    result = {}
    for c in bank['columns']:
        k = c['key']
        r = bank['requests'][k]
        p = bank['prices'][k]
        production = r['candidate']['production_usd2024_per_kg_gate'] * p['upstream_at_reference_kg_y'] / p['reference_net_kg_y']
        transport = c['cost'] - production
        if transport < 0:
            raise ValueError('I10_COST_COMPONENT_NEGATIVE')
        result[k] = dict(production=production, transport=transport)
    return result

def diagnose(supply_id, columns, supplies, demands, baseline, components, *, epsilon_G=1.0):
    base = gross(columns, baseline['flows']).get(supply_id, 0.0)
    experiments = []
    for factor in ('production', 'transport'):
        cc = [dict(c, cost=components[c['key']]['transport' if factor == 'production' else 'production']) if c['supply_id'] == supply_id else c for c in columns]
        result = solve(cc, supplies, demands, coverage=baseline['coverage'], epsilon_G=epsilon_G)
        independent = verify(cc, supplies, demands, result)
        if result.get('branch') != baseline.get('branch'):
            raise ValueError('I10_DIAGNOSTIC_CHANGED_SHORT_SIDE')
        use = gross(cc, result['flows']).get(supply_id, 0.0)
        experiments.append(dict(factor=factor, utilized_kg_y=use, change_kg_y=use - base, positive_response=use > base + epsilon_G, proxy=result, independent=independent, losses_capacities_candidates_ports_unchanged=True))
    changed = any((x['positive_response'] for x in experiments))
    return dict(status='PASS_CERTIFIED_SINGLE_FACTOR_DIAGNOSTIC', supply_id=supply_id, user_decision=DECISION, baseline_gross_kg_y=base, experiments=experiments, classification_changed=changed, reviewed_classification='cost_priority_substitution_or_capacity_competition' if changed else 'mixed_or_unresolved', interpretation='Fixed priced candidate/port model only; no causal or unrestricted RAW claim', formal_result=False)

def strata(rows, source_metadata, supplies, *, scenario, boundary):
    median = statistics.median(supplies.values())
    groups = {}
    for r in rows:
        i = r['supply_id']
        region = source_metadata[i]['iso3']
        key = (1, boundary, scenario, region, 'HIGH' if supplies[i] >= median else 'LOW', r['classification_basis'])
        groups.setdefault(key, []).append(dict(r, sample_order_key=hashlib.sha256(('I10_20261010|' + i).encode()).hexdigest()))
    return (groups, dict(region='frozen supply ISO3', scale='global scenario source capacity median', median_kg_y=median, ordering='sha256(I10_20261010|supply_id)', stop='95% Wilson halfwidth <=0.10 OR stratum exhausted; unselected remain ambiguous', factors=['zero_source_production_cost', 'zero_source_transport_cost'], epsilon_response_kg_y=1.0))

def audit(groups, callback):
    return {str(key): audit_stratum(rows, callback) for key, rows in sorted(groups.items())}

def source_components(index, store, supply_id):
    from controls import digest
    result = {}
    for ref in index['atoms']:
        if ref['supply_id'] != supply_id:
            continue
        bank = store.read(ref['key'])
        if bank is None or digest(bank) != ref['payload_sha256']:
            raise ValueError('I10_PRICING_ATOM_HASH')
        result.update(cost_components(bank))
    return result
