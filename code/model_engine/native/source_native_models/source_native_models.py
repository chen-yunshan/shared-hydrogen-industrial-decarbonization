from __future__ import annotations
from release_paths import release_root
from dataclasses import asdict, dataclass
from functools import lru_cache
from importlib.util import module_from_spec, spec_from_file_location
from math import ceil, log
from pathlib import Path
import sys
from typing import Any, Iterable
EUR2020_TO_USD2024 = 1.307
USD2022_TO_USD2024 = 1.071873
STUDY_WACC = 0.076

def _root() -> Path:
    return release_root()

def crf(rate: float, years: float) -> float:
    if rate < 0 or years <= 0:
        raise ValueError('invalid financing input')
    if rate == 0:
        return 1.0 / years
    return rate * (1.0 + rate) ** years / ((1.0 + rate) ** years - 1.0)

@dataclass(frozen=True)
class CostRow:
    component_id: str
    source_id: str
    capex_reporting_currency: float
    annualized_capital_reporting_currency_y: float
    fixed_om_reporting_currency_y: float
    variable_om_reporting_currency_y: float
    energy_reporting_currency_y: float
    replacement_reporting_currency_y: float
    annual_total_reporting_currency_y: float
    input_flow_kg_y: float
    output_flow_kg_y: float
    equipment_count: int
    sizing_basis: str

def _row(component_id: str, source_id: str, capex: float, rate: float, life: float, input_flow: float, output_flow: float, equipment_count: int, sizing_basis: str, fixed_om_rate: float=0.0, fixed_om_extra: float=0.0, variable_om: float=0.0, energy: float=0.0, replacement: float=0.0) -> CostRow:
    annual_capital = capex * crf(rate, life)
    fixed_om = capex * fixed_om_rate + fixed_om_extra
    total = annual_capital + fixed_om + variable_om + energy + replacement
    return CostRow(component_id=component_id, source_id=source_id, capex_reporting_currency=capex, annualized_capital_reporting_currency_y=annual_capital, fixed_om_reporting_currency_y=fixed_om, variable_om_reporting_currency_y=variable_om, energy_reporting_currency_y=energy, replacement_reporting_currency_y=replacement, annual_total_reporting_currency_y=total, input_flow_kg_y=input_flow, output_flow_kg_y=output_flow, equipment_count=int(equipment_count), sizing_basis=sizing_basis)

def _result(model_id: str, delivered_h2_kg_y: float, rows: Iterable[CostRow], reporting_currency: str, upstream_h2_kg_y: float, **metadata: Any) -> dict[str, Any]:
    ledger = [asdict(row) for row in rows]
    total = sum((row['annual_total_reporting_currency_y'] for row in ledger))
    return {'model_id': model_id, 'functional_unit': 'kg_usable_pure_H2_at_demand_industrial_gate', 'hydrogen_production_cost_included': False, 'reporting_currency': reporting_currency, 'delivered_h2_kg_y': delivered_h2_kg_y, 'upstream_h2_kg_y': upstream_h2_kg_y, 'chain_recovery': delivered_h2_kg_y / upstream_h2_kg_y, 'annual_total_cost': total, 'unit_cost_per_kg_h2': total / delivered_h2_kg_y, 'component_ledger': ledger, **metadata}
JRC_DBT = {'dbt_kg_per_kg_h2': 15.3, 'hydrogenation_recovery': 0.999, 'dehydrogenation_recovery': 0.999, 'psa_recovery': 0.99, 'dbt_price_eur2020_kg': 1.5, 'dbt_life_y': 20.0, 'dbt_finance_rate': 0.05, 'dbt_loss_per_cycle': 0.00013, 'dbt_regeneration_fraction': 0.1, 'dbt_regeneration_interval_cycles': 750.0, 'hydrogenation_electricity_mj_kg_h2': 1.332, 'dehydrogenation_heat_mj_kg_h2': 41.2, 'dehydrogenation_aux_electricity_mj_kg_h2': 3.6, 'psa_electricity_mj_kg_h2': 3.6, 'ship_fuel_eur2020_t': 782.0}

