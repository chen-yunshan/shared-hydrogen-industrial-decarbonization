from release_paths import release_root
from dataclasses import asdict
import hashlib
import importlib.util
from pathlib import Path
import sys
from transport_mass_pressure_v6 import number
HERE = Path(__file__).resolve().parent
ROOT = release_root()
SOURCE = ROOT / 'code/model_engine/native/transport_parameters/transport_cost_evaluator.py'
SOURCE_SHA = 'd287e76bf970725974a9d6b0a764e4cc8e88820aa28598da7fd88b5e419d163a'

def load_kernel():
    name = 'v6_readonly_road_vehicle_kernel'
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, SOURCE)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    old = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = old
    return module

class VehicleCosts:

    def __init__(self):
        self.raw = load_kernel()

    def evaluate(self, mode, annual_vehicle_output_kg_y, one_way_km, diesel_usd2024_l):
        q = number(annual_vehicle_output_kg_y, 'vehicle_output')
        d = number(one_way_km, 'distance')
        diesel = number(diesel_usd2024_l, 'diesel_price')
        if mode == 'GH2_ROAD':
            payload = 795.5021201
            recovery = 1.0
            args = (payload, 1.0, 65, 3, 1.5, 162953.9335, 873380.9658, self.raw.USD2022_TO_USD2024, diesel, 25.0, 0.063 + 0.07 + 0.05)
            returned_per_vehicle = payload * (1 / 0.8302633113 - 1)
        elif mode == 'LH2_ROAD':
            payload = 3300 * 0.95 * 0.95
            recovery = 0.95
            args = (payload, 1 / 0.95, 65, 3, 3.5, 115000, 630000, self.raw.EUR2020_TO_USD2024, diesel, 26.07075461, 0.06 + 0.07 + 0.05)
            returned_per_vehicle = 3300 * (1 - 0.95)
        else:
            raise ValueError('UNREGISTERED_VEHICLE_MODE')
        row = asdict(self.raw._truck(mode + '_VEHICLE_ONLY', 'HASH_LOCKED_PREDECESSOR_VEHICLE_KERNEL;V6_PAYLOAD_MASS_REPAIR', q, d, *args))
        row['input_flow_kg_y'] = q / recovery
        row['recovery'] = recovery if q else 1.0
        return {'status': 'INACTIVE_ZERO_FLOW' if q == 0 else 'EVALUATED_VEHICLE_COMPONENT_ONLY', 'mode': mode, 'component': row, 'net_vehicle_payload_kg': payload, 'actual_vehicle_recovery': recovery, 'annual_roundtrips': q / payload, 'returned_inventory_kg': row['equipment_count'] * returned_per_vehicle, 'inventory_is_annual_loss': False, 'inventory_financing_included': False, 'terminal_and_process_costs_included': False, 'full_chain_certified': False, 'source_sha256': SOURCE_SHA, 'component_input_semantics': 'POST_VEHICLE_LOSS_BEFORE_SEPARATE_GH2_RECEIVER_IF_ANY'}
