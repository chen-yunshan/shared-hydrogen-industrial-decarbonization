from release_paths import release_root
import hashlib
import json
from pathlib import Path
from transport_mass_pressure_v6 import compression_energy, number, pressure_bar_absolute
HERE = Path(__file__).resolve().parent
POLICY_FILE = HERE / 'lh2_pressure_bridge_policy.json'
POLICY = json.loads(POLICY_FILE.read_text())
POLICY_SHA = hashlib.sha256(POLICY_FILE.read_bytes()).hexdigest()
CODE_SHA = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()

def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()

class LH2PressureBridge:

    def __init__(self, *, validation_only=False):
        self.validation_only = validation_only
        self.evidence_sha = POLICY_SHA

    def outlet_contract(self):
        return {'status': 'REGISTERED_PROJECT_HARMONISATION', 'classification': POLICY['classification'], 'pressure': POLICY['pressure_bar_absolute'], 'unit': 'bar_abs', 'policy_id': POLICY['policy_id'], 'policy_sha256': POLICY_SHA, 'evidence_sha256': self.evidence_sha, 'source_native_joint_cost_pressure_certificate': False}

    def downstream_boost(self, mode, post_boost_h2_kg_y):
        q = number(post_boost_h2_kg_y, 'post_boost_flow')
        if mode == 'DIRECT_DEMAND':
            target = 30.0
        elif mode == 'GH2_PIPELINE_NEW':
            target = pressure_bar_absolute(68, 'atm_abs')
        elif mode == 'GH2_ROAD':
            target = pressure_bar_absolute(350, 'atm_abs')
        else:
            raise ValueError('UNREGISTERED_DESTINATION_ACCESS')
        active = q > 0 and target > POLICY['pressure_bar_absolute']
        recovery = 0.995 if active else 1.0
        upstream = q / recovery
        energy = compression_energy(POLICY['pressure_bar_absolute'], target, pin_unit='bar_abs', pout_unit='bar_abs')
        result = {'destination_access': mode, 'inlet_bar_absolute': POLICY['pressure_bar_absolute'], 'required_bar_absolute': target, 'active_boost': active, 'post_boost_h2_kg_y': q, 'pre_boost_h2_kg_y': upstream, 'boost_recovery': recovery, 'specific_electricity_kwh_kg_input': energy['kwh_per_kg'] if active else 0.0, 'annual_boost_electricity_kwh': upstream * energy['kwh_per_kg'] if active else 0.0, 'additional_boost_capital_and_fees': 'REQUIRES_SEPARATE_CERTIFIED_COMPRESSOR' if active else 'ZERO_NO_ADDITIONAL_BOOST', 'noncompressor_equipment_removed': False, 'storage_cost_assumed_zero': False, 'full_access_cost_certified': False, 'policy_sha256': POLICY_SHA, 'code_sha256': CODE_SHA}
        result['interface_key'] = fingerprint(result)
        return result
