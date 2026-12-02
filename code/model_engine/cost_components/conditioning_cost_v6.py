from release_paths import release_root
import hashlib
import json
import math
from pathlib import Path
from transport_fee_basis_v6 import annualize_equipment, operating_ledger
HERE = Path(__file__).resolve().parent
POLICY = HERE / 'industrial_conditioning_policy.json'

def conditioner(net_h2_kg_y, inlet_bar_abs, outlet_bar_abs, electricity_usd2024_kwh):
    vals = (net_h2_kg_y, inlet_bar_abs, outlet_bar_abs, electricity_usd2024_kwh)
    if any((isinstance(x, bool) or not math.isfinite(float(x)) or x < 0 for x in vals)) or min(inlet_bar_abs, outlet_bar_abs) <= 0:
        raise ValueError('INVALID_CONDITIONING_INPUT')
    q, pin, pout, price = map(float, vals)
    ctx = {'q': q, 'pin_bar_abs': pin, 'pout_bar_abs': pout, 'electricity': price, 'files': {n: hashlib.sha256((HERE / n).read_bytes()).hexdigest() for n in ('conditioning_cost_v6.py', 'industrial_conditioning_policy.json', 'transport_fee_basis_v6.py')}}
    key = hashlib.sha256(json.dumps(ctx, sort_keys=True, allow_nan=False).encode()).hexdigest()
    result = {'input_key': key, 'context': ctx, 'status': 'EVALUATED_COLOCATED_CONDITIONING_ONLY', 'output_h2_kg_y': q, 'full_chain_certified': False, 'new_site_or_storage_included': False}
    if q == 0 or pout <= pin:
        return dict(result, status='INACTIVE_ZERO_FLOW' if q == 0 else 'NO_BOOST_REQUIRED', input_h2_kg_y=q, annual_cost_usd2024_y=0.0, annual_electricity_kwh=0.0, installed_capex_usd2024=0.0, stage_blocks=[], recovery=1.0)
    policy = json.loads(POLICY.read_text())
    if policy['true_loss_per_active_train'] != 0.005:
        raise ValueError('CONDITIONING_POLICY_CHANGED')
    upstream = q / 0.995
    stages = math.ceil(math.log(pout / pin) / math.log(2.1))
    ratio = (pout / pin) ** (1 / stages)
    block_stages = [3] * (stages // 3) + ([stages % 3] if stages % 3 else [])
    k = 1.41
    per_stage_shaft_kwh_kg = 8.3144 / 2.0158 * 298.15 * k / (k - 1) * (ratio ** ((k - 1) / k) - 1) / (0.88 * 3600)
    flow = upstream / 8760
    blocks = []
    installed = energy = 0.0
    for count in block_stages:
        total_shaft = flow * count * per_stage_shaft_kwh_kg
        n = max(2, math.ceil(total_shaft * 1.1 / (16000 * 0.9)))
        while True:
            shaft = total_shaft / n
            x = math.log(shaft)
            eff = 8e-05 * x ** 4 - 0.0015 * x ** 3 + 0.0061 * x ** 2 + 0.0311 * x + 0.7617
            if not 0 < eff <= 1:
                raise ValueError('cost_method_unresolved:MOTOR_EFFICIENCY_DOMAIN')
            motor = shaft / eff * 1.1
            if motor <= 16000:
                break
            n += 1
        cap = (n + 1) * 1962.2 * motor ** 0.8225 * (1.2 if count == 3 else 1.0) * (1.704186046511628 / 1.1045847176079735) * 2
        electricity = total_shaft / eff * 8760
        installed += cap
        energy += electricity
        blocks.append({'stages': count, 'operating_units': n, 'backup_units': 1, 'shaft_kw_per_unit': shaft, 'motor_kw_per_unit': motor, 'motor_efficiency': eff, 'installed_usd2022': cap, 'annual_kwh': electricity})
    total = installed * 1.4
    capital = annualize_equipment([{'asset_id': 'COLOCATED_BOOST_WITH_INDIRECTS', 'capex_usd2024': total * 1.071873, 'life_years': 15}])
    labor = 288 * (q / 365 / 100000) ** 0.25 * 40.32480888793533
    fees = operating_ledger('H2_COMPRESSOR', total, installed, labor)
    return dict(result, input_h2_kg_y=upstream, recovery=0.995, stage_blocks=blocks, annual_electricity_kwh=energy, installed_capex_usd2024=installed * 1.071873, capital=capital, operating_fees=fees, annual_cost_usd2024_y=math.fsum([capital['annual_capital_usd2024_y'], fees['annual_operating_cost_usd2024_y'], energy * price]))
