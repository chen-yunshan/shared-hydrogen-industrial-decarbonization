from release_paths import release_root
import hashlib
import json
import math
from pathlib import Path
from gas_terminal_capex_v6 import installed_equipment, SOURCE_SHA256
from transport_fee_basis_v6 import operating_ledger, annualize_equipment
HERE = Path(__file__).resolve().parent
POLICY = HERE / 'gh2_terminal_topology_policy.json'
A = (0.0588846, -0.06136111, -0.002650473, 0.002731125, 0.001802374, -0.001150707, 9.588528e-05, -1.10904e-07, 1.264403e-10)
B = (1.325, 1.87, 2.5, 2.8, 2.938, 3.14, 3.37, 3.75, 4.0)
C = (1.0, 1.0, 2.0, 2.0, 2.42, 2.63, 3.0, 4.0, 5.0)
USD = 1.071873

def positive(x, name, zero=False):
    if isinstance(x, bool):
        raise ValueError('INVALID:' + name)
    x = float(x)
    if not math.isfinite(x) or x < 0 or (not zero and x == 0):
        raise ValueError('INVALID:' + name)
    return x

def source_z(deg_c, atm):
    t = positive(deg_c + 273, 'source_temperature_k')
    p = positive(atm, 'pressure_atm', True) * 0.101325
    if not (200 <= t <= 1000 and p <= 200):
        raise ValueError('cost_method_unresolved:SOURCE_DENSITY_FORMULA_DOMAIN')
    return 1 + sum((a * (100 / t) ** b * p ** c for a, b, c in zip(A, B, C)))

def logmean(a, b):
    a = positive(a, 'logmean_a')
    b = positive(b, 'logmean_b')
    return a if a == b else (a - b) / math.log(a / b)

def work_kwh_kg(pin, pout, stages, zmean):
    if pout <= pin:
        return 0.0
    k = 1.41
    return zmean * (8.3144 / 2.0158) * 298.15 * stages * k / (k - 1) * ((pout / pin) ** ((k - 1) / (stages * k)) - 1) / (0.75 * 3600)

def motor_efficiency(shaft_kw):
    if shaft_kw <= 0:
        return 1.0
    x = math.log(shaft_kw)
    eta = 8e-05 * x ** 4 - 0.0015 * x ** 3 + 0.0061 * x ** 2 + 0.0311 * x + 0.7617
    if not 0 < eta <= 1:
        raise ValueError('cost_method_unresolved:SOURCE_MOTOR_EFFICIENCY_DOMAIN')
    return eta

