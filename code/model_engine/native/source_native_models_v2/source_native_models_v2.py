from __future__ import annotations
from release_paths import release_root
from dataclasses import asdict
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from math import ceil
from pathlib import Path
import sys
from typing import Any
V1_RELATIVE_PATH = Path('code/model_engine/native/source_native_models/source_native_models.py')

def _workspace_root() -> Path:
    return release_root()

def _sha256(path: Path) -> str:
    h = sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()

def _load_v1():
    path = _workspace_root() / V1_RELATIVE_PATH
    actual = _sha256(path)
    name = 'transport_cost_jrc_dbt_hcsam_option2_v1_sealed_dependency'
    if name in sys.modules:
        return sys.modules[name]
    spec = spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError('cannot load sealed V1 dependency')
    module = module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module
V1 = _load_v1()
CostRow = V1.CostRow
JRC_DBT = V1.JRC_DBT
HCSAM_OPTION2 = V1.HCSAM_OPTION2
EUR2020_TO_USD2024 = V1.EUR2020_TO_USD2024
USD2022_TO_USD2024 = V1.USD2022_TO_USD2024
STUDY_WACC = V1.STUDY_WACC
crf = V1.crf
hcsam_option2_cracking = V1.hcsam_option2_cracking
lh2_current_sea_chain = V1.lh2_current_sea_chain
nh3_option2_road_chain = V1.nh3_option2_road_chain
jrc_dbt_road_chain = V1.jrc_dbt_road_chain
jrc_case_a_native = V1.jrc_case_a_native
HCSAM_MARINE_PORT = {'ship_nh3_capacity_t': 55250.0, 'origin_storage_capacity_factor': 1.1, 'storage_reference_capex_usd2022': 50000000.0, 'storage_reference_capacity_t': 58000.0, 'infrastructure_reference_capex_usd2022': 76700000.0, 'pipeline_reference_capex_usd2022': 3300000.0, 'infrastructure_reference_ship_capacity_t': 51000.0, 'number_of_ports': 2.0, 'project_contingency': 0.05, 'port_fixed_om_rate': 0.03, 'life_y': 30.0}

def _hcsam_port_rows(nh3_flow_kg_y: float) -> tuple[CostRow, CostRow]:
    p = HCSAM_MARINE_PORT
    ship_t = p['ship_nh3_capacity_t']
    storage_t = p['origin_storage_capacity_factor'] * ship_t
    storage_pre_contingency = p['storage_reference_capex_usd2022'] / p['storage_reference_capacity_t'] * storage_t
    infrastructure_pre_contingency = (p['infrastructure_reference_capex_usd2022'] + p['pipeline_reference_capex_usd2022']) / p['infrastructure_reference_ship_capacity_t'] * ship_t * p['number_of_ports']

    def port_row(component_id: str, capex_2022: float, count: int, basis: str) -> CostRow:
        capex_2024 = capex_2022 * (1.0 + p['project_contingency']) * USD2022_TO_USD2024
        fixed_om_2024 = capex_2022 * p['port_fixed_om_rate'] * USD2022_TO_USD2024
        return V1._row(component_id, 'HCSAM_2024_BETA_MARINE_CELLS_B82_B84_B100_B130', capex_2024, STUDY_WACC, p['life_y'], nh3_flow_kg_y, nh3_flow_kg_y, count, basis, fixed_om_extra=fixed_om_2024)
    storage = port_row('NH3_ORIGIN_PORT_STORAGE', storage_pre_contingency, 1, 'HCSAM origin-only storage; 1.1 x {0:g} t ship payload = {1:g} t; destination storage is inside cracker-and-storage'.format(ship_t, storage_t))
    infrastructure = port_row('NH3_BOTH_PORT_PIPELINES_INFRASTRUCTURE', infrastructure_pre_contingency, 2, 'HCSAM pipelines and port infrastructure at both origin and destination ports')
    return (storage, infrastructure)

