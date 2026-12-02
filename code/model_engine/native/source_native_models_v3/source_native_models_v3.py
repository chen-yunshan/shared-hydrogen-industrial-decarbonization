from __future__ import annotations
from release_paths import release_root
from dataclasses import asdict
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from math import ceil, floor, isfinite
from pathlib import Path
import sys
from typing import Any
V2_RELATIVE_PATH = Path('code/model_engine/native/source_native_models_v2/source_native_models_v2.py')

def _workspace_root() -> Path:
    return release_root()

def _sha256(path: Path) -> str:
    digest = sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()

def _load_v2():
    root = _workspace_root()
    source = root / V2_RELATIVE_PATH
    name = 'transport_cost_jrc_dbt_hcsam_option2_v2_sealed_dependency'
    if name in sys.modules:
        return sys.modules[name]
    spec = spec_from_file_location(name, source)
    if spec is None or spec.loader is None:
        raise RuntimeError('cannot load sealed V2 dependency')
    module = module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module
V2 = _load_v2()
CostRow = V2.CostRow
HCSAM_OPTION2 = V2.HCSAM_OPTION2
EUR2020_TO_USD2024 = V2.EUR2020_TO_USD2024
USD2022_TO_USD2024 = V2.USD2022_TO_USD2024
STUDY_WACC = V2.STUDY_WACC
crf = V2.crf
jrc_dbt_chain = V2.jrc_dbt_chain
jrc_dbt_road_chain = V2.jrc_dbt_road_chain
nh3_option2_road_chain = V2.nh3_option2_road_chain
hcsam_option2_cracking = V2.hcsam_option2_cracking
jrc_case_a_native = V2.jrc_case_a_native
HCSAM_NH3_SHIPS: tuple[dict[str, Any], ...] = ({'ship_id': 'SMALL_38000_M3', 'volume_m3': 38000.0, 'payload_t': 24700.0, 'capex_usd2022': 52000000.0, 'tie_rank': 0}, {'ship_id': 'MEDIUM_85000_M3', 'volume_m3': 85000.0, 'payload_t': 55250.0, 'capex_usd2022': 130000000.0, 'tie_rank': 1}, {'ship_id': 'LARGE_160000_M3', 'volume_m3': 160000.0, 'payload_t': 104000.0, 'capex_usd2022': 183000000.0, 'tie_rank': 2})
HCSAM_MARINE = {'density_kg_m3': 650.0, 'speed_kmh': 30.0, 'port_days_roundtrip': 2.0, 'propulsion_power_mw': 12.0, 'fuel_kg_mwh': 170.0, 'source_fuel_usd2022_t': 650.0, 'source_port_fee_usd2022_roundtrip': 130000.0, 'source_canal_fee_usd2022_roundtrip': 460000.0, 'origin_storage_payload_factor': 1.1, 'storage_reference_capex_usd2022': 50000000.0, 'storage_reference_capacity_t': 58000.0, 'both_port_infrastructure_reference_capex_usd2022': 76700000.0, 'both_port_pipeline_reference_capex_usd2022': 3300000.0, 'infrastructure_reference_payload_t': 51000.0, 'number_of_ports': 2.0, 'project_contingency': 0.05, 'port_fixed_om_rate': 0.03, 'storage_life_y': 30.0, 'infrastructure_life_y': 30.0, 'ship_life_y': 25.0, 'fuel_lhv_gj_t': 37.5}
JRC_LH2_BULK: dict[str, dict[str, Any]] = {'BULK_B': {'case': 'B', 'reference_payload_t': 4200.0, 'capex_eur2020': 265000000.0, 'annual_opex_eur2020': 4500000.0, 'fuel_t_day': 64.0, 'speed_kmh': 31.0, 'terminal_storage_t': 17300.0, 'terminal_capex_eur2020': 280000000.0, 'terminal_opex_eur2020': 960000.0, 'demand_sized': True, 'tie_rank': 0}, 'BULK_A': {'case': 'A', 'reference_payload_t': 8700.0, 'capex_eur2020': 380000000.0, 'annual_opex_eur2020': 10000000.0, 'fuel_t_day': 135.0, 'speed_kmh': 35.0, 'terminal_storage_t': 34000.0, 'terminal_capex_eur2020': 565000000.0, 'terminal_opex_eur2020': 1200000.0, 'demand_sized': False, 'tie_rank': 1}}
LH2_SHIP_SCALE_EXPONENT = 0.58
LH2_LOADING_UNLOADING_DAYS = 4.0
LH2_AVAILABILITY = 0.9
LH2_VOYAGE_BOILOFF_DAY = 0.002
LH2_TERMINAL_STORAGE_BOILOFF_DAY = 0.0008
LH2_TRANSFER_BOILOFF_TOTAL = 0.045
LH2_RELIQUEFACTION_KWH_KG = 4.0
MARINE_FUEL_LHV_GJ_T = 37.5

