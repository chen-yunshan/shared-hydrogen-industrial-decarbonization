from __future__ import annotations
from release_paths import release_root
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from math import ceil, isfinite
from pathlib import Path
import sys
from typing import Any
V3_RELATIVE_PATH = Path('code/model_engine/native/source_native_models_v3/source_native_models_v3.py')

def _workspace_root() -> Path:
    return release_root()

def _sha256(path: Path) -> str:
    value = sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            value.update(block)
    return value.hexdigest()

def _load_v3():
    root = _workspace_root()
    source = root / V3_RELATIVE_PATH
    name = 'transport_cost_hcsam_nh3_jrc_lh2_v3_sealed_dependency'
    if name in sys.modules:
        return sys.modules[name]
    spec = spec_from_file_location(name, source)
    if spec is None or spec.loader is None:
        raise RuntimeError('cannot load sealed V3 dependency')
    module = module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module
V3 = _load_v3()
CostRow = V3.CostRow
HCSAM_NH3_SHIPS = V3.HCSAM_NH3_SHIPS
HCSAM_OPTION2 = V3.HCSAM_OPTION2
EUR2020_TO_USD2024 = V3.EUR2020_TO_USD2024
STUDY_WACC = V3.STUDY_WACC
hcsam_nh3_marine_engineering = V3.hcsam_nh3_marine_engineering
hcsam_option2_cracking = V3.hcsam_option2_cracking
jrc_case_a_native = V3.jrc_case_a_native
jrc_dbt_chain = V3.jrc_dbt_chain
jrc_dbt_road_chain = V3.jrc_dbt_road_chain
nh3_option2_road_chain = V3.nh3_option2_road_chain
nh3_option2_sea_chain = V3.nh3_option2_sea_chain
JRC_LH2_FIXED_BULK: dict[str, dict[str, Any]] = {'BULK_B_FIXED_4200T': {'case': 'B', 'rated_payload_t': 4200.0, 'capex_eur2020': 265000000.0, 'annual_opex_eur2020': 4500000.0, 'fuel_t_day': 64.0, 'speed_kmh': 31.0, 'both_ports_storage_t': 17300.0, 'both_ports_capex_eur2020': 280000000.0, 'both_ports_opex_eur2020': 960000.0, 'tie_rank': 0}, 'BULK_A_FIXED_8700T': {'case': 'A', 'rated_payload_t': 8700.0, 'capex_eur2020': 380000000.0, 'annual_opex_eur2020': 10000000.0, 'fuel_t_day': 135.0, 'speed_kmh': 35.0, 'both_ports_storage_t': 34000.0, 'both_ports_capex_eur2020': 565000000.0, 'both_ports_opex_eur2020': 1200000.0, 'tie_rank': 1}}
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

def _fixed_ship_schedule(annual_lh2_t: float, distance_km: float, spec: dict[str, Any]) -> dict[str, Any]:
    laden_days = distance_km / spec['speed_kmh'] / 24.0
    cycle_days = 2.0 * laden_days + LH2_LOADING_UNLOADING_DAYS
    maximum_roundtrips_per_ship_y = 365.0 * LH2_AVAILABILITY / cycle_days
    rated_payload_t = spec['rated_payload_t']
    annual_deliveries = annual_lh2_t / rated_payload_t
    fleet = max(1, int(ceil(annual_deliveries / maximum_roundtrips_per_ship_y)))
    roundtrips_per_ship_y = annual_deliveries / fleet
    annual_capacity_utilization = roundtrips_per_ship_y / maximum_roundtrips_per_ship_y
    if not 0.0 < annual_capacity_utilization <= 1.0 + 1e-12:
        raise RuntimeError('fixed-vessel utilization outside (0, 1]')
    return {'laden_days': laden_days, 'cycle_days': cycle_days, 'maximum_roundtrips_per_ship_y': maximum_roundtrips_per_ship_y, 'fleet_count': fleet, 'rated_payload_t': rated_payload_t, 'cargo_t_per_ship': rated_payload_t, 'deliveries_y': annual_deliveries, 'roundtrips_per_ship_y': roundtrips_per_ship_y, 'annual_capacity_utilization': annual_capacity_utilization, 'required_total_in_service_cargo_t': annual_lh2_t * cycle_days / (365.0 * LH2_AVAILABILITY), 'scale': 1.0}

