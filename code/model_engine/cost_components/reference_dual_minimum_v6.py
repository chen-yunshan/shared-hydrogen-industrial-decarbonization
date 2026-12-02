from release_paths import release_root
from dataclasses import asdict
import hashlib
import math
from reference_scale_search_v6 import EPSILON_I4, SearchContractError, fingerprint, objective_cost

def reduce_bilateral(context, supply_id, evaluations, *, expected_attempts, logical_leaf_count, certified_unreachable_leaves, domain_manifest_sha256):
    counts = (expected_attempts, logical_leaf_count, certified_unreachable_leaves)
    if any((type(v) is not int or v < 0 for v in counts)):
        raise SearchContractError('INVALID_DOMAIN_COUNTS')
    if expected_attempts + certified_unreachable_leaves != logical_leaf_count:
        raise SearchContractError('INCOMPLETE_BILATERAL_DOMAIN_ACCOUNTING')
    if len(domain_manifest_sha256) != 64 or any((v not in '0123456789abcdef' for v in domain_manifest_sha256)):
        raise SearchContractError('DOMAIN_MANIFEST_REQUIRED')
    winners = {'I3': None, 'I4': None}
    minima = {'I3': math.inf, 'I4': math.inf}
    ties = {'I3': [], 'I4': []}
    unresolved = []
    seen = set()
    sequence = hashlib.sha256()
    production = None
    for candidate, raw in evaluations:
        if candidate.supply_id != supply_id or candidate.candidate_id in seen:
            raise SearchContractError('MIXED_SUPPLY_OR_DUPLICATE_BILATERAL_CANDIDATE')
        seen.add(candidate.candidate_id)
        if len(seen) > expected_attempts:
            raise SearchContractError('EXTRA_BILATERAL_CANDIDATE')
        cp = candidate.production_usd2024_per_kg_gate
        if production is None:
            production = cp
        if cp != production:
            raise SearchContractError('BILATERAL_PRODUCTION_PRICE_CHANGED')
        if raw.get('status') in ('cost_method_unresolved', 'UNRESOLVED_RESOURCE'):
            row = {'candidate_id': candidate.candidate_id, 'status': raw['status'], 'I3_lower_bound': 0.0, 'I4_lower_bound': max(0.0, math.nextafter(cp, -math.inf))}
            unresolved.append(row)
        else:
            row = {'candidate_id': candidate.candidate_id, 'status': 'EVALUATED_RAW', 'route_recovery': raw['net_delivery_kg_y'] / raw['upstream_h2_kg_y']}
            for indicator in ('I3', 'I4'):
                score = objective_cost(context, candidate, raw, indicator)
                if not math.isfinite(score):
                    raise SearchContractError('NONFINITE_OBJECTIVE')
                row[indicator] = score
                if (score, candidate.candidate_id) < (minima[indicator], winners[indicator] or ''):
                    minima[indicator], winners[indicator] = (score, candidate.candidate_id)
                ties[indicator] = [r for r in ties[indicator] if r['cost_usd2024_kg'] <= minima[indicator] + EPSILON_I4]
                if score <= minima[indicator] + EPSILON_I4:
                    ties[indicator].append({'candidate_id': candidate.candidate_id, 'cost_usd2024_kg': score, 'route_recovery': row['route_recovery']})
        sequence.update(fingerprint(row).encode() + b'\n')
    if len(seen) != expected_attempts:
        raise SearchContractError('TRUNCATED_BILATERAL_CANDIDATE_STREAM')
    answers = {}
    for indicator in ('I3', 'I4'):
        lb = min((r[indicator + '_lower_bound'] for r in unresolved), default=math.inf)
        has_winner = winners[indicator] is not None
        certified = has_winner and lb >= minima[indicator] - EPSILON_I4
        tie_certified = certified and lb > minima[indicator] + EPSILON_I4
        answers[indicator] = {'status': 'PASS_MINIMUM_WITHIN_REGISTERED_TOLERANCE' if certified else 'NO_ELIGIBLE_CANDIDATE_IN_REGISTERED_DOMAIN' if not expected_attempts else 'UNRESOLVED_POTENTIAL_IMPROVEMENT', 'winner_candidate_id': winners[indicator], 'incumbent_usd2024_kg': minima[indicator] if has_winner else None, 'certified_minimum_usd2024_kg': minima[indicator] if certified else None, 'min_remaining_lower_bound': lb if math.isfinite(lb) else None, 'strict_LB_stop_pass': certified, 'co_minimum_efficiency_certified': tie_certified, 'co_minimum_route_efficiency_lower_bound': min((r['route_recovery'] for r in ties[indicator]), default=None) if tie_certified else None, 'co_minima': sorted(ties[indicator], key=lambda r: r['candidate_id']), 'co_minima_are_evaluated_subset_only_until_certified': not tie_certified, 'I5_I6_bilateral_input_certified': indicator == 'I4' and tie_certified, 'pmax_used': False}
    return {'schema': 'V6_DUAL_BILATERAL_REFERENCE_MINIMUM_1', 'stable_key': 'BILAT-' + fingerprint({'context': asdict(context), 'supply_id': supply_id}), 'context_stable_key': context.stable_key, 'supply_id': supply_id, 'domain_manifest_sha256': domain_manifest_sha256, 'logical_leaf_count': logical_leaf_count, 'attempted_leaf_count': len(seen), 'certified_unreachable_leaf_count': certified_unreachable_leaves, 'unresolved': unresolved, 'evaluated_sequence_sha256': sequence.hexdigest(), 'answers': answers, 'epsilon_cost_usd2024_kg': EPSILON_I4, 'unvisited_leaves': 0, 'old_LB_or_cost_used': False}

