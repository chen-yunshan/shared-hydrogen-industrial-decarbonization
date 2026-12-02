from release_paths import release_root
from collections import OrderedDict
import math
from flow_bounds import FlowBounds as CoarseFlowBounds

class FlowBounds(CoarseFlowBounds):

    def __init__(self, api):
        super().__init__(api)
        self.gas = api.raw.kernel.gas
        namespace = type(self.gas).evaluate.__globals__
        if namespace['MODEL'] != self.gas.dependencies['model_id']:
            raise ValueError('VTT_ACTIVE_MODEL_MISMATCH')
        self.policy = namespace['POLICY']
        self.payload = namespace['payload']()
        self.crf = namespace['crf']
        self.gas_cache = OrderedDict()
        self.gas_hits = self.gas_misses = 0

    def annual_access(self, access, carrier, q, d):
        if access != 'GH2_ROAD':
            return super().annual_access(access, carrier, q, d)
        key = (float(q).hex(), float(d).hex())
        if key in self.gas_cache:
            self.gas_hits += 1
            self.gas_cache.move_to_end(key)
            return self.gas_cache[key]
        self.gas_misses += 1
        p = self.policy
        fx = p['usd2024_per_eur_reference']
        rate = p['real_wacc']
        receiver = q / (1 - p['receiver_loss_fraction'])
        u = self.payload['usable_kg']
        trips = receiver / u
        cycle = 2 * d / p['speed_km_h'] + p['handling_hours_per_roundtrip']
        n = math.ceil(trips * cycle / (p['calendar_hours_y'] * p['truck_and_loading_bay_availability']))
        nr = max(n, math.ceil(receiver / (p['calendar_hours_y'] / 24) * p['receiver_nominal_storage_days'] / u))
        km = trips * 2 * d
        tractor = n * p['tractor_eur_reference'] * fx * self.crf(rate, p['tractor_max_life_y']) + km * p['vehicle_variable_om_eur_km'] * fx + km * p['fuel_l_per_km'] * 1.2 + trips * cycle * p['driver_eur_reference_h'] * fx
        trailers = (2 * n + nr) * p['trailer_eur_reference'] * fx * (self.crf(rate, 15) + 0.02)
        site = 500000.0 * fx * self.crf(rate, 15)
        value = math.fsum((tractor, trailers, site))
        self.gas_cache[key] = value
        while len(self.gas_cache) > 40000:
            self.gas_cache.popitem(last=False)
        return value

    def stats(self):
        return dict(super().stats(), current_VTT_subset=dict(entries=len(self.gas_cache), hits=self.gas_hits, misses=self.gas_misses, dependency=self.gas.dependencies))
