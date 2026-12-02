"""Production compressor design and annualized equipment costs."""
import math
from typing import Any
REAL_WACC = 0.076
PLANT_ANALYSIS_YEARS = 30.0
COMPRESSOR_LIFE_Y = 15.0
COMPRESSOR_FOM_SHARE = 0.04
COMPRESSOR_INLET_BAR = 1.0
PLANT_GATE_BAR = 30.0
MAX_RATIO_PER_STAGE = 2.1
COMPRESSOR_STAGES = math.ceil(math.log(PLANT_GATE_BAR / COMPRESSOR_INLET_BAR) / math.log(MAX_RATIO_PER_STAGE))
STAGE_RATIO = (PLANT_GATE_BAR / COMPRESSOR_INLET_BAR) ** (1 / COMPRESSOR_STAGES)
SERIAL_STAGE_BLOCKS = (3, 2)
OPERATING_COMPRESSORS = 2
BACKUP_COMPRESSORS = 1
TOTAL_COMPRESSOR_UNITS = OPERATING_COMPRESSORS + BACKUP_COMPRESSORS
GAS_CONSTANT_KJ_PER_KMOL_K = 8.3144
HYDROGEN_MOLAR_MASS_KG_PER_KMOL = 2.0158
INLET_TEMPERATURE_K = 298.15
CP_CV_RATIO = 1.41
ISENTROPIC_EFFICIENCY = 0.88
MOTOR_SIZING_FACTOR = 1.1
HDSAM_COST_COEFFICIENT = 1962.2
HDSAM_COST_EXPONENT = 0.8225
HDSAM_THIRD_STAGE_SURCHARGE = 0.2
HDSAM_INSTALLATION_FACTOR = 2.0
HDSAM_COST_INDEX_2022 = 1.704186046511628 / 1.1045847176079735
USD2022_TO_USD2024 = 1.071873
HDSAM_MAX_COMMERCIAL_MOTOR_KW = 16000.0
CRF_PLANT = REAL_WACC * (1 + REAL_WACC) ** PLANT_ANALYSIS_YEARS / ((1 + REAL_WACC) ** PLANT_ANALYSIS_YEARS - 1)
CRF_COMPRESSOR = REAL_WACC * (1 + REAL_WACC) ** COMPRESSOR_LIFE_Y / ((1 + REAL_WACC) ** COMPRESSOR_LIFE_Y - 1)

def motor_efficiency(shaft_power_kw: float) -> float:
    if shaft_power_kw <= 0:
        return 1.0
    value = math.log(shaft_power_kw)
    return 8e-05 * value ** 4 - 0.0015 * value ** 3 + 0.0061 * value ** 2 + 0.0311 * value + 0.7617

def compressor_design(input_capacity_kg_y: float, add_compressor: bool) -> dict[str, Any]:
    if not add_compressor:
        return {'compression_capex_added': False, 'design_flow_kg_day': input_capacity_kg_y / 365, 'stage_count': 0, 'stage_ratio': 1.0, 'serial_stage_blocks': '', 'operating_compressors_per_block': 0, 'backup_compressors_per_block': 0, 'compressor_section_count': 0, 'block_3_motor_rating_kw_per_unit': 0.0, 'block_2_motor_rating_kw_per_unit': 0.0, 'max_motor_rating_kw_per_unit': 0.0, 'compressor_installed_capex_usd2024': 0.0, 'annual_compressor_capital_cost_usd2024_y': 0.0, 'annual_compressor_fom_cost_usd2024_y': 0.0, 'hdsam_cost_domain_status': 'NOT_REQUIRED_TARGET_PRESSURE_ALREADY_MET'}
    flow_each_kg_day = input_capacity_kg_y / 365 / OPERATING_COMPRESSORS
    ratings: dict[int, float] = {}
    installed_capex = 0.0
    for stage_count in SERIAL_STAGE_BLOCKS:
        theoretical_power_kw = flow_each_kg_day / 24 / 60 / 60 / HYDROGEN_MOLAR_MASS_KG_PER_KMOL * GAS_CONSTANT_KJ_PER_KMOL_K * INLET_TEMPERATURE_K * stage_count * CP_CV_RATIO / (CP_CV_RATIO - 1) * (STAGE_RATIO ** ((CP_CV_RATIO - 1) / CP_CV_RATIO) - 1)
        shaft_power_kw = theoretical_power_kw / ISENTROPIC_EFFICIENCY
        rating_kw = MOTOR_SIZING_FACTOR * shaft_power_kw / motor_efficiency(shaft_power_kw)
        stage_factor = 1 + HDSAM_THIRD_STAGE_SURCHARGE * (stage_count - 2) if stage_count > 2 else 1.0
        uninstalled_per_unit_2022 = stage_factor * HDSAM_COST_COEFFICIENT * rating_kw ** HDSAM_COST_EXPONENT * HDSAM_COST_INDEX_2022
        installed_capex += TOTAL_COMPRESSOR_UNITS * uninstalled_per_unit_2022 * HDSAM_INSTALLATION_FACTOR * USD2022_TO_USD2024
        ratings[stage_count] = rating_kw
    max_rating = max(ratings.values())
    domain = 'PASS_TWO_AND_THREE_STAGE_SOURCE_DOMAIN' if max_rating <= HDSAM_MAX_COMMERCIAL_MOTOR_KW else 'FAIL_MOTOR_ABOVE_16000_KW'
    return {'compression_capex_added': True, 'design_flow_kg_day': input_capacity_kg_y / 365, 'stage_count': COMPRESSOR_STAGES, 'stage_ratio': STAGE_RATIO, 'serial_stage_blocks': '3+2', 'operating_compressors_per_block': OPERATING_COMPRESSORS, 'backup_compressors_per_block': BACKUP_COMPRESSORS, 'compressor_section_count': len(SERIAL_STAGE_BLOCKS) * TOTAL_COMPRESSOR_UNITS, 'block_3_motor_rating_kw_per_unit': ratings[3], 'block_2_motor_rating_kw_per_unit': ratings[2], 'max_motor_rating_kw_per_unit': max_rating, 'compressor_installed_capex_usd2024': installed_capex, 'annual_compressor_capital_cost_usd2024_y': installed_capex * CRF_COMPRESSOR, 'annual_compressor_fom_cost_usd2024_y': installed_capex * COMPRESSOR_FOM_SHARE, 'hdsam_cost_domain_status': domain}
