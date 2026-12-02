from release_paths import release_root
import hashlib
import json
import math
from pathlib import Path
from native_transport_adapter_v6 import NativeInputs
from liquefaction_currency_repair_v6 import CurrencyRepairedAdapter
from conditioning_cost_v6 import conditioner
from working_inventory_v6 import hash_required
HERE = Path(__file__).resolve().parent

class CarrierRoadAssembly:

    def __init__(self):
        self.native = CurrencyRepairedAdapter()
        self.policy = json.loads((HERE / 'industrial_conditioning_policy.json').read_text())
        evidence = HERE / self.policy['source_pressure_evidence']
        source = json.loads(evidence.read_text())
        self.dependencies = {n: hashlib.sha256((HERE / n).read_bytes()).hexdigest() for n in ('carrier_road_assembly_v6.py', 'industrial_conditioning_policy.json', 'conditioning_cost_v6.py', 'transport_fee_basis_v6.py')}
        self.dependencies['pressure_evidence'] = hashlib.sha256(evidence.read_bytes()).hexdigest()
        self.dependencies['native'] = self.native.dependency_hash

    def evaluate(self, *, mode, net_h2_kg_y, road_km, origin_electricity_usd2024_kwh, destination_electricity_usd2024_kwh, plant_gate_lcoh_usd2024_kg, production_contract_sha256, origin_power_contract_sha256, destination_power_contract_sha256, route_identity_sha256):
        if mode not in ('NH3_ROAD', 'LOHC_ROAD'):
            raise ValueError('CARRIER_ROAD_MODE')
        for h in (production_contract_sha256, origin_power_contract_sha256, destination_power_contract_sha256, route_identity_sha256):
            hash_required(h)
        if not math.isfinite(plant_gate_lcoh_usd2024_kg) or plant_gate_lcoh_usd2024_kg < 0:
            raise ValueError('PRODUCTION_PRICE')
        q = float(net_h2_kg_y)
        inlet = self.policy['NH3_outlet_bar_abs' if mode == 'NH3_ROAD' else 'DBT_outlet_bar_abs']
        boost = conditioner(q, inlet, 30.0, destination_electricity_usd2024_kwh)
        inp = NativeInputs(mode, boost['input_h2_kg_y'], road_km, origin_electricity_usd2024_kwh, destination_electricity_usd2024_kwh, route_identity_sha256)
        result = self.native.options(inp)
        context = {'mode': mode, 'net_h2_kg_y': q, 'dependencies': self.dependencies, 'native_key': result['native_input_key'], 'conditioning_key': boost['input_key'], 'plant_gate_lcoh': plant_gate_lcoh_usd2024_kg, 'production_sha': production_contract_sha256, 'origin_power_sha': origin_power_contract_sha256, 'destination_power_sha': destination_power_contract_sha256}
        base = {'mode': mode, 'input_key': hashlib.sha256(json.dumps(context, sort_keys=True, allow_nan=False).encode()).hexdigest(), 'context': context, 'net_h2_kg_y': q, 'formal_global_candidate_certified': False, 'old_cost_cache_or_LCM_used': False, 'V33_modified': False}
        if not q:
            return dict(base, status='INACTIVE_ZERO_FLOW', upstream_h2_kg_y=0.0, annual_transport_usd2024_y=0.0, component_ledger=[])
        if len(result['options']) != 1 or result['options'][0]['status'] == 'cost_method_unresolved':
            return dict(base, status='cost_method_unresolved', native_evidence=result)
        raw = result['options'][0]['cost_evidence']
        if raw['delivered_h2_kg_y'] != boost['input_h2_kg_y']:
            raise ValueError('RECOVERY_TO_CONDITIONING_MASS_MISMATCH')
        ledger = [{'component_id': r['component_id'], 'annual_usd2024_y': r['annual_total_reporting_currency_y'], 'source_evidence': r} for r in raw['component_ledger']]
        ledger.append({'component_id': 'FINAL_30BAR_CONDITIONING', 'annual_usd2024_y': boost['annual_cost_usd2024_y'], 'source_evidence': boost})
        tc = math.fsum((r['annual_usd2024_y'] for r in ledger))
        upstream = raw['upstream_h2_kg_y']
        return dict(base, status='EVALUATED_CARRIER_ROAD_WITH_30BAR_GATE', component_ledger=ledger, upstream_h2_kg_y=upstream, chain_recovery=q / upstream, annual_transport_usd2024_y=tc, transport_unit_usd2024_kg=tc / q, complete_delivery_unit_usd2024_kg=tc / q + upstream * plant_gate_lcoh_usd2024_kg / q, recovery_output_h2_kg_y=raw['delivered_h2_kg_y'], final_conditioning=boost, pressure_gate_bar_abs=30, production_counted_once=True, native_predecessor=raw['model_id'])
