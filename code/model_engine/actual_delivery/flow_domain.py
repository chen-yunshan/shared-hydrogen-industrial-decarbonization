from release_paths import release_root
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
from actual_raw import MAX_SOURCE_H2, check_request, digest, number
HERE = Path(__file__).resolve().parent

def identity(request):
    r = deepcopy(request)
    r.pop('net_h2_kg_y')
    return digest(r)

def mass_input(q, r):
    m = r['mode']

    def gas(x, kind, d, pin):
        if kind == 'GH2_ROAD':
            return x / 0.998 / (0.995 if pin < 350 else 1.0)
        if d <= 0:
            raise ValueError('cost_method_unresolved:POSITIVE_PIPE_LENGTH_REQUIRED')
        return x / 0.979 ** (d / 1000) / (0.995 if pin < 68.901 else 1.0)
    if m == 'GH2_ROAD':
        return gas(q, m, r['direct_distance_km'], 30.0)
    if m == 'GH2_PIPELINE_NEW':
        return gas(q, m, r['direct_distance_km'], 30.0)
    if m == 'LH2_ROAD':
        return q / 0.95 / 0.995
    if m == 'NH3_ROAD':
        return q / 0.995 / 0.1316 / 0.95 * 0.178
    if m == 'LOHC_ROAD':
        return q / 0.995 / 0.99 / 0.999 / 0.999
    c = m.split('_')[0]
    pin = {'LH2': 70.0, 'NH3': 20.0, 'LOHC': 7.0}[c]
    if r['sea_km'] <= 0:
        raise ValueError('cost_method_unresolved:POSITIVE_SEA_LENGTH_REQUIRED')
    a, b = (r['origin_access'], r['destination_access'])
    recovered = q / (0.995 if pin < 30 else 1.0) if b == 'CARRIER_ROAD' else gas(q, b, r['destination_access_km'], pin)
    cargo = recovered / 0.1316 if c == 'NH3' else recovered / 0.99 / 0.999 if c == 'LOHC' else recovered
    road_eta = 0.95 if c in ('NH3', 'LH2') else 1.0
    landed = cargo / road_eta if b == 'CARRIER_ROAD' else cargo
    if c == 'LH2':
        speed = {'BULK_B_FIXED_4200T': 31.0, 'BULK_A_FIXED_8700T': 35.0}[r['vessel_id']]
        loaded = landed / 0.998 ** (r['sea_km'] / speed / 24)
    else:
        loaded = landed
    converted = loaded / road_eta if a == 'CARRIER_ROAD' else loaded
    h2 = converted * 0.178 if c == 'NH3' else converted / 0.995 if c == 'LH2' else converted / 0.999
    return h2 if a == 'CARRIER_ROAD' else gas(h2, a, r['origin_access_km'], 30.0)

class DomainResolver:

    def __init__(self, raw):
        self.raw = raw
        self.policy = json.loads((HERE / 'domain_policy.json').read_text())
        self.dependency_hash = digest(dict(raw=raw.dependency_hash, resolver=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), policy=hashlib.sha256((HERE / 'domain_policy.json').read_bytes()).hexdigest()))

    def resolve(self, request, *, supply_kg_y, demand_kg_y):
        _, _, r = check_request(request)
        s = number(supply_kg_y, 'supply')
        d = number(demand_kg_y, 'demand')
        if s > MAX_SOURCE_H2:
            raise ValueError('STAGE1_SUPPLY_SCOPE')
        base = dict(schema='I7_ROUTE_MODEL_DOMAIN_1', route_context_sha256=identity(request), dependency_hash=self.dependency_hash, source_capacity_kg_y=s, demand_cap_kg_y=d, mathematical_cost_scope='FROZEN_STANDARDIZED_MODEL_NOT_VENDOR_PERFORMANCE', result_scope='route_feasibility', physical_status=request['route_evidence']['status'])
        state = request['route_evidence']['status']
        if state in ('UNREACHABLE', 'data_unresolved', 'UNRESOLVED_RESOURCE'):
            return dict(base, status=state, certified_net_capacity_kg_y=None)
        try:
            beta = mass_input(1.0, r)
            if not math.isfinite(beta) or beta < 1:
                raise ValueError('cost_method_unresolved:MASS_FLOAT_DOMAIN')
            cap = min(d, s / beta)
            for _ in range(32):
                rr = deepcopy(request)
                rr['net_h2_kg_y'] = cap
                x = self.raw.evaluate(rr)
                if x['status'] not in ('EVALUATED_ACTUAL_RAW', 'INACTIVE_ZERO_FLOW'):
                    return dict(base, status='cost_method_unresolved', reason=x.get('reason', x['status']), certified_net_capacity_kg_y=None)
                if x['upstream_h2_kg_y'] <= s:
                    break
                cap = math.nextafter(cap, 0.0)
            else:
                raise ValueError('CAPACITY_ROUNDING_NOT_CLOSED')
            if cap and (not math.isclose(x['upstream_h2_kg_y'], mass_input(cap, r), rel_tol=1e-12, abs_tol=0)):
                raise ValueError('DOMAIN_MASS_FORMULA_MISMATCH')
        except (ZeroDivisionError, OverflowError) as exc:
            return dict(base, status='cost_method_unresolved', reason='FLOAT_DOMAIN:' + str(exc), certified_net_capacity_kg_y=None)
        except ValueError as exc:
            if not str(exc).startswith('cost_method_unresolved:'):
                raise
            return dict(base, status='cost_method_unresolved', reason=str(exc), certified_net_capacity_kg_y=None)
        cert = dict(base, status='CERTIFIED_STANDARDIZED_MODEL_DOMAIN', beta_gross_per_net=beta, certified_net_capacity_kg_y=cap, positive_lower_bound_kg_y=0.0, lower_bound_open=True, zero_flow_inactive=True, capacity_endpoint_gross_kg_y=x['upstream_h2_kg_y'], float_domain_guard_required=True, shared_supply_constraint_required=True, point_cost_not_used_to_fit_domain=True, limitations=['SOURCE_NATIVE_SCALE_EXTENSIONS_NOT_LOCAL_FEED', 'FLOAT_UNDERFLOW_OR_OVERFLOW_REMAINS_METHOD_UNRESOLVED', 'PHYSICAL_ROUTE_INPUTS_REQUIRE_EXTERNAL_HASH_VERIFICATION'])
        cert['certificate_id'] = digest(cert)
        return cert

    def verify(self, certificate, request, *, supply_kg_y, demand_kg_y):
        expected = self.resolve(request, supply_kg_y=supply_kg_y, demand_kg_y=demand_kg_y)
        if certificate != expected:
            raise ValueError('DOMAIN_CERTIFICATE_CONTEXT_OR_CONTENT_MISMATCH')
        return expected
