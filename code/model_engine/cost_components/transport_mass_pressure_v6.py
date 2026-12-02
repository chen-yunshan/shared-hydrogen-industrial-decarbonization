from release_paths import release_root
from dataclasses import dataclass, asdict
import math
ATM_TO_BAR = 1.01325
GH2_COMPRESSION_RECOVERY = 0.995
GH2_RECEIVER_RECOVERY = 0.998
GH2_USABLE_PAYLOAD_FRACTION = 0.8302633113
GH2_NET_TRAILER_PAYLOAD_KG = 795.5021201
LH2_LIQUEFACTION_RECOVERY = 0.995
LH2_USABLE_TANK_FRACTION = 0.95
LH2_UNLOADING_RECOVERY = 0.95
LH2_TANK_RATED_PAYLOAD_KG = 3300.0

def number(x, name, positive=False):
    x = float(x)
    if not math.isfinite(x) or x < 0 or (positive and x == 0):
        raise ValueError('INVALID_PHYSICAL_INPUT:' + name)
    return x

def pressure_bar_absolute(value, unit):
    value = number(value, 'absolute_pressure', True)
    if unit == 'bar_abs':
        return value
    if unit == 'atm_abs':
        return value * ATM_TO_BAR
    raise ValueError('PRESSURE_UNIT_MUST_BE_EXPLICIT_ABSOLUTE_BAR_OR_ATM')

def compression_energy(pin, pout, pin_unit='bar_abs', pout_unit='atm_abs'):
    inlet = pressure_bar_absolute(pin, pin_unit)
    outlet = pressure_bar_absolute(pout, pout_unit)
    if outlet <= inlet:
        return {'kwh_per_kg': 0.0, 'stages': 0, 'inlet_bar_abs': inlet, 'outlet_bar_abs': outlet}
    k = 1.41
    stages = math.ceil(math.log(outlet / inlet) / math.log(2.1))
    ratio = (outlet / inlet) ** (1 / stages)
    energy = stages * k / (k - 1) * (8.314 / 0.0020158) * 298.15 * (ratio ** ((k - 1) / k) - 1) / 0.88 / 3600000.0 * 1.1
    return {'kwh_per_kg': energy, 'stages': stages, 'inlet_bar_abs': inlet, 'outlet_bar_abs': outlet}

@dataclass(frozen=True)
class MassStage:
    stage_id: str
    input_h2_kg_y: float
    output_h2_kg_y: float

    @property
    def loss_h2_kg_y(self):
        return self.input_h2_kg_y - self.output_h2_kg_y

def mass_result(mode, q, stages, inventory, pressure=None):
    for left, right in zip(stages, stages[1:]):
        if left.output_h2_kg_y != right.input_h2_kg_y:
            raise ValueError('ADJACENT_MASS_FLOW_NOT_CLOSED')
    upstream = stages[0].input_h2_kg_y if stages else 0.0
    return {'mode': mode, 'delivered_kg_y': q, 'upstream_h2_kg_y': upstream, 'recovery': q / upstream if upstream else 1.0, 'annual_true_loss_kg_y': upstream - q, 'mass_ledger': [dict(asdict(s), true_loss_h2_kg_y=s.loss_h2_kg_y) for s in stages], 'working_inventory': inventory, 'compression_pressure': pressure, 'cost_status': 'NOT_EVALUATED_REQUIRES_COMPLETE_COST_ASSEMBLY'}

def fleet_count(trips, km, speed, loading_h, unloading_h, availability=0.98):
    if trips == 0:
        return 0
    return math.ceil(trips * (2 * km / speed + loading_h + unloading_h) / (availability * 8760))

def gh2_road_mass(q, road_km, inlet_bar_abs=30.0):
    q = number(q, 'net_delivery')
    d = number(road_km, 'distance')
    pressure = compression_energy(inlet_bar_abs, 350.0)
    at_receiver = q / GH2_RECEIVER_RECOVERY
    upstream = at_receiver / GH2_COMPRESSION_RECOVERY
    trips = at_receiver / GH2_NET_TRAILER_PAYLOAD_KG
    fleet = fleet_count(trips, d, 65, 3, 1.5)
    residual = GH2_NET_TRAILER_PAYLOAD_KG * (1 / GH2_USABLE_PAYLOAD_FRACTION - 1)
    inventory = {'annual_roundtrips': trips, 'fleet_count': fleet, 'net_discharge_payload_kg': GH2_NET_TRAILER_PAYLOAD_KG, 'returned_residual_kg_per_vehicle': residual, 'initial_working_inventory_kg': fleet * residual, 'initial_inventory_is_not_annual_consumption': True, 'inventory_financing_rule_status': 'PENDING_COMPONENT_COST_BOUNDARY_NOT_ASSUMED_ZERO'}
    stages = [MassStage('SOURCE_COMPRESSION', upstream, at_receiver), MassStage('TUBE_TRAILER_NO_RECURRENT_HEEL_LOSS', at_receiver, at_receiver), MassStage('INDUSTRIAL_RECEIVER', at_receiver, q)] if q else []
    return mass_result('GH2_ROAD', q, stages, inventory, pressure)

def lh2_road_mass(q, road_km):
    q = number(q, 'net_delivery')
    d = number(road_km, 'distance')
    liquid_departure = q / LH2_UNLOADING_RECOVERY
    upstream = liquid_departure / LH2_LIQUEFACTION_RECOVERY
    unloadable = LH2_TANK_RATED_PAYLOAD_KG * LH2_USABLE_TANK_FRACTION
    net_payload = unloadable * LH2_UNLOADING_RECOVERY
    trips = q / net_payload
    fleet = fleet_count(trips, d, 65, 3, 3.5)
    residual = LH2_TANK_RATED_PAYLOAD_KG * (1 - LH2_USABLE_TANK_FRACTION)
    inventory = {'annual_roundtrips': trips, 'fleet_count': fleet, 'unloadable_payload_before_real_loss_kg': unloadable, 'net_discharge_payload_kg': net_payload, 'returned_cold_heel_kg_per_vehicle': residual, 'initial_working_inventory_kg': fleet * residual, 'initial_inventory_is_not_annual_consumption': True, 'inventory_financing_rule_status': 'PENDING_COMPONENT_COST_BOUNDARY_NOT_ASSUMED_ZERO'}
    stages = [MassStage('LIQUEFACTION', upstream, liquid_departure), MassStage('TANKER_AND_REAL_UNLOAD', liquid_departure, q), MassStage('INDUSTRIAL_VAPORIZATION', q, q)] if q else []
    return mass_result('LH2_ROAD', q, stages, inventory)