def nh3_option2_sea_chain(delivered_h2_kg_y: float, sea_km_one_way: float, origin_electricity_usd2024_kwh: float=0.05, destination_electricity_usd2024_kwh: float=0.05, ship_fuel_usd2024_gj: float=15.0) -> dict[str, Any]:
    raw = V1._load_current_evaluator()
    x = float(delivered_h2_kg_y)
    distance = float(sea_km_one_way)
    if x <= 0 or distance <= 0:
        raise ValueError('flow and sea distance must be positive')
    nh3 = x / HCSAM_OPTION2['overall_nh3_to_h2_recovery']
    synthesis = raw._nh3_synthesis(nh3, origin_electricity_usd2024_kwh, 'NH3_SYNTHESIS')
    origin_storage, both_port_infrastructure = _hcsam_port_rows(nh3)
    ship = raw._ship('NH3_ROUNDTRIP_SHIP', nh3, distance, HCSAM_MARINE_PORT['ship_nh3_capacity_t'], 130000000.0, raw.USD2022_TO_USD2024, 25.0, 0.03, 37.0, 96.0, 0.5675, ship_fuel_usd2024_gj, 'HCSAM_2024_BETA;HAMPP_2023_DATA')
    crack = hcsam_option2_cracking(x, destination_electricity_usd2024_kwh)
    rows = [V1._raw_component_to_row(synthesis), origin_storage, both_port_infrastructure, V1._raw_component_to_row(ship), CostRow(**crack['component_ledger'][0])]
    return V1._result('NH3_SEA_CHAIN_HCSAM_OPTION2', x, rows, 'USD2024', nh3 * 0.178, sea_km_one_way=distance, option2_recovery=HCSAM_OPTION2['overall_nh3_to_h2_recovery'], natural_gas_consumption=0.0, option2_bundle_complete=True, hcsam_marine_port_boundary='ORIGIN_STORAGE_PLUS_BOTH_PORT_INFRASTRUCTURE', destination_storage_accounted_in_cracker_and_storage=True, duplicate_destination_storage_removed=True)

