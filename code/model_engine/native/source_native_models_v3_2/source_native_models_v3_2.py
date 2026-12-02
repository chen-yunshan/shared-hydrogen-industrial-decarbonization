from __future__ import annotations
from release_paths import release_root
from dataclasses import asdict
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from math import fsum, isfinite
from pathlib import Path
import sys
from typing import Any
V31_RELATIVE_PATH = Path('code/model_engine/native/source_native_models_v3_1/source_native_models_v3_1.py')

def _workspace_root() -> Path:
    return release_root()

def _sha256(path: Path) -> str:
    value = sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            value.update(block)
    return value.hexdigest()

def _load_v31():
    root = _workspace_root()
    source = root / V31_RELATIVE_PATH
    name = 'transport_cost_hcsam_nh3_jrc_lh2_v3_1_sealed_dependency'
    if name in sys.modules:
        return sys.modules[name]
    spec = spec_from_file_location(name, source)
    if spec is None or spec.loader is None:
        raise RuntimeError('cannot load sealed V3.1 dependency')
    module = module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module
V31 = _load_v31()
CostRow = V31.CostRow
EUR2020_TO_USD2024 = V31.EUR2020_TO_USD2024
USD2022_TO_USD2024 = V31.V3.USD2022_TO_USD2024
STUDY_WACC = V31.STUDY_WACC
HCSAM_NH3_SHIPS = V31.HCSAM_NH3_SHIPS
HCSAM_OPTION2 = V31.HCSAM_OPTION2
JRC_LH2_FIXED_BULK = V31.JRC_LH2_FIXED_BULK
LH2_NATIVE_FUEL_EUR2020_T = 780.0
LOHC_NATIVE_FUEL_EUR2020_T = 782.0
NH3_NATIVE_FUEL_USD2022_T = 650.0
NH3_PORT_FEE_USD2022_ROUNDTRIP = 130000.0
NH3_SOURCE_CANAL_FEE_USD2022_ROUNDTRIP = 460000.0
NH3_APPLIED_CANAL_FEE_USD2022_ROUNDTRIP = 0.0
MARINE_FUEL_LHV_GJ_T = 37.5
LH2_NATIVE_FUEL_USD2024_T = LH2_NATIVE_FUEL_EUR2020_T * EUR2020_TO_USD2024
LOHC_NATIVE_FUEL_USD2024_T = LOHC_NATIVE_FUEL_EUR2020_T * EUR2020_TO_USD2024
NH3_NATIVE_FUEL_USD2024_T = NH3_NATIVE_FUEL_USD2022_T * USD2022_TO_USD2024
LH2_NATIVE_FUEL_USD2024_GJ = LH2_NATIVE_FUEL_USD2024_T / MARINE_FUEL_LHV_GJ_T
NH3_NATIVE_FUEL_USD2024_GJ = NH3_NATIVE_FUEL_USD2024_T / MARINE_FUEL_LHV_GJ_T
hcsam_option2_cracking = V31.hcsam_option2_cracking
jrc_case_a_native = V31.jrc_case_a_native
jrc_dbt_chain = V31.jrc_dbt_chain
jrc_dbt_road_chain = V31.jrc_dbt_road_chain
nh3_option2_road_chain = V31.nh3_option2_road_chain

def _positive(value: float, label: str) -> float:
    result = float(value)
    if not isfinite(result) or result <= 0.0:
        raise ValueError('{0} must be finite and positive'.format(label))
    return result

def _recalculate_result(base: dict[str, Any], ledger: list[dict[str, Any]], **metadata: Any) -> dict[str, Any]:
    result = dict(base)
    result['component_ledger'] = ledger
    result['annual_total_cost'] = fsum((row['annual_total_reporting_currency_y'] for row in ledger))
    result['unit_cost_per_kg_h2'] = result['annual_total_cost'] / result['delivered_h2_kg_y']
    result.update(metadata)
    return result

def _replace_row_cost(row: dict[str, Any], *, variable_om: float | None=None, energy: float | None=None) -> dict[str, Any]:
    updated = dict(row)
    if variable_om is not None:
        updated['variable_om_reporting_currency_y'] = float(variable_om)
    if energy is not None:
        updated['energy_reporting_currency_y'] = float(energy)
    updated['annual_total_reporting_currency_y'] = fsum((updated[key] for key in ('annualized_capital_reporting_currency_y', 'fixed_om_reporting_currency_y', 'variable_om_reporting_currency_y', 'energy_reporting_currency_y', 'replacement_reporting_currency_y')))
    return updated

