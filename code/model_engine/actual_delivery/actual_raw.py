from release_paths import release_root
from dataclasses import dataclass
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import sys
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
MAX_SOURCE_H2 = 44775000.0
MODES = ('GH2_ROAD', 'LH2_ROAD', 'NH3_ROAD', 'LOHC_ROAD', 'GH2_PIPELINE_NEW', 'LH2_SEA_CHAIN', 'NH3_SEA_CHAIN', 'LOHC_SEA_CHAIN')
SITES = ('SUPPLY', 'EXPORT_PORT', 'IMPORT_PORT', 'DEMAND')

def digest(x):
    return hashlib.sha256(json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()

def number(x, name):
    if isinstance(x, bool) or not isinstance(x, (int, float)) or (not math.isfinite(x)) or (x < 0):
        raise ValueError('INVALID:' + name)
    return float(x)

def hash_required(h):
    if not isinstance(h, str) or len(h) != 64 or any((c not in '0123456789abcdef' for c in h)):
        raise ValueError('SHA256_REQUIRED')

@dataclass(frozen=True)
class ActualContext:
    demand_id: str
    q_actual_net_kg_y: float
    formula_dependency_hash: str
    request_identity: str

    @property
    def q_ref_net_kg_y(self):
        return self.q_actual_net_kg_y

    @property
    def stable_key(self):
        return 'I7ACTUAL-' + self.request_identity

def check_request(request):
    if set(request) != {'schema', 'stage', 'scenario_id', 'boundary_case', 'net_h2_kg_y', 'candidate', 'route_evidence'}:
        raise ValueError('ACTUAL_REQUEST_FIELDS')
    if request['schema'] != 'I7_ACTUAL_RAW_REQUEST_1' or type(request['stage']) is not int or request['stage'] != 1:
        raise ValueError('ACTUAL_STAGE_SCHEMA')
    if not request['scenario_id'] or request['boundary_case'] not in ('C0', 'C1'):
        raise ValueError('ACTUAL_SCENARIO')
    q = number(request['net_h2_kg_y'], 'actual_net_h2')
    c = request['candidate']
    r = c['route_inputs']
    if set(c) != {'candidate_id', 'supply_id', 'production_usd2024_per_kg_gate', 'route_inputs'}:
        raise ValueError('CANDIDATE_FIELDS')
    number(c['production_usd2024_per_kg_gate'], 'plant_gate_cost')
    if r['mode'] not in MODES or r['supply_id'] != c['supply_id']:
        raise ValueError('MODE_OR_SUPPLY')
    if r.get('schema') != 'V6_RAW_REFERENCE_ROUTE_INPUT_1':
        raise ValueError('SEALED_ROUTE_COMPONENT_SCHEMA')
    if r['source_pressure_bar_absolute'] != 30 or r['demand_pressure_bar_absolute'] != 30:
        raise ValueError('COMMON_30BAR')
    if set(r['power_contracts']) != set(SITES) or set(r['electricity_usd2024_kwh']) != set(SITES):
        raise ValueError('FOUR_POWER_SITES')
    for h in (*r['power_contracts'].values(), r['production_contract_sha256'], r['route_identity_sha256']):
        hash_required(h)
    for price in r['electricity_usd2024_kwh'].values():
        number(price, 'power_price')
    number(r['diesel_usd2024_l'], 'diesel')
    sea = r['mode'].endswith('_SEA_CHAIN')
    if sea:
        for side in ('origin_access', 'destination_access'):
            if r[side] not in ('CARRIER_ROAD', 'GH2_ROAD', 'GH2_PIPELINE_NEW'):
                raise ValueError('ACCESS')
        if not r['export_port_id'] or not r['import_port_id']:
            raise ValueError('PORTS')
        for k in ('origin_access_km', 'sea_km', 'destination_access_km'):
            number(r[k], k)
    else:
        number(r['direct_distance_km'], 'direct_distance')
    ev = request['route_evidence']
    if ev['status'] not in ('CERTIFIED_PHYSICAL', 'ISOLATED_FIXTURE', 'UNREACHABLE', 'data_unresolved', 'UNRESOLVED_RESOURCE'):
        raise ValueError('ROUTE_EVIDENCE_STATE')
    hash_required(ev['evidence_sha256'])
    if ev['route_identity_sha256'] != r['route_identity_sha256']:
        raise ValueError('ROUTE_BINDING')
    if ev['status'] == 'UNREACHABLE' and ev.get('certificate_kind') not in ('DIFFERENT_COMPLETE_UNDIRECTED_COMPONENTS', 'CERTIFIED_PHYSICAL_INCOMPATIBILITY'):
        raise ValueError('INVALID_UNREACHABLE_CERTIFICATE')
    return (q, c, r)

class ActualRaw:

    def __init__(self):
        from low_power_entry import build_verified
        self.kernel = build_verified()
        self.dependency_hash = digest(dict(transport=self.kernel.dependency_hash, actual_adapter=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), verified_entry=hashlib.sha256((HERE / 'low_power_entry.py').read_bytes()).hexdigest(), conditioning_seal=hashlib.sha256((HERE / 'components/conditioning_low_power_v1/policy.json').read_bytes()).hexdigest(), scope='STAGE1_ACTUAL_COMPONENTS_NOT_FORMAL_CONFIGURATION'))

    def evaluate(self, request):
        q, c, r = check_request(request)
        key = digest(dict(request=request, dependencies=self.dependency_hash))
        base = dict(schema='I7_ACTUAL_RAW_RESULT_1', input_key=key, dependency_hash=self.dependency_hash, mode=r['mode'], candidate_id=c['candidate_id'], supply_id=c['supply_id'], demand_id=r['demand_id'], net_h2_kg_y=q, unit='kg-H2/y', cost_currency='USD2024', cost_basis='ACTUAL_FLOW_RAW_INTEGER_EQUIPMENT', result_scope='route_and_mass_accounting', global_optimality_claim=False, route_evidence_status=request['route_evidence']['status'])
        if q > MAX_SOURCE_H2:
            return dict(base, status='OUTSIDE_STAGE1_SCOPE', upstream_h2_kg_y=None, certified_net_capacity_kg_y=None)
        if q == 0:
            return dict(base, status='INACTIVE_ZERO_FLOW', upstream_h2_kg_y=0.0, annual_true_loss_kg_y=0.0, annual_transport_usd2024_y=0.0, annual_production_usd2024_y=0.0, annual_complete_usd2024_y=0.0, transport_unit_usd2024_kg=None, complete_unit_usd2024_kg=None, recovery=None, component_evidence={'component_ledger': []}, positive_flow_domain_certified=False)
        if request['route_evidence']['status'] in ('UNREACHABLE', 'data_unresolved', 'UNRESOLVED_RESOURCE'):
            return dict(base, status=request['route_evidence']['status'], upstream_h2_kg_y=None, certified_net_capacity_kg_y=None, reason='PHYSICAL_EVIDENCE_SEPARATE_FROM_COST', component_evidence=None)
        from reference_scale_search_v6 import Candidate
        ctx = ActualContext(r['demand_id'], q, self.kernel.dependency_hash, key)
        try:
            out = self.kernel(ctx, Candidate(**c))
        except (OverflowError, ZeroDivisionError) as e:
            return dict(base, status='cost_method_unresolved', reason='FLOAT_ARITHMETIC_DOMAIN:' + str(e), upstream_h2_kg_y=None, certified_net_capacity_kg_y=None, positive_flow_domain_certified=False)
        except ValueError as e:
            if not str(e).startswith('cost_method_unresolved:'):
                raise
            return dict(base, status='cost_method_unresolved', reason=str(e), upstream_h2_kg_y=None, certified_net_capacity_kg_y=None, positive_flow_domain_certified=False)
        if out['status'] == 'cost_method_unresolved':
            return dict(base, status='cost_method_unresolved', reason=out.get('reason'), upstream_h2_kg_y=None, certified_net_capacity_kg_y=None, component_evidence=out.get('evidence'), positive_flow_domain_certified=False)
        up = out['upstream_h2_kg_y']
        tc = out['annual_transport_cost_usd2024_y']
        prod = up * c['production_usd2024_per_kg_gate']
        total = math.fsum((tc, prod))
        return dict(base, status='EVALUATED_ACTUAL_RAW', upstream_h2_kg_y=up, annual_true_loss_kg_y=up - q, annual_transport_usd2024_y=tc, annual_production_usd2024_y=prod, annual_complete_usd2024_y=total, transport_unit_usd2024_kg=tc / q, complete_unit_usd2024_kg=total / q, recovery=q / up, component_evidence=out['component_evidence'], positive_flow_domain_certified=False, stage1_gross_scope_pass=up <= MAX_SOURCE_H2, point_evaluation_not_continuous_domain_certificate=True)

    def proxy_candidate(self, request, *, supply_kg_y, demand_kg_y, domain_certificate):
        from flow_domain import DomainResolver
        s = number(supply_kg_y, 'supply')
        d = number(demand_kg_y, 'demand')
        if s > MAX_SOURCE_H2:
            raise ValueError('STAGE1_SUPPLY_SCOPE')
        resolver = DomainResolver(self)
        cert = resolver.resolve(request, supply_kg_y=s, demand_kg_y=d) if domain_certificate is None else resolver.verify(domain_certificate, request, supply_kg_y=s, demand_kg_y=d)
        out = self.evaluate(request)
        base = dict(candidate_id=out['candidate_id'], physical_status=request['route_evidence']['status'], reference_net_kg_y=request['net_h2_kg_y'], reference_selected_by_this_interface=False, logical_candidate_retained=True, domain_certificate=cert, result_scope='route_and_mass_accounting')
        if cert['status'] != 'CERTIFIED_STANDARDIZED_MODEL_DOMAIN':
            return dict(base, status=cert['status'], reason=cert.get('reason'), net_capacity_kg_y=None, proxy_cost_usd2024_kg=None)
        cap = cert['certified_net_capacity_kg_y']
        if out['status'] != 'EVALUATED_ACTUAL_RAW' or not 0 < request['net_h2_kg_y'] <= cap:
            return dict(base, status='REFERENCE_FLOW_NOT_CERTIFIED', net_capacity_kg_y=cap, point_status=out['status'], proxy_cost_usd2024_kg=None)
        return dict(base, status='READY_CERTIFIED_PROXY_COST_INPUT', net_capacity_kg_y=cap, proxy_cost_usd2024_kg=out['complete_unit_usd2024_kg'], proxy_recovery=out['recovery'], upstream_at_reference_kg_y=out['upstream_h2_kg_y'], shared_source_rule='sum(candidate_net_flow / proxy_recovery) <= source_capacity', reference_cost_includes_production_once=True)

    def assess_allocation(self, problem, flows):
        if problem['schema'] != 'I7_FIXED_SUPPORT_RAW_PROBLEM_1':
            raise ValueError('PROBLEM_SCHEMA')
        if type(problem['stage']) is not int or problem['stage'] != 1:
            raise ValueError('PROBLEM_STAGE')
        requests = problem['candidate_requests']
        ids = [r['candidate']['candidate_id'] for r in requests]
        if len(set(ids)) != len(ids) or set(flows) != set(ids):
            raise ValueError('COMPLETE_UNIQUE_FLOW_VECTOR_REQUIRED')
        supplies = problem['supply_capacity_kg_y']
        demands = problem['demand_cap_kg_y']
        for v in supplies.values():
            if number(v, 'supply') > MAX_SOURCE_H2:
                raise ValueError('STAGE1_SUPPLY_SCOPE')
        for v in demands.values():
            number(v, 'demand')
        frozen = {(x['supply_id'], x['demand_id']): x for x in problem['frozen_od']}
        if len(frozen) != len(problem['frozen_od']):
            raise ValueError('DUPLICATE_FROZEN_OD')
        for (i, j), x in frozen.items():
            if i not in supplies or j not in demands:
                raise ValueError('FROZEN_ENDPOINT')
            number(x['proxy_net_kg_y'], 'proxy_target')
            if not 0 <= number(problem['rho_by_supply'][i], 'rho') <= 1:
                raise ValueError('RHO_RANGE')
        used = {i: [] for i in supplies}
        delivered = {j: [] for j in demands}
        od = {k: [] for k in frozen}
        results = []
        production_contracts = {}
        for req in sorted(requests, key=lambda x: x['candidate']['candidate_id']):
            check_request(req)
            if req['scenario_id'] != problem['scenario_id'] or req['boundary_case'] != problem['boundary_case']:
                raise ValueError('MIXED_SCENARIO_OR_BOUNDARY')
            r = req['candidate']['route_inputs']
            pair = (r['supply_id'], r['demand_id'])
            if pair not in frozen:
                raise ValueError('NEW_OD_NOT_ALLOWED')
            prod = (req['candidate']['production_usd2024_per_kg_gate'], r['production_contract_sha256'])
            if pair[0] in production_contracts and production_contracts[pair[0]] != prod:
                raise ValueError('INCONSISTENT_SOURCE_PRODUCTION_CONTRACT')
            production_contracts[pair[0]] = prod
            if r['mode'].endswith('_SEA_CHAIN'):
                entries = frozen[pair].get('frozen_gateways', [])
                rows = [x for x in entries if x['branch_id'] == r.get('gateway_branch_id')]
                if len(rows) != 1:
                    raise ValueError('FROZEN_BRANCH_GATEWAY_REQUIRED')
                x = rows[0]
                if any((x[k] != r[k] for k in ('mode', 'gateway_id', 'export_port_id', 'import_port_id'))):
                    raise ValueError('FROZEN_PORT_VIOLATION')
            q = number(flows[req['candidate']['candidate_id']], 'flow')
            rr = deepcopy(req)
            rr['net_h2_kg_y'] = q
            x = self.evaluate(rr)
            results.append(x)
            if x['status'] not in ('EVALUATED_ACTUAL_RAW', 'INACTIVE_ZERO_FLOW'):
                return dict(status='ALLOCATION_METHOD_OR_ROUTE_UNRESOLVED', blocking_candidate=x, objective=None, feasible=None, optimality_certified=False)
            used[pair[0]].append(x['upstream_h2_kg_y'])
            delivered[pair[1]].append(q)
            od[pair].append(q)
        used = {k: math.fsum(v) for k, v in used.items()}
        delivered = {k: math.fsum(v) for k, v in delivered.items()}
        od = {k: math.fsum(v) for k, v in od.items()}
        violation = []
        for i, g in used.items():
            if g > supplies[i]:
                violation.append(dict(kind='SUPPLY_CAPACITY', id=i, residual_kg_y=g - supplies[i]))
        for j, y in delivered.items():
            if y > demands[j]:
                violation.append(dict(kind='DEMAND_UPPER', id=j, residual_kg_y=y - demands[j]))
        for pair, y in od.items():
            target = problem['rho_by_supply'][pair[0]] * frozen[pair]['proxy_net_kg_y']
            if y <= 0.0:
                violation.append(dict(kind='FROZEN_POSITIVE_SUPPORT_LOST', id=list(pair), actual_kg_y=y))
            if abs(y - target) > max(1.0, 1e-09 * abs(target)):
                violation.append(dict(kind='PROPORTIONAL_OD_TARGET', id=list(pair), residual_kg_y=y - target))
        return dict(status='FEASIBLE_ACCOUNTING_ONLY' if not violation else 'INFEASIBLE_ALLOCATION', feasible=not violation, violations=violation, upstream_by_supply_kg_y=used, delivered_by_demand_kg_y=delivered, annual_transport_usd2024_y=math.fsum((x['annual_transport_usd2024_y'] for x in results)), annual_production_usd2024_y=math.fsum((x['annual_production_usd2024_y'] for x in results)), annual_complete_usd2024_y=math.fsum((x['annual_complete_usd2024_y'] for x in results)), results=results, optimality_certified=False, rho_optimality_certified=False, result_scope='route_and_mass_accounting', physical_capacity_checked_without_tolerance_inflation=True)

    def compare_proposals(self, problem, proposals):
        results = [(key, self.assess_allocation(problem, flows)) for key, flows in sorted(proposals.items())]
        if any((x['status'] == 'ALLOCATION_METHOD_OR_ROUTE_UNRESOLVED' for _, x in results)):
            return dict(status='BLOCKED_UNRESOLVED_PROPOSAL', selected=None, optimality_certified=False)
        feasible = [(k, x) for k, x in results if x['feasible']]
        if not feasible:
            return dict(status='NO_FEASIBLE_PROPOSAL', selected=None, optimality_certified=False)
        best = min(feasible, key=lambda z: (z[1]['annual_complete_usd2024_y'], z[0]))
        return dict(status='DIAGNOSTIC_PROPOSAL_COMPARISON_ONLY', selected=best[0], result=best[1], optimality_certified=False, scope='EXPLICIT_PROPOSALS_ONLY_NOT_CONTINUOUS_SPLIT_OPTIMIZATION')
