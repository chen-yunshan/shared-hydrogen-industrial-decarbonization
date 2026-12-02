from release_paths import release_root
import hashlib
import json
import math
from pathlib import Path
HERE = Path(__file__).resolve().parent
POLICY_SHA = hashlib.sha256((HERE / 'power_service_proxy_policy.json').read_bytes()).hexdigest()
COMPONENTS = ('energy', 'network', 'balancing', 'green_attributes')

def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()).hexdigest()

def hash_ok(x):
    return isinstance(x, str) and len(x) == 64 and all((c in '0123456789abcdef' for c in x))

def require(ok, reason):
    if not ok:
        raise ValueError('POWER_SERVICE_CONTRACT:' + reason)

def validate_service(contract, accepted_contract_sha256, *, supply_id, scenario):
    require(hash_ok(accepted_contract_sha256) and fingerprint(contract) == accepted_contract_sha256, 'UNACCEPTED_OR_CHANGED_CONTRACT')
    require(contract['schema'] == 'V6_DELIVERED_RENEWABLE_POWER_SERVICE_1', 'SCHEMA')
    require(contract['policy_sha256'] == POLICY_SHA, 'POLICY_HASH')
    require(contract['supply_id'] == supply_id and scenario in contract['technology_scenarios'], 'SUPPLY_OR_SCENARIO')
    require(len(set(contract['technology_scenarios'])) == len(contract['technology_scenarios']), 'DUPLICATE_SCENARIO')
    require(contract['source_kind'] in ('PROJECT_SERVICE', 'REGIONAL_SERVICE_PROXY'), 'SOURCE_KIND')
    require(contract['unit'] == 'USD2024_PER_KWH_AT_ELECTROLYSER_METER', 'UNIT_BOUNDARY')
    require(contract['matching_boundary'] == 'ANNUAL_RENEWABLE_ENERGY_MATCHING', 'MATCHING_BOUNDARY')
    require(contract['hourly_100pct_renewable_claim'] is False, 'UNSUPPORTED_HOURLY_CLAIM')
    require(contract['actual_project_payment_claim'] is False or contract['source_kind'] == 'PROJECT_SERVICE', 'PROXY_IS_NOT_PROJECT_PAYMENT')
    require(bool(contract['geographic_scope']) and bool(contract['price_reference_period']), 'SPACE_TIME_MISSING')
    require(hash_ok(contract['currency_conversion_evidence_sha256']), 'CURRENCY_EVIDENCE')
    require(hash_ok(contract['annual_green_attribute_coverage_evidence_sha256']), 'ANNUAL_GREEN_COVERAGE')
    require(bool(contract['sensitivity_selection_rationale']), 'SENSITIVITY_NOT_PREREGISTERED')
    rows = contract['components']
    require(set(rows) == set(COMPONENTS), 'INCOMPLETE_OR_EXTRA_COST_COMPONENTS')
    unresolved = []
    priced = {}
    for name, row in rows.items():
        status = row['status']
        if status == 'UNRESOLVED':
            unresolved.append(name)
            continue
        require(hash_ok(row['source_sha256']) and bool(row['source_locator']), 'COMPONENT_SOURCE:' + name)
        if status == 'PRICED':
            require(set(row['usd2024_per_kwh']) == {'lower', 'central', 'upper'}, 'PRICE_BOUNDS:' + name)
            values = row['usd2024_per_kwh']
            require(all((isinstance(x, (float, int)) and (not isinstance(x, bool)) and math.isfinite(x) and (x >= 0) for x in values.values())), 'INVALID_PRICE:' + name)
            require(values['lower'] <= values['central'] <= values['upper'], 'UNORDERED_BOUNDS:' + name)
            priced[name] = values
        elif status == 'INCLUDED_IN_OTHER_COMPONENT':
            require(row['included_in'] in COMPONENTS and row['included_in'] != name, 'BUNDLE_TARGET:' + name)
            require('usd2024_per_kwh' not in row, 'DOUBLE_CHARGED_BUNDLE:' + name)
        elif status == 'SOURCE_CERTIFIED_NOT_APPLICABLE':
            require(bool(row['non_applicability_reason']), 'UNEXPLAINED_ZERO:' + name)
            require('usd2024_per_kwh' not in row, 'NONAPPLICABLE_PRICE:' + name)
        else:
            raise ValueError('POWER_SERVICE_CONTRACT:UNKNOWN_COMPONENT_STATUS:' + name)
    if unresolved:
        return {'status': 'cost_method_unresolved', 'service_certified': False, 'unresolved_components': sorted(unresolved), 'supply_id': supply_id, 'scenario': scenario, 'contract_sha256': accepted_contract_sha256, 'accepted_design_supply_changed': False}
    for name in COMPONENTS:
        current = name
        seen = set()
        while rows[current]['status'] == 'INCLUDED_IN_OTHER_COMPONENT':
            require(current not in seen, 'BUNDLE_CYCLE')
            seen.add(current)
            current = rows[current]['included_in']
        if seen:
            require(current in priced, 'BUNDLE_WITHOUT_PRICED_ROOT')
    require('energy' in priced or rows['energy']['status'] == 'INCLUDED_IN_OTHER_COMPONENT', 'ENERGY_NOT_COVERED')
    prices = {key: math.fsum((row[key] for row in priced.values())) for key in ('lower', 'central', 'upper')}
    return {'status': 'VALIDATED_PREACCEPTED_POWER_SERVICE_CONTRACT', 'service_certified': True, 'supply_id': supply_id, 'scenario': scenario, 'price_usd2024_kwh': prices['central'], 'price_sensitivity_usd2024_kwh': prices, 'contract_sha256': accepted_contract_sha256, 'policy_sha256': POLICY_SHA, 'source_kind': contract['source_kind'], 'boundary': contract['matching_boundary'], 'hourly_100pct_renewable_claim': False, 'accepted_design_supply_changed': False, 'source_review_performed_by_this_function': False}