def _nh3_engineering_with_price(annual_nh3_kg: float, sea_km_one_way: float, ship_id: str, fuel_usd2024_gj: float, *, diagnostic_only: bool) -> dict[str, Any]:
    raw = V31.hcsam_nh3_marine_engineering(annual_nh3_kg, sea_km_one_way, ship_id, fuel_usd2024_gj)
    annual_port_fee_2022 = raw['deliveries_y'] * NH3_PORT_FEE_USD2022_ROUNDTRIP
    rows: list[CostRow] = []
    for row in raw['rows']:
        values = asdict(row)
        if row.component_id == 'NH3_PORT_AND_CANAL_FEES':
            values = _replace_row_cost(values, variable_om=annual_port_fee_2022 * USD2022_TO_USD2024)
            values['source_id'] = 'HCSAM_2024_BETA_MARINE_B54_PORT_ONLY_ZERO_UNCERTIFIED_CANAL_V3_2'
            values['sizing_basis'] = '{0:.12g} roundtrips; USD2022 130000 port fee; applied canal fee=0 without route-level crossing certificate'.format(raw['deliveries_y'])
        rows.append(CostRow(**values))
    result = {key: value for key, value in raw.items() if key != 'rows'}
    result.update(annual_port_and_canal_fees_usd2022=annual_port_fee_2022, annual_port_fees_usd2022=annual_port_fee_2022, source_canal_fee_usd2022_roundtrip=NH3_SOURCE_CANAL_FEE_USD2022_ROUNDTRIP, applied_canal_fee_usd2022_roundtrip=NH3_APPLIED_CANAL_FEE_USD2022_ROUNDTRIP, route_level_canal_crossing_certificate_present=False, fuel_price_authority='COMMON_FUEL_DIAGNOSTIC' if diagnostic_only else 'HCSAM_B53_NATIVE', fuel_price_usd2024_gj=fuel_usd2024_gj, fuel_price_usd2024_t=fuel_usd2024_gj * MARINE_FUEL_LHV_GJ_T, diagnostic_only=diagnostic_only, main_scenario=not diagnostic_only, rows=tuple(rows))
    return result

def hcsam_nh3_marine_engineering(annual_nh3_kg: float, sea_km_one_way: float, ship_id: str) -> dict[str, Any]:
    return _nh3_engineering_with_price(annual_nh3_kg, sea_km_one_way, ship_id, NH3_NATIVE_FUEL_USD2024_GJ, diagnostic_only=False)

def _nh3_chain_for_ship(delivered_h2_kg_y: float, sea_km_one_way: float, ship_id: str, fuel_usd2024_gj: float, *, diagnostic_only: bool, origin_electricity_usd2024_kwh: float, destination_electricity_usd2024_kwh: float) -> dict[str, Any]:
    base = V31.nh3_option2_sea_chain(delivered_h2_kg_y, sea_km_one_way, origin_electricity_usd2024_kwh, destination_electricity_usd2024_kwh, fuel_usd2024_gj, forced_ship_id=ship_id)
    port_only = base['deliveries_y'] * NH3_PORT_FEE_USD2022_ROUNDTRIP * USD2022_TO_USD2024
    ledger = []
    for row in base['component_ledger']:
        if row['component_id'] == 'NH3_PORT_AND_CANAL_FEES':
            updated = _replace_row_cost(row, variable_om=port_only)
            updated['source_id'] = 'HCSAM_2024_BETA_MARINE_B54_PORT_ONLY_ZERO_UNCERTIFIED_CANAL_V3_2'
            updated['sizing_basis'] = '{0:.12g} roundtrips; USD2022 130000 port fee; applied canal fee=0 without route-level crossing certificate'.format(base['deliveries_y'])
            ledger.append(updated)
        else:
            ledger.append(dict(row))
    result = _recalculate_result(base, ledger, model_id='NH3_SEA_CHAIN_COMMON_FUEL_DIAGNOSTIC_ONLY_V3_2' if diagnostic_only else 'NH3_SEA_CHAIN_HCSAM_OPTION2_SOURCE_FUEL_ZERO_CANAL_V3_2', annual_port_and_canal_fees_usd2022=base['deliveries_y'] * NH3_PORT_FEE_USD2022_ROUNDTRIP, annual_port_fees_usd2022=base['deliveries_y'] * NH3_PORT_FEE_USD2022_ROUNDTRIP, source_canal_fee_usd2022_roundtrip=NH3_SOURCE_CANAL_FEE_USD2022_ROUNDTRIP, applied_canal_fee_usd2022_roundtrip=0.0, route_level_canal_crossing_certificate_present=False, fuel_price_authority='COMMON_FUEL_DIAGNOSTIC' if diagnostic_only else 'HCSAM_B53_NATIVE', fuel_price_native_value=None if diagnostic_only else NH3_NATIVE_FUEL_USD2022_T, fuel_price_native_unit=None if diagnostic_only else 'USD2022/t_fuel', fuel_price_usd2024_t=fuel_usd2024_gj * MARINE_FUEL_LHV_GJ_T, diagnostic_only=diagnostic_only, main_scenario=not diagnostic_only)
    return result

