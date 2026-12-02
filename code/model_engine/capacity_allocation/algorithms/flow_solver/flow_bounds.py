from release_paths import release_root
import math

def downward_flow(q):
    m, exponent = math.frexp(q)
    return math.nextafter(math.ldexp(math.floor(m * 32) / 32, exponent), 0.0)

class FlowBounds:

    def __init__(self, api):
        from core_bound import CurrentRawCoreBounds
        from access_bound import AccessLowerBounds
        self.core = CurrentRawCoreBounds(api.raw.kernel, max_entries=40000)
        self.access = AccessLowerBounds(api.raw.kernel, max_entries=40000)
        self.calls = 0

    def annual_access(self, access, carrier, q, d):
        if access == 'GH2_ROAD':
            return 0.0
        return self.access.annual_floor(access, carrier, q, d)

    def lower(self, route, supply, demand, production):
        from flow_domain import mass_input
        if any((x != 0.05 for x in route['electricity_usd2024_kwh'].values())):
            raise ValueError('BOUND_POWER_SCOPE_CHANGED')
        if route['diesel_usd2024_l'] != 1.2:
            raise ValueError('BOUND_DIESEL_SCOPE_CHANGED')
        beta = mass_input(1.0, route)
        if not math.isfinite(beta) or beta < 1.0:
            raise ValueError('UNRESOLVED_BOUND_MASS')
        q = min(demand, supply / beta)
        if q <= 0.0:
            raise ValueError('NO_POSITIVE_BOUND_FLOW')
        qlo = downward_flow(q * (1 - 2e-12))
        qhi = math.nextafter(q * (1 + 2e-12), math.inf)
        self.calls += 1
        carrier = route['mode'].split('_')[0]
        ds = max(min(route['sea_km'], 1e-09), math.floor(route['sea_km'] / 100.0) * 100.0)
        da = math.floor(route['origin_access_km'] / 100.0) * 100.0
        db = math.floor(route['destination_access_km'] / 100.0) * 100.0
        core = self.core.cores(carrier, qlo, ds)[route['vessel_id']]
        if core is None:
            core_annual = self.core.process_floor(carrier, qlo, 0.0, 'I3')['annual_process_cost']
        else:
            core_annual = core[0]
        a = 0.0 if da == 0.0 else self.annual_access(route['origin_access'], carrier, qlo, da)
        b = 0.0 if db == 0.0 else self.annual_access(route['destination_access'], carrier, qlo, db)
        value = production * beta + math.fsum((core_annual, a, b)) / qhi
        return max(0.0, math.nextafter(value - 1e-10 * max(1.0, abs(value)), -math.inf))

    def stats(self):
        return dict(calls=self.calls, core=self.core.cache_stats(), access=self.access.stats())
