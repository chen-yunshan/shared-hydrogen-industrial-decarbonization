from release_paths import release_root
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
HERE = Path(__file__).resolve().parent
POLICY = json.loads((HERE / 'policy.json').read_text())

def digest(x):
    return hashlib.sha256(json.dumps(x, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()).hexdigest()

def dependencies():
    return {n: hashlib.sha256((HERE / n).read_bytes()).hexdigest() for n in ('nh3_asu.py', 'policy.json')}

def asu_component(nh3_output_kg_y):
    if isinstance(nh3_output_kg_y, bool) or not isinstance(nh3_output_kg_y, (int, float)) or (not math.isfinite(nh3_output_kg_y)) or (nh3_output_kg_y < 0):
        raise ValueError('INVALID_ASU_FLOW')
    p = POLICY
    a = float(nh3_output_kg_y)
    nitrogen = a * p['nitrogen_kg_per_kg_nh3']
    capacity = nitrogen / 1000 / p['annual_hours']
    capex = capacity * p['asu_eur_per_tN2_per_hour'] * p['eur2020_to_usd2024']
    r = p['real_wacc']
    crf = r / (1 - (1 + r) ** (-p['life_years']))
    capital = capex * crf
    fixed = capex * p['fixed_om_fraction']
    variable = nitrogen / 1000 * p['variable_om_eur_per_tN2'] * p['eur2020_to_usd2024']
    return dict(component_id=p['component_id'], schema='NH3_ASU_COMPONENT_1', synthesis_output_nh3_kg_y=a, nitrogen_kg_y=nitrogen, nitrogen_capacity_t_h=capacity, capex_usd2024=capex, annualized_capital_usd2024_y=capital, fixed_om_usd2024_y=fixed, variable_om_usd2024_y=variable, energy_usd2024_y=0.0, annual_total_usd2024_y=math.fsum((capital, fixed, variable)), hydrogen_purchase_usd2024_y=0.0, additional_hydrogen_loss_kg_y=0.0, cost_location='SAME_AS_ACTUAL_NH3_SYNTHESIS', dependencies=dependencies(), electricity_already_in_inherited_synthesis=True, source=p['source'])

def supplement(result, *, sea):
    if result['status'] in ('cost_method_unresolved', 'INACTIVE_ZERO_FLOW'):
        return deepcopy(result)
    x = deepcopy(result)
    rows = x['component_ledger']
    key = 'id' if sea else 'component_id'
    if any((z[key] == POLICY['component_id'] for z in rows)):
        raise ValueError('ASU_DUPLICATE_CHARGE')
    synth = [z for z in rows if z[key] == 'NH3_SYNTHESIS']
    if len(synth) != 1:
        raise ValueError('SYNTHESIS_COUNT')
    ev = synth[0]['evidence' if sea else 'source_evidence']
    a = ev['output_flow_kg_y']
    row = asu_component(a)
    if sea:
        rows.append(dict(id=POLICY['component_id'], cost=row['annual_total_usd2024_y'], location=synth[0]['location'], evidence=row))
        total = math.fsum((z['cost'] for z in rows))
    else:
        rows.append(dict(component_id=POLICY['component_id'], annual_usd2024_y=row['annual_total_usd2024_y'], source_evidence=row))
        total = math.fsum((z['annual_usd2024_y'] for z in rows))
    q = x['net_h2_kg_y']
    cp = x['context']['production_price' if sea else 'plant_gate_lcoh']
    x['annual_transport_usd2024_y'] = total
    x['transport_unit_usd2024_kg'] = total / q
    x['complete_delivery_unit_usd2024_kg'] = total / q + x['upstream_h2_kg_y'] * cp / q
    x['inherited_pre_asu_input_key'] = x['input_key']
    x['context']['active_nh3_asu_dependencies'] = dependencies()
    x['input_key'] = digest(x['context'])
    x['active_nh3_synthesis_id'] = 'INHERITED_HABER_BOSCH_PLUS_SOURCE_ASU_V1'
    x['inherited_nested_evidence_scope'] = 'PRE_ASU_SOURCE_EVIDENCE_NOT_CURRENT_CHAIN_TOTAL'
    x['source_storage_coverage'] = POLICY['source_storage_policy']
    return x

class AssemblyOverlay:

    def __init__(self, base, *, sea):
        self.base = base
        self.is_sea = sea
        self.dependencies = {'inherited': base.dependencies, 'nh3_asu': dependencies()}

    def __getattr__(self, k):
        return getattr(self.base, k)

    def evaluate(self, **kw):
        result = self.base.evaluate(**kw)
        affected = kw.get('carrier') == 'NH3' if self.is_sea else kw.get('mode') == 'NH3_ROAD'
        return supplement(result, sea=self.is_sea) if affected else result