def _select_nh3_candidates(candidates: list[dict[str, Any]]) -> dict[str, Any]:
    selected = min(candidates, key=lambda row: (row['annual_total_cost'], row['tie_rank']))
    result = dict(selected)
    result['ship_selection_rule'] = 'MINIMUM_COMPLETE_CHAIN_ANNUAL_COST_ALL_THREE_HCSAM_SHIPS_V3_2'
    result['ship_selection_tie_break'] = 'SMALL_THEN_MEDIUM_THEN_LARGE'
    result['ship_candidate_annual_costs'] = {row['ship_id']: row['annual_total_cost'] for row in candidates}
    result['ship_candidate_unit_costs'] = {row['ship_id']: row['unit_cost_per_kg_h2'] for row in candidates}
    return result

def nh3_option2_sea_chain(delivered_h2_kg_y: float, sea_km_one_way: float, origin_electricity_usd2024_kwh: float=0.05, destination_electricity_usd2024_kwh: float=0.05, forced_ship_id: str | None=None) -> dict[str, Any]:
    common = dict(delivered_h2_kg_y=delivered_h2_kg_y, sea_km_one_way=sea_km_one_way, fuel_usd2024_gj=NH3_NATIVE_FUEL_USD2024_GJ, diagnostic_only=False, origin_electricity_usd2024_kwh=origin_electricity_usd2024_kwh, destination_electricity_usd2024_kwh=destination_electricity_usd2024_kwh)
    if forced_ship_id is not None:
        result = _nh3_chain_for_ship(ship_id=forced_ship_id, **common)
        result['ship_selection_rule'] = 'FORCED_DIAGNOSTIC_ONLY'
        return result
    return _select_nh3_candidates([_nh3_chain_for_ship(ship_id=ship['ship_id'], **common) for ship in HCSAM_NH3_SHIPS])

def lh2_jrc_bulk_sea_chain(delivered_h2_kg_y: float, sea_km_one_way: float, origin_electricity_usd2024_kwh: float=0.05, destination_electricity_usd2024_kwh: float=0.05, forced_vessel_id: str | None=None) -> dict[str, Any]:
    result = V31.lh2_jrc_bulk_sea_chain(delivered_h2_kg_y, sea_km_one_way, origin_electricity_usd2024_kwh, destination_electricity_usd2024_kwh, LH2_NATIVE_FUEL_USD2024_GJ, forced_vessel_id=forced_vessel_id)
    result = dict(result)
    result['model_id'] = 'LH2_SEA_CHAIN_JRC_FIXED_BULK_SOURCE_FUEL_V3_2'
    result['fuel_price_authority'] = 'JRC_2022_NATIVE_780_EUR2020_T'
    result['fuel_price_native_value'] = LH2_NATIVE_FUEL_EUR2020_T
    result['fuel_price_native_unit'] = 'EUR2020/t_biodiesel'
    result['fuel_price_usd2024_t'] = LH2_NATIVE_FUEL_USD2024_T
    result['diagnostic_only'] = False
    result['main_scenario'] = True
    return result
lh2_current_sea_chain = lh2_jrc_bulk_sea_chain

