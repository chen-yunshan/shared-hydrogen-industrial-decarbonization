from release_paths import release_root
from dataclasses import asdict
from collections import OrderedDict
import math
from liquefaction_currency_repair_v6 import repair_component
from native_transport_adapter_v6 import NativeInputs, OPTIONS
from nh3_asu import asu_component
PROCESS_IDS = {'LH2': {'LH2_LIQUEFACTION', 'LH2_IMPORT_VAPORISATION'}, 'NH3': {'NH3_SYNTHESIS', 'NH3_AIR_SEPARATION_UNIT', 'HCSAM_OPTION2_AMMONIA_CRACKING'}, 'LOHC': {'DBT_HYDROGENATION_PACKING', 'DBT_DEHYDROGENATION', 'DBT_PSA_PURIFICATION'}}

class CurrentRawCoreBounds:

    def __init__(self, raw, max_entries=100000):
        if not isinstance(max_entries, int) or max_entries < 3:
            raise ValueError('CORE_CACHE_LIMIT')
        self.raw = raw
        self.sea = raw.sea.base if hasattr(raw.sea, 'base') else raw.sea
        self.native = self.sea.native
        self.v1 = self.sea.v1
        self.electricity = self.sea.native.base.native.V32.V31.V3.V2.V1._load_current_evaluator
        self.cache = OrderedDict()
        self.max_entries = max_entries
        self.hits = 0
        self.misses = 0
        self.evictions = 0

    def _put(self, key, value):
        self.cache[key] = value
        self.cache.move_to_end(key)
        while len(self.cache) > self.max_entries:
            self.cache.popitem(last=False)
            self.evictions += 1

    @staticmethod
    def _objective(cost, upstream, q, cp, indicator):
        return cost / q if indicator == 'I3' else cost / q + cp * upstream / q

    def _options(self, carrier, q, distance):
        self.misses += 1
        x = self.native.options(NativeInputs(carrier + '_SEA_CHAIN', float(q), float(distance), 0.05, 0.05, '0' * 64))
        if any((r['status'] == 'cost_method_unresolved' for r in x['options'])):
            pass
        return x

    def _lh2_rows(self, q, distance, source):
        rows = {r['component_id']: r for r in source['component_ledger']}
        loaded = q / source['voyage_recovery']
        liquid = repair_component(asdict(self.sea.raw._liquefaction(loaded, 0.05, 'LH2_LIQUEFACTION')), schema='legacy_component')
        vapor = asdict(self.sea.raw._component('LH2_IMPORT_VAPORISATION', 'APPROVED_V33_COST_70BAR_BRIDGE', q, q, 1, 'relaxed lossless endpoint access; current recovery formula', q * self.sea.raw.H2_LHV_KWH_KG / 8760 * 143.64 * self.sea.raw.EUR2020_TO_USD2024, 20, 0.025, energy=q * 0.6 * 0.05))
        terminal = rows['LH2_EXPORT_IMPORT_TERMINALS']['annual_total_reporting_currency_y']
        if source.get('ship_scale_exponent') is not None:
            n = int(source['fleet_count'])
            scale = float(source['scale'])
            terminal *= min(1.0, n / (n + 1) / scale)
        costs = {'LH2_LIQUEFACTION': liquid['annual_total_usd2024_y'], 'LH2_IMPORT_VAPORISATION': vapor['annual_total_usd2024_y'], 'LH2_EXPORT_IMPORT_TERMINALS_CONSERVATIVE_FLEET_TRANSITION_FLOOR': terminal, 'LH2_BULK_SHIP': rows['LH2_BULK_SHIP']['annual_total_reporting_currency_y']}
        return (costs, loaded / 0.995)

    def _nh3_rows(self, q, source):
        rows = {r['component_id']: r for r in source['component_ledger']}
        nh3 = q / 0.1316
        synth = asdict(self.sea.raw._nh3_synthesis(nh3, 0.05, 'NH3_SYNTHESIS'))
        crack = self.v1.hcsam_option2_cracking(q, 0.05)['component_ledger'][0]
        asu = asu_component(nh3)
        costs = {r['component_id']: r['annual_total_reporting_currency_y'] for r in source['component_ledger'] if r['component_id'] not in ('NH3_SYNTHESIS', 'HCSAM_OPTION2_AMMONIA_CRACKING')}
        costs.update(NH3_SYNTHESIS=synth['annual_total_usd2024_y'], HCSAM_OPTION2_AMMONIA_CRACKING=crack['annual_total_reporting_currency_y'], NH3_AIR_SEPARATION_UNIT=asu['annual_total_usd2024_y'])
        return (costs, nh3 * 0.178)

    @staticmethod
    def _lohc_rows(source):
        return ({r['component_id']: r['annual_total_reporting_currency_y'] for r in source['component_ledger']}, source['upstream_h2_kg_y'])

    def cores(self, carrier, q, distance):
        key = ('CORE', carrier, float(q).hex(), float(distance).hex())
        if key in self.cache:
            self.hits += 1
            self.cache.move_to_end(key)
            return self.cache[key]
        options = self._options(carrier, q, distance)
        result = {}
        for option in options['options']:
            vessel = option['option_id']
            if option['status'] == 'cost_method_unresolved':
                result[vessel] = None
                continue
            source = option['cost_evidence']
            if carrier == 'LH2':
                costs, up = self._lh2_rows(float(q), float(distance), source)
            elif carrier == 'NH3':
                costs, up = self._nh3_rows(float(q), source)
            else:
                costs, up = self._lohc_rows(source)
            result[vessel] = (math.fsum(costs.values()), up)
        self._put(key, result)
        return result

    def vessel(self, carrier, q, distance, vessel, cp, indicator):
        value = self.cores(carrier, q, distance)[vessel]
        if value is None:
            return {'status': 'UNRESOLVED_BOUND', 'lower_bound': self.process_floor(carrier, q, cp, indicator)['lower_bound']}
        total, up = value
        return {'status': 'PASS_ADMISSIBLE_RELAXED_ACCESS_CORE', 'lower_bound': self._objective(total, up, float(q), float(cp), indicator), 'annual_core_cost': total, 'upstream_floor': up, 'carrier': carrier, 'vessel': vessel, 'q': q, 'distance': distance, 'indicator': indicator}

    def process_floor(self, carrier, q, cp, indicator):
        key = ('PROCESS', carrier, float(q).hex())
        if key not in self.cache:
            values = []
            one = self._options(carrier, q, 1.0)
            for vessel in OPTIONS[carrier + '_SEA_CHAIN']:
                option = next((r for r in one['options'] if r['option_id'] == vessel))
                if option['status'] == 'cost_method_unresolved':
                    continue
                source = option['cost_evidence']
                if carrier == 'LH2':
                    costs, up = self._lh2_rows(float(q), 0.0, dict(source, voyage_recovery=1.0))
                elif carrier == 'NH3':
                    costs, up = self._nh3_rows(float(q), source)
                else:
                    costs, up = self._lohc_rows(source)
                cost = math.fsum((v for k, v in costs.items() if k in PROCESS_IDS[carrier]))
                values.append((cost, up))
            if not values:
                raise ValueError('NO_PROCESS_FLOOR:' + carrier)
            self._put(key, min(values))
        else:
            self.cache.move_to_end(key)
        cost, up = self.cache[key]
        return {'status': 'PASS_ADMISSIBLE_PROCESS_ONLY', 'lower_bound': self._objective(cost, up, float(q), float(cp), indicator), 'annual_process_cost': cost, 'upstream_floor': up, 'carrier': carrier, 'q': q, 'indicator': indicator}

    def cache_stats(self):
        return {'entries': len(self.cache), 'max_entries': self.max_entries, 'hits': self.hits, 'misses': self.misses, 'evictions': self.evictions}
