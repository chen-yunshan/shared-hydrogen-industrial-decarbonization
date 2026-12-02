from release_paths import release_root
from dataclasses import asdict
import hashlib
import json
import math
from pathlib import Path
from gh2_dispatch_v6 import dispatch
from road_vehicle_components_v6 import load_kernel, SOURCE_SHA
from transport_fee_basis_v6 import annualize_equipment, operating_ledger
from working_inventory_v6 import finance_inventory, hash_required
HERE = Path(__file__).resolve().parent
USD = 1.071873

class GasRoadAssembly:

    def __init__(self):
        self.raw = load_kernel()
        self.dependencies = {n: hashlib.sha256((HERE / n).read_bytes()).hexdigest() for n in ('gh2_road_assembly_v6.py', 'gh2_dispatch_v6.py', 'gh2_terminal_topology_policy.json', 'gh2_receiver_policy.json', 'gas_terminal_capex_v6.py', 'transport_fee_basis_v6.py', 'working_inventory_v6.py', 'working_inventory_policy.json')}
        self.dependencies['source'] = SOURCE_SHA

    def evaluate(self, *, net_h2_kg_y, road_km, source_pressure_bar_abs, origin_electricity_usd2024_kwh, destination_electricity_usd2024_kwh, diesel_usd2024_l, plant_gate_lcoh_usd2024_kg, production_contract_sha256, origin_power_contract_sha256, destination_power_contract_sha256, route_identity_sha256):
        numbers = (net_h2_kg_y, road_km, source_pressure_bar_abs, origin_electricity_usd2024_kwh, destination_electricity_usd2024_kwh, diesel_usd2024_l, plant_gate_lcoh_usd2024_kg)
        if any((isinstance(x, bool) or not math.isfinite(x) or x < 0 for x in numbers)) or source_pressure_bar_abs <= 0:
            raise ValueError('GH2_ROAD_INPUT')
        for h in (production_contract_sha256, origin_power_contract_sha256, destination_power_contract_sha256, route_identity_sha256):
            hash_required(h)
        q = float(net_h2_kg_y)
        vout = q / 0.998
        source = dispatch(vout, source_pressure_bar_abs, origin_electricity_usd2024_kwh)
        ctx = {'numbers': numbers, 'production_sha': production_contract_sha256, 'origin_power_sha': origin_power_contract_sha256, 'destination_power_sha': destination_power_contract_sha256, 'route_sha': route_identity_sha256, 'dependencies': self.dependencies}
        base = {'mode': 'GH2_ROAD', 'input_key': hashlib.sha256(json.dumps(ctx, sort_keys=True, allow_nan=False).encode()).hexdigest(), 'context': ctx, 'net_h2_kg_y': q, 'formal_global_candidate_certified': False}
        if not q:
            return dict(base, status='INACTIVE_ZERO_FLOW', upstream_h2_kg_y=0.0, annual_transport_usd2024_y=0.0, component_ledger=[])
        payload = 795.5021201
        vehicle = asdict(self.raw._truck('GH2_CIRCULATING_FLEET', 'FROZEN_VEHICLE_KERNEL_WITH_SOURCE10H_LOADING', vout, road_km, payload, 1.0, 65, 10, 1.5, 162953.9335, 873380.9658, USD, diesel_usd2024_l, 25.0, 0.063 + 0.07 + 0.05))
        holding = math.ceil(vout / 365 / payload)
        held_cap = holding * 873380.9658
        bays = holding
        width = math.ceil(bays / 2) * 5 + 30
        length = 2 * 22 + 15 + 30
        land = width * length * 12.35
        auxiliary = 20454.178984144048 * bays + 370029.2069197933
        total = held_cap * 1.12 + auxiliary * 1.4 + land
        capital = annualize_equipment([{'asset_id': 'HELD_RECEIVER_TRAILERS_WITH_OWNER_COST', 'capex_usd2024': held_cap * 1.12 * USD, 'life_years': 15}, {'asset_id': 'RECEIVER_BAYS_BUILDING_LAND', 'capex_usd2024': (auxiliary * 1.4 + land) * USD, 'life_years': 30}])
        labor = 17520 * (vout / 365 / 100000) ** 0.25 * 35.1055535603513
        fees = operating_ledger('GH2_TERMINAL', total, held_cap + auxiliary, labor, compressor_installed_usd2022=0)
        receiver_cost = math.fsum([capital['annual_capital_usd2024_y'], fees['annual_operating_cost_usd2024_y'], q * 0.05 * destination_electricity_usd2024_kwh])
        heel_each = payload * (1 / 0.8302633113 - 1)
        heel = (holding + vehicle['equipment_count']) * heel_each
        after_storage = heel / 0.995
        before_storage = after_storage / 0.995 if source_pressure_bar_abs < 400 * 1.01325 else after_storage
        storage_bank = source['storage_compression']
        load_bank = source['loading']

        def shaft_energy_per_input(bank):
            if not bank['operating_units']:
                return 0.0
            motor_eff = bank['shaft_kw_per_unit'] / bank['motor_nameplate_kw_per_unit'] * 1.1
            return bank['design_shaft_kwh_kg'] / motor_eff
        initial_stages = [{'stage_id': 'INITIAL_STORAGE_COMPRESSION', 'input_h2_kg': before_storage, 'output_h2_kg': after_storage, 'electricity_kwh': before_storage * shaft_energy_per_input(storage_bank), 'electricity_usd2024_kwh': origin_electricity_usd2024_kwh, 'process_formula_sha256': self.dependencies['gh2_dispatch_v6.py'], 'power_contract_sha256': origin_power_contract_sha256, 'equipment_already_in_annual_chain': True}, {'stage_id': 'INITIAL_TRAILER_LOADING', 'input_h2_kg': after_storage, 'output_h2_kg': heel, 'electricity_kwh': after_storage * shaft_energy_per_input(load_bank), 'electricity_usd2024_kwh': origin_electricity_usd2024_kwh, 'process_formula_sha256': self.dependencies['gh2_dispatch_v6.py'], 'power_contract_sha256': origin_power_contract_sha256, 'equipment_already_in_annual_chain': True}]
        inventory = finance_inventory(inventory_kind='GH2_RETURNED_TRAILER_HYDROGEN', retained_inventory_kg=heel, plant_gate_lcoh_usd2024_kg=plant_gate_lcoh_usd2024_kg, production_contract_sha256=production_contract_sha256, startup_stages=initial_stages)
        cushion = source['storage_cushion_kg']
        cushion_input = cushion / 0.995 if storage_bank['operating_units'] else cushion
        cushion_value = cushion_input * (plant_gate_lcoh_usd2024_kg + shaft_energy_per_input(storage_bank) * origin_electricity_usd2024_kwh)
        stationary_inventory = {'classification': 'PROJECT_SPECIFIC_EXTENSION_OF_APPROVED_RECOVERABLE_CUSHION_FINANCE', 'held_cushion_h2_kg': cushion, 'initial_upstream_h2_kg': cushion_input, 'initial_value_usd2024': cushion_value, 'annual_carrying_usd2024_y': 0.076 * cushion_value, 'added_annual_production_h2_kg': 0.0, 'terminal_value_recovered': True}
        receiver = {'held_trailers': holding, 'required_pre_loss_one_day_h2_kg': vout / 365, 'installed_usable_h2_kg': holding * payload, 'min_supply_bar_abs': 50 * 1.01325, 'demand_bar_abs': 30.0, 'additional_boost': False, 'duplicate_fixed_storage_bank': False, 'capital': capital, 'operating_fees': fees, 'annual_cost_usd2024_y': receiver_cost}
        ledger = [{'id': 'SOURCE_DISPATCH', 'cost': source['annual_cost_usd2024_y'], 'evidence': source}, {'id': 'CIRCULATING_VEHICLES', 'cost': vehicle['annual_total_usd2024_y'], 'evidence': vehicle}, {'id': 'DROP_SWAP_INDUSTRIAL_RECEIVER', 'cost': receiver_cost, 'evidence': receiver}, {'id': 'RETURNED_TRAILER_HEEL_FINANCE', 'cost': inventory['annual_inventory_carrying_usd2024_y'], 'evidence': inventory}, {'id': 'SOURCE_CUSHION_FINANCE', 'cost': stationary_inventory['annual_carrying_usd2024_y'], 'evidence': stationary_inventory}]
        tc = math.fsum((r['cost'] for r in ledger))
        upstream = source['input_h2_kg_y']
        return dict(base, status='EVALUATED_GH2_ROAD_30BAR_REFERENCE_CHAIN', component_ledger=ledger, upstream_h2_kg_y=upstream, chain_recovery=q / upstream, annual_transport_usd2024_y=tc, transport_unit_usd2024_kg=tc / q, complete_delivery_unit_usd2024_kg=(tc + upstream * plant_gate_lcoh_usd2024_kg) / q, mass_ledger=source['mass_ledger'] + [{'id': 'TRAILER', 'input': vout, 'output': vout}, {'id': 'RECEIVER', 'input': vout, 'output': q}], inventory_not_annual_consumption=True, receiver=receiver, source_dispatch=source)