def _positive(value: float, label: str) -> float:
    result = float(value)
    if not isfinite(result) or result <= 0.0:
        raise ValueError('{0} must be finite and positive'.format(label))
    return result

def _excel_round_nonnegative(value: float) -> int:
    return int(floor(value + 0.5))

def _zero_capex_row(component_id: str, source_id: str, flow: float, annual_cost: float, cost_field: str, sizing_basis: str) -> CostRow:
    kwargs = {'variable_om': 0.0, 'energy': 0.0}
    kwargs[cost_field] = annual_cost
    return V2.V1._row(component_id, source_id, 0.0, STUDY_WACC, 1.0, flow, flow, 0, sizing_basis, **kwargs)

def hcsam_nh3_marine_engineering(annual_nh3_kg: float, sea_km_one_way: float, ship_id: str, ship_fuel_usd2024_gj: float=15.0) -> dict[str, Any]:
    flow = _positive(annual_nh3_kg, 'annual_nh3_kg')
    distance = _positive(sea_km_one_way, 'sea_km_one_way')
    fuel_gj = _positive(ship_fuel_usd2024_gj, 'ship_fuel_usd2024_gj')
    matches = [row for row in HCSAM_NH3_SHIPS if row['ship_id'] == ship_id]
    if len(matches) != 1:
        raise ValueError('unknown HCSAM NH3 ship_id: {0}'.format(ship_id))
    ship = matches[0]
    p = HCSAM_MARINE
    payload_t = ship['volume_m3'] * p['density_kg_m3'] / 1000.0
    if abs(payload_t - ship['payload_t']) > 1e-09:
        raise RuntimeError('HCSAM ship volume/payload registry mismatch')
    annual_t = flow / 1000.0
    deliveries = annual_t / payload_t
    cruise_days = _excel_round_nonnegative(distance / p['speed_kmh'] / 24.0 * 2.0)
    maximum_roundtrips = int(365.0 / (cruise_days + p['port_days_roundtrip']))
    if maximum_roundtrips < 1:
        raise ValueError('route is too long for one HCSAM roundtrip per year')
    fleet = max(1, int(ceil(deliveries / maximum_roundtrips)))
    trips_per_ship = deliveries / fleet
    storage_capacity_t = p['origin_storage_payload_factor'] * payload_t
    storage_base_2022 = p['storage_reference_capex_usd2022'] / p['storage_reference_capacity_t'] * storage_capacity_t
    infrastructure_base_2022 = (p['both_port_infrastructure_reference_capex_usd2022'] + p['both_port_pipeline_reference_capex_usd2022']) / p['infrastructure_reference_payload_t'] * payload_t * p['number_of_ports']
    ship_base_2022 = ship['capex_usd2022'] * fleet
    base_capital_2022 = storage_base_2022 + infrastructure_base_2022 + ship_base_2022
    contingency_2022 = p['project_contingency'] * base_capital_2022
    storage_capex_2024 = storage_base_2022 * (1.0 + p['project_contingency']) * USD2022_TO_USD2024
    infrastructure_capex_2024 = infrastructure_base_2022 * (1.0 + p['project_contingency']) * USD2022_TO_USD2024
    ship_capex_2024 = ship_base_2022 * (1.0 + p['project_contingency']) * USD2022_TO_USD2024
    propulsion_mwh_roundtrip = p['propulsion_power_mw'] * 24.0 * cruise_days
    fuel_kg_roundtrip = propulsion_mwh_roundtrip * p['fuel_kg_mwh']
    annual_fuel_t = fuel_kg_roundtrip / 1000.0 * deliveries
    source_fuel_2022 = annual_fuel_t * p['source_fuel_usd2022_t']
    study_fuel_2024 = annual_fuel_t * p['fuel_lhv_gj_t'] * fuel_gj
    annual_fees_2022 = deliveries * (p['source_port_fee_usd2022_roundtrip'] + p['source_canal_fee_usd2022_roundtrip'])
    storage_row = V2.V1._row('NH3_ORIGIN_PORT_STORAGE', 'HCSAM_2024_BETA_MARINE_B33_B82_B100_B130', storage_capex_2024, STUDY_WACC, p['storage_life_y'], flow, flow, 1, 'origin only; 1.1 x {0:g} t payload; destination storage remains in cracker'.format(payload_t), fixed_om_extra=storage_base_2022 * p['port_fixed_om_rate'] * USD2022_TO_USD2024)
    infrastructure_row = V2.V1._row('NH3_BOTH_PORT_PIPELINES_INFRASTRUCTURE', 'HCSAM_2024_BETA_MARINE_B84_B100_B130', infrastructure_capex_2024, STUDY_WACC, p['infrastructure_life_y'], flow, flow, 2, 'both ports; scaled from 51000-t reference to {0:g}-t payload'.format(payload_t), fixed_om_extra=infrastructure_base_2022 * p['port_fixed_om_rate'] * USD2022_TO_USD2024)
    ship_row = V2.V1._row('NH3_ROUNDTRIP_SHIP', 'HCSAM_2024_BETA_MARINE_B38_B44_B45_B48_B49_B50_B51_B86_B100', ship_capex_2024, STUDY_WACC, p['ship_life_y'], flow, flow, fleet, '{0}; payload={1:g} t; deliveries={2:.12g}; rounded_cruise_days={3}; max_trips={4}; actual_trips_per_ship={5:.12g}'.format(ship_id, payload_t, deliveries, cruise_days, maximum_roundtrips, trips_per_ship))
    fee_row = _zero_capex_row('NH3_PORT_AND_CANAL_FEES', 'HCSAM_2024_BETA_MARINE_B54_B55_B113_B116', flow, annual_fees_2022 * USD2022_TO_USD2024, 'variable_om', '{0:.12g} roundtrips; USD2022 130000 port plus 460000 canal fee'.format(deliveries))
    fuel_row = _zero_capex_row('NH3_SHIP_PROPULSION_FUEL', 'HCSAM_2024_BETA_MARINE_B52_B119_B120_B121_B122', flow, study_fuel_2024, 'energy', '{0:.12g} MWh/roundtrip; {1:.12g} kg/roundtrip; {2:.12g} t/y'.format(propulsion_mwh_roundtrip, fuel_kg_roundtrip, annual_fuel_t))
    return {'ship_id': ship_id, 'tie_rank': ship['tie_rank'], 'ship_volume_m3': ship['volume_m3'], 'ship_payload_t_nh3': payload_t, 'annual_nh3_t': annual_t, 'deliveries_y': deliveries, 'rounded_roundtrip_cruise_days': cruise_days, 'maximum_roundtrips_per_ship_y': maximum_roundtrips, 'fleet_count': fleet, 'actual_roundtrips_per_ship_y': trips_per_ship, 'origin_storage_capacity_t_nh3': storage_capacity_t, 'storage_base_capex_usd2022': storage_base_2022, 'both_port_infrastructure_base_capex_usd2022': infrastructure_base_2022, 'ship_base_capex_usd2022': ship_base_2022, 'project_contingency_usd2022': contingency_2022, 'annual_port_and_canal_fees_usd2022': annual_fees_2022, 'propulsion_mwh_roundtrip': propulsion_mwh_roundtrip, 'fuel_kg_roundtrip': fuel_kg_roundtrip, 'annual_fuel_t': annual_fuel_t, 'source_fuel_cost_usd2022_y': source_fuel_2022, 'study_fuel_cost_usd2024_y': study_fuel_2024, 'rows': (storage_row, infrastructure_row, ship_row, fee_row, fuel_row)}