def reduce_demand(context, bilateral_rows, expected_supply_ids):
    expected = set(expected_supply_ids)
    rows = list(bilateral_rows)
    ids = [r['supply_id'] for r in rows]
    if len(ids) != len(set(ids)) or set(ids) != expected:
        raise SearchContractError('DEMAND_SUPPLY_DOMAIN_INCOMPLETE_OR_DUPLICATED')
    if any((r['context_stable_key'] != context.stable_key for r in rows)):
        raise SearchContractError('CROSS_SCENARIO_DEMAND_REDUCTION')
    answers = {}
    for indicator in ('I3', 'I4'):
        valid = [(r, r['answers'][indicator]) for r in rows if r['answers'][indicator]['incumbent_usd2024_kg'] is not None]
        unresolved_bounds = [u[indicator + '_lower_bound'] for r in rows for u in r['unresolved']]
        lb = min(unresolved_bounds, default=math.inf)
        if not valid:
            answers[indicator] = {'status': 'UNRESOLVED_POTENTIAL_IMPROVEMENT' if unresolved_bounds else 'NO_ELIGIBLE_CANDIDATE_IN_REGISTERED_DOMAIN', 'winner_supply_id': None, 'winner_candidate_id': None, 'certified_minimum_usd2024_kg': None, 'strict_LB_stop_pass': False, 'I5_I6_bilateral_input_certified': False}
            continue
        row, win = min(valid, key=lambda ra: (ra[1]['incumbent_usd2024_kg'], ra[1]['winner_candidate_id']))
        value = win['incumbent_usd2024_kg']
        certified = lb >= value - EPSILON_I4
        tie_certified = certified and lb > value + EPSILON_I4
        co = [t for r, a in valid for t in a['co_minima'] if t['cost_usd2024_kg'] <= value + EPSILON_I4]
        answers[indicator] = {'status': 'PASS_MINIMUM_WITHIN_REGISTERED_TOLERANCE' if certified else 'UNRESOLVED_POTENTIAL_IMPROVEMENT', 'winner_supply_id': row['supply_id'], 'winner_candidate_id': win['winner_candidate_id'], 'certified_minimum_usd2024_kg': value if certified else None, 'strict_LB_stop_pass': certified, 'min_remaining_lower_bound': lb if math.isfinite(lb) else None, 'co_minimum_efficiency_certified': tie_certified, 'co_minimum_route_efficiency_lower_bound': min((r['route_recovery'] for r in co), default=None) if tie_certified else None, 'I5_I6_bilateral_input_certified': False}
    return {'schema': 'V6_DEMAND_REFERENCE_MINIMUM_1', 'context_stable_key': context.stable_key, 'answers': answers, 'bilateral_rows': len(rows), 'all_bilateral_I5_I6_inputs_complete': all((r['answers']['I4']['I5_I6_bilateral_input_certified'] or r['answers']['I4']['status'] == 'NO_ELIGIBLE_CANDIDATE_IN_REGISTERED_DOMAIN' for r in rows)), 'I5_I6_bilateral_input_certified': False}
