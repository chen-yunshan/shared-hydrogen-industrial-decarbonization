from release_paths import release_root
import hashlib
import math
from pathlib import Path
HERE = Path(__file__).resolve().parent
SOURCE_SHA256 = '19074f1d87ecaf3d9e3fd23190131ee14aacc6c9deb1a0b2f83871b8fbe42b91'
USD2022_TO_USD2024 = 1.071873
COMPRESSOR_INDEX = 1.704186046511628 / 1.1045847176079735
STORAGE_INDEX = 1.696438995913602 / 1.0840630472854642
INSTALLATION = 1.3
MODEL_ID = 'FROZEN_HDSAM_GAS_TERMINAL_EQUIPMENT_PRICE_REPAIR_V6'

def nonnegative(x, name):
    x = float(x)
    if not math.isfinite(x) or x < 0:
        raise ValueError('INVALID:' + name)
    return x

def integer(x, name):
    if isinstance(x, bool) or not isinstance(x, int) or x < 0:
        raise ValueError('NONNEGATIVE_INTEGER_REQUIRED:' + name)
    return x

def installed_equipment(*, compressor_unit_power_kw, operating_compressors, backup_compressors, storage_cylinders, cylinder_gross_h2_kg, active=True):
    power = nonnegative(compressor_unit_power_kw, 'unit_power')
    gross = nonnegative(cylinder_gross_h2_kg, 'gross_cylinder')
    op = integer(operating_compressors, 'operating_compressors')
    backup = integer(backup_compressors, 'backup_compressors')
    cylinders = integer(storage_cylinders, 'storage_cylinders')
    if not isinstance(active, bool):
        raise ValueError('ACTIVE_MUST_BE_BOOLEAN')
    if not active:
        power = gross = 0.0
        op = backup = cylinders = 0
    elif (op == 0) != (power == 0) or (op == 0 and backup):
        raise ValueError('COMPRESSOR_CONFIGURATION_CONFLICT')
    if power > 100:
        raise ValueError('cost_method_unresolved:MODULE_POWER_EXCEEDS_REGISTERED_100KW')
    if cylinders and (not gross):
        raise ValueError('STORAGE_GROSS_CAPACITY_REQUIRED')
    compressor_2022 = (op + backup) * (3758.2 * power + 107562) * COMPRESSOR_INDEX * INSTALLATION
    storage_2022 = cylinders * gross * 1200 * STORAGE_INDEX * INSTALLATION
    return {'model_id': MODEL_ID, 'source_sha256': SOURCE_SHA256, 'code_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), 'compressor_installed_usd2022': compressor_2022, 'storage_installed_usd2022': storage_2022, 'compressor_installed_usd2024': compressor_2022 * USD2022_TO_USD2024, 'storage_installed_usd2024': storage_2022 * USD2022_TO_USD2024, 'compressor_life_y': 15, 'storage_life_y': 30, 'operating_compressors': op, 'backup_compressors': backup, 'cylinder_count': cylinders, 'gross_storage_kg': cylinders * gross, 'compressor_index_source': 'Feedstock & Utility Prices!W136/W154 (2022/2007)', 'storage_index_source': 'Feedstock & Utility Prices!S136/S163 (2022/2016)', 'technology_improvement_factors': {'TB1CostFactor': 1.0, 'TB2CostFactor': 1.0}, 'usable_storage_certified': False, 'complete_terminal_cost_certified': False, 'land_indirect_labor_or_inventory_assumed_zero': False, 'active': active}