def _nh3_chain_for_ship(delivered_h2_kg_y: float, sea_km_one_way: float, ship_id: str, origin_electricity_usd2024_kwh: float, destination_electricity_usd2024_kwh: float, ship_fuel_usd2024_gj: float) -> dict[str, Any]:
    x = _positive(delivered_h2_kg_y, 'delivered_h2_kg_y')
    distance = _positive(sea_km_one_way, 'sea_km_one_way')
    raw = V2.V1._load_current_evaluator()
    annual_nh3 = x / HCSAM_OPTION2['overall_nh3_to_h2_recovery']
    synthesis = raw._nh3_synthesis(annual_nh3, origin_electricity_usd2024_kwh, 'NH3_SYNTHESIS')
    marine = hcsam_nh3_marine_engineering(annual_nh3, distance, ship_id, ship_fuel_usd2024_gj)
    cracking = hcsam_option2_cracking(x, destination_electricity_usd2024_kwh)
    rows = [V2.V1._raw_component_to_row(synthesis), *marine['rows'], CostRow(**cracking['component_ledger'][0])]
    metadata = {key: value for key, value in marine.items() if key != 'rows'}
    return V2.V1._result('NH3_SEA_CHAIN_HCSAM_OPTION2_THREE_SHIP_V3', x, rows, 'USD2024', annual_nh3 * 0.178, sea_km_one_way=distance, option2_recovery=HCSAM_OPTION2['overall_nh3_to_h2_recovery'], option2_bundle_complete=True, hcsam_marine_formula_scope='B33_B135_ENGINEERING_SUBSYSTEM', destination_storage_accounted_in_cracker_and_storage=True, duplicate_destination_storage_removed=True, **metadata)

