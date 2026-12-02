from release_paths import release_root
from copy import deepcopy
import math
from actual_raw import digest, number
from flow_domain import DomainResolver

class SelectionInterface:

    def __init__(self, raw):
        self.raw = raw
        self.domains = DomainResolver(raw)

    def compile(self, problem):
        p = deepcopy(problem)
        if p['schema'] != 'I7_FIXED_SUPPORT_RAW_PROBLEM_1' or p['stage'] != 1:
            raise ValueError('PROBLEM_SCOPE')
        ids = [r['candidate']['candidate_id'] for r in p['candidate_requests']]
        self.raw.assess_allocation(p, {k: 0.0 for k in ids})
        capacities = p['supply_capacity_kg_y']
        demands = p['demand_cap_kg_y']
        frozen = {(x['supply_id'], x['demand_id']): x for x in p['frozen_od']}
        incoming = {j: [] for j in demands}
        sources = {}
        byod = {k: [] for k in frozen}
        domains = {}
        blocked = []
        for (i, j), x in frozen.items():
            if number(x['proxy_net_kg_y'], 'proxy') <= 0:
                raise ValueError('FROZEN_OD_NOT_POSITIVE')
            incoming[j].append(x['proxy_net_kg_y'])
        if any((math.fsum(v) > demands[j] for j, v in incoming.items())):
            raise ValueError('PROXY_DEMAND_CAPACITY_INVALID')
        for r in sorted(p['candidate_requests'], key=lambda r: r['candidate']['candidate_id']):
            c = r['candidate']
            ri = c['route_inputs']
            i, j = (ri['supply_id'], ri['demand_id'])
            k = c['candidate_id']
            prod = (c['production_usd2024_per_kg_gate'], ri['production_contract_sha256'])
            if i in sources and sources[i] != prod:
                raise ValueError('INCONSISTENT_SOURCE_PRODUCTION_CONTRACT')
            sources[i] = prod
            dc = self.domains.resolve(r, supply_kg_y=capacities[i], demand_kg_y=demands[j])
            domains[k] = dc
            if dc['status'] == 'CERTIFIED_STANDARDIZED_MODEL_DOMAIN':
                byod[i, j].append(dc['beta_gross_per_net'])
            elif dc['status'] != 'UNREACHABLE':
                blocked.append(dict(candidate_id=k, status=dc['status'], reason=dc.get('reason')))
        if any((not vals for vals in byod.values())):
            blocked.append(dict(status='FROZEN_SUPPORT_WITHOUT_CERTIFIED_ROUTE'))
        rho = {}
        if not blocked:
            for i, s in capacities.items():
                gross = math.fsum((x['proxy_net_kg_y'] * min(byod[ii, j]) for (ii, j), x in frozen.items() if ii == i))
                rho[i] = min(1.0, s / gross) if gross else 1.0
        return dict(schema='I7_RAW_CONDITIONAL_SELECTION_INTERFACE_1', status='BLOCKED_DOMAIN_OR_SUPPORT' if blocked else 'READY_FOR_RAW_CONDITIONAL_SOLVER', problem=p, problem_key=digest(dict(problem=p, domain_dependency=self.domains.dependency_hash)), domains=domains, blockers=blocked, analytic_rho_upper=rho, objective='min sum(actual_RAW_transport(z) + production_cost * actual_upstream(z))', variables='one nonnegative continuous net flow per complete route; integer equipment internal to RAW', constraints=['fixed OD sums=rho_i*proxy_OD', 'shared gross supply <= S', 'demand net <= D', 'per-route certified capacity', 'frozen OD and per-branch ports'], solver_optimality_certified=False, result_scope='fixed_support_accounting')

    def evaluate_vector(self, compiled, flows):
        again = self.compile(compiled['problem'])
        if again != compiled:
            raise ValueError('SELECTION_CONTEXT_CHANGED')
        if compiled['status'] != 'READY_FOR_RAW_CONDITIONAL_SOLVER':
            return dict(status='BLOCKED_DOMAIN_OR_SUPPORT', blockers=compiled['blockers'])
        for k, q in flows.items():
            number(q, 'flow')
            dc = compiled['domains'][k]
            if dc['status'] == 'UNREACHABLE':
                if q:
                    raise ValueError('POSITIVE_UNREACHABLE_FLOW')
            elif q > dc['certified_net_capacity_kg_y']:
                raise ValueError('ROUTE_CAPACITY_EXCEEDED')
        x = self.raw.assess_allocation(compiled['problem'], flows)
        x['selection_problem_key'] = compiled['problem_key']
        return x

    def accept_optimizer_result(self, compiled, flows, proof=None):
        result = self.evaluate_vector(compiled, flows)
        return dict(status='OPTIMALITY_PROOF_REQUIRED', accounting=result, optimizer_proof_accepted=False, result_scope='fixed_support_accounting')

    def i10_inputs(self, compiled, flows):
        a = self.evaluate_vector(compiled, flows)
        if a.get('feasible') is not True:
            raise ValueError('I10_REQUIRES_FEASIBLE_ACTUAL_MASS')
        p = compiled['problem']
        rows = []
        for i, s in sorted(p['supply_capacity_kg_y'].items()):
            used = a['upstream_by_supply_kg_y'][i]
            proxy = math.fsum((x['proxy_net_kg_y'] for x in p['frozen_od'] if x['supply_id'] == i))
            actual = math.fsum((x['net_h2_kg_y'] for x in a['results'] if x['supply_id'] == i))
            rows.append(dict(supply_id=i, supply_kg_y=s, actual_used_gross_kg_y=used, unused_gross_kg_y=s - used, utilization=used / s if s else None, proxy_target_net_kg_y=proxy, actual_net_kg_y=actual, absolute_reduction_net_kg_y=proxy - actual, relative_reduction=1 - actual / proxy if proxy else None, retained_fraction=p['rho_by_supply'].get(i), attribution_status='NOT_CLASSIFIED_REQUIRES_REGISTERED_I10_DIAGNOSTICS'))
        return dict(schema='I10_ACTUAL_MASS_INPUT_1', rows=rows, accounting_only=True, allocation_optimality_certified=False, formal_I10_result=False, source_selection_key=compiled['problem_key'])
