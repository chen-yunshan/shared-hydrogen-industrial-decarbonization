from release_paths import release_root
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
from conditioning_cost_v6 import conditioner as inherited
from transport_fee_basis_v6 import annualize_equipment, operating_ledger
HERE = Path(__file__).resolve().parent
POLICY_PATH = HERE / 'policy.json'
POLICY = json.loads(POLICY_PATH.read_text())

def dependencies():
    root = Path(inherited.__code__.co_filename).parent
    return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in (Path(__file__), POLICY_PATH, root / 'conditioning_cost_v6.py', root / 'industrial_conditioning_policy.json', root / 'transport_fee_basis_v6.py')}

def efficiency(shaft):
    x = math.log(shaft)
    return 8e-05 * x ** 4 - 0.0015 * x ** 3 + 0.0061 * x ** 2 + 0.0311 * x + 0.7617

@lru_cache(maxsize=1)
def shaft_anchor():
    rating = POLICY['motor_design_floor_kw']
    lo, hi = (0.1, 1.0)
    if not lo / efficiency(lo) * 1.1 < rating < hi / efficiency(hi) * 1.1:
        raise ValueError('LOW_POWER_ROOT_BRACKET')
    for _ in range(100):
        mid = (lo + hi) / 2
        if 1.1 * mid / efficiency(mid) < rating:
            lo = mid
        else:
            hi = mid
    return hi

def conditioner(net_h2_kg_y, inlet_bar_abs, outlet_bar_abs, electricity_usd2024_kwh):
    vals = (net_h2_kg_y, inlet_bar_abs, outlet_bar_abs, electricity_usd2024_kwh)
    if any((isinstance(x, bool) or not math.isfinite(float(x)) or x < 0 for x in vals)) or min(inlet_bar_abs, outlet_bar_abs) <= 0:
        raise ValueError('INVALID_CONDITIONING_INPUT')
    q, pin, pout, price = map(float, vals)
    if q == 0 or pout <= pin:
        return inherited(q, pin, pout, price)
    if not any((pin == a and math.isclose(pout, b, rel_tol=0, abs_tol=1e-12) for a, b in POLICY['pressure_pairs_bar_abs'])):
        raise ValueError('cost_method_unresolved:UNREGISTERED_CONDITIONING_PRESSURE_PAIR')
    upstream = q / 0.995
    stages = math.ceil(math.log(pout / pin) / math.log(2.1))
    ratio = (pout / pin) ** (1 / stages)
    block_stages = [3] * (stages // 3) + ([stages % 3] if stages % 3 else [])
    k = 1.41
    per_stage_shaft_kwh_kg = 8.3144 / 2.0158 * 298.15 * k / (k - 1) * (ratio ** ((k - 1) / k) - 1) / (0.88 * 3600)
    flow = upstream / 8760
    floor = shaft_anchor()
    blocks = []
    installed = energy = 0.0
    changed = False
    for count in block_stages:
        total_shaft = flow * count * per_stage_shaft_kwh_kg
        if total_shaft <= 0 or not math.isfinite(total_shaft):
            raise ValueError('cost_method_unresolved:CONDITIONING_FLOAT_RANGE')
        n = max(2, math.ceil(total_shaft * 1.1 / (16000 * 0.9)))
        while True:
            actual_shaft = total_shaft / n
            shaft = max(actual_shaft, floor)
            eff = efficiency(shaft)
            if not 0 < eff <= 1:
                raise ValueError('cost_method_unresolved:MOTOR_EFFICIENCY_DOMAIN')
            motor = shaft / eff * 1.1
            if motor <= 16000:
                break
            n += 1
        low = actual_shaft < floor
        changed |= low
        cap = (n + 1) * 1962.2 * motor ** 0.8225 * (1.2 if count == 3 else 1.0) * (1.704186046511628 / 1.1045847176079735) * 2
        electricity = total_shaft / eff * 8760
        installed += cap
        energy += electricity
        blocks.append({'stages': count, 'operating_units': n, 'backup_units': 1, 'shaft_kw_per_unit': shaft, 'motor_kw_per_unit': motor, 'motor_efficiency': eff, 'installed_usd2022': cap, 'annual_kwh': electricity, 'actual_average_shaft_kw_per_unit': actual_shaft, 'duty_fraction': actual_shaft / shaft, 'low_power_floor_active': low})
    if not changed:
        return inherited(q, pin, pout, price)
    total = installed * 1.4
    capital = annualize_equipment([{'asset_id': 'COLOCATED_BOOST_WITH_INDIRECTS', 'capex_usd2024': total * 1.071873, 'life_years': 15}])
    labor = 288 * (q / 365 / 100000) ** 0.25 * 40.32480888793533
    fees = operating_ledger('H2_COMPRESSOR', total, installed, labor)
    ctx = {'q': q, 'pin_bar_abs': pin, 'pout_bar_abs': pout, 'electricity': price, 'active_low_power_dependencies': dependencies()}
    return dict(input_key=hashlib.sha256(json.dumps(ctx, sort_keys=True, allow_nan=False).encode()).hexdigest(), context=ctx, status='EVALUATED_COLOCATED_CONDITIONING_ONLY', output_h2_kg_y=q, full_chain_certified=False, new_site_or_storage_included=False, low_power_extension_active=True, model_rule=POLICY['classification'], equipment_performance_certified=False, release_id=POLICY['release_id'], input_h2_kg_y=upstream, recovery=0.995, stage_blocks=blocks, annual_electricity_kwh=energy, installed_capex_usd2024=installed * 1.071873, capital=capital, operating_fees=fees, annual_cost_usd2024_y=math.fsum([capital['annual_capital_usd2024_y'], fees['annual_operating_cost_usd2024_y'], energy * price]))