def nh3_option2_sea_chain(delivered_h2_kg_y: float, sea_km_one_way: float, origin_electricity_usd2024_kwh: float=0.05, destination_electricity_usd2024_kwh: float=0.05, ship_fuel_usd2024_gj: float=15.0, forced_ship_id: str | None=None) -> dict[str, Any]:
    common = dict(delivered_h2_kg_y=delivered_h2_kg_y, sea_km_one_way=sea_km_one_way, origin_electricity_usd2024_kwh=origin_electricity_usd2024_kwh, destination_electricity_usd2024_kwh=destination_electricity_usd2024_kwh, ship_fuel_usd2024_gj=ship_fuel_usd2024_gj)
    if forced_ship_id is not None:
        result = _nh3_chain_for_ship(ship_id=forced_ship_id, **common)
        result['ship_selection_rule'] = 'FORCED_DIAGNOSTIC_ONLY'
        return result
    candidates = [_nh3_chain_for_ship(ship_id=row['ship_id'], **common) for row in HCSAM_NH3_SHIPS]
    selected = min(candidates, key=lambda row: (row['annual_total_cost'], row['tie_rank']))
    result = dict(selected)
    result['ship_selection_rule'] = 'MINIMUM_COMPLETE_CHAIN_ANNUAL_COST_ALL_THREE_HCSAM_SHIPS'
    result['ship_selection_tie_break'] = 'SMALL_THEN_MEDIUM_THEN_LARGE'
    result['ship_candidate_annual_costs'] = {row['ship_id']: row['annual_total_cost'] for row in candidates}
    result['ship_candidate_unit_costs'] = {row['ship_id']: row['unit_cost_per_kg_h2'] for row in candidates}
    return result