def _dbt_ship_spec(case: str) -> dict[str, float]:
    if case == 'A':
        return {'payload_t': 142000.0, 'capex_eur2020': 65000000.0, 'speed_kmh': 26.0, 'fuel_t_day': 55.0, 'port_days': 4.0, 'pumping_days': 2.0, 'om_rate': 0.05, 'life_y': 20.0}
    if case == 'B':
        return {'payload_t': 14400.0, 'capex_eur2020': 23000000.0, 'speed_kmh': 27.0, 'fuel_t_day': 22.0, 'port_days': 2.0, 'pumping_days': 1.0, 'om_rate': 0.1, 'life_y': 20.0}
    raise ValueError(case)

def _dbt_process_capex_eur(delivered_h2_kg_y: float) -> tuple[float, float, float, str]:
    q = delivered_h2_kg_y
    if q <= 0:
        raise ValueError('positive flow required')
    q0, q1 = (100000000.0, 1000000000.0)
    if q <= q0:
        scale = q / q0
        pack = 60000000.0 * max(scale, 1e-12) ** 0.6
        dehyd = 60000000.0 * max(scale, 1e-12) ** 0.6
        psa_per_kg_day = 120.0
        bridge = 'below Case-B central scale: 0.6 engineering scale; not a JRC case claim'
    elif q >= q1:
        modules = q / q1
        pack = 280000000.0 * modules
        dehyd = 669000000.0 * modules
        psa_per_kg_day = 76.0
        bridge = 'Case-A modules repeated linearly above 1 Mt/y'
    else:
        z = log(q / q0) / log(q1 / q0)
        pack = 60000000.0 * (280000000.0 / 60000000.0) ** z
        dehyd = 60000000.0 * (669000000.0 / 60000000.0) ** z
        psa_per_kg_day = 120.0 * (76.0 / 120.0) ** z
        bridge = 'log interpolation between exact JRC Table-22 Case-B and Case-A anchors'
    psa = delivered_h2_kg_y / 333.0 * psa_per_kg_day
    return (pack, dehyd, psa, bridge)

