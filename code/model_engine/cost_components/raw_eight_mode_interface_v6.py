from release_paths import release_root
from dataclasses import asdict
import hashlib
import math
from pathlib import Path
from carrier_road_assembly_v6 import CarrierRoadAssembly
from gh2_road_assembly_v6 import GasRoadAssembly
from lh2_road_assembly_v6 import LiquidRoadAssembly
from lh2_pressure_bridge_v6 import LH2PressureBridge
from pipeline_chain_v6 import evaluate_pipeline
from sea_access_assembly_v6 import SeaAccessAssembly, SITES
from native_transport_adapter_v6 import OPTIONS
from reference_scale_search_v6 import fingerprint
from working_inventory_v6 import hash_required
from consumer_startup_gate_v6 import check_consumer
HERE = Path(__file__).resolve().parent
MODES = ('GH2_ROAD', 'LH2_ROAD', 'NH3_ROAD', 'LOHC_ROAD', 'GH2_PIPELINE_NEW', 'LH2_SEA_CHAIN', 'NH3_SEA_CHAIN', 'LOHC_SEA_CHAIN')

class DevelopmentRawExecutor:

    def __init__(self, *, validation_only):
        if validation_only is not True:
            raise ValueError('ROUTE_EVALUATION_REQUIRES_EXPLICIT_SCOPE')
        self.consumer_gate = {indicator: check_consumer(indicator, cost_basis='REFERENCE_RAW', dependency_kinds=['REFERENCE_RAW', 'NEW_PRODUCTION', 'CERTIFIED_GEOGRAPHY'], method_id='GLOBAL_ACCESSIBILITY_REFERENCE_SCALE_RAW_PROXY_ROAD_V6_20260918') for indicator in ('I3', 'I4')}
        self.sea = SeaAccessAssembly()
        self.gas = self.sea.gas
        self.carrier = CarrierRoadAssembly()
        self.liquid = LiquidRoadAssembly()
        self.bridge = self.sea.lh2_bridge
        self.dependencies = {n: hashlib.sha256((HERE / n).read_bytes()).hexdigest() for n in ('raw_eight_mode_interface_v6.py', 'raw_interface_schema.json', 'method_contract.json', 'reference_scale_search_v6.py', 'pipeline_chain_v6.py', 'pipeline_body_v6.py', 'consumer_startup_gate_v6.py', 'lcm_consumer_policy.json')}
        self.dependencies.update({'sea': self.sea.dependencies, 'carrier_road': self.carrier.dependencies, 'liquid_road': self.liquid.dependencies})
        self.dependency_hash = fingerprint(self.dependencies)

    def __call__(self, context, candidate):
        if context.formula_dependency_hash != self.dependency_hash:
            raise ValueError('RAW_FORMULA_CONTEXT_HASH_MISMATCH')
        r = candidate.route_inputs
        if r.get('schema') != 'V6_RAW_REFERENCE_ROUTE_INPUT_1' or r.get('mode') not in MODES:
            raise ValueError('RAW_ROUTE_SCHEMA_OR_MODE')
        if r['supply_id'] != candidate.supply_id or r['demand_id'] != context.demand_id:
            raise ValueError('RAW_ENDPOINT_ID_MISMATCH')
        power = r['power_contracts']
        e = r['electricity_usd2024_kwh']
        if set(power) != set(SITES) or set(e) != set(SITES):
            raise ValueError('RAW_POWER_SITE_SCHEMA')
        for h in (*power.values(), r['production_contract_sha256'], r['route_identity_sha256']):
            hash_required(h)
        if r.get('source_pressure_bar_absolute') != 30.0 or r.get('demand_pressure_bar_absolute') != 30.0:
            raise ValueError('RAW_COMMON_PRESSURE_BOUNDARY')
        q = context.q_ref_net_kg_y
        mode = r['mode']
        cp = candidate.production_usd2024_per_kg_gate
        shared = dict(net_h2_kg_y=q, plant_gate_lcoh_usd2024_kg=cp, production_contract_sha256=r['production_contract_sha256'])
        road_shared = dict(shared, road_km=r.get('direct_distance_km'), origin_electricity_usd2024_kwh=e['SUPPLY'], destination_electricity_usd2024_kwh=e['DEMAND'], origin_power_contract_sha256=power['SUPPLY'], destination_power_contract_sha256=power['DEMAND'])
        diesel = r['diesel_usd2024_l']
        base = dict(schema='V6_RAW_REFERENCE_RESULT_1', context_stable_key=context.stable_key, candidate_input_hash=fingerprint(asdict(candidate)), net_delivery_kg_y=q, includes_production_cost=False, cost_basis='RAW_INTEGER_EQUIPMENT', validation_only=True, formal_global_candidate_certified=False, formula_dependency_hash=self.dependency_hash)
        if mode.endswith('_SEA_CHAIN'):
            carrier = mode.split('_')[0]
            if not all((isinstance(r.get(k), str) and r[k] for k in ('export_port_id', 'import_port_id'))):
                raise ValueError('RAW_PORT_IDENTITIES_REQUIRED')
            if r['vessel_id'] not in OPTIONS[mode]:
                raise ValueError('RAW_SOURCE_VESSEL_ID')
            result = self.sea.evaluate(carrier=carrier, origin_access=r['origin_access'], destination_access=r['destination_access'], vessel_id=r['vessel_id'], origin_km=r['origin_access_km'], sea_km=r['sea_km'], destination_km=r['destination_access_km'], electricity=e, power_contracts=power, diesel_usd2024_l=diesel, route_identity_sha256=r['route_identity_sha256'], **shared)
        elif mode == 'GH2_ROAD':
            result = self.gas.evaluate(source_pressure_bar_abs=30.0, diesel_usd2024_l=diesel, route_identity_sha256=r['route_identity_sha256'], **road_shared)
        elif mode == 'LH2_ROAD':
            result = self.liquid.evaluate(diesel_usd2024_l=diesel, vaporiser_outlet_contract=self.bridge.outlet_contract(), **road_shared)
        elif mode in ('NH3_ROAD', 'LOHC_ROAD'):
            if mode == 'NH3_ROAD' and diesel != 1.2:
                raise ValueError('NH3_NATIVE_ROAD_FUEL_POLICY_1_20_REQUIRES_EXPLICIT_NEW_CONTRACT_FOR_CHANGE')
            result = self.carrier.evaluate(mode=mode, route_identity_sha256=r['route_identity_sha256'], **road_shared)
        else:
            result = evaluate_pipeline(pipeline_km=r['direct_distance_km'], source_pressure_bar_abs=30.0, source_electricity_usd2024_kwh=e['SUPPLY'], source_power_contract_sha256=power['SUPPLY'], route_identity_sha256=r['route_identity_sha256'], **shared)
        if result['status'] == 'cost_method_unresolved':
            return dict(base, status='cost_method_unresolved', reason=result.get('reason', 'COMPONENT_METHOD_UNRESOLVED'), evidence=result)
        upstream = result['upstream_h2_kg_y']
        tc = result['annual_transport_cost_usd2024_y'] if mode == 'LH2_ROAD' else result['annual_transport_usd2024_y']
        if not all((math.isfinite(x) for x in (upstream, tc))) or upstream < q or tc < 0:
            raise ValueError('RAW_FINAL_MASS_OR_COST')
        return dict(base, status='EVALUATED_RAW', upstream_h2_kg_y=upstream, annual_transport_cost_usd2024_y=tc, route_recovery=q / upstream, component_evidence=result)
