from release_paths import release_root
import hashlib
import json
from pathlib import Path
from transport_mass_pressure_v6 import pressure_bar_absolute, compression_energy, number
HERE = Path(__file__).resolve().parent
POLICY_FILE = HERE / 'delivery_pressure_policy.json'
POLICY = json.loads(POLICY_FILE.read_text())
POLICY_SHA = hashlib.sha256(POLICY_FILE.read_bytes()).hexdigest()

def valid_hash(x):
    return isinstance(x, str) and len(x) == 64 and all((c in '0123456789abcdef' for c in x))

def conditioning_plan(net_h2_kg_y, source_pressure, compressor_contract):
    q = number(net_h2_kg_y, 'net_h2')
    target = POLICY['demand_gate_pressure_bar_absolute']
    result = {'policy_id': POLICY['policy_id'], 'policy_sha256': POLICY_SHA, 'demand_pressure_bar_absolute': target, 'net_h2_kg_y': q, 'formal_conditioning_cost_certified': False}
    if q == 0:
        return dict(result, status='INACTIVE_ZERO_FLOW', input_h2_kg_y=0.0, electricity_kwh_y=0.0, compression_required=False)
    accepted = source_pressure.get('status') == 'SOURCE_CERTIFIED'
    if source_pressure.get('status') == 'REGISTERED_PROJECT_HARMONISATION':
        accepted = source_pressure.get('classification') == 'PROJECT_SPECIFIC_HARMONISATION' and valid_hash(source_pressure.get('policy_sha256')) and bool(source_pressure.get('policy_id'))
    if not accepted or not valid_hash(source_pressure.get('evidence_sha256')):
        return dict(result, status='cost_method_unresolved', reason='PROCESS_EXIT_PRESSURE_NOT_SOURCE_CERTIFIED')
    inlet = pressure_bar_absolute(source_pressure['pressure'], source_pressure['unit'])
    result.update(source_pressure_bar_absolute=inlet, source_pressure_evidence_sha256=source_pressure['evidence_sha256'], pressure_evidence_classification=source_pressure.get('classification', 'SOURCE_MODEL_BOUNDARY'))
    if inlet >= target:
        return dict(result, status='NO_ADDITIONAL_COMPRESSION_REQUIRED', input_h2_kg_y=q, conditioning_recovery=1.0, electricity_kwh_y=0.0, energy_recovery_credit_usd2024_y=0.0, compression_required=False)
    if compressor_contract.get('status') != 'SOURCE_CERTIFIED' or not valid_hash(compressor_contract.get('evidence_sha256')):
        return dict(result, status='cost_method_unresolved', reason='CONDITIONING_LOSS_AND_EQUIPMENT_CONTRACT_MISSING')
    loss = number(compressor_contract['true_loss_fraction'], 'compressor_loss')
    if loss >= 1:
        raise ValueError('INVALID_CONDITIONING_LOSS')
    input_q = q / (1 - loss)
    energy = compression_energy(inlet, target, pin_unit='bar_abs', pout_unit='bar_abs')
    return dict(result, status='COMPRESSION_MASS_ENERGY_PLAN_COST_PENDING', input_h2_kg_y=input_q, conditioning_recovery=1 - loss, compression_required=True, source_compressor_contract_hash=compressor_contract['evidence_sha256'], annual_actual_conditioning_loss_kg_y=input_q - q, specific_electricity_kwh_kg_input=energy['kwh_per_kg'], electricity_kwh_y=input_q * energy['kwh_per_kg'], compression_stages=energy['stages'], nominal_capacity_rule='MUST_BE_EXPLICIT_IN_EQUIPMENT_COST_CONTRACT_NOT_ASSUMED_FREE')
