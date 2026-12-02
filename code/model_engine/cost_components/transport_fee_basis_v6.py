from release_paths import release_root
import math
USD2022_TO_USD2024 = 1.071873

def nonnegative(value, name):
    value = float(value)
    if not math.isfinite(value) or value < 0:
        raise ValueError('INVALID_FEE_BASIS:' + name)
    return value

def operating_ledger(profile, total_investment_usd2022, installed_equipment_usd2022, labor_usd2022_y, *, compressor_installed_usd2022=None, active=True):
    if profile not in ('GH2_TERMINAL', 'H2_COMPRESSOR', 'H2_PIPELINE', 'H2_LIQUEFIER_SOURCE_DIAGNOSTIC'):
        raise ValueError('UNKNOWN_HDSAM_FEE_PROFILE')
    total = nonnegative(total_investment_usd2022, 'total_investment')
    installed = nonnegative(installed_equipment_usd2022, 'installed_equipment')
    labor = nonnegative(labor_usd2022_y, 'labor')
    if total < installed:
        raise ValueError('TOTAL_INVESTMENT_BELOW_INSTALLED_COST')
    if not isinstance(active, bool):
        raise ValueError('ACTIVE_MUST_BE_BOOLEAN')
    compressor = 0.0
    if profile == 'GH2_TERMINAL':
        if compressor_installed_usd2022 is None:
            raise ValueError('SEPARATE_COMPRESSOR_BASIS_REQUIRED')
        compressor = nonnegative(compressor_installed_usd2022, 'compressor_installed')
        if compressor > installed:
            raise ValueError('COMPRESSOR_EXCEEDS_TOTAL_INSTALLED')
    if not active:
        total = installed = labor = compressor = 0.0
    if profile == 'GH2_TERMINAL':
        maintenance = 0.04 * compressor + 0.01 * (installed - compressor)
    else:
        rate = {'H2_COMPRESSOR': 0.04, 'H2_PIPELINE': 0.005, 'H2_LIQUEFIER_SOURCE_DIAGNOSTIC': 0.01}[profile]
        maintenance = rate * installed
    source = {'insurance': 0.01 * total, 'property_tax': 0.01 * total, 'licensing_and_permits': 0.001 * total, 'maintenance_and_repairs': maintenance, 'direct_labor': labor, 'overhead_and_GA': 0.5 * labor}
    result = {key + '_usd2024_y': value * USD2022_TO_USD2024 for key, value in source.items()}
    return {'profile': profile, 'source_year': 2022, 'reporting_year': 2024, 'fee_components': result, 'annual_operating_cost_usd2024_y': math.fsum(result.values()), 'input_bases_usd2022': {'total_investment': total, 'installed_equipment': installed, 'compressor_installed': compressor, 'direct_labor_per_year': labor}, 'capital_annuity_included': False, 'energy_included': False, 'full_chain_certified': False, 'active': active}

def annualize_equipment(parts, real_wacc=0.076):
    rate = nonnegative(real_wacc, 'wacc')
    rows = []
    keys = set()
    for part in parts:
        key = part['asset_id']
        if not isinstance(key, str) or not key or key in keys:
            raise ValueError('ASSET_KEY_INVALID')
        keys.add(key)
        capex = nonnegative(part['capex_usd2024'], 'asset_capex')
        life = nonnegative(part['life_years'], 'life')
        if life == 0:
            raise ValueError('ZERO_ASSET_LIFE')
        crf = 1 / life if rate == 0 else rate / -math.expm1(-life * math.log1p(rate))
        rows.append({'asset_id': key, 'capex_usd2024': capex, 'life_years': life, 'capital_annuity_usd2024_y': capex * crf})
    return {'assets': rows, 'annual_capital_usd2024_y': math.fsum((r['capital_annuity_usd2024_y'] for r in rows)), 'unallocated_capital_implicitly_assumed_zero': False, 'full_chain_certified': False}
