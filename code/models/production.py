"""Project production costs and plant-gate hydrogen availability."""
import math
import json
VERSION = "production-cost-model"
TECHS = ('solar_pv', 'onshore_wind', 'offshore_wind', 'hydropower')

class InputContractError(ValueError):
    pass

def finite_number(value, name, positive=False):
    value = float(value)
    if not math.isfinite(value) or value < 0 or (positive and value == 0):
        raise InputContractError('INVALID_NONNEGATIVE_NUMBER:' + name)
    return value

def crf(rate, years):
    rate = finite_number(rate, 'real_wacc')
    years = finite_number(years, 'life_y', True)
    return 1 / years if rate == 0 else rate / (1 - (1 + rate) ** (-years))

def stack_schedule(capex, share, life_h, rotation_equivalent_flh, plant_life, rate):
    interval = finite_number(life_h, 'stack_life_h', True) / finite_number(rotation_equivalent_flh, 'stack_rotation_flh', True)
    times = []
    n = 1
    while n * interval < plant_life:
        times.append(n * interval)
        n += 1
    present = math.fsum((capex * share / (1 + rate) ** t for t in times))
    return {'replacement_interval_y': interval, 'replacement_times_y': times, 'replacement_count': len(times), 'present_value_usd2024': present, 'annual_stack_cost_usd2024_y': present * crf(rate, plant_life)}

def donor_weights(contracts, power_records):
    totals = {}
    seen = set()
    for row in contracts:
        key = (row['supply_id'], row['scenario'])
        if key in seen:
            raise InputContractError('DUPLICATE_SUPPLY_SCENARIO')
        seen.add(key)
        power = power_records[row['supply_id']]
        scenario = totals.setdefault(row['scenario'], {t: [] for t in TECHS})
        if power['power_source_status'] == 'EXPLICIT_SINGLE_SOURCE':
            t = power['explicit_power_technology']
            if t not in TECHS:
                raise InputContractError('UNKNOWN_EXPLICIT_POWER_TYPE')
            scenario[t].append(finite_number(row['input_gross_capacity_kg_y'], 'gross', True) * 50)
    output = {}
    for scenario, groups in totals.items():
        amounts = {t: math.fsum(groups[t]) for t in TECHS}
        denominator = math.fsum(amounts.values())
        if denominator <= 0:
            raise InputContractError('NO_ELIGIBLE_DONOR_MASS')
        output[scenario] = {t: amounts[t] / denominator for t in TECHS}
    return output

def electricity_proxy(row, source, weights):
    if source['power_source_status'] == 'EXPLICIT_SINGLE_SOURCE':
        w = {t: float(t == source['explicit_power_technology']) for t in TECHS}
    else:
        allowed = json.loads(source['candidate_technologies_json']) or list(TECHS)
        if not set(allowed) <= set(TECHS) or len(allowed) != len(set(allowed)):
            raise InputContractError('INVALID_POWER_CANDIDATE_DOMAIN')
        subtotal = math.fsum((weights[t] for t in allowed))
        w = {t: (weights[t] / subtotal if subtotal else 1 / len(allowed)) if t in allowed else 0 for t in TECHS}
    price = math.fsum((w[t] * finite_number(source['component_cost_' + t + '_usd2024_per_kwh'], 'component_price') for t in TECHS))
    return {'supply_id': row['supply_id'], 'scenario': row['scenario'], 'price_usd2024_kwh': price, 'weights': w, 'boundary': 'INHERITED_IRENA_COMPONENT_PRICES_REWEIGHTED_NEW_GROSS_CAPACITY_ENERGY_ONLY', 'service_certified': False, 'high_flh_review_required': 'HIGH_FLH_REQUIRES_MATCHED_POWER_SERVICE_COST_BEFORE_LCOH_PASS' in row['warnings']}