def _lh2_ship_sizing(annual_lh2_t: float, distance: float, spec: dict[str, Any]) -> dict[str, Any]:
    laden_days = distance / spec['speed_kmh'] / 24.0
    cycle_days = 2.0 * laden_days + LH2_LOADING_UNLOADING_DAYS
    required_total_t = annual_lh2_t * cycle_days / (365.0 * LH2_AVAILABILITY)
    reference_t = spec['reference_payload_t']
    fleet = max(1, int(ceil(required_total_t / reference_t)))
    if spec['demand_sized']:
        cargo_each_t = required_total_t / fleet
        scale = cargo_each_t / reference_t
    else:
        cargo_each_t = reference_t
        scale = 1.0
    if cargo_each_t > reference_t * (1.0 + 1e-12):
        raise RuntimeError('LH2 reference payload exceeded')
    deliveries = annual_lh2_t / cargo_each_t
    trips_per_ship = deliveries / fleet
    return {'laden_days': laden_days, 'cycle_days': cycle_days, 'required_total_in_service_cargo_t': required_total_t, 'fleet_count': fleet, 'cargo_t_per_ship': cargo_each_t, 'scale': scale, 'deliveries_y': deliveries, 'roundtrips_per_ship_y': trips_per_ship}

def _lh2_chain_for_case(delivered_h2_kg_y: float, sea_km_one_way: float, vessel_id: str, origin_electricity_usd2024_kwh: float, destination_electricity_usd2024_kwh: float, ship_fuel_usd2024_gj: float) -> dict[str, Any]:
    x = _positive(delivered_h2_kg_y, 'delivered_h2_kg_y')
    distance = _positive(sea_km_one_way, 'sea_km_one_way')
    origin_e = _positive(origin_electricity_usd2024_kwh, 'origin electricity')
    destination_e = _positive(destination_electricity_usd2024_kwh, 'destination electricity')
    fuel_gj = _positive(ship_fuel_usd2024_gj, 'ship fuel')
    if vessel_id not in JRC_LH2_BULK:
        raise ValueError('unknown JRC LH2 bulk vessel: {0}'.format(vessel_id))
    spec = JRC_LH2_BULK[vessel_id]
    raw = V2.V1._load_current_evaluator()
    laden_days = distance / spec['speed_kmh'] / 24.0
    voyage_recovery = (1.0 - LH2_VOYAGE_BOILOFF_DAY) ** laden_days
    annual_ship_lh2_kg = x / voyage_recovery
    annual_ship_lh2_t = annual_ship_lh2_kg / 1000.0
    sizing = _lh2_ship_sizing(annual_ship_lh2_t, distance, spec)
    scale = sizing['scale']
    scale_power = scale ** LH2_SHIP_SCALE_EXPONENT if spec['demand_sized'] else 1.0
    ship_capex_eur = sizing['fleet_count'] * spec['capex_eur2020'] * scale_power
    ship_opex_eur = sizing['fleet_count'] * spec['annual_opex_eur2020'] * scale_power
    daily_fuel_t = spec['fuel_t_day'] * scale_power
    annual_fuel_t = sizing['deliveries_y'] * 2.0 * sizing['laden_days'] * daily_fuel_t
    ship_fuel_cost = annual_fuel_t * MARINE_FUEL_LHV_GJ_T * fuel_gj
    terminal_scale = sizing['cargo_t_per_ship'] / spec['reference_payload_t']
    terminal_storage_both_ports_t = spec['terminal_storage_t'] * terminal_scale
    terminal_storage_per_port_t = terminal_storage_both_ports_t / 2.0
    terminal_capex_eur = spec['terminal_capex_eur2020'] * terminal_scale
    terminal_opex_eur = spec['terminal_opex_eur2020'] * terminal_scale
    storage_boiloff_kg_y = terminal_storage_both_ports_t * 1000.0 * LH2_TERMINAL_STORAGE_BOILOFF_DAY * 365.0
    transfer_boiloff_kg_y = annual_ship_lh2_kg * LH2_TRANSFER_BOILOFF_TOTAL
    reliquefaction_kg_y = storage_boiloff_kg_y + transfer_boiloff_kg_y
    reliquefaction_energy = reliquefaction_kg_y * LH2_RELIQUEFACTION_KWH_KG * (origin_e + destination_e) / 2.0
    liquefaction = raw._liquefaction(annual_ship_lh2_kg, origin_e, 'LH2_LIQUEFACTION')
    ship_row = V2.V1._row('LH2_BULK_SHIP', 'JRC130442_2022_TABLE9_TABLE19;IRENA_TRADE_2022_SCALE_0P58', ship_capex_eur * EUR2020_TO_USD2024, STUDY_WACC, 20.0, annual_ship_lh2_kg, annual_ship_lh2_kg, sizing['fleet_count'], '{0}; fleet={1}; cargo_per_ship={2:.12g} t; cycle={3:.12g} d; scale={4:.12g}; demand_sized={5}'.format(vessel_id, sizing['fleet_count'], sizing['cargo_t_per_ship'], sizing['cycle_days'], scale, spec['demand_sized']), fixed_om_extra=ship_opex_eur * EUR2020_TO_USD2024, energy=ship_fuel_cost)
    terminal_row = V2.V1._row('LH2_EXPORT_IMPORT_TERMINALS', 'JRC130442_2022_TABLE7_TABLE8_TABLE19', terminal_capex_eur * EUR2020_TO_USD2024, STUDY_WACC, 20.0, annual_ship_lh2_kg, annual_ship_lh2_kg, 2, 'source {0} bulk terminal pair; storage_per_port={1:.12g} t; storage_both_ports={2:.12g} t; scale uses per-ship cargo only and never fleet count; storage and transfer boil-off re-liquefied'.format(spec['case'], terminal_storage_per_port_t, terminal_storage_both_ports_t), fixed_om_extra=terminal_opex_eur * EUR2020_TO_USD2024, energy=reliquefaction_energy)
    output_kw = x * raw.H2_LHV_KWH_KG / 8760.0
    import_row = raw._component('LH2_IMPORT_VAPORISATION', 'JRC_DELIVERY_2022;IRENA_TRADE_2022', annual_ship_lh2_kg, x, 1, 'import transfer, vaporisation and delivery conditioning; storage is in terminal component', output_kw * 143.64 * raw.EUR2020_TO_USD2024, 20.0, 0.025, energy=x * 0.6 * destination_e)
    rows = [V2.V1._raw_component_to_row(liquefaction), terminal_row, ship_row, V2.V1._raw_component_to_row(import_row)]
    return V2.V1._result('LH2_SEA_CHAIN_JRC_BULK_V3', x, rows, 'USD2024', liquefaction.input_flow_kg_y, sea_km_one_way=distance, vessel_id=vessel_id, jrc_case=spec['case'], tie_rank=spec['tie_rank'], iso_container_included=False, ship_reference_payload_t=spec['reference_payload_t'], ship_scale_exponent=LH2_SHIP_SCALE_EXPONENT if spec['demand_sized'] else None, voyage_days_one_way=laden_days, voyage_recovery=voyage_recovery, terminal_boiloff_reliquefied=True, terminal_storage_basis='SELECTED_PER_SHIP_CARGO_NOT_THREE_DAY_FLOW_NOT_TOTAL_FLEET', terminal_storage_t=terminal_storage_both_ports_t, terminal_storage_both_ports_t=terminal_storage_both_ports_t, terminal_storage_per_port_t=terminal_storage_per_port_t, terminal_storage_per_port_to_actual_ship_cargo_ratio=terminal_storage_per_port_t / sizing['cargo_t_per_ship'], annual_storage_boiloff_reliquefied_kg=storage_boiloff_kg_y, annual_transfer_boiloff_reliquefied_kg=transfer_boiloff_kg_y, annual_ship_fuel_t=annual_fuel_t, **sizing)

