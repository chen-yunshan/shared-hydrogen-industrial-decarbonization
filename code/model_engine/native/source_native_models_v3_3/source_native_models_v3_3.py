from __future__ import annotations
from release_paths import release_root
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys
from typing import Any
V32_RELATIVE_PATH = Path('code/model_engine/native/source_native_models_v3_2/source_native_models_v3_2.py')

def _workspace_root() -> Path:
    return release_root()

def _sha256(path: Path) -> str:
    value = sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            value.update(block)
    return value.hexdigest()

def _load_v32():
    root = _workspace_root()
    source = root / V32_RELATIVE_PATH
    name = 'transport_cost_hcsam_nh3_jrc_lh2_v3_2_sealed_dependency'
    if name in sys.modules:
        return sys.modules[name]
    spec = spec_from_file_location(name, source)
    if spec is None or spec.loader is None:
        raise RuntimeError('cannot load sealed V3.2 dependency')
    module = module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module
V32 = _load_v32()
LOHC_SMALL_DEVICE_T_H2_DAY = 1.12
LOHC_SMALL_DEVICE_OPERATING_DAYS_YEAR = 333
LOHC_SMALL_DEVICE_KT_H2_YEAR = 0.37296
LOHC_SMALL_DEVICE_ANNOTATION = 'JRC 1.12 t-H2/day small dehydrogenation plant at 333 operating days/year equals approximately 0.373 kt-H2/year.'

def _main_lohc_metadata(result: dict[str, Any]) -> dict[str, Any]:
    updated = dict(result)
    updated['main_scenario'] = True
    updated['diagnostic_only'] = False
    return updated

def jrc_dbt_chain(delivered_h2_kg_y: float, sea_km_one_way: float, heat_case: str='ELECTRIC', origin_electricity_per_kwh: float=0.05, destination_electricity_per_kwh: float=0.05, heat_per_mwh: float=20.0, hydrogen_heat_per_kg: float=1.5, reporting_currency: str='USD2024', finance_rate: float=0.076, currency_factor: float=1.307, forced_jrc_case: str | None=None) -> dict[str, Any]:
    return _main_lohc_metadata(V32.jrc_dbt_chain(delivered_h2_kg_y, sea_km_one_way, heat_case=heat_case, origin_electricity_per_kwh=origin_electricity_per_kwh, destination_electricity_per_kwh=destination_electricity_per_kwh, heat_per_mwh=heat_per_mwh, hydrogen_heat_per_kg=hydrogen_heat_per_kg, reporting_currency=reporting_currency, finance_rate=finance_rate, currency_factor=currency_factor, forced_jrc_case=forced_jrc_case))

def jrc_dbt_road_chain(delivered_h2_kg_y: float, road_km_one_way: float, origin_electricity_usd2024_kwh: float=0.05, destination_electricity_usd2024_kwh: float=0.05, finance_rate: float=0.076) -> dict[str, Any]:
    return _main_lohc_metadata(V32.jrc_dbt_road_chain(delivered_h2_kg_y, road_km_one_way, origin_electricity_usd2024_kwh=origin_electricity_usd2024_kwh, destination_electricity_usd2024_kwh=destination_electricity_usd2024_kwh, finance_rate=finance_rate))

def jrc_case_a_native(heat_case: str='ELECTRIC') -> dict[str, Any]:
    return _main_lohc_metadata(V32.jrc_case_a_native(heat_case=heat_case))

def compare_three(delivered_h2_kg_y: float, sea_km_one_way: float, origin_electricity_usd2024_kwh: float=0.05, destination_electricity_usd2024_kwh: float=0.05, dbt_heat_case: str='ELECTRIC') -> list[dict[str, Any]]:
    rows = V32.compare_three(delivered_h2_kg_y, sea_km_one_way, origin_electricity_usd2024_kwh=origin_electricity_usd2024_kwh, destination_electricity_usd2024_kwh=destination_electricity_usd2024_kwh, dbt_heat_case=dbt_heat_case)
    return [rows[0], rows[1], _main_lohc_metadata(rows[2])]
HCSAM_NH3_SHIPS = V32.HCSAM_NH3_SHIPS
JRC_LH2_FIXED_BULK = V32.JRC_LH2_FIXED_BULK
hcsam_nh3_marine_engineering = V32.hcsam_nh3_marine_engineering
hcsam_option2_cracking = V32.hcsam_option2_cracking
jrc_dbt_chain_diagnostic_common_fuel = V32.jrc_dbt_chain_diagnostic_common_fuel
lh2_current_sea_chain = V32.lh2_current_sea_chain
lh2_jrc_bulk_sea_chain = V32.lh2_jrc_bulk_sea_chain
lh2_jrc_bulk_sea_chain_diagnostic_common_fuel = V32.lh2_jrc_bulk_sea_chain_diagnostic_common_fuel
nh3_option2_road_chain = V32.nh3_option2_road_chain
nh3_option2_sea_chain = V32.nh3_option2_sea_chain
nh3_option2_sea_chain_diagnostic_common_fuel = V32.nh3_option2_sea_chain_diagnostic_common_fuel
compare_three_diagnostic_common_fuel = V32.compare_three_diagnostic_common_fuel

def __getattr__(name: str) -> Any:
    return getattr(V32, name)
__all__ = ['HCSAM_NH3_SHIPS', 'JRC_LH2_FIXED_BULK', 'LOHC_SMALL_DEVICE_ANNOTATION', 'LOHC_SMALL_DEVICE_KT_H2_YEAR', 'compare_three', 'compare_three_diagnostic_common_fuel', 'hcsam_nh3_marine_engineering', 'hcsam_option2_cracking', 'jrc_case_a_native', 'jrc_dbt_chain', 'jrc_dbt_chain_diagnostic_common_fuel', 'jrc_dbt_road_chain', 'lh2_current_sea_chain', 'lh2_jrc_bulk_sea_chain', 'lh2_jrc_bulk_sea_chain_diagnostic_common_fuel', 'nh3_option2_road_chain', 'nh3_option2_sea_chain', 'nh3_option2_sea_chain_diagnostic_common_fuel']
