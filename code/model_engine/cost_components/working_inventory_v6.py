from release_paths import release_root
import hashlib
import json
import math
from pathlib import Path
HERE = Path(__file__).resolve().parent
POLICY_PATH = HERE / 'working_inventory_policy.json'
POLICY = json.loads(POLICY_PATH.read_text())
POLICY_SHA = hashlib.sha256(POLICY_PATH.read_bytes()).hexdigest()
CODE_SHA = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()

def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()).hexdigest()

def value(x, name):
    if isinstance(x, bool):
        raise ValueError('INVALID_INVENTORY_INPUT:' + name)
    x = float(x)
    if not math.isfinite(x) or x < 0:
        raise ValueError('INVALID_INVENTORY_INPUT:' + name)
    return x

def hash_required(x):
    if not isinstance(x, str) or len(x) != 64 or any((c not in '0123456789abcdef' for c in x)):
        raise ValueError('INVENTORY_SOURCE_HASH_REQUIRED')
    return x

def finance_inventory(*, inventory_kind, retained_inventory_kg, plant_gate_lcoh_usd2024_kg, production_contract_sha256, startup_stages):
    if inventory_kind not in POLICY['scope']:
        raise ValueError('INVENTORY_SCOPE_NOT_APPROVED')
    if POLICY['real_wacc'] != 0.076 or POLICY['terminal_recovery_fraction'] != 1:
        raise ValueError('INVENTORY_FINANCE_POLICY_CHANGED')
    stock = value(retained_inventory_kg, 'stock')
    cp = value(plant_gate_lcoh_usd2024_kg, 'plant_gate_lcoh')
    hash_required(production_contract_sha256)
    if stock == 0:
        if startup_stages:
            raise ValueError('INACTIVE_INVENTORY_HAS_PROCESSING_STAGES')
    elif not startup_stages:
        raise ValueError('INITIAL_FILLING_COST_BOUNDARY_MISSING')
    rows = []
    ids = set()
    previous_out = None
    for original in startup_stages:
        row = dict(original)
        required = {'stage_id', 'input_h2_kg', 'output_h2_kg', 'electricity_kwh', 'electricity_usd2024_kwh', 'process_formula_sha256', 'power_contract_sha256', 'equipment_already_in_annual_chain'}
        if set(row) != required:
            raise ValueError('STARTUP_PROCESSING_SCHEMA_FAIL')
        name = row['stage_id']
        if not isinstance(name, str) or not name or name in ids:
            raise ValueError('STARTUP_STAGE_KEY_FAIL')
        ids.add(name)
        for key in ('input_h2_kg', 'output_h2_kg', 'electricity_kwh', 'electricity_usd2024_kwh'):
            row[key] = value(row[key], key)
        if row['input_h2_kg'] < row['output_h2_kg']:
            raise ValueError('STARTUP_MASS_CREATION')
        if previous_out is not None and previous_out != row['input_h2_kg']:
            raise ValueError('STARTUP_ADJACENT_MASS_MISMATCH')
        previous_out = row['output_h2_kg']
        if row['equipment_already_in_annual_chain'] is not True:
            raise ValueError('INITIAL_ASSET_COST_BOUNDARY_UNRESOLVED')
        hash_required(row['process_formula_sha256'])
        hash_required(row['power_contract_sha256'])
        row['initial_utility_cost_usd2024'] = row['electricity_kwh'] * row['electricity_usd2024_kwh']
        rows.append(row)
    if stock and previous_out != stock:
        raise ValueError('STARTUP_INVENTORY_FINAL_MASS_MISMATCH')
    initial_upstream = rows[0]['input_h2_kg'] if rows else 0.0
    initial_production = initial_upstream * cp
    initial_utilities = math.fsum((row['initial_utility_cost_usd2024'] for row in rows))
    initial_value = initial_production + initial_utilities
    result = {'policy_id': POLICY['policy_id'], 'policy_sha256': POLICY_SHA, 'code_sha256': CODE_SHA, 'classification': POLICY['classification'], 'inventory_kind': inventory_kind, 'retained_inventory_kg': stock, 'initial_upstream_h2_kg': initial_upstream, 'initial_processing_loss_h2_kg': initial_upstream - stock, 'initial_production_value_usd2024': initial_production, 'initial_processing_utilities_usd2024': initial_utilities, 'initial_inventory_value_usd2024': initial_value, 'annual_inventory_carrying_usd2024_y': initial_value * POLICY['real_wacc'], 'terminal_recovery_value_usd2024': initial_value, 'added_annual_hydrogen_consumption_kg_y': 0.0, 'added_initial_equipment_capex_usd2024': 0.0, 'production_contract_sha256': production_contract_sha256, 'plant_gate_lcoh_usd2024_kg': cp, 'startup_processing_ledger': rows, 'status': 'EVALUATED_RETURN_INVENTORY_NOT_COMPLETE_TRANSPORT_CHAIN'}
    result['inventory_cost_key'] = fingerprint(result)
    return result