def lh2_jrc_bulk_sea_chain(delivered_h2_kg_y: float, sea_km_one_way: float, origin_electricity_usd2024_kwh: float=0.05, destination_electricity_usd2024_kwh: float=0.05, ship_fuel_usd2024_gj: float=15.0, forced_vessel_id: str | None=None) -> dict[str, Any]:
    common = dict(delivered_h2_kg_y=delivered_h2_kg_y, sea_km_one_way=sea_km_one_way, origin_electricity_usd2024_kwh=origin_electricity_usd2024_kwh, destination_electricity_usd2024_kwh=destination_electricity_usd2024_kwh, ship_fuel_usd2024_gj=ship_fuel_usd2024_gj)
    if forced_vessel_id is not None:
        result = _lh2_chain_for_case(vessel_id=forced_vessel_id, **common)
        result['vessel_selection_rule'] = 'FORCED_DIAGNOSTIC_ONLY'
        return result
    candidates = [_lh2_chain_for_case(vessel_id=vessel, **common) for vessel in ('BULK_B', 'BULK_A')]
    selected = min(candidates, key=lambda row: (row['annual_total_cost'], row['tie_rank']))
    result = dict(selected)
    result['vessel_selection_rule'] = 'MINIMUM_COMPLETE_CHAIN_ANNUAL_COST_BULK_ONLY'
    result['vessel_selection_tie_break'] = 'BULK_B_THEN_BULK_A'
    result['vessel_candidate_annual_costs'] = {row['vessel_id']: row['annual_total_cost'] for row in candidates}
    result['vessel_candidate_unit_costs'] = {row['vessel_id']: row['unit_cost_per_kg_h2'] for row in candidates}
    return result
