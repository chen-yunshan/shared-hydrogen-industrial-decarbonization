from release_paths import release_root
from dataclasses import asdict
import math
from pathlib import Path
import json
import numpy as np
from reference_scale_search_v6 import Context, METHOD_ID, fingerprint
HERE = Path(__file__).resolve().parent
PROBS = (0.1, 0.25, 0.5, 0.75, 0.9, 0.95)
MINIMUM = 'PASS_MINIMUM_WITHIN_REGISTERED_TOLERANCE'
EMPTY = 'NO_ELIGIBLE_CANDIDATE_IN_REGISTERED_DOMAIN'

class ThresholdContractError(ValueError):
    pass

def require(condition, message):
    if not condition:
        raise ThresholdContractError(message)

def quantiles(finite_rows, equal_weight=False):
    rows = sorted(finite_rows, key=lambda r: (r['I4_ref_usd2024_kg'], r['demand_id']))
    require(bool(rows), 'NO_FINITE_REFERENCE_DISTRIBUTION')
    values = np.array([r['I4_ref_usd2024_kg'] for r in rows], dtype=np.float64)
    weights = np.array([1.0 if equal_weight else r['demand_kg_y'] for r in rows], dtype=np.float64)
    require(bool(np.all(np.isfinite(values)) and np.all(values >= 0)), 'INVALID_COST')
    require(bool(np.all(np.isfinite(weights)) and np.all(weights > 0)), 'INVALID_DEMAND_WEIGHT')
    total = weights.sum()
    require(bool(np.isfinite(total)), 'NONFINITE_WEIGHT_SUM')
    cumulative = np.cumsum(weights) / total
    return [float(np.interp(p, cumulative, values)) for p in PROBS]

