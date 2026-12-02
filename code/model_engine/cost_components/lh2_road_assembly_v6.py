from release_paths import release_root
from dataclasses import asdict
import hashlib
import json
import math
from pathlib import Path
from road_vehicle_components_v6 import VehicleCosts, SOURCE_SHA
from liquefaction_currency_repair_v6 import repair_component
from pressure_interface_v6 import conditioning_plan
from transport_mass_pressure_v6 import number
from working_inventory_v6 import finance_inventory, hash_required
HERE = Path(__file__).resolve().parent

def digest(x):
    return hashlib.sha256(json.dumps(x, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()

class LiquidRoadAssembly:

    def __init__(self):
        self.vehicle = VehicleCosts()
        self.raw = self.vehicle.raw
        self.dependencies = {n: hashlib.sha256((HERE / n).read_bytes()).hexdigest() for n in ('lh2_road_assembly_v6.py', 'road_vehicle_components_v6.py', 'liquefaction_currency_repair_v6.py', 'liquefaction_currency_policy.json', 'working_inventory_v6.py', 'working_inventory_policy.json', 'pressure_interface_v6.py', 'delivery_pressure_policy.json')}
        self.dependencies['legacy_source'] = SOURCE_SHA

    def evaluate(self, *, net_h2_kg_y, road_km, origin_electricity_usd2024_kwh, destination_electricity_usd2024_kwh, diesel_usd2024_l, plant_gate_lcoh_usd2024_kg, production_contract_sha256, origin_power_contract_sha256, destination_power_contract_sha256, vaporiser_outlet_contract):
        q = number(net_h2_kg_y, 'delivery')
        d = number(road_km, 'road_distance')
        oe = number(origin_electricity_usd2024_kwh, 'origin_electricity')
        de = number(destination_electricity_usd2024_kwh, 'destination_electricity')
        diesel = number(diesel_usd2024_l, 'diesel')
        cp = number(plant_gate_lcoh_usd2024_kg, 'production_cost')
        for h in (production_contract_sha256, origin_power_contract_sha256, destination_power_contract_sha256):
            hash_required(h)
        context = {'q': q, 'road_km': d, 'origin_electricity': oe, 'destination_electricity': de, 'diesel': diesel, 'plant_gate_lcoh': cp, 'production_hash': production_contract_sha256, 'origin_power_hash': origin_power_contract_sha256, 'destination_power_hash': destination_power_contract_sha256, 'vaporiser_outlet': vaporiser_outlet_contract, 'dependencies': self.dependencies}
        base = {'mode': 'LH2_ROAD', 'input_key': digest(context), 'input_context': context, 'net_delivered_h2_kg_y': q, 'formal_scientific_certified': False}
        if not q:
            return dict(base, status='INACTIVE_ZERO_FLOW', upstream_h2_kg_y=0.0, annual_transport_cost_usd2024_y=0.0, annual_hydrogen_production_purchase_usd2024_y=0.0, component_ledger=[], inventory=None)
        gate = conditioning_plan(q, vaporiser_outlet_contract, {})
        if gate['status'] != 'NO_ADDITIONAL_COMPRESSION_REQUIRED':
            return dict(base, status='cost_method_unresolved', reason='SOURCE_BOUND_VAPORISER_OUTLET_OR_ADDITIONAL_CONDITIONING_COST_REQUIRED', conditioning=gate)
        v = self.vehicle.evaluate('LH2_ROAD', q, d, diesel)
        liquefaction_out = v['component']['input_flow_kg_y']
        liquid = repair_component(asdict(self.raw._liquefaction(liquefaction_out, oe)), schema='legacy_component')
        receiver = asdict(self.raw._component('LH2_INDUSTRIAL_RECOVERY', 'INHERITED_V33_COMPOSITE_VAPORISATION_COST_BOUNDARY', q, q, 1, 'one vaporiser at actual output; explicit pressure contract; not a second5percent unloading loss', q * self.raw.H2_LHV_KWH_KG / 8760 * 143.64 * self.raw.EUR2020_TO_USD2024, 20, 0.025, energy=q * 0.6 * de))
        stock = v['returned_inventory_kg']
        annual_upstream = liquid['input_flow_kg_y']
        trains = liquid['equipment_count']
        tpd_per_train = annual_upstream / 365 / 1000 / trains
        specific_liquid_energy = 13.382 * tpd_per_train ** (-0.1)
        startup = [{'stage_id': 'INITIAL_LH2_HEEL_USING_EXISTING_LIQUEFIER', 'input_h2_kg': stock / 0.995, 'output_h2_kg': stock, 'electricity_kwh': stock / 0.995 * specific_liquid_energy, 'electricity_usd2024_kwh': oe, 'process_formula_sha256': SOURCE_SHA, 'power_contract_sha256': origin_power_contract_sha256, 'equipment_already_in_annual_chain': True}]
        inventory = finance_inventory(inventory_kind='LH2_RETURNED_TANKER_COLD_HEEL', retained_inventory_kg=stock, plant_gate_lcoh_usd2024_kg=cp, production_contract_sha256=production_contract_sha256, startup_stages=startup)
        ledger = [liquid, v['component'], receiver]
        for a, b in zip(ledger, ledger[1:]):
            if a['output_flow_kg_y'] != b['input_flow_kg_y']:
                raise ValueError('LH2_ADJACENT_FLOW_MISMATCH')
        transport = math.fsum([r['annual_total_usd2024_y'] for r in ledger] + [inventory['annual_inventory_carrying_usd2024_y']])
        production = annual_upstream * cp
        return dict(base, status='EVALUATED_LH2_ROAD', upstream_h2_kg_y=annual_upstream, chain_recovery=q / annual_upstream, annual_true_h2_loss_kg_y=annual_upstream - q, component_ledger=ledger, inventory=inventory, annual_transport_cost_usd2024_y=transport, transport_unit_cost_usd2024_kg=transport / q, annual_hydrogen_production_purchase_usd2024_y=production, complete_delivery_unit_cost_usd2024_kg=(production + transport) / q, conditioning=gate, old_LCM_or_cost_cache_used=False, original_V33_modified=False, pressure_conditioning_scope='supplied_vaporiser_contract')