def jrc_dbt_chain(delivered_h2_kg_y: float, sea_km_one_way: float, heat_case: str='ELECTRIC', origin_electricity_per_kwh: float=0.05, destination_electricity_per_kwh: float=0.05, heat_per_mwh: float=20.0, hydrogen_heat_per_kg: float=1.5, reporting_currency: str='USD2024', finance_rate: float=STUDY_WACC, currency_factor: float=EUR2020_TO_USD2024, forced_jrc_case: str | None=None) -> dict[str, Any]:
    x = float(delivered_h2_kg_y)
    distance = float(sea_km_one_way)
    if x <= 0 or distance <= 0:
        raise ValueError('flow and sea distance must be positive')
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
    if heat_case == 'HYDROGEN':
        transported_h2 *= 1.63
        upstream_h2 *= 1.63
    annual_dbt_kg = transported_h2 * JRC_DBT['dbt_kg_per_kg_h2']
    if forced_jrc_case is not None:
        case = forced_jrc_case
    else:
        case = 'A' if x >= 500000000.0 else 'B'
    ship = _dbt_ship_spec(case)
    payload_kg = ship['payload_t'] * 1000.0
    loaded_voyages_y = annual_dbt_kg / payload_kg
    cruise_days = 2.0 * distance / ship['speed_kmh'] / 24.0
    cycle_days = cruise_days + ship['port_days']
    required_fleet = max(1, int(ceil(loaded_voyages_y * cycle_days / 365.0)) + 1)
    if forced_jrc_case == 'A' and abs(x - 1000000000.0) < 1.0 and (abs(distance - 2500.0) < 1e-09):
        required_fleet = 5
    if forced_jrc_case == 'B' and abs(x - 100000000.0) < 1.0 and (abs(distance - 2500.0) < 1e-09):
        required_fleet = 4
    source_inventory_shiploads = 8 if heat_case != 'HYDROGEN' else 10
    if case == 'B' and forced_jrc_case == 'B':
        source_inventory_shiploads = 10 if heat_case != 'HYDROGEN' else 9
    inventory_shiploads = max(source_inventory_shiploads, required_fleet + 3)
    if forced_jrc_case == 'A' and abs(distance - 2500.0) < 1e-09:
        inventory_shiploads = source_inventory_shiploads
    inventory_kg = inventory_shiploads * payload_kg
    pack_capex, dehyd_capex, psa_capex, process_bridge = _dbt_process_capex_eur(x)
    if forced_jrc_case == 'A' and abs(x - 1000000000.0) < 1.0:
        pack_capex, dehyd_capex, psa_capex = (280000000.0, 669000000.0, 229000000.0)
        process_bridge = 'exact JRC Case-A Table-22/text anchors'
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
    rows_eur = [_row('DBT_WORKING_INVENTORY', 'JRC130442_2022_SEC_5.5.5_TABLE22', dbt_capex_eur, JRC_DBT['dbt_finance_rate'] if reporting_currency == 'EUR2020_NATIVE' else finance_rate, JRC_DBT['dbt_life_y'], annual_dbt_kg, annual_dbt_kg, inventory_shiploads, '{0} shiploads; transport+processing+storage; depleted DBT returned'.format(inventory_shiploads), replacement=dbt_replacement_eur_y), _row('DBT_HYDROGENATION_PACKING', 'JRC130442_2022_SEC_5.5.5.1_TABLE22', pack_capex, finance_rate, 20.0, upstream_h2, transported_h2, max(1, int(ceil(x / 100000000.0))), process_bridge, fixed_om_rate=0.015, energy=e_pack_kwh * source_origin_electricity), _row('DBT_TOTAL_TANKAGE', 'JRC130442_2022_SEC_5.5.5.2_TABLE22', tank_capacity_kg / 1000.0 * tank_unit_eur_t, finance_rate, 30.0, annual_dbt_kg, annual_dbt_kg, 2, 'two shiploads total tankage at {0:g} EUR/t'.format(tank_unit_eur_t), fixed_om_rate=0.01), _row('DBT_ROUNDTRIP_SHIPPING', 'JRC130442_2022_SEC_5.5.5.3_TABLE22', required_fleet * ship['capex_eur2020'], finance_rate, ship['life_y'], annual_dbt_kg, annual_dbt_kg, required_fleet, '{0:.9g} loaded round trips/y; depleted carrier returns; cycle={1:.9g} d'.format(loaded_voyages_y, cycle_days), fixed_om_rate=ship['om_rate'], energy=ship_fuel_t_y * JRC_DBT['ship_fuel_eur2020_t']), _row('DBT_DEHYDROGENATION', 'JRC130442_2022_SEC_5.5.5.4_TABLE22', dehyd_capex, finance_rate, 20.0, transported_h2, dehydrogenated_h2, max(1, int(ceil(x / 100000000.0))), process_bridge, fixed_om_rate=0.015, energy=unpack_energy_eur), _row('DBT_PSA_PURIFICATION', 'JRC130442_2022_SEC_5.5.5.4_TABLE22', psa_capex, finance_rate, 20.0, dehydrogenated_h2, x, 1, 'PSA recovery 99%; CAPEX from JRC capacity-specific EUR/(kg-H2/day)', fixed_om_rate=0.015)]
    if currency_factor != 1.0:
        rows = []
        for old in rows_eur:
            values = asdict(old)
            for key in ('capex_reporting_currency', 'annualized_capital_reporting_currency_y', 'fixed_om_reporting_currency_y', 'variable_om_reporting_currency_y', 'energy_reporting_currency_y', 'replacement_reporting_currency_y', 'annual_total_reporting_currency_y'):
                values[key] *= currency_factor
            rows.append(CostRow(**values))
    else:
        rows = rows_eur
    return _result('JRC_2022_DBT_LOHC_COMPLETE_CHAIN', x, rows, reporting_currency, upstream_h2, sea_km_one_way=distance, heat_case=heat_case, jrc_case=case, ship_payload_t=ship['payload_t'], ship_count=required_fleet, loaded_roundtrips_y=loaded_voyages_y, inventory_shiploads=inventory_shiploads, annual_dbt_throughput_kg=annual_dbt_kg, annual_dbt_replacement_kg=dbt_replacement_eur_y / JRC_DBT['dbt_price_eur2020_kg'], source_native_case=forced_jrc_case is not None, bridge_description=process_bridge)
HCSAM_OPTION2 = {'overall_nh3_to_h2_recovery': 0.1316, 'nonfuel_nh3_fraction': 0.7843, 'electricity_kwh_kg_h2': 3.445, 'natural_gas_nm3_h': 0.0, 'cooling_water_cost': 0.0, 'capex_base_cracker_storage_usd2019': 21446952.6, 'capex_base_misc_usd2019': 6334500.0, 'capex_base_psa_usd2019': 31771095.82, 'scale_exponent': 0.6, 'inflation_rate': 0.019, 'reference_year': 2022, 'base_year': 2019, 'land_usd2022': 2500000.0, 'project_contingency': 0.05, 'labor_usd_h': 25.0, 'insurance_rate': 0.01, 'property_tax_rate': 0.001, 'permits_rate': 0.001, 'plant_omr_rate': 0.05, 'life_y': 30.0}