def evaluate_production(row, params, power, compressor_kernel, *, diagnostic_only=True):
    if (row['supply_id'], row['scenario']) != (power['supply_id'], power['scenario']):
        raise InputContractError('POWER_SUPPLY_KEY_MISMATCH')
    if row['technology'] != params['technology_effective']:
        raise InputContractError('TECHNOLOGY_PARAMETER_MISMATCH')
    if not diagnostic_only and power.get('service_certified') is not True:
        raise InputContractError('POWER_SERVICE_BOUNDARY_UNRESOLVED')
    get = lambda key, positive=False: finite_number(row[key], key, positive)
    param = lambda key, positive=False: finite_number(params[key], key, positive)
    gross, gate = (get('input_gross_capacity_kg_y', True), get('plant_gate_capacity_kg_y', True))
    loss = get('compression_mass_loss_fraction')
    if loss >= 1 or not math.isclose(gross * (1 - loss), gate, rel_tol=1e-12, abs_tol=1e-08):
        raise InputContractError('PRODUCTION_MASS_BOUNDARY_FAIL')
    if not all((math.isclose(get(k), gate, rel_tol=1e-12, abs_tol=1e-08) for k in ('cost_denominator_kg_y', 'model_available_capacity_kg_y'))):
        raise InputContractError('DENOMINATOR_OR_SUPPLY_BOUNDARY_FAIL')
    if not math.isclose(get('specific_electricity_kwh_per_kg'), param('specific_electricity_kwh_per_kg'), rel_tol=1e-12):
        raise InputContractError('PRODUCTION_ELECTRICITY_PARAMETER_MISMATCH')
    if not math.isclose(loss, param('compression_mass_loss_fraction'), abs_tol=1e-15):
        raise InputContractError('PRODUCTION_LOSS_PARAMETER_MISMATCH')
    if not math.isclose(get('delivery_pressure_bar'), param('plant_gate_pressure_bar'), abs_tol=1e-12):
        raise InputContractError('PLANT_GATE_PRESSURE_MISMATCH')
    asset_mw, operating_mw = (get('total_asset_mw_for_capex', True), get('operating_mw_for_cost', True))
    if not math.isclose(asset_mw, operating_mw + get('standby_mw_proxy'), abs_tol=1e-09, rel_tol=1e-12):
        raise InputContractError('STANDBY_ASSET_BALANCE_FAIL')
    if not math.isclose(get('stack_equivalent_flh_with_rotation') * asset_mw, get('equivalent_flh_y') * operating_mw, rel_tol=1e-12, abs_tol=1e-08):
        raise InputContractError('STACK_ROTATION_HOURS_FAIL')
    if not math.isclose(gross * get('specific_electricity_kwh_per_kg'), get('annual_electrolysis_kwh_y'), rel_tol=1e-12):
        raise InputContractError('ANNUAL_ELECTROLYSIS_ENERGY_FAIL')
    nominal = get('compressor_nominal_flow_kg_h', True)
    design = compressor_kernel(nominal * 8760, loss > 0)
    if design['hdsam_cost_domain_status'].startswith('FAIL'):
        raise InputContractError('cost_method_unresolved:COMPRESSOR_PARALLEL_EXTENSION_NOT_REGISTERED')
    rate, years = (param('real_wacc'), param('plant_life_y', True))
    if rate != 0.076 or years != 30:
        raise InputContractError('INHERITED_COMPRESSOR_FINANCE_BOUNDARY_CHANGED')
    unit_capex = param('installed_capex_china_usd2024_per_kw' if row['iso3'] == 'CHN' else 'installed_capex_non_china_usd2024_per_kw', True)
    capex = asset_mw * 1000 * unit_capex
    schedule = stack_schedule(capex, param('stack_replacement_share_of_installed_capex'), param('stack_life_operating_h', True), get('stack_equivalent_flh_with_rotation', True), years, rate)
    price = finite_number(power['price_usd2024_kwh'], 'power_price')
    costs = {'electrolyser_capital': capex * crf(rate, years), 'electrolyser_fixed_om': capex * param('fixed_om_share_of_installed_capex_y'), 'stack_replacement': schedule['annual_stack_cost_usd2024_y'], 'electrolysis_electricity': gross * get('specific_electricity_kwh_per_kg') * price, 'water': gross * param('water_withdrawal_l_per_kg') / 1000 * param('water_price_usd2024_per_m3'), 'production_compression_energy': gross * param('compression_electricity_kwh_per_kg') * price, 'production_compressor_capital': design['annual_compressor_capital_cost_usd2024_y'], 'production_compressor_fixed_om': design['annual_compressor_fom_cost_usd2024_y']}
    total = math.fsum(costs.values())
    return {'version': VERSION, 'supply_id': row['supply_id'], 'scenario': row['scenario'], 'technology': row['technology'], 'input_gross_kg_y': gross, 'plant_gate_kg_y': gate, 'model_available_kg_y': gate, 'cost_denominator_kg_y': gate, 'installed_electrolyser_capex_usd2024': capex, 'annual_component_costs_usd2024_y': costs, 'annual_total_cost_usd2024_y': total, 'lcoh_full_usd2024_kg': total / gate, 'stack': schedule, 'compressor': design, 'power_contract': power, 'diagnostic_only': diagnostic_only, 'status': 'DIAGNOSTIC_ARITHMETIC_ONLY' if diagnostic_only else 'EVALUATED_WITH_CALLER_CERTIFIED_POWER_CONTRACT'}

def uniform_hours_contracts(rows):
    """Update annual throughput while retaining installed and operating equipment."""
    from copy import deepcopy
    output=[]
    for original in rows:
        row=deepcopy(original)
        oldh=float(row['equivalent_flh_y'])
        gross=float(row['input_gross_capacity_kg_y'])*3750/oldh
        op=float(row['operating_mw_for_cost'])
        asset=float(row['total_asset_mw_for_capex'])
        specific=float(row['specific_electricity_kwh_per_kg'])
        gate=gross*(1-float(row['compression_mass_loss_fraction']))
        if not math.isclose(gross,op*1000*3750/specific,rel_tol=1e-12,abs_tol=1e-8):
            raise InputContractError('Annual energy and production disagree')
        row.update(input_gross_capacity_kg_y=str(gross),plant_gate_capacity_kg_y=str(gate),model_available_capacity_kg_y=str(gate),cost_denominator_kg_y=str(gate),annual_electrolysis_kwh_y=str(gross*specific),equivalent_flh_y='3750.0',stack_equivalent_flh_with_rotation=str(3750*op/asset))
        output.append(row)
    return output