def dispatch(out_to_trailer_kg_y, source_pressure_bar_abs, electricity_usd2024_kwh):
    q = positive(out_to_trailer_kg_y, 'dispatch_flow', True)
    pin = positive(source_pressure_bar_abs, 'source_bar') / 1.01325
    price = positive(electricity_usd2024_kwh, 'electricity', True)
    context = {'q': q, 'source_pressure_bar_abs': source_pressure_bar_abs, 'electricity': price, 'source_sha256': SOURCE_SHA256, 'policy_sha256': hashlib.sha256(POLICY.read_bytes()).hexdigest(), 'files': {n: hashlib.sha256((HERE / n).read_bytes()).hexdigest() for n in ('gh2_dispatch_v6.py', 'gas_terminal_capex_v6.py', 'transport_fee_basis_v6.py')}}
    base = {'context': context, 'formal_route_certified': False, 'receiver_and_vehicles_included': False, 'fixed_storage_hydrogen_inventory_financing_included': False}
    if not q:
        return dict(base, status='INACTIVE_ZERO_FLOW', input_h2_kg_y=0.0, output_h2_kg_y=0.0, annual_cost_usd2024_y=0.0, capital_ledger=[], mass_ledger=[])
    pmax, pmin, header = (400.0, 200.0, 357.0)
    storage_active = pin < pmax
    after_storage = q / 0.995
    upstream = after_storage / 0.995 if storage_active else after_storage
    zmax = source_z(25, pmax)
    zmin = source_z(25, pmin)
    fraction = 1 - pmin / zmin / (pmax / zmax)
    gross_cylinder = 20.346155417042638
    usable_cylinder = gross_cylinder * fraction
    buffer_required = after_storage / 365 * 0.25
    cylinders = math.ceil(buffer_required / usable_cylinder)
    trips = q / 795.5021201
    fills = math.ceil(trips / 365)
    loading_hours = 10.0
    bays = math.ceil(fills * (loading_hours + 1.5) / 24)
    loading_flow_kg_h = bays * 795.5021201 / loading_hours / 0.995
    meanp = logmean(pmax, pmin)
    loading_z = logmean(source_z(25, header), zmin)
    loading_stages = math.ceil(math.log(header / pmin) / math.log(2.1))
    load_design_specific = work_kwh_kg(pmin, header, loading_stages, loading_z)
    load_operating_specific = work_kwh_kg(meanp, header, loading_stages, loading_z)
    load_shaft_total = loading_flow_kg_h * load_design_specific
    load_units = max(1, math.ceil(loading_flow_kg_h / 85), math.ceil(load_shaft_total / 100))
    load_shaft_unit = load_shaft_total / load_units
    load_motor_eta = motor_efficiency(load_shaft_unit)
    load_energy = after_storage * load_operating_specific / load_motor_eta
    if storage_active:
        storage_z = logmean(zmax, source_z(25, pin))
        storage_stages = math.ceil(math.log(pmax / pin) / math.log(2.1))
        storage_design_specific = work_kwh_kg(pin, pmax, storage_stages, storage_z)
        storage_operating_specific = work_kwh_kg(pin, meanp, storage_stages, storage_z)
        storage_flow = upstream / 8760
        storage_total_shaft = storage_flow * storage_design_specific
        storage_units = max(1, math.ceil(storage_flow / 50), math.ceil(storage_total_shaft / 100))
        storage_shaft = storage_total_shaft / storage_units
        storage_motor_eta = motor_efficiency(storage_shaft)
        storage_energy = upstream * storage_operating_specific / storage_motor_eta
    else:
        storage_stages = storage_units = 0
        storage_shaft = storage_energy = storage_design_specific = 0.0
        storage_motor_eta = 1.0
    lc = installed_equipment(compressor_unit_power_kw=load_shaft_unit, operating_compressors=load_units, backup_compressors=1, storage_cylinders=0, cylinder_gross_h2_kg=0)
    sc = installed_equipment(compressor_unit_power_kw=storage_shaft, operating_compressors=storage_units, backup_compressors=int(storage_active), storage_cylinders=cylinders, cylinder_gross_h2_kg=gross_cylinder)
    comp = lc['compressor_installed_usd2022'] + sc['compressor_installed_usd2022']
    storage = sc['storage_installed_usd2022']
    width = math.ceil(bays / 2) * 5 + 30
    stacks = math.ceil(cylinders / 6)
    rows = math.ceil((46 + 0.406 * stacks + (stacks - 1) * 0.3) / width)
    length = 44 + 15 + (15 + (rows * 9.144 + (rows - 1) * 4.3) + 15) + 23 + 15
    land = width * length * 12.35
    flow_loading = loading_flow_kg_h / 3600 / 2.0158 * 8314.4 * 298.15 * zmin / (pmin * 101325)
    flow_storage = (upstream / 8760 if storage_active else 0) / 3600 / 2.0158 * 8314.4 * 298.15 * zmax / (pmax * 101325)
    diameter = max(math.sqrt(flow_loading / 20 * 4 / math.pi), math.sqrt(flow_storage / 20 * 4 / math.pi))
    piping = (195.81 + 2179 * diameter) * (15 + (rows - 1) * 4.3 + 15 + 44 + 15 + 5 * bays)
    plumbing = 20454.178984144048 * bays
    buildings = 370029.2069197933
    scale = 152304.57973146954
    other = storage + piping + plumbing + buildings + scale
    installed = comp + other
    total = comp * 1.12 + other * 1.4 + land
    capital = [{'asset_id': 'COMPRESSORS_WITH_ALLOCATED_OWNER_COST', 'capex_usd2024': comp * 1.12 * USD, 'life_years': 15}, {'asset_id': 'STORAGE_BALANCE_LAND_WITH_ALLOCATED_INDIRECT_COST', 'capex_usd2024': (other * 1.4 + land) * USD, 'life_years': 30}]
    annuity = annualize_equipment(capital)['annual_capital_usd2024_y']
    labor = 17520 * (upstream / 365 / 100000) ** 0.25 * 35.1055535603513
    om = operating_ledger('GH2_TERMINAL', total, installed, labor, compressor_installed_usd2022=comp)
    energy = load_energy + storage_energy
    result = dict(base, status='EVALUATED_DISPATCH_EQUIPMENT_AND_OPERATION_ONLY_INVENTORY_AND_RECEIVER_PENDING', input_h2_kg_y=upstream, output_h2_kg_y=q, dispatch_recovery=q / upstream, mass_ledger=[{'id': 'STORAGE_COMPRESSION', 'input': upstream, 'output': after_storage}, {'id': 'TRUCK_LOADING_COMPRESSION', 'input': after_storage, 'output': q}], storage_usable_fraction=fraction, storage_cylinders=cylinders, buffer_required_kg=buffer_required, buffer_installed_usable_kg=cylinders * usable_cylinder, storage_gross_kg=cylinders * gross_cylinder, storage_cushion_kg=cylinders * (gross_cylinder - usable_cylinder), loading_connected_hours=loading_hours, loading_bays=bays, piping_design={'loading_volume_m3_s': flow_loading, 'storage_volume_m3_s': flow_storage, 'internal_diameter_m': diameter, 'design_velocity_m_s': 20.0}, pressure={'source_atm': pin, 'storage_max_atm': pmax, 'storage_min_atm': pmin, 'loading_header_atm': header, 'mean_storage_atm': meanp, 'trailer_atm': 350.0}, loading={'operating_units': load_units, 'backup_units': 1, 'shaft_kw_per_unit': load_shaft_unit, 'motor_nameplate_kw_per_unit': load_shaft_unit / load_motor_eta * 1.1, 'annual_kwh': load_energy, 'design_shaft_kwh_kg': load_design_specific, 'operating_shaft_kwh_kg': load_operating_specific, 'design_flow_kg_h': loading_flow_kg_h}, storage_compression={'operating_units': storage_units, 'backup_units': int(storage_active), 'shaft_kw_per_unit': storage_shaft, 'motor_nameplate_kw_per_unit': storage_shaft / storage_motor_eta * 1.1, 'annual_kwh': storage_energy, 'design_shaft_kwh_kg': storage_design_specific}, capital_ledger=capital, installed_costs_usd2022={'compressors': comp, 'storage': storage, 'piping': piping, 'bay_plumbing': plumbing, 'buildings': buildings, 'truck_scale': scale}, land_usd2022=land, total_investment_usd2024=total * USD, operating_fees=om, annual_electricity_kwh=energy, annual_cost_usd2024_y=math.fsum([annuity, om['annual_operating_cost_usd2024_y'], energy * price]))
    result['input_key'] = hashlib.sha256(json.dumps(context, sort_keys=True, allow_nan=False).encode()).hexdigest()
    return result
