from release_paths import release_root
import hashlib
import json
import math
from pathlib import Path
from conditioning_cost_v6 import conditioner
from pipeline_body_v6 import evaluate_pipe_body
from working_inventory_v6 import hash_required
HERE = Path(__file__).resolve().parent

def evaluate_pipeline(*, net_h2_kg_y, pipeline_km, source_pressure_bar_abs, source_electricity_usd2024_kwh, plant_gate_lcoh_usd2024_kg, production_contract_sha256, source_power_contract_sha256, route_identity_sha256):
    for h in (production_contract_sha256, source_power_contract_sha256, route_identity_sha256):
        hash_required(h)
    if not math.isfinite(plant_gate_lcoh_usd2024_kg) or plant_gate_lcoh_usd2024_kg < 0:
        raise ValueError('PRODUCTION_PRICE')
    body = evaluate_pipe_body(net_h2_kg_y, pipeline_km)
    if body['status'] == 'cost_method_unresolved':
        return body
    q = float(net_h2_kg_y)
    boost = conditioner(body['upstream_h2_kg_y'], source_pressure_bar_abs, 68 * 1.01325, source_electricity_usd2024_kwh)
    ctx = {'q': q, 'pipeline_km': pipeline_km, 'capital_basis': 'INHERITED_HDSAM_REGION6_STANDARDIZED_PROXY', 'source_pressure_bar_abs': source_pressure_bar_abs, 'source_power_sha': source_power_contract_sha256, 'production_sha': production_contract_sha256, 'lcoh': plant_gate_lcoh_usd2024_kg, 'route_identity': route_identity_sha256, 'boost_key': boost['input_key'], 'files': {n: hashlib.sha256((HERE / n).read_bytes()).hexdigest() for n in ('pipeline_chain_v6.py', 'pipeline_body_v6.py', 'conditioning_cost_v6.py', 'industrial_conditioning_policy.json', 'transport_fee_basis_v6.py')}}
    upstream = boost['input_h2_kg_y']
    cost = math.fsum([body['annual_total_cost_usd2024_y'], boost['annual_cost_usd2024_y']])
    return {'status': 'INACTIVE_ZERO_FLOW' if not q else 'EVALUATED_PIPELINE_30BAR_CHAIN', 'input_key': hashlib.sha256(json.dumps(ctx, sort_keys=True, allow_nan=False).encode()).hexdigest(), 'context': ctx, 'net_h2_kg_y': q, 'upstream_h2_kg_y': upstream, 'chain_recovery': q / upstream if q else 1.0, 'annual_transport_usd2024_y': cost, 'transport_unit_usd2024_kg': cost / q if q else 0.0, 'complete_delivery_unit_usd2024_kg': (cost + upstream * plant_gate_lcoh_usd2024_kg) / q if q else 0.0, 'component_ledger': [{'id': 'COLOCATED_INLET_BOOST', 'cost': boost['annual_cost_usd2024_y'], 'evidence': boost}, {'id': 'PIPE_BODY', 'cost': body['annual_total_cost_usd2024_y'], 'evidence': body}] if q else [], 'pipe_input_h2_kg_y': body['upstream_h2_kg_y'], 'conditioning': boost, 'pipe_exit_bar_abs': 48 * 1.01325, 'demand_gate_bar_abs': 30.0, 'automotive_compression_included': False, 'physical_OD_eligibility_certified': False, 'formal_global_candidate_certified': False}
