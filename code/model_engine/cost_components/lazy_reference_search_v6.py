from release_paths import release_root
from dataclasses import asdict, dataclass
import hashlib
import heapq
import math
from reference_scale_search_v6 import EPSILON_I4, SearchContractError, fingerprint, objective_cost

@dataclass(frozen=True)
class Block:
    key: str
    production_usd2024_kg: float
    leaf_count: int
    payload: dict

    def __post_init__(self):
        if not self.key or not math.isfinite(self.production_usd2024_kg) or self.production_usd2024_kg < 0:
            raise SearchContractError('INVALID_BLOCK_ID_OR_PRODUCTION')
        if type(self.leaf_count) is not int or self.leaf_count <= 0:
            raise SearchContractError('INVALID_BLOCK_LEAF_COUNT')
        fingerprint(self.payload)

def block_manifest(blocks):
    rows = sorted((asdict(b) for b in blocks), key=lambda x: x['key'])
    if len({r['key'] for r in rows}) != len(rows):
        raise SearchContractError('DUPLICATE_BLOCK')
    return fingerprint(rows)

def search_blocks(context, blocks, expand, evaluate_raw, indicator, expected_manifest, *, validation_only, emit=None):
    if validation_only is not True:
        raise SearchContractError('FORMAL_RELEASE_PENDING')
    if indicator not in ('I3', 'I4'):
        raise SearchContractError('UNKNOWN_INDICATOR')
    blocks = list(blocks)
    if block_manifest(blocks) != expected_manifest:
        raise SearchContractError('BLOCK_DOMAIN_MANIFEST_MISMATCH')
    heap, seen_candidates = ([], set())
    bounds, by_key = ({}, {})
    for b in blocks:
        lb = 0.0 if indicator == 'I3' else max(0.0, math.nextafter(b.production_usd2024_kg, -math.inf))
        bounds[b.key] = lb
        by_key[b.key] = b
        rank = 1 if b.payload.get('kind') == 'LAND' else 2
        heapq.heappush(heap, (lb, rank, b.key, None))
    incumbent, winner = (math.inf, None)
    unresolved, excluded, co_minima = ([], [], [])
    attempted, resolved_leaves, peak_heap = (0, 0, len(heap))
    counters = {}
    evaluated_hash = hashlib.sha256()

    def next_leaf(key, iterator):
        nonlocal resolved_leaves
        try:
            c = next(iterator)
        except StopIteration:
            if counters[key] != by_key[key].leaf_count:
                raise SearchContractError('BLOCK_ENUMERATION_INCOMPLETE_OR_EXTRA:' + key)
            return
        counters[key] += 1
        if counters[key] > by_key[key].leaf_count:
            raise SearchContractError('BLOCK_ENUMERATION_EXTRA:' + key)
        if c.production_usd2024_per_kg_gate != by_key[key].production_usd2024_kg:
            raise SearchContractError('BLOCK_PRODUCTION_BOUND_MISMATCH')
        if c.candidate_id in seen_candidates:
            raise SearchContractError('DUPLICATE_CANDIDATE_ACROSS_BLOCKS')
        seen_candidates.add(c.candidate_id)
        heapq.heappush(heap, (bounds[key], 0, key, (c, iterator)))
    while heap:
        peak_heap = max(peak_heap, len(heap))
        if winner is not None and heap[0][0] > incumbent + EPSILON_I4:
            break
        lb, rank, key, cursor = heapq.heappop(heap)
        if cursor is None:
            b = by_key[key]
            before = fingerprint(asdict(b))
            result = expand(b)
            if fingerprint(asdict(b)) != before:
                raise SearchContractError('BLOCK_MUTATED_DURING_EXPANSION')
            status = result.get('status')
            if status in ('cost_method_unresolved', 'UNRESOLVED_RESOURCE'):
                unresolved.append({'block_key': key, 'lower_bound': lb, 'status': status, 'leaf_count': b.leaf_count})
            elif status == 'UNREACHABLE':
                certificate = result.get('certificate', {})
                if certificate.get('certificate') != 'DIFFERENT_COMPLETE_FROZEN_MARNET_COMPONENTS' or certificate.get('status') != 'UNREACHABLE' or (not certificate.get('identity_sha256')):
                    raise SearchContractError('UNSUPPORTED_COMPLETE_UNREACHABLE')
                excluded.append({'block_key': key, 'leaf_count': b.leaf_count, 'certificate': certificate})
            elif status == 'READY':
                counters[key] = 0
                next_leaf(key, iter(result['candidates']))
            else:
                raise SearchContractError('UNKNOWN_EXPANSION_STATUS')
            continue
        c, iterator = cursor
        before = fingerprint(asdict(c))
        raw = evaluate_raw(context, c)
        if fingerprint(asdict(c)) != before:
            raise SearchContractError('CANDIDATE_MUTATED_DURING_EVALUATION')
        attempted += 1
        if raw.get('status') in ('cost_method_unresolved', 'UNRESOLVED_RESOURCE'):
            row = {'candidate_id': c.candidate_id, 'block_key': key, 'lower_bound': lb, 'status': raw['status']}
            unresolved.append(row)
        else:
            score = objective_cost(context, c, raw, indicator)
            if not math.isfinite(score) or lb > score + EPSILON_I4:
                raise SearchContractError('BLOCK_LB_OR_FINITE_OBJECTIVE_FAIL')
            resolved_leaves += 1
            row = {'candidate_id': c.candidate_id, 'supply_id': c.supply_id, 'status': 'EVALUATED_RAW', 'cost_usd2024_kg': score, 'route_recovery': raw['net_delivery_kg_y'] / raw['upstream_h2_kg_y']}
            if (score, c.candidate_id) < (incumbent, winner or ''):
                incumbent, winner = (score, c.candidate_id)
            co_minima = [r for r in co_minima if r['cost_usd2024_kg'] <= incumbent + EPSILON_I4]
            if score <= incumbent + EPSILON_I4:
                co_minima.append(row)
        evaluated_hash.update(fingerprint(row).encode() + b'\n')
        if emit is not None:
            emit(row)
        next_leaf(key, iterator)
    remaining = [{'block_key': key, 'lower_bound': lb, 'remaining_leaf_count': by_key[key].leaf_count - (counters.get(key, 0) - int(cursor is not None))} for lb, _, key, cursor in sorted(heap)]
    all_remaining = remaining + unresolved
    minimum_lb = min((r['lower_bound'] for r in all_remaining), default=math.inf)
    certified = winner is not None and minimum_lb >= incumbent - EPSILON_I4
    co_min_certified = certified and all((r['lower_bound'] > incumbent + EPSILON_I4 for r in unresolved))
    logical_count = sum((b.leaf_count for b in blocks))
    accounted = attempted + sum((r['remaining_leaf_count'] for r in remaining)) + sum((r['leaf_count'] for r in excluded)) + sum((r.get('leaf_count', 0) for r in unresolved))
    if accounted != logical_count:
        raise SearchContractError('LOGICAL_DOMAIN_COVERAGE_ACCOUNTING_FAIL')
    status = 'PASS_MINIMUM_WITHIN_REGISTERED_TOLERANCE' if certified else 'NO_ELIGIBLE_CANDIDATE_IN_REGISTERED_DOMAIN' if not logical_count or logical_count == sum((r['leaf_count'] for r in excluded)) else 'UNRESOLVED_POTENTIAL_IMPROVEMENT'
    return {'status': status, 'context_stable_key': context.stable_key, 'indicator': indicator, 'candidate_block_manifest_sha256': expected_manifest, 'logical_leaf_count': logical_count, 'attempted_leaf_count': attempted, 'resolved_leaf_count': resolved_leaves, 'accounted_leaf_count': accounted, 'remaining_blocks': remaining, 'unresolved': unresolved, 'complete_component_exclusions': excluded, 'winner_candidate_id': winner, 'incumbent_usd2024_kg': incumbent if winner else None, 'certified_minimum_usd2024_kg': incumbent if certified else None, 'min_remaining_lower_bound': minimum_lb if math.isfinite(minimum_lb) else None, 'strict_LB_stop_pass': certified, 'co_minimum_efficiency_certified': co_min_certified, 'co_minimum_route_efficiency_lower_bound': min((r['route_recovery'] for r in co_minima), default=None) if co_min_certified else None, 'I5_I6_bilateral_input_certified': indicator == 'I4' and co_min_certified, 'evaluated_sequence_sha256': evaluated_hash.hexdigest(), 'peak_frontier_size': peak_heap, 'epsilon_cost_usd2024_kg': EPSILON_I4, 'pmax_used': False, 'bound_proof': 'NONNEGATIVE_RAW_COST_AND_RECOVERY_LE_ONE_ONLY', 'global_throughput_certified': False}
