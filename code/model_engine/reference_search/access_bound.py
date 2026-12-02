from release_paths import release_root
import math
from collections import OrderedDict
from pipeline_body_v6 import evaluate_pipe_body
from transport_fee_basis_v6 import annualize_equipment, USD2022_TO_USD2024

class AccessLowerBounds:

    def __init__(self, raw, diesel_usd2024_l=1.2, max_entries=100000):
        if not isinstance(max_entries, int) or max_entries < 1:
            raise ValueError('ACCESS_CACHE_LIMIT')
        self.sea = raw.sea.base if hasattr(raw.sea, 'base') else raw.sea
        self.diesel = float(diesel_usd2024_l)
        self.cache = OrderedDict()
        self.max_entries = max_entries
        self.hits = 0
        self.misses = 0
        self.evictions = 0

    def annual_floor(self, access, carrier, q, distance):
        key = (access, carrier, float(q).hex(), float(distance).hex(), self.diesel.hex())
        if key in self.cache:
            self.hits += 1
            self.cache.move_to_end(key)
            return self.cache[key]
        self.misses += 1
        q = float(q)
        d = float(distance)
        if access == 'CARRIER_ROAD':
            if carrier == 'LH2':
                value = self.sea.vehicle.evaluate('LH2_ROAD', q, d, self.diesel)['component']['annual_total_usd2024_y']
            elif carrier == 'NH3':
                cargo = q / 0.1316
                value = self.sea.raw._truck('ACCESS_BOUND_NH3_TRUCKS', 'CURRENT_HCSAM_LOGISTICS_SUBSET', cargo, d, 22673.1535431, 1 / 0.95, 70, 3, 3.5, 115000, 94950, self.sea.raw.USD2022_TO_USD2024, self.diesel, 25, 0.06 + 0.07 + 0.05).annual_total_usd2024_y
            else:
                road = self.sea.native.base.native.jrc_dbt_road_chain(q, d, 0.0, 0.0)
                keep = {'DBT_ROAD_TRACTORS', 'DBT_ROAD_TRAILERS_AND_PORTABLE_TANKS'}
                value = math.fsum((r['annual_total_reporting_currency_y'] for r in road['component_ledger'] if r['component_id'] in keep))
        elif access == 'GH2_ROAD':
            value = self.sea.vehicle.evaluate('GH2_ROAD', q / 0.998, d, self.diesel)['component']['annual_total_usd2024_y']
        elif access == 'GH2_PIPELINE_NEW':
            body = evaluate_pipe_body(q, d)
            if body['status'] == 'cost_method_unresolved':
                value = 0.0
            else:
                installed = body['installed_cost_usd2022']
                labor = body['routine_labor_usd2022_y']
                capital = annualize_equipment([{'asset_id': 'ACCESS_BOUND_INSTALLED_ONLY', 'capex_usd2024': installed * USD2022_TO_USD2024, 'life_years': 30}])['annual_capital_usd2024_y']
                value = capital + (0.026 * installed + 1.5 * labor) * USD2022_TO_USD2024
        else:
            raise ValueError('UNKNOWN_ACCESS_BOUND_MODE')
        if not math.isfinite(value) or value < 0:
            raise ValueError('INVALID_ACCESS_BOUND')
        self.cache[key] = float(value)
        self.cache.move_to_end(key)
        while len(self.cache) > self.max_entries:
            self.cache.popitem(last=False)
            self.evictions += 1
        return float(value)

    def stats(self):
        return {'entries': len(self.cache), 'max_entries': self.max_entries, 'hits': self.hits, 'misses': self.misses, 'evictions': self.evictions}
