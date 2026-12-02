from release_paths import release_root
import hashlib
import json
from pathlib import Path
POLICY = Path(__file__).with_name('lcm_consumer_policy.json')
METHOD_ID = 'GLOBAL_ACCESSIBILITY_REFERENCE_SCALE_RAW_PROXY_ROAD_V6_20260918'

def check_consumer(indicator, *, cost_basis, dependency_kinds, method_id):
    policy = json.loads(POLICY.read_text())
    if method_id != METHOD_ID or policy['method_id'] != METHOD_ID:
        raise ValueError('CONSUMER_METHOD_ID_MISMATCH')
    if indicator in policy['excluded_indicators']:
        raise ValueError('REFERENCE_COST_INTERFACE_EXCLUDES_INDICATOR:' + indicator)
    if indicator not in policy['non_consumers']:
        raise ValueError('INDICATOR_OUTSIDE_REFERENCE_COST_INTERFACE')
    allowed = {'NEW_PRODUCTION', 'FROZEN_DEMAND_INPUT', 'CERTIFIED_GEOGRAPHY', 'REFERENCE_RAW', 'NEW_BILATERAL_RAW', 'NEW_REFERENCE_THRESHOLDS'}
    if not isinstance(dependency_kinds, (list, tuple)) or any((k not in allowed for k in dependency_kinds)):
        raise ValueError('OLD_OR_UNKNOWN_CONSUMER_DEPENDENCY_REJECTED')
    expected = {'I1': 'NEW_PRODUCTION', 'I2': 'FROZEN_DEMAND_INPUT', 'I3': 'REFERENCE_RAW', 'I4': 'REFERENCE_RAW', 'I5': 'NEW_BILATERAL_RAW', 'I6': 'NEW_BILATERAL_RAW'}
    if cost_basis != expected[indicator] or expected[indicator] not in dependency_kinds:
        raise ValueError('CONSUMER_COST_BASIS_MISMATCH')
    return {'status': 'PASS_NON_LCM_CONSUMER_INTERFACE_ONLY', 'indicator': indicator, 'policy_sha256': hashlib.sha256(POLICY.read_bytes()).hexdigest(), 'cost_basis': cost_basis}