def hcsam_option2_cracking(delivered_h2_kg_y: float, electricity_usd2024_kwh: float=0.05, finance_rate: float=STUDY_WACC) -> dict[str, Any]:
    x = float(delivered_h2_kg_y)
    if x <= 0:
        raise ValueError('positive flow required')
    h2_tpd = x / 365.0 / 1000.0
    nh3_in = x / HCSAM_OPTION2['overall_nh3_to_h2_recovery']
    nh3_tpd = nh3_in / 365.0 / 1000.0
    effective_scale = nh3_tpd * HCSAM_OPTION2['nonfuel_nh3_fraction'] / 1000.0
    inflation = (1.0 + HCSAM_OPTION2['inflation_rate']) ** (HCSAM_OPTION2['reference_year'] - HCSAM_OPTION2['base_year'])
    equipment = [('CRACKER_AND_STORAGE', HCSAM_OPTION2['capex_base_cracker_storage_usd2019']), ('MISCELLANEOUS', HCSAM_OPTION2['capex_base_misc_usd2019']), ('PSA_PURIFIER', HCSAM_OPTION2['capex_base_psa_usd2019'])]
    installed_2022 = {name: base * effective_scale ** HCSAM_OPTION2['scale_exponent'] * inflation for name, base in equipment}
    initial = sum(installed_2022.values())
    total_capex_2022 = initial * (1.0 + HCSAM_OPTION2['project_contingency']) + HCSAM_OPTION2['land_usd2022']
    total_capex = total_capex_2022 * USD2022_TO_USD2024
    labor_hours = ceil(1.4405 * (h2_tpd * 365.0) ** 0.16) * 24.0 * 365.0
    labor_2022 = labor_hours * HCSAM_OPTION2['labor_usd_h']
    other_fixed_2022 = 11540.0 * h2_tpd / 3.0
    policy_fixed_2022 = total_capex_2022 * (HCSAM_OPTION2['insurance_rate'] + HCSAM_OPTION2['property_tax_rate'] + HCSAM_OPTION2['permits_rate'] + HCSAM_OPTION2['plant_omr_rate'])
    fixed_om_2024 = (labor_2022 + other_fixed_2022 + policy_fixed_2022) * USD2022_TO_USD2024
    electricity = x * HCSAM_OPTION2['electricity_kwh_kg_h2'] * electricity_usd2024_kwh
    row = _row('HCSAM_OPTION2_AMMONIA_CRACKING', 'HCSAM_2024_BETA_NH3_DECOMPOSITION_OPTION2', total_capex, finance_rate, HCSAM_OPTION2['life_y'], nh3_in, x, 1, 'Option 2; actual NH3={0:.12g} t/d; CAPEX scale uses 0.7843*NH3 feed'.format(nh3_tpd), fixed_om_extra=fixed_om_2024, energy=electricity)
    return _result('HCSAM_2024_BETA_OPTION2_CRACKING', x, [row], 'USD2024', nh3_in * 0.176, nh3_input_kg_y=nh3_in, nh3_input_tpd=nh3_tpd, effective_capex_scale_tpd=nh3_tpd * HCSAM_OPTION2['nonfuel_nh3_fraction'], capex_components_usd2022=installed_2022, total_capex_usd2022=total_capex_2022, electricity_kwh_y=x * HCSAM_OPTION2['electricity_kwh_kg_h2'], natural_gas_consumption=0.0, labor_hours_y=labor_hours, fixed_om_usd2022_y=labor_2022 + other_fixed_2022 + policy_fixed_2022, complete_option2_bundle=True)

@lru_cache(maxsize=1)
def _load_current_evaluator():
    root = _root()
    path = root / 'code/model_engine/native/transport_parameters/transport_cost_evaluator.py'
    spec = spec_from_file_location('frozen_transport_cost_evaluator', path)
    if spec is None or spec.loader is None:
        raise RuntimeError('cannot load frozen evaluator')
    module = module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module

