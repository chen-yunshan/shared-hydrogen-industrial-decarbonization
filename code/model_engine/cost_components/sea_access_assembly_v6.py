from release_paths import release_root
from dataclasses import asdict
import hashlib
import json
import math
from pathlib import Path
from conditioning_cost_v6 import conditioner
from gh2_road_assembly_v6 import GasRoadAssembly
from pipeline_chain_v6 import evaluate_pipeline
from liquefaction_currency_repair_v6 import CurrencyRepairedAdapter, repair_component
from native_transport_adapter_v6 import NativeInputs, OPTIONS, COST_FIELDS
from road_vehicle_components_v6 import VehicleCosts
from lh2_pressure_bridge_v6 import LH2PressureBridge
from working_inventory_v6 import finance_inventory, hash_required
HERE = Path(__file__).resolve().parent
ACCESS = ('CARRIER_ROAD', 'GH2_ROAD', 'GH2_PIPELINE_NEW')
SITES = ('SUPPLY', 'EXPORT_PORT', 'IMPORT_PORT', 'DEMAND')
PRESSURE = {'NH3': 20.0, 'LOHC': 7.0, 'LH2': 70.0}

def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()

class SeaAccessAssembly:

    def __init__(self):
        self.native = CurrencyRepairedAdapter()
        self.v1 = self.native.base.native.V32.V31.V3.V2.V1
        self.raw = self.v1._load_current_evaluator()
        self.gas = GasRoadAssembly()
        self.vehicle = VehicleCosts()
        self.lh2_bridge = LH2PressureBridge()
        self.dependencies = {n: hashlib.sha256((HERE / n).read_bytes()).hexdigest() for n in ('sea_access_assembly_v6.py', 'sea_access_assembly_policy.json', 'conditioning_cost_v6.py', 'industrial_conditioning_policy.json', 'pipeline_chain_v6.py', 'pipeline_body_v6.py', 'road_vehicle_components_v6.py', 'lh2_pressure_bridge_v6.py', 'lh2_pressure_bridge_activation.json', 'working_inventory_v6.py', 'working_inventory_policy.json')}
        self.dependencies.update(self.gas.dependencies)
        self.dependencies['native_adapter'] = self.native.dependency_hash
        self.dependencies['lh2_pressure_policy'] = self.lh2_bridge.outlet_contract()['policy_sha256']

    def evaluate(self, *, carrier, origin_access, destination_access, vessel_id, net_h2_kg_y, origin_km, sea_km, destination_km, electricity, power_contracts, diesel_usd2024_l, plant_gate_lcoh_usd2024_kg, production_contract_sha256, route_identity_sha256):
        if carrier not in PRESSURE or origin_access not in ACCESS or destination_access not in ACCESS:
            raise ValueError('SEA_ACCESS_PROFILE')
        if vessel_id not in OPTIONS[carrier + '_SEA_CHAIN']:
            raise ValueError('SOURCE_VESSEL')
        if set(electricity) != set(SITES) or set(power_contracts) != set(SITES):
            raise ValueError('FOUR_SITE_POWER_INPUTS')
        values = (net_h2_kg_y, origin_km, sea_km, destination_km, diesel_usd2024_l, plant_gate_lcoh_usd2024_kg, *electricity.values())
        if any((isinstance(x, bool) or not math.isfinite(x) or x < 0 for x in values)):
            raise ValueError('SEA_NUMERIC_INPUT')
        for h in (*power_contracts.values(), production_contract_sha256, route_identity_sha256):
            hash_required(h)
        q = float(net_h2_kg_y)
        cp = plant_gate_lcoh_usd2024_kg
        ctx = dict(carrier=carrier, origin_access=origin_access, destination_access=destination_access, vessel_id=vessel_id, q=q, origin_km=origin_km, sea_km=sea_km, destination_km=destination_km, electricity=electricity, power_contracts=power_contracts, diesel=diesel_usd2024_l, production_price=cp, production_sha=production_contract_sha256, route_sha=route_identity_sha256, dependencies=self.dependencies)
        base = {'input_key': digest(ctx), 'context': ctx, 'net_h2_kg_y': q, 'formal_global_candidate_certified': False, 'old_LCM_or_cost_cache_used': False}
        if q == 0:
            return dict(base, status='INACTIVE_ZERO_FLOW', upstream_h2_kg_y=0.0, annual_transport_usd2024_y=0.0, component_ledger=[], mass_ledger=[])
        if sea_km <= 0:
            return dict(base, status='cost_method_unresolved', reason='POSITIVE_NATIVE_SEA_DISTANCE_REQUIRED')
        ledger = []

        def add(key, cost, evidence, location):
            if not math.isfinite(cost) or cost < 0:
                raise ValueError('INVALID_COMPONENT_COST:' + key)
            ledger.append({'id': key, 'cost': cost, 'location': location, 'evidence': evidence})

        def native_row(row, location):
            add(row['component_id'], row['annual_total_reporting_currency_y'], row, location)

        def gas_access(mode, flow, distance, pin, start, end):
            if mode == 'GH2_PIPELINE_NEW':
                r = evaluate_pipeline(net_h2_kg_y=flow, pipeline_km=distance, source_pressure_bar_abs=pin, source_electricity_usd2024_kwh=electricity[start], plant_gate_lcoh_usd2024_kg=cp, production_contract_sha256=production_contract_sha256, source_power_contract_sha256=power_contracts[start], route_identity_sha256=route_identity_sha256)
            else:
                r = self.gas.evaluate(net_h2_kg_y=flow, road_km=distance, source_pressure_bar_abs=pin, origin_electricity_usd2024_kwh=electricity[start], destination_electricity_usd2024_kwh=electricity[end], diesel_usd2024_l=diesel_usd2024_l, plant_gate_lcoh_usd2024_kg=cp, production_contract_sha256=production_contract_sha256, origin_power_contract_sha256=power_contracts[start], destination_power_contract_sha256=power_contracts[end], route_identity_sha256=route_identity_sha256)
            return r
        recovery_site = 'DEMAND' if destination_access == 'CARRIER_ROAD' else 'IMPORT_PORT'
        conversion_site = 'SUPPLY' if origin_access == 'CARRIER_ROAD' else 'EXPORT_PORT'
        destination_gas = None
        final = None
        if destination_access == 'CARRIER_ROAD':
            final = conditioner(q, PRESSURE[carrier], 30.0, electricity['DEMAND'])
            recovery_out = final['input_h2_kg_y']
        else:
            destination_gas = gas_access(destination_access, q, destination_km, PRESSURE[carrier], 'IMPORT_PORT', 'DEMAND')
            if destination_gas['status'] == 'cost_method_unresolved':
                return dict(base, status='cost_method_unresolved', reason='DESTINATION_ACCESS', evidence=destination_gas)
            recovery_out = destination_gas['upstream_h2_kg_y']
        recovery_in = recovery_out / 0.1316 if carrier == 'NH3' else recovery_out / 0.99 / 0.999 if carrier == 'LOHC' else recovery_out
        road_eta = 0.95 if carrier in ('NH3', 'LH2') else 1.0
        landed = recovery_in / road_eta if destination_access == 'CARRIER_ROAD' else recovery_in
        native_q = landed * 0.1316 if carrier == 'NH3' else landed * 0.999 * 0.99 if carrier == 'LOHC' else landed
        options = self.native.options(NativeInputs(carrier + '_SEA_CHAIN', native_q, sea_km, electricity['EXPORT_PORT'], electricity['IMPORT_PORT'], route_identity_sha256))
        selected = next((r for r in options['options'] if r['option_id'] == vessel_id))
        if selected['status'] == 'cost_method_unresolved':
            return dict(base, status='cost_method_unresolved', reason=selected['reason'])
        source = selected['cost_evidence']
        loaded = landed / source['voyage_recovery'] if carrier == 'LH2' else landed
        conversion_out = loaded / road_eta if origin_access == 'CARRIER_ROAD' else loaded
        process_h2_in = conversion_out * 0.178 if carrier == 'NH3' else conversion_out / 0.995 if carrier == 'LH2' else conversion_out / 0.999
        source_rows = {r['component_id']: r for r in source['component_ledger']}
        if carrier == 'LH2':
            liquid = repair_component(asdict(self.raw._liquefaction(conversion_out, electricity[conversion_site], 'LH2_LIQUEFACTION')), schema='legacy_component')
            add('LH2_LIQUEFACTION', liquid['annual_total_usd2024_y'], liquid, conversion_site)
            for key in ('LH2_EXPORT_IMPORT_TERMINALS', 'LH2_BULK_SHIP'):
                native_row(source_rows[key], 'TWO_PORT_SYSTEM' if key.endswith('TERMINALS') else 'SEA')
            vapor = asdict(self.raw._component('LH2_IMPORT_VAPORISATION', 'APPROVED_V33_COST_70BAR_BRIDGE', recovery_in, recovery_out, 1, 'one actual recovery; voyage and access losses are separate', recovery_out * self.raw.H2_LHV_KWH_KG / 8760 * 143.64 * self.raw.EUR2020_TO_USD2024, 20, 0.025, energy=recovery_out * 0.6 * electricity[recovery_site]))
            add('LH2_IMPORT_VAPORISATION', vapor['annual_total_usd2024_y'], vapor, recovery_site)
        elif carrier == 'NH3':
            synth = asdict(self.raw._nh3_synthesis(conversion_out, electricity[conversion_site], 'NH3_SYNTHESIS'))
            add('NH3_SYNTHESIS', synth['annual_total_usd2024_y'], synth, conversion_site)
            for row in source['component_ledger']:
                if row['component_id'] not in ('NH3_SYNTHESIS', 'HCSAM_OPTION2_AMMONIA_CRACKING'):
                    native_row(row, 'NATIVE_PORT_AND_MARINE_SYSTEM')
            crack = self.v1.hcsam_option2_cracking(recovery_out, electricity[recovery_site])
            native_row(crack['component_ledger'][0], recovery_site + ';STORAGE_AGGREGATED_IMPORT_RECOVERY_SYSTEM')
        else:
            process_options = self.native.options(NativeInputs('LOHC_SEA_CHAIN', recovery_out, sea_km, electricity[conversion_site], electricity[recovery_site], route_identity_sha256))
            proc = next((r for r in process_options['options'] if r['option_id'] == vessel_id))['cost_evidence']
            for row in proc['component_ledger']:
                site = conversion_site if row['component_id'] == 'DBT_HYDROGENATION_PACKING' else recovery_site if row['component_id'] in ('DBT_DEHYDROGENATION', 'DBT_PSA_PURIFICATION') else 'NATIVE_CLOSED_MARINE_PROCESS_STORAGE_SYSTEM'
                native_row(row, site)

        def carrier_road(prefix, delivered_cargo, distance, start, end):
            if carrier == 'NH3':
                vehicle = asdict(self.raw._truck(prefix + '_NH3_TRUCKS', 'INHERITED_HCSAM_LOGISTICS_ONLY', delivered_cargo, distance, 22673.1535431, 1 / 0.95, 70, 3, 3.5, 115000, 94950, self.raw.USD2022_TO_USD2024, diesel_usd2024_l, 25, 0.06 + 0.07 + 0.05))
                vehicle['input_flow_kg_y'] = delivered_cargo / 0.95
                add(prefix + '_NH3_TRUCKS', vehicle['annual_total_usd2024_y'], vehicle, start + '->' + end)
            elif carrier == 'LH2':
                v = self.vehicle.evaluate('LH2_ROAD', delivered_cargo, distance, diesel_usd2024_l)
                add(prefix + '_LH2_TRUCKS', v['component']['annual_total_usd2024_y'], v, start + '->' + end)
                stock = v['returned_inventory_kg']
                specific_energy = 13.382 * (liquid['input_flow_kg_y'] / 365 / 1000 / liquid['equipment_count']) ** (-0.1)
                inv = finance_inventory(inventory_kind='LH2_RETURNED_TANKER_COLD_HEEL', retained_inventory_kg=stock, plant_gate_lcoh_usd2024_kg=cp, production_contract_sha256=production_contract_sha256, startup_stages=[{'stage_id': 'INITIAL_LIQUID_HEEL_USING_EXISTING_TRAIN', 'input_h2_kg': stock / 0.995, 'output_h2_kg': stock, 'electricity_kwh': stock / 0.995 * specific_energy, 'electricity_usd2024_kwh': electricity[conversion_site], 'power_contract_sha256': power_contracts[conversion_site], 'process_formula_sha256': self.native.dependency_hash, 'equipment_already_in_annual_chain': True}])
                add(prefix + '_LH2_HEEL_FINANCE', inv['annual_inventory_carrying_usd2024_y'], inv, start + '->' + end)
            else:
                road = self.native.base.native.jrc_dbt_road_chain(recovery_out, distance, electricity[start], electricity[end])
                for row in road['component_ledger']:
                    if row['component_id'] in ('DBT_ROAD_TRACTORS', 'DBT_ROAD_TRAILERS_AND_PORTABLE_TANKS'):
                        add(prefix + '_' + row['component_id'], row['annual_total_reporting_currency_y'], row, start + '->' + end)
                stock = road['truck_count'] * 33000.0
                inv = asdict(self.v1._row(prefix + '_DBT_ADDITIONAL_ROAD_OCCUPANCY', 'REGISTERED_EXTENSION_OF_JRC_FLEET_PAYLOAD_INVENTORY', stock * self.v1.JRC_DBT['dbt_price_eur2020_kg'] * self.v1.EUR2020_TO_USD2024, 0.076, 20.0, delivered_cargo * 15.3, delivered_cargo * 15.3, road['truck_count'], 'additional road fleet inventory only; no second process buffer or chemical-cycle replacement'))
                native_row(inv, start + '->' + end)
        if destination_access == 'CARRIER_ROAD':
            carrier_road('D', recovery_in, destination_km, 'IMPORT_PORT', 'DEMAND')
            add('FINAL_30BAR_CONDITIONING', final['annual_cost_usd2024_y'], final, 'DEMAND')
        else:
            add('D_H2_ACCESS', destination_gas['annual_transport_usd2024_y'], destination_gas, 'IMPORT_PORT->DEMAND')
        origin_gas = None
        if origin_access == 'CARRIER_ROAD':
            carrier_road('O', loaded, origin_km, 'SUPPLY', 'EXPORT_PORT')
            upstream = process_h2_in
        else:
            origin_gas = gas_access(origin_access, process_h2_in, origin_km, 30.0, 'SUPPLY', 'EXPORT_PORT')
            if origin_gas['status'] == 'cost_method_unresolved':
                return dict(base, status='cost_method_unresolved', reason='ORIGIN_ACCESS', evidence=origin_gas)
            add('O_H2_ACCESS', origin_gas['annual_transport_usd2024_y'], origin_gas, 'SUPPLY->EXPORT_PORT')
            upstream = origin_gas['upstream_h2_kg_y']
        material = {'LH2': 'LH2_KG', 'NH3': 'NH3_KG', 'LOHC': 'LOADED_DBT_H2_CONTENT_KG'}[carrier]
        mass = []

        def flow(key, a, b, im, iq, om, oq):
            mass.append({'id': key, 'from': a, 'to': b, 'input_material': im, 'input': iq, 'output_material': om, 'output': oq})
        if origin_gas:
            flow('O_H2_ACCESS', 'SUPPLY', 'EXPORT_PORT', 'GH2_KG', upstream, 'GH2_KG', process_h2_in)
        flow('CONVERSION', conversion_site, conversion_site, 'GH2_KG', process_h2_in, material, conversion_out)
        if origin_access == 'CARRIER_ROAD':
            flow('O_CARRIER_ACCESS', 'SUPPLY', 'EXPORT_PORT', material, conversion_out, material, loaded)
        flow('SEA', 'EXPORT_PORT', 'IMPORT_PORT', material, loaded, material, landed)
        if destination_access == 'CARRIER_ROAD':
            flow('D_CARRIER_ACCESS', 'IMPORT_PORT', 'DEMAND', material, landed, material, recovery_in)
        flow('RECOVERY', recovery_site, recovery_site, material, recovery_in, 'GH2_KG', recovery_out)
        if destination_gas:
            flow('D_H2_ACCESS', 'IMPORT_PORT', 'DEMAND', 'GH2_KG', recovery_out, 'GH2_KG', q)
        elif recovery_out != q:
            flow('FINAL_CONDITIONING', 'DEMAND', 'DEMAND', 'GH2_KG', recovery_out, 'GH2_KG', q)
        for a, b in zip(mass, mass[1:]):
            if (a['to'], a['output_material'], a['output']) != (b['from'], b['input_material'], b['input']):
                raise ValueError('SEA_ADJACENT_MASS_OR_LOCATION')
        if len({r['id'] for r in ledger}) != len(ledger):
            raise ValueError('DUPLICATE_COST_COMPONENT')
        ledger.sort(key=lambda r: r['id'])
        total = math.fsum((r['cost'] for r in ledger))
        return dict(base, status='EVALUATED_SEA_PHYSICAL_COMPONENT_ASSEMBLY', component_ledger=ledger, mass_ledger=mass, upstream_h2_kg_y=upstream, chain_recovery=q / upstream, annual_transport_usd2024_y=total, transport_unit_usd2024_kg=total / q, complete_delivery_unit_usd2024_kg=(total + cp * upstream) / q, conversion_site=conversion_site, recovery_site=recovery_site, sea_load=loaded, sea_land=landed, sea_material=material, native_marine_evidence=source, source_bundle_allocation_policy_sha256=self.dependencies['sea_access_assembly_policy.json'], site_level_storage_dispatch_feasibility_claimed=False)
