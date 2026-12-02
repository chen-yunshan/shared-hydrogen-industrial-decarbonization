from release_paths import release_root
from copy import deepcopy
import json
import math
from pathlib import Path
from native_transport_adapter_v6 import NativeAdapter, sha, check
from reference_scale_search_v6 import fingerprint
HERE = Path(__file__).resolve().parent
POLICY_PATH = HERE / 'liquefaction_currency_policy.json'
POLICY = json.loads(POLICY_PATH.read_text())
REPAIR_ID = 'LH2_LIQUEFACTION_CEPCI_2007_2022_REPAIR_V6_1'
FACTOR = float(POLICY['index_numerator_decimal']) / float(POLICY['index_denominator_decimal'])

def repair_component(row, schema='native'):
    check(POLICY['repair_id'] == REPAIR_ID, 'UNEXPECTED_CURRENCY_REPAIR_POLICY')
    check('currency_repair' not in row, 'CURRENCY_REPAIR_ALREADY_APPLIED')
    check(row['component_id'] in ('LH2_LIQUEFACTION', 'H2_LIQUEFACTION', 'LH2_CONVERSION_PROCESS_MODULE'), 'NOT_A_LIQUEFACTION_COMPONENT')
    if schema == 'native':
        cap = 'capex_reporting_currency'
        capital = 'annualized_capital_reporting_currency_y'
        fixed = 'fixed_om_reporting_currency_y'
        total = 'annual_total_reporting_currency_y'
        source = row['source_id']
        fields = (capital, fixed, 'variable_om_reporting_currency_y', 'energy_reporting_currency_y', 'replacement_reporting_currency_y')
    elif schema == 'legacy_component':
        cap = 'capex_usd2024'
        capital = 'annualized_capital_usd2024_y'
        fixed = 'fixed_om_usd2024_y'
        total = 'annual_total_usd2024_y'
        source = row['source_ids']
        fields = (capital, fixed, 'variable_om_usd2024_y', 'energy_usd2024_y', 'other_usd2024_y')
    else:
        raise ValueError('UNKNOWN_COMPONENT_SCHEMA')
    check('HDSAM' in source, 'UNEXPECTED_LIQUEFACTION_SOURCE')
    check(all((math.isfinite(row[k]) and row[k] >= 0 for k in (cap,) + fields)), 'INVALID_LIQUEFACTION_COST')
    original = {key: row[key] for key in (cap, capital, fixed, total)}
    result = deepcopy(row)
    for key in (cap, capital, fixed):
        result[key] = row[key] * FACTOR
    result[total] = math.fsum((result[k] for k in fields))
    result['currency_repair'] = {'repair_id': REPAIR_ID, 'source_formula': POLICY['source_formula'], 'policy_hash': sha(POLICY_PATH), 'cost_index_factor': FACTOR, 'original_cost_fields': original}
    return result

def repair_native_chain(raw):
    check('currency_repair_id' not in raw, 'CHAIN_CURRENCY_REPAIR_ALREADY_APPLIED')
    result = deepcopy(raw)
    matches = [i for i, r in enumerate(result['component_ledger']) if r['component_id'] == 'LH2_LIQUEFACTION']
    check(len(matches) == 1, 'EXPECTED_ONE_NATIVE_LIQUEFACTION_COMPONENT')
    i = matches[0]
    result['component_ledger'][i] = repair_component(result['component_ledger'][i])
    result['annual_total_cost'] = math.fsum((r['annual_total_reporting_currency_y'] for r in result['component_ledger']))
    result['unit_cost_per_kg_h2'] = result['annual_total_cost'] / result['delivered_h2_kg_y']
    result['currency_repair_id'] = REPAIR_ID
    result['model_id'] = raw['model_id'] + '__' + REPAIR_ID
    return result

class CurrencyRepairedAdapter:

    def __init__(self, max_cache_entries=256):
        self.base = NativeAdapter(max_cache_entries)
        self.dependency_hash = fingerprint({'native_dependencies': self.base.dependency_hash, 'currency_policy': sha(POLICY_PATH), 'repair_code': sha(Path(__file__))})

    def options(self, inputs):
        native = self.base.options(inputs)
        result = deepcopy(native)
        result['native_input_key'] = 'REPAIRED-' + fingerprint({'original_key': native['native_input_key'], 'dependencies': self.dependency_hash})
        result['native_predecessor_input_key'] = native['native_input_key']
        result['dependency_hash'] = self.dependency_hash
        if native['status'] == 'PASS_NATIVE_OPTIONS_ONLY_NOT_FULL_ROUTE_COST':
            result['status'] = 'PASS_REPAIRED_NATIVE_OPTIONS_ONLY_NOT_FULL_ROUTE_COST'
        for option in result['options']:
            if option['status'] == 'cost_method_unresolved':
                continue
            raw = option['native_evidence']
            repaired = repair_native_chain(raw) if inputs.mode == 'LH2_SEA_CHAIN' else deepcopy(raw)
            option['cost_evidence'] = repaired
            option['annual_transport_cost_usd2024_y'] = repaired['annual_total_cost']
            option['option_key'] = result['native_input_key'] + ':' + option['option_id']
            option['currency_repair_applied'] = inputs.mode == 'LH2_SEA_CHAIN'
        return result