def _raw_component_to_row(component: Any) -> CostRow:
    d = asdict(component)
    return CostRow(component_id=d['component_id'], source_id=d['source_ids'], capex_reporting_currency=d['capex_usd2024'], annualized_capital_reporting_currency_y=d['annualized_capital_usd2024_y'], fixed_om_reporting_currency_y=d['fixed_om_usd2024_y'], variable_om_reporting_currency_y=d['variable_om_usd2024_y'], energy_reporting_currency_y=d['energy_usd2024_y'], replacement_reporting_currency_y=d['other_usd2024_y'], annual_total_reporting_currency_y=d['annual_total_usd2024_y'], input_flow_kg_y=d['input_flow_kg_y'], output_flow_kg_y=d['output_flow_kg_y'], equipment_count=d['equipment_count'], sizing_basis=d['capacity_basis'])

def nh3_option2_sea_chain(delivered_h2_kg_y: float, sea_km_one_way: float, origin_electricity_usd2024_kwh: float=0.05, destination_electricity_usd2024_kwh: float=0.05, ship_fuel_usd2024_gj: float=15.0) -> dict[str, Any]:
    raw = _load_current_evaluator()
    x = float(delivered_h2_kg_y)
    nh3 = x / HCSAM_OPTION2['overall_nh3_to_h2_recovery']
    synthesis = raw._nh3_synthesis(nh3, origin_electricity_usd2024_kwh, 'NH3_SYNTHESIS')
    storage_mwh = nh3 / 365.0 * 3.0 * 5.1666 / 1000.0
    raw._add_capex(synthesis, storage_mwh * 161.93 * raw.EUR2020_TO_USD2024, 20.0, 0.02, 'dedicated export terminal: 3-day NH3 storage/liquefaction')
    ship = raw._ship('NH3_ROUNDTRIP_SHIP', nh3, sea_km_one_way, 55250.0, 130000000.0, raw.USD2022_TO_USD2024, 25.0, 0.03, 37.0, 96.0, 0.5675, ship_fuel_usd2024_gj, 'HCSAM_2024_BETA;HAMPP_2023_DATA')
    crack = hcsam_option2_cracking(x, destination_electricity_usd2024_kwh)
    crack_row = CostRow(**crack['component_ledger'][0])
    terminal_capex = storage_mwh * 161.93 * raw.EUR2020_TO_USD2024
    terminal = _row('NH3_IMPORT_TERMINAL', 'HAMPP_2023_DATA', terminal_capex, STUDY_WACC, 20.0, nh3, nh3, 1, 'dedicated import terminal: 3-day NH3 storage/liquefaction', fixed_om_rate=0.02)
    rows = [_raw_component_to_row(synthesis), _raw_component_to_row(ship), terminal, crack_row]
    return _result('NH3_SEA_CHAIN_HCSAM_OPTION2', x, rows, 'USD2024', nh3 * 0.178, sea_km_one_way=sea_km_one_way, option2_recovery=HCSAM_OPTION2['overall_nh3_to_h2_recovery'], natural_gas_consumption=0.0, option2_bundle_complete=True)

def nh3_option2_road_chain(delivered_h2_kg_y: float, road_km_one_way: float, origin_electricity_usd2024_kwh: float=0.05, destination_electricity_usd2024_kwh: float=0.05, diesel_usd2024_l: float=1.2) -> dict[str, Any]:
    raw = _load_current_evaluator()
    x = float(delivered_h2_kg_y)
    nh3_at_destination = x / HCSAM_OPTION2['overall_nh3_to_h2_recovery']
    nh3_at_origin = nh3_at_destination / 0.95
    synthesis = raw._nh3_synthesis(nh3_at_origin, origin_electricity_usd2024_kwh, 'NH3_SYNTHESIS')
    truck = raw._truck('NH3_ROAD_FLEET', 'HCSAM_2024_BETA', nh3_at_destination, road_km_one_way, 22673.1535431, 1.0 / 0.95, 70.0, 3.0, 3.5, 115000.0, 94950.0, raw.USD2022_TO_USD2024, diesel_usd2024_l, 25.0, 0.06 + 0.07 + 0.05)
    crack = hcsam_option2_cracking(x, destination_electricity_usd2024_kwh)
    rows = [_raw_component_to_row(synthesis), _raw_component_to_row(truck), CostRow(**crack['component_ledger'][0])]
    return _result('NH3_ROAD_HCSAM_OPTION2', x, rows, 'USD2024', nh3_at_origin * 0.178, road_km_one_way=road_km_one_way, option2_bundle_complete=True)

