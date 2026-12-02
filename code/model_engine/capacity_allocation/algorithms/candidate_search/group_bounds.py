from release_paths import release_root
import math
import numpy as np
from flow_bounds_v2 import FlowBounds

class GroupBounds(FlowBounds):

    def __init__(self, api):
        super().__init__(api)
        self.groups = 0

    def interval(self, mode, vessels, a, b, distances, S, D, cp):
        from flow_domain import mass_input
        if distances.shape[1] != 3 or len(distances) == 0:
            raise ValueError('EMPTY_GROUP')
        low = np.min(distances, axis=0)
        high = np.max(distances, axis=0)

        def route(v, dd):
            return dict(mode=mode, vessel_id=v, origin_access=a, destination_access=b, origin_access_km=float(dd[0]), destination_access_km=float(dd[1]), sea_km=float(dd[2]))
        beta_min = min((mass_input(1.0, route(v, low)) for v in vessels))
        beta_max = max((mass_input(1.0, route(v, high)) for v in vessels))
        blo = max(1.0, math.nextafter(beta_min * (1 - 2e-12), 0.0))
        bhi = math.nextafter(beta_max * (1 + 2e-12), math.inf)
        qlo = math.nextafter(min(D, S / bhi) * (1 - 2e-12), 0.0)
        qhi = math.nextafter(min(D, S / blo) * (1 + 2e-12), math.inf)
        if not 0 < qlo <= qhi:
            raise ValueError('INVALID_GROUP_FLOW_INTERVAL')
        carrier = mode.split('_')[0]
        cores = self.core.cores(carrier, qlo, float(low[2]))
        cc = []
        for v in vessels:
            value = cores[v]
            cc.append(value[0] if value is not None else self.core.process_floor(carrier, qlo, 0.0, 'I3')['annual_process_cost'])
        la = 0.0 if low[0] == 0 else self.annual_access(a, carrier, qlo, float(low[0]))
        lb = 0.0 if low[1] == 0 else self.annual_access(b, carrier, qlo, float(low[1]))
        transport = math.fsum((min(cc), la, lb)) / qhi
        transport = max(0.0, math.nextafter(transport - 1e-10 * max(1.0, abs(transport)), -math.inf))
        production = max(0.0, math.nextafter(cp * (1 - 1e-10), 0.0))
        bound = max(0.0, math.nextafter(production * blo + transport, -math.inf))
        self.groups += 1
        return dict(lower=bound, transport_floor=transport, production_floor=production, beta_min=blo, beta_max=bhi, qlo=qlo, qhi=qhi, min_distances=list(map(float, low)), max_distances=list(map(float, high)), proof='CURRENT_MONOTONE_ANNUAL_SUBSETS_AT_QLO_DISTANCE_MIN_DIVIDED_BY_QHI')

    def stats(self):
        return dict(super().stats(), group_bounds=self.groups)
