from release_paths import release_root
import hashlib
import json
import math
from pressure_interface_v6 import conditioning_plan
ACCESS = ('CARRIER_ROAD', 'GH2_ROAD', 'GH2_PIPELINE_NEW')
CARRIERS = ('LH2', 'NH3', 'LOHC')
VESSELS = {'LH2': {'BULK_B_FIXED_4200T': 31.0, 'BULK_A_FIXED_8700T': 35.0}, 'NH3': {'SMALL_38000_M3': 30.0, 'MEDIUM_85000_M3': 30.0, 'LARGE_160000_M3': 30.0}, 'LOHC': {'A': 27.78, 'B': 27.78}}

def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()).hexdigest()

def nonnegative(x, name):
    if isinstance(x, bool):
        raise ValueError('INVALID_MASS_PLAN_INPUT:' + name)
    x = float(x)
    if not math.isfinite(x) or x < 0:
        raise ValueError('INVALID_MASS_PLAN_INPUT:' + name)
    return x

def h2_access_recovery(mode, d):
    if mode == 'GH2_ROAD':
        return 0.995 * 0.998
    if mode == 'GH2_PIPELINE_NEW':
        return 0.995 * 0.979 ** (d / 1000)
    raise ValueError('NOT_H2_ACCESS')

def build_mass_plan(*, carrier, origin_access, destination_access, q_net_kg_y, origin_km, sea_km, destination_km, vessel_id):
    if carrier not in CARRIERS or origin_access not in ACCESS or destination_access not in ACCESS:
        raise ValueError('INVALID_CARRIER_ACCESS_PROFILE')
    if vessel_id not in VESSELS[carrier]:
        raise ValueError('INVALID_SOURCE_VESSEL_OPTION')
    q = nonnegative(q_net_kg_y, 'flow')
    od = nonnegative(origin_km, 'origin')
    sd = nonnegative(sea_km, 'sea')
    dd = nonnegative(destination_km, 'destination')
    context = {'carrier': carrier, 'origin_access': origin_access, 'destination_access': destination_access, 'q_net_kg_y': q, 'origin_km': od, 'sea_km': sd, 'destination_km': dd, 'vessel_id': vessel_id}
    if q == 0:
        return {'status': 'INACTIVE_ZERO_FLOW', 'context': context, 'segments': [], 'upstream_h2_kg_y': 0.0, 'net_delivered_h2_kg_y': 0.0, 'active_conversion_count': 0, 'active_recovery_count': 0, 'annual_fixed_cost_required': False, 'formal_cost_certified': False, 'plan_key': fingerprint(context)}
    recovery_location = 'DEMAND' if destination_access == 'CARRIER_ROAD' else 'IMPORT_PORT'
    conversion_location = 'SUPPLY' if origin_access == 'CARRIER_ROAD' else 'EXPORT_PORT'
    recovery_h2_out = q if destination_access == 'CARRIER_ROAD' else q / h2_access_recovery(destination_access, dd)
    if carrier == 'NH3':
        recovered_cargo = recovery_h2_out / 0.1316
        material = 'NH3_KG'
    elif carrier == 'LH2':
        recovered_cargo = recovery_h2_out
        material = 'LH2_KG'
    else:
        recovered_cargo = recovery_h2_out / (0.999 * 0.99)
        material = 'LOADED_DBT_H2_CONTENT_KG'
    road_recovery = 0.95 if carrier in ('NH3', 'LH2') else 1.0
    ship_landed = recovered_cargo / road_recovery if destination_access == 'CARRIER_ROAD' else recovered_cargo
    voyage_recovery = (1 - 0.002) ** (sd / VESSELS[carrier][vessel_id] / 24) if carrier == 'LH2' else 1.0
    if voyage_recovery <= 0:
        raise ValueError('cost_method_unresolved:VOYAGE_RECOVERY_UNDERFLOW')
    ship_loaded = ship_landed / voyage_recovery
    conversion_cargo_out = ship_loaded / road_recovery if origin_access == 'CARRIER_ROAD' else ship_loaded
    if carrier == 'NH3':
        conversion_h2_in = conversion_cargo_out * 0.178
    elif carrier == 'LH2':
        conversion_h2_in = conversion_cargo_out / 0.995
    else:
        conversion_h2_in = conversion_cargo_out / 0.999
    upstream = conversion_h2_in if origin_access == 'CARRIER_ROAD' else conversion_h2_in / h2_access_recovery(origin_access, od)
    rows = []

    def add(key, site_from, site_to, im, iq, om, oq, role):
        row = {'segment_id': key, 'from_site': site_from, 'to_site': site_to, 'input_material': im, 'input_kg_y': iq, 'output_material': om, 'output_kg_y': oq, 'role': role, 'cost_evaluated': False}
        if material == 'LOADED_DBT_H2_CONTENT_KG' and (im == material or om == material):
            row['dbt_carrier_kg_per_loaded_h2_kg'] = 15.3
            row['depleted_dbt_return_required'] = role in ('O_CARRIER_ACCESS', 'SEA', 'D_CARRIER_ACCESS')
        rows.append(row)
    if origin_access != 'CARRIER_ROAD':
        add('O_H2_ACCESS', 'SUPPLY', 'EXPORT_PORT', 'GH2_KG', upstream, 'GH2_KG', conversion_h2_in, 'O_H2_ACCESS')
    add('CONVERSION', conversion_location, conversion_location, 'GH2_KG', conversion_h2_in, material, conversion_cargo_out, 'CONVERSION')
    if origin_access == 'CARRIER_ROAD':
        add('O_CARRIER_ACCESS', 'SUPPLY', 'EXPORT_PORT', material, conversion_cargo_out, material, ship_loaded, 'O_CARRIER_ACCESS')
    add('SEA', 'EXPORT_PORT', 'IMPORT_PORT', material, ship_loaded, material, ship_landed, 'SEA')
    if destination_access == 'CARRIER_ROAD':
        add('D_CARRIER_ACCESS', 'IMPORT_PORT', 'DEMAND', material, ship_landed, material, recovered_cargo, 'D_CARRIER_ACCESS')
    add('RECOVERY', recovery_location, recovery_location, material, recovered_cargo, 'GH2_KG', recovery_h2_out, 'RECOVERY')
    if destination_access != 'CARRIER_ROAD':
        add('D_H2_ACCESS', 'IMPORT_PORT', 'DEMAND', 'GH2_KG', recovery_h2_out, 'GH2_KG', q, 'D_H2_ACCESS')
    for left, right in zip(rows, rows[1:]):
        if (left['to_site'], left['output_material'], left['output_kg_y']) != (right['from_site'], right['input_material'], right['input_kg_y']):
            raise ValueError('ADJACENT_SEGMENT_FLOW_OR_LOCATION_FAIL')
    if not math.isfinite(upstream) or upstream < q:
        raise ValueError('INVALID_UPSTREAM_MASS')
    bundle = {'LH2': 'ONE_FIXED_TWO_PORT_TERMINAL_PER_VESSEL_CASE; REPLACE_ONLY_PROCESS_ROWS_FOR_ACCESS_MASS; NO_OLD_THREE_DAY_SHELL', 'NH3': 'ONE_ORIGIN_1_1_CARGO_STORAGE_AND_TWO_PORT_INFRASTRUCTURE; CRACKER_CONTAINS_DESTINATION_STORAGE; OFF_PORT_STORAGE_ALLOCATION_REQUIRES_COST_CONTRACT', 'LOHC': 'ONE_CLOSED_DBT_CIRCULATION_SYSTEM; ADD_LAND_LEG_CARRIER_INVENTORY_WITHOUT_DUPLICATING_PROCESS_OR_MARINE_INVENTORY'}[carrier]
    result = {'status': 'MASS_LOCATION_PLAN_ONLY_COST_AND_PRESSURE_NOT_CERTIFIED', 'context': context, 'segments': rows, 'upstream_h2_kg_y': upstream, 'net_delivered_h2_kg_y': q, 'chain_recovery': q / upstream, 'active_conversion_count': 1, 'active_recovery_count': 1, 'formal_cost_certified': False, 'conversion_location': conversion_location, 'recovery_location': recovery_location, 'sea_load_kg_y': ship_loaded, 'sea_land_kg_y': ship_landed, 'sea_material': material, 'voyage_recovery': voyage_recovery, 'source_bundle_assembly_obligation': bundle, 'complete_chain_total_addition_permitted': False, 'final_pressure_contract': 'REQUIRED_NOT_ASSUMED'}
    result['plan_key'] = fingerprint(result)
    return result

