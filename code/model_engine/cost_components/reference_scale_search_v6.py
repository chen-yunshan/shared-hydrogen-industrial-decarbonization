from release_paths import release_root
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import math
METHOD_ID = 'GLOBAL_ACCESSIBILITY_REFERENCE_SCALE_RAW_PROXY_ROAD_V6_20260918'
EPSILON_I4 = 2e-07
SCALES = (10000000, 30000000, 100000000)

class SearchContractError(ValueError):
    pass

def fingerprint(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()

@dataclass(frozen=True)
class Context:
    stage: int
    scenario_id: str
    technology_case: str
    boundary_case: str
    demand_id: str
    q_ref_net_kg_y: int
    formula_dependency_hash: str
    supply_contract_hash: str
    power_contract_hash: str
    distance_contract_hash: str
    c0_policy_hash: str
    method_id: str = METHOD_ID

    def __post_init__(self):
        if self.method_id != METHOD_ID or self.stage not in (1, 2, 3) or self.boundary_case not in ('C0', 'C1') or (self.q_ref_net_kg_y not in SCALES):
            raise SearchContractError('INVALID_FROZEN_REFERENCE_CONTEXT')
        if any((not isinstance(v, (str, int)) or v == '' for v in asdict(self).values())):
            raise SearchContractError('INCOMPLETE_CONTEXT')
        for k, v in asdict(self).items():
            if k.endswith('_hash') and (len(v) != 64 or any((c not in '0123456789abcdef' for c in v))):
                raise SearchContractError('INVALID_DEPENDENCY_SHA256:' + k)

    @property
    def stable_key(self):
        return 'REF-' + fingerprint(asdict(self))

@dataclass(frozen=True)
class Candidate:
    candidate_id: str
    supply_id: str
    production_usd2024_per_kg_gate: float
    route_inputs: dict

    def __post_init__(self):
        if not self.candidate_id or not self.supply_id or (not math.isfinite(self.production_usd2024_per_kg_gate)) or (self.production_usd2024_per_kg_gate < 0):
            raise SearchContractError('INVALID_CANDIDATE')
        fingerprint(self.route_inputs)

def domain_hash(candidates):
    rows = sorted((asdict(c) for c in candidates), key=lambda r: r['candidate_id'])
    if len({r['candidate_id'] for r in rows}) != len(rows):
        raise SearchContractError('DUPLICATE_CANDIDATE_ID')
    return fingerprint(rows)

def objective_cost(context, candidate, raw, indicator):
    if raw['status'] != 'EVALUATED_RAW':
        raise SearchContractError('RAW_STATUS_NOT_EVALUATED')
    if raw.get('context_stable_key') != context.stable_key or raw.get('candidate_input_hash') != fingerprint(asdict(candidate)):
        raise SearchContractError('STALE_OR_CROSS_SCENARIO_RAW_CACHE')
    q = float(raw['net_delivery_kg_y'])
    up = float(raw['upstream_h2_kg_y'])
    cost = float(raw['annual_transport_cost_usd2024_y'])
    if not all((math.isfinite(v) for v in (q, up, cost))) or q != context.q_ref_net_kg_y or up < q or (cost < 0):
        raise SearchContractError('RAW_MASS_COST_OR_REFERENCE_SCALE_FAIL')
    if raw.get('includes_production_cost') is not False:
        raise SearchContractError('RAW_PRODUCTION_DOUBLE_COUNT')
    if raw.get('cost_basis') != 'RAW_INTEGER_EQUIPMENT':
        raise SearchContractError('LCM_OR_UNKNOWN_COST_BASIS_NOT_ALLOWED')
    if indicator == 'I3':
        return cost / q
    if indicator == 'I4':
        return candidate.production_usd2024_per_kg_gate / (q / up) + cost / q
    raise SearchContractError('UNKNOWN_INDICATOR')

def safe_lower_bound(candidate, indicator):
    if indicator == 'I3':
        return 0.0
    if indicator == 'I4':
        return max(0.0, math.nextafter(candidate.production_usd2024_per_kg_gate, -math.inf))
    raise SearchContractError('UNKNOWN_INDICATOR')

def search(context, candidates, evaluate_raw, indicator, expected_domain_hash):
    candidates = list(candidates)
    if domain_hash(candidates) != expected_domain_hash:
        raise SearchContractError('CANDIDATE_DOMAIN_HASH_MISMATCH')
    queue = sorted(candidates, key=lambda c: (safe_lower_bound(c, indicator), c.candidate_id))
    value = math.inf
    winner = None
    ledger = []
    unresolved = []
    unvisited = []
    for pos, candidate in enumerate(queue):
        lb = safe_lower_bound(candidate, indicator)
        if winner is not None and lb > value + EPSILON_I4:
            unvisited = [{'candidate_id': c.candidate_id, 'lower_bound': safe_lower_bound(c, indicator)} for c in queue[pos:]]
            break
        before = fingerprint(asdict(candidate))
        raw = evaluate_raw(context, candidate)
        if fingerprint(asdict(candidate)) != before:
            raise SearchContractError('CANDIDATE_MUTATED_DURING_EVALUATION')
        if raw.get('status') in ('cost_method_unresolved', 'UNRESOLVED_RESOURCE'):
            unresolved.append({'candidate_id': candidate.candidate_id, 'lower_bound': lb, 'status': raw['status']})
            ledger.append({'candidate_id': candidate.candidate_id, 'status': raw['status']})
            continue
        score = objective_cost(context, candidate, raw, indicator)
        if not math.isfinite(score):
            raise SearchContractError('NONFINITE_OBJECTIVE')
        if lb > score + EPSILON_I4:
            raise SearchContractError('NEW_LOWER_BOUND_EXCEEDS_RAW_COST')
        ledger.append({'candidate_id': candidate.candidate_id, 'supply_id': candidate.supply_id, 'status': 'EVALUATED_RAW', 'cost_usd2024_kg': score, 'route_recovery': raw['net_delivery_kg_y'] / raw['upstream_h2_kg_y']})
        if (score, candidate.candidate_id) < (value, winner or ''):
            value, winner = (score, candidate.candidate_id)
    remaining = unvisited + unresolved
    min_remaining = min((r['lower_bound'] for r in remaining), default=math.inf)
    incomplete = any((r['lower_bound'] < value - EPSILON_I4 for r in unresolved))
    certified = winner is not None and (not incomplete) and (min_remaining >= value - EPSILON_I4)
    tie_efficiency_certified = certified and all((r['lower_bound'] > value + EPSILON_I4 for r in unresolved))
    co_minima = [r for r in ledger if r['status'] == 'EVALUATED_RAW' and r['cost_usd2024_kg'] <= value + EPSILON_I4]
    if not candidates:
        status = 'NO_ELIGIBLE_CANDIDATE_IN_REGISTERED_DOMAIN'
    elif certified:
        status = 'PASS_MINIMUM_WITHIN_REGISTERED_TOLERANCE'
    else:
        status = 'UNRESOLVED_POTENTIAL_IMPROVEMENT'
    return {'context': asdict(context), 'context_stable_key': context.stable_key, 'indicator': indicator, 'status': status, 'certified_minimum_usd2024_kg': value if certified else None, 'incumbent_usd2024_kg': value if winner is not None else None, 'winner_candidate_id': winner, 'candidate_domain_hash': expected_domain_hash, 'domain_size': len(candidates), 'evaluated_or_attempted': ledger, 'remaining': remaining, 'min_remaining_lower_bound': None if min_remaining == math.inf else min_remaining, 'strict_LB_stop_pass': certified, 'epsilon_cost_usd2024_kg': EPSILON_I4, 'co_minimum_efficiency_certified': tie_efficiency_certified, 'co_minimum_route_efficiency_lower_bound': min((r['route_recovery'] for r in co_minima), default=None) if tie_efficiency_certified else None, 'I5_I6_bilateral_input_certified': indicator == 'I4' and tie_efficiency_certified, 'pmax_used': False, 'cost_model': 'FIXED_REFERENCE_SCALE_RAW_PROXY_ROAD_EXACT_MARNET', 'not_a_true_road_shortest_cost_claim': True}

def bilateral_minima(context, candidates, evaluate_raw, indicator, expected_domain_hash):
    candidates = list(candidates)
    if domain_hash(candidates) != expected_domain_hash:
        raise SearchContractError('CANDIDATE_DOMAIN_HASH_MISMATCH')
    groups = {}
    for candidate in candidates:
        groups.setdefault(candidate.supply_id, []).append(candidate)
    return {s: search(context, group, evaluate_raw, indicator, domain_hash(group)) for s, group in sorted(groups.items())}