lh2_current_sea_chain = lh2_jrc_bulk_sea_chain

def compare_three(delivered_h2_kg_y: float, sea_km_one_way: float, origin_electricity_usd2024_kwh: float=0.05, destination_electricity_usd2024_kwh: float=0.05, ship_fuel_usd2024_gj: float=15.0, dbt_heat_case: str='ELECTRIC') -> list[dict[str, Any]]:
    return [lh2_jrc_bulk_sea_chain(delivered_h2_kg_y, sea_km_one_way, origin_electricity_usd2024_kwh, destination_electricity_usd2024_kwh, ship_fuel_usd2024_gj), nh3_option2_sea_chain(delivered_h2_kg_y, sea_km_one_way, origin_electricity_usd2024_kwh, destination_electricity_usd2024_kwh, ship_fuel_usd2024_gj), jrc_dbt_chain(delivered_h2_kg_y, sea_km_one_way, heat_case=dbt_heat_case, origin_electricity_per_kwh=origin_electricity_usd2024_kwh, destination_electricity_per_kwh=destination_electricity_usd2024_kwh)]
__all__ = ['HCSAM_NH3_SHIPS', 'JRC_LH2_BULK', 'compare_three', 'hcsam_nh3_marine_engineering', 'hcsam_option2_cracking', 'jrc_case_a_native', 'jrc_dbt_chain', 'jrc_dbt_road_chain', 'lh2_current_sea_chain', 'lh2_jrc_bulk_sea_chain', 'nh3_option2_road_chain', 'nh3_option2_sea_chain']