def _lh2_fixed_chain_for_case(delivered_h2_kg_y: float, sea_km_one_way: float, vessel_id: str, origin_electricity_usd2024_kwh: float, destination_electricity_usd2024_kwh: float, ship_fuel_usd2024_gj: float) -> dict[str, Any]:
    x = _positive(delivered_h2_kg_y, 'delivered_h2_kg_y')
    distance = _positive(sea_km_one_way, 'sea_km_one_way')
    origin_e = _positive(origin_electricity_usd2024_kwh, 'origin electricity')
    destination_e = _positive(destination_electricity_usd2024_kwh, 'destination electricity')
    fuel_gj = _positive(ship_fuel_usd2024_gj, 'ship fuel')
    if vessel_id not in JRC_LH2_FIXED_BULK:
        raise ValueError('unknown fixed JRC LH2 bulk vessel: {0}'.format(vessel_id))
    spec = JRC_LH2_FIXED_BULK[vessel_id]
    raw = V3.V2.V1._load_current_evaluator()
    laden_days = distance / spec['speed_kmh'] / 24.0
    voyage_recovery = (1.0 - LH2_VOYAGE_BOILOFF_DAY) ** laden_days
    annual_ship_lh2_kg = x / voyage_recovery
    annual_ship_lh2_t = annual_ship_lh2_kg / 1000.0
    schedule = _fixed_ship_schedule(annual_ship_lh2_t, distance, spec)
    ship_capex_eur = schedule['fleet_count'] * spec['capex_eur2020']
    ship_opex_eur = schedule['fleet_count'] * spec['annual_opex_eur2020']
    annual_fuel_t = schedule['deliveries_y'] * 2.0 * schedule['laden_days'] * spec['fuel_t_day']
    ship_fuel_cost = annual_fuel_t * MARINE_FUEL_LHV_GJ_T * fuel_gj
    terminal_storage_both_ports_t = spec['both_ports_storage_t']
    terminal_storage_per_port_t = terminal_storage_both_ports_t / 2.0
    terminal_capex_eur = spec['both_ports_capex_eur2020']
    terminal_opex_eur = spec['both_ports_opex_eur2020']
    storage_boiloff_kg_y = terminal_storage_both_ports_t * 1000.0 * LH2_TERMINAL_STORAGE_BOILOFF_DAY * 365.0
    transfer_boiloff_kg_y = annual_ship_lh2_kg * LH2_TRANSFER_BOILOFF_TOTAL
    reliquefaction_kg_y = storage_boiloff_kg_y + transfer_boiloff_kg_y
    reliquefaction_energy = reliquefaction_kg_y * LH2_RELIQUEFACTION_KWH_KG * (origin_e + destination_e) / 2.0
    liquefaction = raw._liquefaction(annual_ship_lh2_kg, origin_e, 'LH2_LIQUEFACTION')
    terminal_row = V3.V2.V1._row('LH2_EXPORT_IMPORT_TERMINALS', 'JRC130442_2022_TABLE7_TABLE8_TABLE19_FIXED_RATED_CASE', terminal_capex_eur * EUR2020_TO_USD2024, STUDY_WACC, 20.0, annual_ship_lh2_kg, annual_ship_lh2_kg, 2, 'fixed JRC Case {0} two-port terminal; storage_per_port={1:g} t; storage_both_ports={2:g} t; not scaled by annual load or fleet count'.format(spec['case'], terminal_storage_per_port_t, terminal_storage_both_ports_t), fixed_om_extra=terminal_opex_eur * EUR2020_TO_USD2024, energy=reliquefaction_energy)
    ship_row = V3.V2.V1._row('LH2_BULK_SHIP', 'JRC130442_2022_TABLE9_TABLE19_FIXED_RATED_VESSEL', ship_capex_eur * EUR2020_TO_USD2024, STUDY_WACC, 20.0, annual_ship_lh2_kg, annual_ship_lh2_kg, schedule['fleet_count'], '{0}; fixed_payload={1:g} t; fleet={2}; deliveries={3:.12g}; utilization={4:.12g}'.format(vessel_id, spec['rated_payload_t'], schedule['fleet_count'], schedule['deliveries_y'], schedule['annual_capacity_utilization']), fixed_om_extra=ship_opex_eur * EUR2020_TO_USD2024, energy=ship_fuel_cost)
    output_kw = x * raw.H2_LHV_KWH_KG / 8760.0
    import_row = raw._component('LH2_IMPORT_VAPORISATION', 'JRC_DELIVERY_2022;IRENA_TRADE_2022', annual_ship_lh2_kg, x, 1, 'import transfer, vaporisation and delivery conditioning; fixed storage is in terminal component', output_kw * 143.64 * raw.EUR2020_TO_USD2024, 20.0, 0.025, energy=x * 0.6 * destination_e)
    rows = [V3.V2.V1._raw_component_to_row(liquefaction), terminal_row, ship_row, V3.V2.V1._raw_component_to_row(import_row)]
    return V3.V2.V1._result('LH2_SEA_CHAIN_JRC_FIXED_BULK_V3_1', x, rows, 'USD2024', liquefaction.input_flow_kg_y, sea_km_one_way=distance, vessel_id=vessel_id, jrc_case=spec['case'], tie_rank=spec['tie_rank'], iso_container_included=False, vessel_size_scaling_used=False, ship_scale_exponent=None, ship_reference_payload_t=spec['rated_payload_t'], fixed_rated_payload_t=spec['rated_payload_t'], voyage_days_one_way=laden_days, voyage_recovery=voyage_recovery, terminal_boiloff_reliquefied=True, terminal_storage_basis='FIXED_JRC_RATED_CASE_NOT_ACTUAL_LOAD_NOT_FLEET', terminal_storage_t=terminal_storage_both_ports_t, terminal_storage_both_ports_t=terminal_storage_both_ports_t, terminal_storage_per_port_t=terminal_storage_per_port_t, terminal_capex_eur2020=terminal_capex_eur, terminal_opex_eur2020_y=terminal_opex_eur, annual_storage_boiloff_reliquefied_kg=storage_boiloff_kg_y, annual_transfer_boiloff_reliquefied_kg=transfer_boiloff_kg_y, annual_ship_fuel_t=annual_fuel_t, **schedule)

