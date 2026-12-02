from release_paths import release_root
from copy import deepcopy
import json
from pathlib import Path
import sys
from allocation_paths import HERE, T2, sha
sys.dont_write_bytecode = True
sys.path.insert(0, str(T2))

class ReferenceScenario:

    def __init__(self):
        from task2_entry import build_verified
        from flow_domain import DomainResolver
        from selection_interface import SelectionInterface
        self.raw = build_verified()
        self.domain = DomainResolver(self.raw)
        self.A = SelectionInterface(self.raw)
        self.contract = json.loads((HERE / 'reference_scenario_contract.json').read_text())
        if self.contract['scope'] != 'route_pricing' or self.contract['certifies_allocation_optimality'] is not False:
            raise ValueError('REFERENCE_PRICING_SCOPE_MISMATCH')
        self.contract_hash = sha(HERE / 'reference_scenario_contract.json')

    def price(self, request, *, supply_kg_y, demand_kg_y):
        cert = self.domain.resolve(request, supply_kg_y=supply_kg_y, demand_kg_y=demand_kg_y)
        if cert['status'] != 'CERTIFIED_STANDARDIZED_MODEL_DOMAIN':
            return dict(status=cert['status'], domain_certificate=cert, reference_rule='CAPACITY_1', reference_net_kg_y=None, proxy_cost_usd2024_kg=None, logical_candidate_retained=True, scenario_contract_sha256=self.contract_hash, result_scope='capacity_reference_route')
        q = cert['certified_net_capacity_kg_y']
        if q <= 0:
            return dict(status='NO_POSITIVE_CERTIFIED_CAPACITY', domain_certificate=cert, reference_net_kg_y=q, proxy_cost_usd2024_kg=None, reference_rule='CAPACITY_1', scenario_contract_sha256=self.contract_hash, result_scope='capacity_reference_route')
        req = deepcopy(request)
        req['net_h2_kg_y'] = q
        result = self.raw.proxy_candidate(req, supply_kg_y=supply_kg_y, demand_kg_y=demand_kg_y, domain_certificate=cert)
        result.update(reference_rule='CAPACITY_1', alpha=1, reference_selected_by_this_interface=True, scenario_contract_sha256=self.contract_hash, result_scope='capacity_reference_route')
        return result

    def compile_A(self, problem):
        return self.A.compile(problem)

    def accept_A(self, compiled, flows, proof=None):
        return self.A.accept_optimizer_result(compiled, flows, proof)
