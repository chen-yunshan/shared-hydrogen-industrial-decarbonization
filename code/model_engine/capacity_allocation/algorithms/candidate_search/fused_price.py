from release_paths import release_root
from copy import deepcopy
from pathlib import Path
import hashlib

class FusedPrice:

    def __init__(self, api):
        self.api = api
        self.original = api.price
        self.busy = False
        self.calls = 0
        self.raw_calls = 0
        contract = Path(type(api).price.__globals__['HERE']) / 'release_contract.json'
        self.release_hash = hashlib.sha256(contract.read_bytes()).hexdigest()
        self.dep = api.raw.dependency_hash
        self.contract_hash = api.P.contract_hash

    def __call__(self, request, *, supply_kg_y, demand_kg_y):
        if self.busy:
            raise ValueError('FUSED_PRICER_REENTRY')
        if self.api.raw.dependency_hash != self.dep or self.api.P.contract_hash != self.contract_hash:
            raise ValueError('FUSED_DEPENDENCY_CHANGED')
        original_evaluate = self.api.raw.evaluate
        captured = []
        self.calls += 1

        def capture(r):
            value = original_evaluate(r)
            captured[:] = [(r, value)]
            self.raw_calls += 1
            return value
        self.busy = True
        self.api.raw.evaluate = capture
        try:
            cert = self.api.P.domain.resolve(request, supply_kg_y=supply_kg_y, demand_kg_y=demand_kg_y)
        finally:
            self.api.raw.evaluate = original_evaluate
            self.busy = False
        if cert['status'] != 'CERTIFIED_STANDARDIZED_MODEL_DOMAIN' or cert['certified_net_capacity_kg_y'] <= 0:
            return self.original(request, supply_kg_y=supply_kg_y, demand_kg_y=demand_kg_y)
        q = cert['certified_net_capacity_kg_y']
        req, out = captured[-1]
        expected = deepcopy(request)
        expected['net_h2_kg_y'] = q
        if req != expected or out['status'] != 'EVALUATED_ACTUAL_RAW' or out['net_h2_kg_y'] != q:
            raise ValueError('FUSED_POINT_NOT_SAME_ENDPOINT')
        if not 0 < q <= cert['certified_net_capacity_kg_y']:
            raise ValueError('FUSED_UNCERTIFIED_REFERENCE')
        return dict(candidate_id=out['candidate_id'], physical_status=request['route_evidence']['status'], reference_net_kg_y=q, reference_selected_by_this_interface=True, logical_candidate_retained=True, domain_certificate=cert, status='READY_CERTIFIED_PROXY_COST_INPUT', net_capacity_kg_y=q, proxy_cost_usd2024_kg=out['complete_unit_usd2024_kg'], proxy_recovery=out['recovery'], upstream_at_reference_kg_y=out['upstream_h2_kg_y'], shared_source_rule='sum(candidate_net_flow / proxy_recovery) <= source_capacity', reference_cost_includes_production_once=True, reference_rule='CAPACITY_1', alpha=1, scenario_contract_sha256=self.contract_hash, result_scope='capacity_reference_route', active_release_contract_sha256=self.release_hash)

def install(api):
    value = FusedPrice(api)
    api.price = value
    return value