def lh2_jrc_bulk_sea_chain(delivered_h2_kg_y: float, sea_km_one_way: float, origin_electricity_usd2024_kwh: float=0.05, destination_electricity_usd2024_kwh: float=0.05, ship_fuel_usd2024_gj: float=15.0, forced_vessel_id: str | None=None) -> dict[str, Any]:
    common = dict(delivered_h2_kg_y=delivered_h2_kg_y, sea_km_one_way=sea_km_one_way, origin_electricity_usd2024_kwh=origin_electricity_usd2024_kwh, destination_electricity_usd2024_kwh=destination_electricity_usd2024_kwh, ship_fuel_usd2024_gj=ship_fuel_usd2024_gj)
    if forced_vessel_id is not None:
        result = _lh2_fixed_chain_for_case(vessel_id=forced_vessel_id, **common)
        result['vessel_selection_rule'] = 'FORCED_DIAGNOSTIC_ONLY'
        return result
    candidates = [_lh2_fixed_chain_for_case(vessel_id=vessel_id, **common) for vessel_id in ('BULK_B_FIXED_4200T', 'BULK_A_FIXED_8700T')]
    selected = min(candidates, key=lambda row: (row['annual_total_cost'], row['tie_rank']))
    result = dict(selected)
    result['vessel_selection_rule'] = 'MINIMUM_COMPLETE_CHAIN_ANNUAL_COST_TWO_FIXED_JRC_BULK_VESSELS'
    result['vessel_selection_tie_break'] = 'BULK_B_FIXED_4200T_THEN_BULK_A_FIXED_8700T'
    result['vessel_candidate_annual_costs'] = {row['vessel_id']: row['annual_total_cost'] for row in candidates}
    result['vessel_candidate_unit_costs'] = {row['vessel_id']: row['unit_cost_per_kg_h2'] for row in candidates}
    return result
lh2_current_sea_chain = lh2_jrc_bulk_sea_chain

def compare_three(delivered_h2_kg_y: float, sea_km_one_way: float, origin_electricity_usd2024_kwh: float=0.05, destination_electricity_usd2024_kwh: float=0.05, ship_fuel_usd2024_gj: float=15.0, dbt_heat_case: str='ELECTRIC') -> list[dict[str, Any]]:
    return [lh2_jrc_bulk_sea_chain(delivered_h2_kg_y, sea_km_one_way, origin_electricity_usd2024_kwh, destination_electricity_usd2024_kwh, ship_fuel_usd2024_gj), nh3_option2_sea_chain(delivered_h2_kg_y, sea_km_one_way, origin_electricity_usd2024_kwh, destination_electricity_usd2024_kwh, ship_fuel_usd2024_gj), jrc_dbt_chain(delivered_h2_kg_y, sea_km_one_way, heat_case=dbt_heat_case, origin_electricity_per_kwh=origin_electricity_usd2024_kwh, destination_electricity_per_kwh=destination_electricity_usd2024_kwh)]
__all__ = ['HCSAM_NH3_SHIPS', 'JRC_LH2_FIXED_BULK', 'compare_three', 'hcsam_nh3_marine_engineering', 'hcsam_option2_cracking', 'jrc_case_a_native', 'jrc_dbt_chain', 'jrc_dbt_road_chain', 'lh2_current_sea_chain', 'lh2_jrc_bulk_sea_chain', 'nh3_option2_road_chain', 'nh3_option2_sea_chain']