def build_reference(rows, frozen_contexts, demand_weights, expected_weights_hash, expected_contexts_hash, accepted_i4_results_hash, decision):
    require(decision['reference_stage'] == 1 and decision['reference_boundary'] == 'C1' and (decision['reference_q_net_kg_y'] == 30000000) and (tuple(decision['quantiles']) == PROBS) and (decision['recompute_percentiles_for_other_scales'] is False), 'UNAPPROVED_THRESHOLD_DECISION')
    require(fingerprint(demand_weights) == expected_weights_hash, 'FROZEN_DEMAND_HASH_MISMATCH')
    require(bool(demand_weights), 'EMPTY_DEMAND_UNIVERSE')
    require(all((isinstance(k, str) and k and isinstance(v, (int, float)) and (not isinstance(v, bool)) and math.isfinite(v) and (v > 0) for k, v in demand_weights.items())), 'INVALID_DEMAND_UNIVERSE')
    contexts = sorted(frozen_contexts, key=lambda c: c['context_stable_key'])
    ordered_rows = sorted(rows, key=lambda r: r['context_stable_key'])
    require(fingerprint(contexts) == expected_contexts_hash, 'FROZEN_CONTEXT_HASH_MISMATCH')
    require(fingerprint(ordered_rows) == accepted_i4_results_hash, 'ACCEPTED_I4_HASH_MISMATCH')
    expected = {}
    for record in contexts:
        ctx = Context(**record['context'])
        require(ctx.stage == 1 and ctx.boundary_case == 'C1' and (ctx.q_ref_net_kg_y == 30000000) and (ctx.technology_case in ('ALK', 'PEM')), 'NONREFERENCE_CONTEXT')
        require(ctx.stable_key == record['context_stable_key'], 'INVALID_CONTEXT_STABLE_KEY')
        key = (ctx.demand_id, ctx.technology_case)
        require(key not in expected, 'DUPLICATE_REFERENCE_CONTEXT')
        expected[key] = record
    universe = {(d, t) for d in demand_weights for t in ('ALK', 'PEM')}
    require(set(expected) == universe, 'INCOMPLETE_GLOBAL_REFERENCE_CONTEXTS')
    results = {}
    for row in ordered_rows:
        ctx = row['context']
        key = (ctx['demand_id'], ctx['technology_case'])
        require(key in expected and key not in results, 'UNEXPECTED_OR_DUPLICATE_I4_KEY')
        require(ctx == expected[key]['context'] and row['context_stable_key'] == expected[key]['context_stable_key'], 'STALE_I4_CONTEXT')
        require(row['indicator'] == 'I4' and row['pmax_used'] is False, 'NOT_UNTRUNCATED_I4')
        require(row['cost_model'] == 'FIXED_REFERENCE_SCALE_RAW_PROXY_ROAD_EXACT_MARNET', 'WRONG_COST_MODEL')
        if row['status'] == MINIMUM:
            value = row['certified_minimum_usd2024_kg']
            require(row['strict_LB_stop_pass'] is True and isinstance(value, (int, float)) and math.isfinite(value) and (value >= 0) and (row['domain_size'] > 0), 'UNCERTIFIED_I4_MINIMUM')
            results[key] = value
        elif row['status'] == EMPTY:
            require(row['domain_size'] == 0 and row['certified_minimum_usd2024_kg'] is None and (not row['remaining']), 'INVALID_EMPTY_DOMAIN_CERTIFICATE')
            results[key] = None
        else:
            raise ThresholdContractError('UNRESOLVED_REFERENCE_DEMAND_CANNOT_BE_DROPPED')
    require(set(results) == universe, 'INCOMPLETE_GLOBAL_I4_COVERAGE')
    finite = []
    excluded = []
    separate = {'ALK': [], 'PEM': []}
    for d, weight in sorted(demand_weights.items()):
        costs = {t: results[d, t] for t in ('ALK', 'PEM')}
        for t, value in costs.items():
            if value is not None:
                separate[t].append({'demand_id': d, 'demand_kg_y': weight, 'I4_ref_usd2024_kg': value})
        available = [v for v in costs.values() if v is not None]
        if available:
            finite.append({'demand_id': d, 'demand_kg_y': weight, 'I4_ref_usd2024_kg': min(available), 'technology_costs': costs})
        else:
            excluded.append({'demand_id': d, 'demand_kg_y': weight, 'reason': 'BOTH_TECHNOLOGIES_CERTIFIED_EMPTY_ELIGIBLE_DOMAIN'})
    artifact = {'schema_version': 'I5_I6_COMMON_THRESHOLD_V6_1', 'method_id': METHOD_ID, 'status': 'PASS_COMMON_REFERENCE_THRESHOLDS', 'reference_stage': 1, 'reference_boundary': 'C1', 'reference_q_net_kg_y': 30000000, 'decision_hash': fingerprint(decision), 'frozen_demand_hash': expected_weights_hash, 'frozen_contexts_hash': expected_contexts_hash, 'accepted_I4_results_hash': accepted_i4_results_hash, 'quantiles': list(PROBS), 'price_unit': 'USD2024_PER_KG_NET_DELIVERED_H2', 'common_absolute_thresholds': quantiles(finite), 'equal_facility_weight_sensitivity_not_replacement': quantiles(finite, equal_weight=True), 'separate_technology_diagnostics_not_replacement': {t: {'weighted_quantiles': quantiles(v) if v else None, 'finite_demands': len(v), 'finite_demand_kg_y': math.fsum((r['demand_kg_y'] for r in v))} for t, v in separate.items()}, 'reference_distribution': finite, 'excluded_certified_empty_domains': excluded, 'total_demand_count': len(demand_weights), 'finite_demand_count': len(finite), 'total_demand_kg_y': math.fsum(demand_weights.values()), 'excluded_demand_kg_y': math.fsum((r['demand_kg_y'] for r in excluded)), 'allocation_threshold_screen': False, 'numpy_version': np.__version__}
    artifact['stable_key'] = 'THRESHOLD-' + fingerprint(artifact)
    return artifact

def common_thresholds(artifact, expected_artifact_hash, stage, boundary, scale, technology):
    require(fingerprint(artifact) == expected_artifact_hash, 'STALE_THRESHOLD_ARTIFACT')
    require(artifact['stable_key'] == 'THRESHOLD-' + fingerprint({k: v for k, v in artifact.items() if k != 'stable_key'}), 'THRESHOLD_STABLE_KEY_MISMATCH')
    require(artifact['method_id'] == METHOD_ID and artifact['reference_q_net_kg_y'] == 30000000, 'WRONG_REFERENCE_METHOD')
    require(stage in (1, 2, 3) and boundary in ('C0', 'C1') and (scale in (10000000, 30000000, 100000000)) and isinstance(technology, str) and bool(technology), 'UNREGISTERED_APPLICATION_CONTEXT')
    return tuple(artifact['common_absolute_thresholds'])