def build_conditioned_mass_plan(*, final_process_pressure, conditioning_compressor, **kwargs):
    final_q = nonnegative(kwargs['q_net_kg_y'], 'final_delivery')
    condition = conditioning_plan(final_q, final_process_pressure, conditioning_compressor)
    if condition['status'] == 'cost_method_unresolved':
        return {'status': 'cost_method_unresolved', 'reason': condition['reason'], 'conditioning': condition, 'formal_cost_certified': False}
    inputs = dict(kwargs, q_net_kg_y=condition['input_h2_kg_y'])
    core = build_mass_plan(**inputs)
    rows = core['segments']
    if final_q and condition['compression_required']:
        rows = rows + [{'segment_id': 'FINAL_GATE_CONDITIONING', 'from_site': 'DEMAND', 'to_site': 'DEMAND', 'input_material': 'GH2_KG', 'input_kg_y': condition['input_h2_kg_y'], 'output_material': 'GH2_KG', 'output_kg_y': final_q, 'role': 'FINAL_GATE_CONDITIONING', 'cost_evaluated': False}]
    result = dict(core, segments=rows, net_delivered_h2_kg_y=final_q, chain_recovery=final_q / core['upstream_h2_kg_y'] if final_q else 1.0, final_gate_conditioning=condition, final_pressure_contract='30_BAR_ABSOLUTE_FINAL_MASS_INTERFACE_ONLY', interior_pressure_interfaces_certified=False)
    result['context'] = dict(core['context'], q_net_kg_y=final_q, pre_conditioning_net_h2_kg_y=condition['input_h2_kg_y'])
    result['pressure_input_contract'] = {'outlet': final_process_pressure, 'compressor': conditioning_compressor}
    result.pop('plan_key', None)
    result['plan_key'] = fingerprint(result)
    return result
