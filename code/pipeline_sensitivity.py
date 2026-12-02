from copy import copy, deepcopy
from pathlib import Path
from types import FunctionType, MethodType
import hashlib
import json
import math
HERE = Path(__file__).resolve().parent

def digest(x):
    return hashlib.sha256(json.dumps(x, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()).hexdigest()

def clone(fn, **replacements):
    g = FunctionType(fn.__code__, dict(fn.__globals__, **replacements), fn.__name__, fn.__defaults__, fn.__closure__)
    g.__kwdefaults__ = fn.__kwdefaults__
    return g

def policy(name):
    c = json.loads((HERE.parent / 'config/scenarios.json').read_text())
    return dict(c['pipeline_cases'][name], sensitivity_id=name, contract_sha256=hashlib.sha256((HERE.parent / 'config/scenarios.json').read_bytes()).hexdigest())

def dependencies(p):
    return dict(policy=p, files={'pipeline_sensitivity.py': hashlib.sha256(Path(__file__).read_bytes()).hexdigest()})

def pipe_body(p, q, km):
    from pipeline_body_v6 import evaluate_pipe_body
    from transport_fee_basis_v6 import operating_ledger, annualize_equipment, USD2022_TO_USD2024
    x = evaluate_pipe_body(q, km)
    if x['status'] != 'EVALUATED_PIPE_BODY_NOT_FULL_CHAIN':
        return x
    k = p['pipe_capital_multiplier']
    if k == 1:
        return x
    x = deepcopy(x)
    installed = x['installed_cost_usd2022'] * k
    land = x['land_cost_usd2022'] * k
    fees = operating_ledger('H2_PIPELINE', installed + land, installed, x['routine_labor_usd2022_y'])
    capex = (installed + land) * USD2022_TO_USD2024
    capital = annualize_equipment([dict(asset_id='NEW_PIPE_BODY_WITH_LAND_INHERITED_CRF_BOUNDARY', capex_usd2024=capex, life_years=30)])['annual_capital_usd2024_y']
    x.update(installed_cost_usd2022=installed, land_cost_usd2022=land, operating_ledger=fees, capex_usd2024=capex, annual_capital_usd2024_y=capital, annual_total_cost_usd2024_y=capital + fees['annual_operating_cost_usd2024_y'], annual_cost_delta_vs_same_capital_2_1pct_only_usd2024_y=(0.005 * installed + 1.5 * x['routine_labor_usd2022_y']) * USD2022_TO_USD2024, active_pipeline_sensitivity=p)
    return x

def adapt_api(api, p):
    from pipeline_chain_v6 import evaluate_pipeline
    from components.conditioning_low_power_v1.model import conditioner
    from nh3_asu import AssemblyOverlay
    old = api.raw.kernel
    fn = clone(evaluate_pipeline, conditioner=conditioner, evaluate_pipe_body=lambda q, d: pipe_body(p, q, d))

    def pipe(**kw):
        x = fn(**kw)
        if 'context' in x:
            x['context']['pipeline_sensitivity'] = dependencies(p)
            x['input_key'] = digest(x['context'])
        return x
    new = copy(old)
    for name, sea in (('carrier', False), ('sea', True)):
        original = getattr(old, name).base
        obj = copy(original)
        obj.dependencies = dict(deepcopy(original.dependencies), pipeline_sensitivity=dependencies(p))
        obj.evaluate = MethodType(clone(original.evaluate.__func__, evaluate_pipeline=pipe), obj)
        setattr(new, name, AssemblyOverlay(obj, sea=sea))
    new.call = MethodType(clone(old.call.__func__, evaluate_pipeline=pipe), new)
    new.dependencies = dict(deepcopy(old.dependencies), pipeline_sensitivity=dependencies(p), carrier_road=new.carrier.dependencies, sea=new.sea.dependencies)
    new.dependency_hash = digest(new.dependencies)
    api.raw.kernel = new
    api.raw.dependency_hash = digest(dict(parent=api.raw.dependency_hash, pipeline_sensitivity=dependencies(p), kernel=new.dependency_hash))
    if api.P.raw is not api.raw:
        raise ValueError('P_A_RAW_OBJECT_DISAGREEMENT')
    return api

def adapt_domain(d, p):
    from reference_scale_search_v6 import fingerprint
    ratio = p['pipeline_detour_factor'] / 1.2
    old_blocks = d.blocks
    old_gateways = d.gateways

    def gateways(node, boundary):
        value = old_gateways(node, boundary)
        if ratio != 1:
            for row in value['rows']:
                if row['pipeline_access_eligible']:
                    row['pipeline_reference_km'] = row['great_circle_km'] * p['pipeline_detour_factor']
                    row['pipeline_sensitivity'] = p
        return value
    d.gateways = gateways

    def blocks(i, j, b):
        for block in old_blocks(i, j, b):
            if block['kind'] == 'LAND' and block['mode'] == 'GH2_PIPELINE_NEW' and (ratio != 1):
                block = deepcopy(block)
                cert = block['certificate']
                cert['inherited_eligibility_stable_key'] = cert['stable_key']
                cert['distance_km'] = cert['great_circle_km'] * p['pipeline_detour_factor']
                cert['pipeline_sensitivity'] = p
                cert['distance_basis'] = 'great_circle_x_1.40'
                cert['distance_type'] = 'SPHERICAL_GC_X_1_40'
                if 'detour_factor' in cert:
                    cert['detour_factor'] = p['pipeline_detour_factor']
                cert['stable_key'] = 'LAND-' + fingerprint({k: v for k, v in cert.items() if k != 'stable_key'})
                block['block_key'] = 'RB-' + fingerprint({k: v for k, v in block.items() if k != 'block_key'})
            yield block
    d.blocks = blocks
    d.identity = dict(d.identity, pipeline_sensitivity=dependencies(p))
    return d

def initialize_with(original, p):
    d, prod, api = original()
    return (adapt_domain(d, p), prod, adapt_api(api, p))

def pipeline_interval(p, original_interval, bound, a, b):
    if p['pipe_capital_multiplier'] == 1:
        return original_interval(a, b)
    from conditional_cost_bounds import I, iv, crf, down, up
    n, ds = bound.designs(a, b)
    m = a['pipe_km'] / 1.609344
    values = []
    labour = I(down(a['routine_labor_usd2022_y']), up(b['routine_labor_usd2022_y']))
    for value in ds:
        diam = iv(value)
        installed = n * (5605 * diam ** 1.41642 / m ** 0.06441 * (2.3562610229 / 1.5347122014) + 1.13 * 19211 * diam ** 0.85822 / m ** 0.04697 * (1.7428449381 / 1.288124733) + 95295 * diam ** 0.46152 * m ** 0.0307 * (1.1596858639 / 1.0952225131)) * m
        land = n * 72634 * diam ** (-0.07566) * m ** 1.05284 * (1.7428449381 / 1.288124733)
        values.append(((installed + land) * (crf(30) + 0.021) * p['pipe_capital_multiplier'] + 0.005 * installed * p['pipe_capital_multiplier'] + 1.5 * labour) * 1.071873)
    return I(min((v.l for v in values)), max((v.h for v in values)))