def _jrc_dbt_chain_for_ship(delivered_h2_kg_y: float, sea_km_one_way: float, case: str, heat_case: str='ELECTRIC', origin_electricity_per_kwh: float=0.05, destination_electricity_per_kwh: float=0.05, heat_per_mwh: float=20.0, hydrogen_heat_per_kg: float=1.5, reporting_currency: str='USD2024', finance_rate: float=STUDY_WACC, currency_factor: float=EUR2020_TO_USD2024) -> dict[str, Any]:
    x = float(delivered_h2_kg_y)
    distance = float(sea_km_one_way)
    if x <= 0 or distance <= 0:
        raise ValueError('flow and sea distance must be positive')
    if case not in {'A', 'B'}:
        raise ValueError('case must be A or B')
    heat_case = heat_case.upper()
    if heat_case not in {'ELECTRIC', 'WASTE_HEAT', 'HYDROGEN'}:
        raise ValueError('unsupported heat case')
    source_origin_electricity = origin_electricity_per_kwh / currency_factor
    source_destination_electricity = destination_electricity_per_kwh / currency_factor
    source_heat = heat_per_mwh / currency_factor
    source_hydrogen_heat = hydrogen_heat_per_kg / currency_factor
    dehydrogenated_h2 = x / JRC_DBT['psa_recovery']
    transported_h2 = dehydrogenated_h2 / JRC_DBT['dehydrogenation_recovery']
    upstream_h2 = transported_h2 / JRC_DBT['hydrogenation_recovery']
    no_hydrogen_heat_upstream_h2 = upstream_h2
    process_design_flow = x
    if heat_case == 'HYDROGEN':
        transported_h2 *= 1.63
        upstream_h2 *= 1.63
        process_design_flow = 1.63 * x
    annual_dbt_kg = transported_h2 * JRC_DBT['dbt_kg_per_kg_h2']
    ship = V1._dbt_ship_spec(case)
    payload_kg = ship['payload_t'] * 1000.0
    loaded_voyages_y = annual_dbt_kg / payload_kg
    cruise_days = 2.0 * distance / ship['speed_kmh'] / 24.0
    cycle_days = cruise_days + ship['port_days']
    required_fleet = max(1, int(ceil(loaded_voyages_y * cycle_days / 365.0)) + 1)
    base_inventory_shiploads = 10 if heat_case == 'HYDROGEN' else 8
    inventory_shiploads = max(base_inventory_shiploads, required_fleet + 3)
    inventory_kg = inventory_shiploads * payload_kg
    pack_capex, dehyd_capex, _, process_bridge = V1._dbt_process_capex_eur(process_design_flow)
    _, _, psa_capex, _ = V1._dbt_process_capex_eur(x)
    if heat_case == 'HYDROGEN':
        process_bridge += '; hydrogenation/dehydrogenation design flow = 1.63 x delivered H2'
    tank_unit_eur_t = 264.0 if case == 'A' else 368.0
    tank_capacity_kg = 2.0 * payload_kg
    dbt_capex_eur = inventory_kg * JRC_DBT['dbt_price_eur2020_kg']
    dbt_replacement_eur_y = annual_dbt_kg * (JRC_DBT['dbt_loss_per_cycle'] + JRC_DBT['dbt_regeneration_fraction'] / JRC_DBT['dbt_regeneration_interval_cycles']) * JRC_DBT['dbt_price_eur2020_kg']
    e_pack_kwh = upstream_h2 * JRC_DBT['hydrogenation_electricity_mj_kg_h2'] / 3.6
    if heat_case == 'ELECTRIC':
        e_unpack_kwh = x * (JRC_DBT['dehydrogenation_heat_mj_kg_h2'] + JRC_DBT['dehydrogenation_aux_electricity_mj_kg_h2'] + JRC_DBT['psa_electricity_mj_kg_h2']) / 3.6
        unpack_energy_eur = e_unpack_kwh * source_destination_electricity
    elif heat_case == 'WASTE_HEAT':
        e_unpack_kwh = x * (JRC_DBT['dehydrogenation_aux_electricity_mj_kg_h2'] + JRC_DBT['psa_electricity_mj_kg_h2']) / 3.6
        unpack_energy_eur = e_unpack_kwh * source_destination_electricity + x * JRC_DBT['dehydrogenation_heat_mj_kg_h2'] / 3600.0 * source_heat
    else:
        e_unpack_kwh = x * (JRC_DBT['dehydrogenation_aux_electricity_mj_kg_h2'] + JRC_DBT['psa_electricity_mj_kg_h2']) / 3.6
        unpack_energy_eur = e_unpack_kwh * source_destination_electricity + (upstream_h2 - no_hydrogen_heat_upstream_h2) * source_hydrogen_heat
    ship_fuel_t_y = loaded_voyages_y * (cruise_days * ship['fuel_t_day'] + ship['pumping_days'] * 0.3 * ship['fuel_t_day'])
    rows_eur = [V1._row('DBT_WORKING_INVENTORY', 'JRC130442_2022_SEC_5.5.5_TABLE22', dbt_capex_eur, JRC_DBT['dbt_finance_rate'] if reporting_currency == 'EUR2020_NATIVE' else finance_rate, JRC_DBT['dbt_life_y'], annual_dbt_kg, annual_dbt_kg, inventory_shiploads, '{0} shiploads; transport+processing+storage; depleted DBT returned'.format(inventory_shiploads), replacement=dbt_replacement_eur_y), V1._row('DBT_HYDROGENATION_PACKING', 'JRC130442_2022_SEC_5.5.5.1_TABLE22', pack_capex, finance_rate, 20.0, upstream_h2, transported_h2, max(1, int(ceil(process_design_flow / 100000000.0))), process_bridge, fixed_om_rate=0.015, energy=e_pack_kwh * source_origin_electricity), V1._row('DBT_TOTAL_TANKAGE', 'JRC130442_2022_SEC_5.5.5.2_TABLE22', tank_capacity_kg / 1000.0 * tank_unit_eur_t, finance_rate, 30.0, annual_dbt_kg, annual_dbt_kg, 2, 'two shiploads total tankage at {0:g} EUR/t'.format(tank_unit_eur_t), fixed_om_rate=0.01), V1._row('DBT_ROUNDTRIP_SHIPPING', 'JRC130442_2022_SEC_5.5.5.3_TABLE22', required_fleet * ship['capex_eur2020'], finance_rate, ship['life_y'], annual_dbt_kg, annual_dbt_kg, required_fleet, '{0:.9g} loaded round trips/y; depleted carrier returns; cycle={1:.9g} d'.format(loaded_voyages_y, cycle_days), fixed_om_rate=ship['om_rate'], energy=ship_fuel_t_y * JRC_DBT['ship_fuel_eur2020_t']), V1._row('DBT_DEHYDROGENATION', 'JRC130442_2022_SEC_5.5.5.4_TABLE22', dehyd_capex, finance_rate, 20.0, transported_h2, dehydrogenated_h2, max(1, int(ceil(process_design_flow / 100000000.0))), process_bridge, fixed_om_rate=0.015, energy=unpack_energy_eur), V1._row('DBT_PSA_PURIFICATION', 'JRC130442_2022_SEC_5.5.5.4_TABLE22', psa_capex, finance_rate, 20.0, dehydrogenated_h2, x, 1, 'PSA recovery 99%; CAPEX from JRC capacity-specific EUR/(kg-H2/day)', fixed_om_rate=0.015)]
    if currency_factor != 1.0:
        rows = []
        for old in rows_eur:
            values = asdict(old)
            for key in ('capex_reporting_currency', 'annualized_capital_reporting_currency_y', 'fixed_om_reporting_currency_y', 'variable_om_reporting_currency_y', 'energy_reporting_currency_y', 'replacement_reporting_currency_y', 'annual_total_reporting_currency_y'):
                values[key] *= currency_factor
            rows.append(CostRow(**values))
    else:
        rows = rows_eur
    return V1._result('JRC_2022_DBT_LOHC_COMPLETE_CHAIN', x, rows, reporting_currency, upstream_h2, sea_km_one_way=distance, heat_case=heat_case, jrc_case=case, ship_payload_t=ship['payload_t'], ship_count=required_fleet, loaded_roundtrips_y=loaded_voyages_y, inventory_shiploads=inventory_shiploads, annual_dbt_throughput_kg=annual_dbt_kg, annual_dbt_replacement_kg=dbt_replacement_eur_y / JRC_DBT['dbt_price_eur2020_kg'], source_native_case=False, bridge_description=process_bridge, process_design_h2_kg_y=process_design_flow, process_design_multiplier=process_design_flow / x, hydrogen_heat_capacity_consistent=heat_case != 'HYDROGEN' or process_design_flow == 1.63 * x)