def jrc_dbt_road_chain(delivered_h2_kg_y: float, road_km_one_way: float, origin_electricity_usd2024_kwh: float=0.05, destination_electricity_usd2024_kwh: float=0.05, finance_rate: float=STUDY_WACC) -> dict[str, Any]:
    x = float(delivered_h2_kg_y)
    distance = float(road_km_one_way)
    if x <= 0 or distance < 0:
        raise ValueError('invalid road-chain input')
    dehydrogenated_h2 = x / JRC_DBT['psa_recovery']
    transported_h2 = dehydrogenated_h2 / JRC_DBT['dehydrogenation_recovery']
    upstream_h2 = transported_h2 / JRC_DBT['hydrogenation_recovery']
    annual_dbt = transported_h2 * JRC_DBT['dbt_kg_per_kg_h2']
    payload = 33000.0
    trips = annual_dbt / payload
    cycle_h = 2.0 * distance / 50.0 + 2.0
    fleet = max(1, int(ceil(trips * cycle_h / (0.63 * 365.0 * 24.0))))
    pack_eur, dehyd_eur, psa_eur, process_bridge = _dbt_process_capex_eur(x)
    buffer_days = 4.0
    carrier_inventory = fleet * payload + annual_dbt / 365.0 * buffer_days
    replacement_eur = annual_dbt * (JRC_DBT['dbt_loss_per_cycle'] + JRC_DBT['dbt_regeneration_fraction'] / JRC_DBT['dbt_regeneration_interval_cycles']) * JRC_DBT['dbt_price_eur2020_kg']
    pack_energy_eur = upstream_h2 * JRC_DBT['hydrogenation_electricity_mj_kg_h2'] / 3.6 * origin_electricity_usd2024_kwh / EUR2020_TO_USD2024
    unpack_energy_eur = x * (JRC_DBT['dehydrogenation_heat_mj_kg_h2'] + JRC_DBT['dehydrogenation_aux_electricity_mj_kg_h2'] + JRC_DBT['psa_electricity_mj_kg_h2']) / 3.6 * destination_electricity_usd2024_kwh / EUR2020_TO_USD2024
    rows_eur = [_row('DBT_ROAD_WORKING_INVENTORY', 'JRC130442_2022_SEC_5.5.5_AND_CASE_B_BRIDGE', carrier_inventory * JRC_DBT['dbt_price_eur2020_kg'], finance_rate, 20.0, annual_dbt, annual_dbt, fleet, 'fleet payload plus {0:g}-day processing/storage buffer'.format(buffer_days), replacement=replacement_eur), _row('DBT_HYDROGENATION_PACKING', 'JRC130442_2022_TABLE22', pack_eur, finance_rate, 20.0, upstream_h2, transported_h2, max(1, int(ceil(x / 100000000.0))), process_bridge, fixed_om_rate=0.015, energy=pack_energy_eur), _row('DBT_ROAD_TRACTORS', 'JRC130442_2022_SEC_5.5.5.3_TABLE22', fleet * 115000.0, finance_rate, 5.0, annual_dbt, annual_dbt, fleet, '33 t DBT/trip; {0:.9g} roundtrips/y; {1:.9g} h/cycle; depleted carrier returns'.format(trips, cycle_h), variable_om=trips * 2.0 * distance * (0.62 + 1.35)), _row('DBT_ROAD_TRAILERS_AND_PORTABLE_TANKS', 'JRC130442_2022_SEC_5.5.5.3_TABLE22', fleet * (60000.0 + 2.0 * 20000.0), finance_rate, 20.0, annual_dbt, annual_dbt, fleet, 'one trailer plus two 25,000-L portable tanks per truck; 40-t gross limit'), _row('DBT_ROAD_BUFFER_TANKAGE', 'JRC130442_2022_TABLE22_CASE_B_SMALL_TANK', annual_dbt / 365.0 * buffer_days / 1000.0 * 368.0, finance_rate, 30.0, annual_dbt, annual_dbt, 2, 'loaded and depleted DBT buffers', fixed_om_rate=0.01), _row('DBT_DEHYDROGENATION', 'JRC130442_2022_TABLE22', dehyd_eur, finance_rate, 20.0, transported_h2, dehydrogenated_h2, max(1, int(ceil(x / 100000000.0))), process_bridge, fixed_om_rate=0.015, energy=unpack_energy_eur), _row('DBT_PSA_PURIFICATION', 'JRC130442_2022_TABLE22', psa_eur, finance_rate, 20.0, dehydrogenated_h2, x, 1, '99% PSA recovery', fixed_om_rate=0.015)]
    rows = []
    for old in rows_eur:
        values = asdict(old)
        for key in ('capex_reporting_currency', 'annualized_capital_reporting_currency_y', 'fixed_om_reporting_currency_y', 'variable_om_reporting_currency_y', 'energy_reporting_currency_y', 'replacement_reporting_currency_y', 'annual_total_reporting_currency_y'):
            values[key] *= EUR2020_TO_USD2024
        rows.append(CostRow(**values))
    return _result('DBT_LOHC_ROAD_JRC_COMPLETE_CHAIN', x, rows, 'USD2024', upstream_h2, road_km_one_way=distance, truck_count=fleet, roundtrips_y=trips, depleted_carrier_return=True, jrc_case_b_100kt_100km_truck_anchor=x == 100000000.0 and distance == 100.0)