def nh3_option2_sea_chain_diagnostic_common_fuel(delivered_h2_kg_y: float, sea_km_one_way: float, common_ship_fuel_usd2024_gj: float, origin_electricity_usd2024_kwh: float=0.05, destination_electricity_usd2024_kwh: float=0.05, forced_ship_id: str | None=None) -> dict[str, Any]:
    fuel = _positive(common_ship_fuel_usd2024_gj, 'common diagnostic fuel')
    common = dict(delivered_h2_kg_y=delivered_h2_kg_y, sea_km_one_way=sea_km_one_way, fuel_usd2024_gj=fuel, diagnostic_only=True, origin_electricity_usd2024_kwh=origin_electricity_usd2024_kwh, destination_electricity_usd2024_kwh=destination_electricity_usd2024_kwh)
    if forced_ship_id is not None:
        result = _nh3_chain_for_ship(ship_id=forced_ship_id, **common)
        result['ship_selection_rule'] = 'FORCED_DIAGNOSTIC_ONLY'
        return result
    return _select_nh3_candidates([_nh3_chain_for_ship(ship_id=ship['ship_id'], **common) for ship in HCSAM_NH3_SHIPS])

def lh2_jrc_bulk_sea_chain_diagnostic_common_fuel(delivered_h2_kg_y: float, sea_km_one_way: float, common_ship_fuel_usd2024_gj: float, origin_electricity_usd2024_kwh: float=0.05, destination_electricity_usd2024_kwh: float=0.05, forced_vessel_id: str | None=None) -> dict[str, Any]:
    fuel = _positive(common_ship_fuel_usd2024_gj, 'common diagnostic fuel')
    result = V31.lh2_jrc_bulk_sea_chain(delivered_h2_kg_y, sea_km_one_way, origin_electricity_usd2024_kwh, destination_electricity_usd2024_kwh, fuel, forced_vessel_id=forced_vessel_id)
    result = dict(result)
    result['model_id'] = 'LH2_SEA_CHAIN_COMMON_FUEL_DIAGNOSTIC_ONLY_V3_2'
    result['fuel_price_authority'] = 'COMMON_FUEL_DIAGNOSTIC'
    result['fuel_price_native_value'] = None
    result['fuel_price_native_unit'] = None
    result['fuel_price_usd2024_t'] = fuel * MARINE_FUEL_LHV_GJ_T
    result['diagnostic_only'] = True
    result['main_scenario'] = False
    return result

def _lohc_diagnostic_for_case(delivered_h2_kg_y: float, sea_km_one_way: float, common_ship_fuel_usd2024_gj: float, *, forced_jrc_case: str, heat_case: str, origin_electricity_per_kwh: float, destination_electricity_per_kwh: float) -> dict[str, Any]:
    base = V31.jrc_dbt_chain(delivered_h2_kg_y, sea_km_one_way, heat_case=heat_case, origin_electricity_per_kwh=origin_electricity_per_kwh, destination_electricity_per_kwh=destination_electricity_per_kwh, forced_jrc_case=forced_jrc_case)
    ledger = []
    for row in base['component_ledger']:
        if row['component_id'] == 'DBT_ROUNDTRIP_SHIPPING':
            fuel_t = row['energy_reporting_currency_y'] / LOHC_NATIVE_FUEL_USD2024_T
            ledger.append(_replace_row_cost(row, energy=fuel_t * MARINE_FUEL_LHV_GJ_T * common_ship_fuel_usd2024_gj))
        else:
            ledger.append(dict(row))
    return _recalculate_result(base, ledger, model_id='JRC_2022_DBT_LOHC_COMMON_FUEL_DIAGNOSTIC_ONLY_V3_2', fuel_price_authority='COMMON_FUEL_DIAGNOSTIC', fuel_price_native_value=None, fuel_price_native_unit=None, fuel_price_usd2024_t=common_ship_fuel_usd2024_gj * MARINE_FUEL_LHV_GJ_T, diagnostic_only=True, main_scenario=False)