def jrc_dbt_chain(delivered_h2_kg_y: float, sea_km_one_way: float, heat_case: str='ELECTRIC', origin_electricity_per_kwh: float=0.05, destination_electricity_per_kwh: float=0.05, heat_per_mwh: float=20.0, hydrogen_heat_per_kg: float=1.5, reporting_currency: str='USD2024', finance_rate: float=STUDY_WACC, currency_factor: float=EUR2020_TO_USD2024, forced_jrc_case: str | None=None) -> dict[str, Any]:
    common = dict(delivered_h2_kg_y=delivered_h2_kg_y, sea_km_one_way=sea_km_one_way, heat_case=heat_case, origin_electricity_per_kwh=origin_electricity_per_kwh, destination_electricity_per_kwh=destination_electricity_per_kwh, heat_per_mwh=heat_per_mwh, hydrogen_heat_per_kg=hydrogen_heat_per_kg, reporting_currency=reporting_currency, finance_rate=finance_rate, currency_factor=currency_factor)
    if forced_jrc_case is not None:
        result = _jrc_dbt_chain_for_ship(case=forced_jrc_case, **common)
        result['ship_selection_rule'] = 'FORCED_DIAGNOSTIC_ONLY'
        result['ship_selection_tie_break'] = 'A_BEFORE_B'
        return result
    candidates = [_jrc_dbt_chain_for_ship(case=case, **common) for case in ('A', 'B')]
    selected = min(candidates, key=lambda r: (r['annual_total_cost'], r['jrc_case']))
    result = dict(selected)
    result['ship_selection_rule'] = 'MINIMUM_COMPLETE_CHAIN_ANNUAL_COST'
    result['ship_selection_tie_break'] = 'A_BEFORE_B'
    result['ship_candidate_unit_costs'] = {row['jrc_case']: row['unit_cost_per_kg_h2'] for row in candidates}
    result['ship_candidate_annual_costs'] = {row['jrc_case']: row['annual_total_cost'] for row in candidates}
    return result

def compare_three(delivered_h2_kg_y: float, sea_km_one_way: float, origin_electricity_usd2024_kwh: float=0.05, destination_electricity_usd2024_kwh: float=0.05, ship_fuel_usd2024_gj: float=15.0, dbt_heat_case: str='ELECTRIC') -> list[dict[str, Any]]:
    return [lh2_current_sea_chain(delivered_h2_kg_y, sea_km_one_way, origin_electricity_usd2024_kwh, destination_electricity_usd2024_kwh, ship_fuel_usd2024_gj), nh3_option2_sea_chain(delivered_h2_kg_y, sea_km_one_way, origin_electricity_usd2024_kwh, destination_electricity_usd2024_kwh, ship_fuel_usd2024_gj), jrc_dbt_chain(delivered_h2_kg_y, sea_km_one_way, dbt_heat_case, origin_electricity_usd2024_kwh, destination_electricity_usd2024_kwh, reporting_currency='USD2024', finance_rate=STUDY_WACC, currency_factor=EUR2020_TO_USD2024)]

def __getattr__(name: str):
    return getattr(V1, name)