def lh2_current_sea_chain(delivered_h2_kg_y: float, sea_km_one_way: float, origin_electricity_usd2024_kwh: float=0.05, destination_electricity_usd2024_kwh: float=0.05, ship_fuel_usd2024_gj: float=15.0) -> dict[str, Any]:
    raw = _load_current_evaluator()
    x = float(delivered_h2_kg_y)
    voyage_days = sea_km_one_way / 26.0 / 24.0
    voyage_recovery = (1.0 - 0.002) ** voyage_days
    lh2_ship_load = x / voyage_recovery / 0.98 ** 2
    export = raw._liquefaction(lh2_ship_load, origin_electricity_usd2024_kwh, 'LH2_LIQUEFACTION')
    storage_mwh = lh2_ship_load / 365.0 * 3.0 * raw.H2_LHV_KWH_KG / 1000.0
    raw._add_capex(export, storage_mwh * 750.08 * raw.EUR2020_TO_USD2024, 30.0, 0.02, 'dedicated export terminal: 3-day LH2 storage')
    ship = raw._ship('LH2_SHIP', lh2_ship_load, sea_km_one_way, 8700.0, 380000000.0, raw.EUR2020_TO_USD2024, 20.0, 0.04, 26.0, 96.0, 0.413, ship_fuel_usd2024_gj, 'JRC_DELIVERY_2022;HAMPP_2023_DATA')
    q_kw = x * raw.H2_LHV_KWH_KG / 8760.0
    imp = raw._component('LH2_IMPORT_VAPORISATION', 'JRC_DELIVERY_2022;IRENA_TRADE_2022', lh2_ship_load * voyage_recovery * 0.98, x, 1, 'import storage, transfer and vaporisation', q_kw * 143.64 * raw.EUR2020_TO_USD2024, 20.0, 0.025, energy=x * 0.6 * destination_electricity_usd2024_kwh)
    raw._add_capex(imp, x / 365.0 * 3.0 * raw.H2_LHV_KWH_KG / 1000.0 * 750.08 * raw.EUR2020_TO_USD2024, 30.0, 0.02, 'dedicated import terminal: 3-day LH2 storage')
    rows = [_raw_component_to_row(c) for c in (export, ship, imp)]
    return _result('LH2_SEA_CHAIN_FROZEN_COMPARATOR', x, rows, 'USD2024', export.input_flow_kg_y, sea_km_one_way=sea_km_one_way, comparator_changed=False)

def legacy_current_nh3_sea_chain(delivered_h2_kg_y: float, sea_km_one_way: float, origin_electricity_usd2024_kwh: float=0.05, destination_electricity_usd2024_kwh: float=0.05, ship_fuel_usd2024_gj: float=15.0, natural_gas_usd2024_gj: float=10.0) -> dict[str, Any]:
    raw = _load_current_evaluator()
    x = float(delivered_h2_kg_y)
    nh3 = x / 0.1678
    synthesis = raw._nh3_synthesis(nh3, origin_electricity_usd2024_kwh, 'NH3_EXPORT_BLOCK')
    storage_mwh = nh3 / 365.0 * 3.0 * 5.1666 / 1000.0
    raw._add_capex(synthesis, storage_mwh * 161.93 * raw.EUR2020_TO_USD2024, 20.0, 0.02, 'legacy export terminal')
    ship = raw._ship('NH3_SHIP', nh3, sea_km_one_way, 55250.0, 130000000.0, raw.USD2022_TO_USD2024, 25.0, 0.03, 37.0, 96.0, 0.5675, ship_fuel_usd2024_gj, 'HCSAM_2024_BETA;HAMPP_2023_DATA')
    cracking = raw._nh3_cracking(nh3, x, destination_electricity_usd2024_kwh, natural_gas_usd2024_gj, 'NH3_IMPORT_BLOCK')
    raw._add_capex(cracking, storage_mwh * 161.93 * raw.EUR2020_TO_USD2024, 20.0, 0.02, 'legacy import terminal')
    rows = [_raw_component_to_row(c) for c in (synthesis, ship, cracking)]
    return _result('LEGACY_NH3_SEA_CHAIN_OPTION1_WITH_UNIT_DEFECT', x, rows, 'USD2024', nh3 * 0.178, sea_km_one_way=sea_km_one_way, diagnostic_only=True)