def jrc_dbt_chain_diagnostic_common_fuel(delivered_h2_kg_y: float, sea_km_one_way: float, common_ship_fuel_usd2024_gj: float, heat_case: str='ELECTRIC', origin_electricity_per_kwh: float=0.05, destination_electricity_per_kwh: float=0.05, forced_jrc_case: str | None=None) -> dict[str, Any]:
    fuel = _positive(common_ship_fuel_usd2024_gj, 'common diagnostic fuel')
    common = dict(delivered_h2_kg_y=delivered_h2_kg_y, sea_km_one_way=sea_km_one_way, common_ship_fuel_usd2024_gj=fuel, heat_case=heat_case, origin_electricity_per_kwh=origin_electricity_per_kwh, destination_electricity_per_kwh=destination_electricity_per_kwh)
    if forced_jrc_case is not None:
        result = _lohc_diagnostic_for_case(forced_jrc_case=forced_jrc_case, **common)
        result['ship_selection_rule'] = 'FORCED_DIAGNOSTIC_ONLY'
        return result
    candidates = [_lohc_diagnostic_for_case(forced_jrc_case=case, **common) for case in ('A', 'B')]
    selected = min(candidates, key=lambda row: (row['annual_total_cost'], row['jrc_case']))
    result = dict(selected)
    result['ship_selection_rule'] = 'MINIMUM_COMPLETE_CHAIN_ANNUAL_COST_DIAGNOSTIC_ONLY'
    result['ship_candidate_annual_costs'] = {row['jrc_case']: row['annual_total_cost'] for row in candidates}
    result['ship_candidate_unit_costs'] = {row['jrc_case']: row['unit_cost_per_kg_h2'] for row in candidates}
    return result

def compare_three(delivered_h2_kg_y: float, sea_km_one_way: float, origin_electricity_usd2024_kwh: float=0.05, destination_electricity_usd2024_kwh: float=0.05, dbt_heat_case: str='ELECTRIC') -> list[dict[str, Any]]:
    return [lh2_jrc_bulk_sea_chain(delivered_h2_kg_y, sea_km_one_way, origin_electricity_usd2024_kwh, destination_electricity_usd2024_kwh), nh3_option2_sea_chain(delivered_h2_kg_y, sea_km_one_way, origin_electricity_usd2024_kwh, destination_electricity_usd2024_kwh), jrc_dbt_chain(delivered_h2_kg_y, sea_km_one_way, heat_case=dbt_heat_case, origin_electricity_per_kwh=origin_electricity_usd2024_kwh, destination_electricity_per_kwh=destination_electricity_usd2024_kwh)]

def compare_three_diagnostic_common_fuel(delivered_h2_kg_y: float, sea_km_one_way: float, common_ship_fuel_usd2024_gj: float, origin_electricity_usd2024_kwh: float=0.05, destination_electricity_usd2024_kwh: float=0.05, dbt_heat_case: str='ELECTRIC') -> list[dict[str, Any]]:
    rows = [lh2_jrc_bulk_sea_chain_diagnostic_common_fuel(delivered_h2_kg_y, sea_km_one_way, common_ship_fuel_usd2024_gj, origin_electricity_usd2024_kwh, destination_electricity_usd2024_kwh), nh3_option2_sea_chain_diagnostic_common_fuel(delivered_h2_kg_y, sea_km_one_way, common_ship_fuel_usd2024_gj, origin_electricity_usd2024_kwh, destination_electricity_usd2024_kwh), jrc_dbt_chain_diagnostic_common_fuel(delivered_h2_kg_y, sea_km_one_way, common_ship_fuel_usd2024_gj, heat_case=dbt_heat_case, origin_electricity_per_kwh=origin_electricity_usd2024_kwh, destination_electricity_per_kwh=destination_electricity_usd2024_kwh)]
    if not all((row.get('diagnostic_only') is True for row in rows)):
        raise RuntimeError('common-fuel result lacks diagnostic-only certificate')
    return rows
__all__ = ['HCSAM_NH3_SHIPS', 'JRC_LH2_FIXED_BULK', 'compare_three', 'compare_three_diagnostic_common_fuel', 'hcsam_nh3_marine_engineering', 'hcsam_option2_cracking', 'jrc_case_a_native', 'jrc_dbt_chain', 'jrc_dbt_chain_diagnostic_common_fuel', 'jrc_dbt_road_chain', 'lh2_current_sea_chain', 'lh2_jrc_bulk_sea_chain', 'lh2_jrc_bulk_sea_chain_diagnostic_common_fuel', 'nh3_option2_road_chain', 'nh3_option2_sea_chain', 'nh3_option2_sea_chain_diagnostic_common_fuel']