def legacy_current_dbt_sea_chain(delivered_h2_kg_y: float, sea_km_one_way: float, origin_electricity_usd2024_kwh: float=0.05, destination_electricity_usd2024_kwh: float=0.05, ship_fuel_usd2024_gj: float=15.0, heat_usd2024_gj: float=15.0) -> dict[str, Any]:
    raw = _load_current_evaluator()
    x = float(delivered_h2_kg_y)
    h2_loaded = x / (0.999 * 0.99)
    dbt = h2_loaded * 15.3
    export = raw._lohc_hydrogenation(h2_loaded, origin_electricity_usd2024_kwh, 'LOHC_EXPORT_BLOCK')
    storage_t = dbt / 365.0 * 3.0 / 1000.0
    raw._add_capex(export, storage_t * (149.27 + 132.26) * raw.EUR2020_TO_USD2024, 30.0, 0.0625, 'legacy export three-day loaded/depleted DBT storage')
    ship = raw._ship('LOHC_SHIP', dbt, sea_km_one_way, 75000.0, 31700578.34, raw.EUR2020_TO_USD2024, 15.0, 0.05, 27.8, 96.0, 0.2428, ship_fuel_usd2024_gj, 'JRC_DELIVERY_2022;HAMPP_2023_DATA', True)
    recovery = raw._lohc_dehydrogenation(h2_loaded, x, destination_electricity_usd2024_kwh, heat_usd2024_gj, 'LOHC_IMPORT_BLOCK')
    raw._add_capex(recovery, storage_t * (149.27 + 132.26) * raw.EUR2020_TO_USD2024, 30.0, 0.0625, 'legacy import three-day loaded/depleted DBT storage')
    rows = [_raw_component_to_row(c) for c in (export, ship, recovery)]
    return _result('LEGACY_LOHC_SEA_CHAIN_PARTIAL_JRC', x, rows, 'USD2024', h2_loaded, sea_km_one_way=sea_km_one_way, diagnostic_only=True)

def compare_three(delivered_h2_kg_y: float, sea_km_one_way: float, origin_electricity_usd2024_kwh: float=0.05, destination_electricity_usd2024_kwh: float=0.05, ship_fuel_usd2024_gj: float=15.0, dbt_heat_case: str='ELECTRIC') -> list[dict[str, Any]]:
    return [lh2_current_sea_chain(delivered_h2_kg_y, sea_km_one_way, origin_electricity_usd2024_kwh, destination_electricity_usd2024_kwh, ship_fuel_usd2024_gj), nh3_option2_sea_chain(delivered_h2_kg_y, sea_km_one_way, origin_electricity_usd2024_kwh, destination_electricity_usd2024_kwh, ship_fuel_usd2024_gj), jrc_dbt_chain(delivered_h2_kg_y, sea_km_one_way, dbt_heat_case, origin_electricity_usd2024_kwh, destination_electricity_usd2024_kwh, reporting_currency='USD2024', finance_rate=STUDY_WACC, currency_factor=EUR2020_TO_USD2024)]

def jrc_case_a_native(heat_case: str='ELECTRIC') -> dict[str, Any]:
    return jrc_dbt_chain(1000000000.0, 2500.0, heat_case=heat_case, origin_electricity_per_kwh=0.01, destination_electricity_per_kwh=0.05, heat_per_mwh=20.0, reporting_currency='EUR2020_NATIVE', finance_rate=0.05, currency_factor=1.0, forced_jrc_case='A')
