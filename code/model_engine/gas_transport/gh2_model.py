from release_paths import release_root
import hashlib
import json
import math
from pathlib import Path
HERE = Path(__file__).resolve().parent
POLICY = json.loads((HERE / 'policy.json').read_text())
MODEL = POLICY['model_id']

def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def digest(v):
    return hashlib.sha256(json.dumps(v, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()).hexdigest()

def crf(r, n):
    return r / -math.expm1(-n * math.log1p(r))

def logmean(a, b):
    return a if a == b else (a - b) / math.log(a / b)

def required_hash(h):
    if not isinstance(h, str) or len(h) != 64 or any((c not in '0123456789abcdef' for c in h)):
        raise ValueError('SHA256_REQUIRED')

def number(x, name):
    if isinstance(x, bool) or not isinstance(x, (int, float)) or (not math.isfinite(x)) or (x < 0):
        raise ValueError('INVALID_' + name)
    return float(x)

def zfactor(pressure_bar, temperature_k=313.15):
    if not 200 <= temperature_k <= 1000 or not 0 < pressure_bar <= 2000:
        raise ValueError('Z_CORRELATION_DOMAIN')
    a = (0.0588846, -0.06136111, -0.002650473, 0.002731125, 0.001802374, -0.001150707, 9.588528e-05, -1.10904e-07, 1.264403e-10)
    b = (1.325, 1.87, 2.5, 2.8, 2.938, 3.14, 3.37, 3.75, 4.0)
    c = (1.0, 1.0, 2.0, 2.0, 2.42, 2.63, 3.0, 4.0, 5.0)
    return 1 + sum((ai * (100 / temperature_k) ** bi * (pressure_bar * 0.1) ** ci for ai, bi, ci in zip(a, b, c)))

def work(pin, pout):
    if pout <= pin:
        return dict(kwh_kg=0.0, stages=0)
    n = math.ceil(math.log(pout / pin) / math.log(POLICY['max_stage_pressure_ratio']))
    z = logmean(zfactor(pin), zfactor(pout))
    g = 1.41
    specific = z * 8.3145 / 2.016 * POLICY['temperature_k'] * n * g / (g - 1) * ((pout / pin) ** ((g - 1) / (n * g)) - 1) / 0.75 / 3600
    return dict(kwh_kg=specific, stages=n)

def compressor_capex_eur(flow_kg_h, pin, pout):
    if pout <= pin:
        return 0.0
    f = (flow_kg_h / 50) ** 0.66
    return 1000 * (100 * f + 300 * f * (pout / pin / (200 / 30)) ** 0.25 * (pout / 200) ** 0.25)

def payload():
    pmax = POLICY['max_pressure_bar_abs']
    pref = POLICY['source_reference_residual_bar_abs']
    pres = POLICY['study_residual_bar_abs']
    coefficient = POLICY['source_reference_usable_payload_kg'] / (pmax / zfactor(pmax) - pref / zfactor(pref))
    gross = coefficient * pmax / zfactor(pmax)
    heel = coefficient * pres / zfactor(pres)
    return dict(gross_kg=gross, heel_kg=heel, usable_kg=gross - heel, volume_m3=coefficient * 8.3145 * POLICY['temperature_k'] / (2.016 * 100))

class GasRoadAssembly:

    def __init__(self):
        self.dependencies = {n: sha(HERE / n) for n in ('gh2_model.py', 'policy.json')}
        self.dependencies['model_id'] = MODEL

    def evaluate(self, *, net_h2_kg_y, road_km, source_pressure_bar_abs, origin_electricity_usd2024_kwh, destination_electricity_usd2024_kwh, diesel_usd2024_l, plant_gate_lcoh_usd2024_kg, production_contract_sha256, origin_power_contract_sha256, destination_power_contract_sha256, route_identity_sha256):
        names = ('net_h2_kg_y', 'road_km', 'source_pressure_bar_abs', 'origin_electricity_usd2024_kwh', 'destination_electricity_usd2024_kwh', 'diesel_usd2024_l', 'plant_gate_lcoh_usd2024_kg')
        values = (net_h2_kg_y, road_km, source_pressure_bar_abs, origin_electricity_usd2024_kwh, destination_electricity_usd2024_kwh, diesel_usd2024_l, plant_gate_lcoh_usd2024_kg)
        v = {k: number(x, k) for k, x in zip(names, values)}
        q, d, pin, pe, pd, diesel, cp = [v[k] for k in names]
        if not 0 < pin <= 2000:
            raise ValueError('SOURCE_PRESSURE_DOMAIN')
        hashes = dict(production=production_contract_sha256, origin_power=origin_power_contract_sha256, destination_power=destination_power_contract_sha256, route=route_identity_sha256)
        for h in hashes.values():
            required_hash(h)
        context = dict(inputs=v, contracts=hashes, dependencies=self.dependencies)
        base = dict(schema='GH2_VTT_INDUSTRIAL_RESULT_1', model_id=MODEL, mode='GH2_ROAD', input_key=digest(context), context=context, net_h2_kg_y=q, formal_global_candidate_certified=False, old_LCM_or_cost_cache_used=False, demand_gate_bar_abs=30.0, classification=POLICY['classification'])
        if not q:
            return dict(base, status='INACTIVE_ZERO_FLOW', upstream_h2_kg_y=0.0, chain_recovery=1.0, annual_transport_usd2024_y=0.0, transport_unit_usd2024_kg=0.0, complete_delivery_unit_usd2024_kg=0.0, component_ledger=[], mass_ledger=[])
        p = POLICY
        cap = payload()
        u = cap['usable_kg']
        h = p['calendar_hours_y']
        avail = p['truck_and_loading_bay_availability']
        receiver_in = q / (1 - p['receiver_loss_fraction'])
        active = pin < p['max_pressure_bar_abs']
        upstream = receiver_in / (1 - p['compression_loss_fraction']) if active else receiver_in
        trips = receiver_in / u
        driving_h = 2 * d / p['speed_km_h']
        cycle = driving_h + p['handling_hours_per_roundtrip']
        ntruck = math.ceil(trips * cycle / (h * avail))
        nsource = ntruck
        nreceiver = max(ntruck, math.ceil(receiver_in / (h / 24) * p['receiver_nominal_storage_days'] / u))
        ntrailer = nsource + ntruck + nreceiver
        source_fill_hours = nsource * h * avail - trips * p['source_swap_hours_per_trip']
        if source_fill_hours <= 0:
            raise ValueError('SOURCE_BAY_OCCUPANCY_INFEASIBLE')
        fill_kg_h_per_bay = upstream / source_fill_hours
        design_flow = fill_kg_h_per_bay * nsource
        fill_h = upstream / trips / fill_kg_h_per_bay
        nm = math.ceil(design_flow / p['module_max_compressor_kg_h'])
        module_flow = design_flow / nm
        pmean = logmean(p['max_pressure_bar_abs'], min(p['max_pressure_bar_abs'], max(pin, p['study_residual_bar_abs'])))
        energy = work(pin, pmean)
        peak = work(pin, p['max_pressure_bar_abs'])
        annual_compression_kwh = upstream * energy['kwh_kg']
        peak_kw = design_flow * peak['kwh_kg']
        fx = p['usd2024_per_eur_reference']
        rate = p['real_wacc']
        compcap = nm * compressor_capex_eur(module_flow, pin, p['max_pressure_bar_abs']) * fx
        sitecap = nm * 1000000 * math.sqrt(max(75, module_flow) / 300) * fx
        annual_km = trips * 2 * d
        tractor_life = min(p['tractor_max_life_y'], p['tractor_life_km'] / (annual_km / ntruck)) if d else p['tractor_max_life_y']
        tcap = ntruck * p['tractor_eur_reference'] * fx
        trailcap = ntrailer * p['trailer_eur_reference'] * fx
        heel = ntrailer * cap['heel_kg']
        iw = work(pin, p['study_residual_bar_abs'])
        initial_in = heel / (1 - p['compression_loss_fraction']) if pin < p['study_residual_bar_abs'] else heel
        inventory_value = initial_in * cp + initial_in * iw['kwh_kg'] * pe
        ledger = []

        def row(name, capital=0.0, life=15.0, fixed_fraction=0.0, electricity=0.0, fuel=0.0, labour=0.0, variable=0.0, finance=0.0):
            capital_annual = capital * crf(rate, life) if capital else 0.0
            costs = dict(capital=capital_annual, fixed_om=capital * fixed_fraction, electricity=electricity, fuel=fuel, labour=labour, variable_om=variable, inventory_finance=finance)
            ledger.append(dict(id=name, cost=math.fsum(costs.values()), capex_usd2024=capital, life_years=life, annual_cost_components=costs))
        row('VTT_SOURCE_COMPRESSION', compcap, 15, 0.04, electricity=annual_compression_kwh * pe)
        row('VTT_CHAIN_SITE_WORKS', sitecap, 15)
        row('VTT_TRACTORS', tcap, tractor_life, variable=annual_km * p['vehicle_variable_om_eur_km'] * fx, fuel=annual_km * p['fuel_l_per_km'] * diesel, labour=trips * cycle * p['driver_eur_reference_h'] * fx)
        row('VTT_ALL_TRAILER_ROLE_POOLS', trailcap, 15, 0.02)
        row('INHERITED_RECEIVER_AUXILIARY', electricity=q * p['receiver_aux_kwh_per_net_kg'] * pd)
        row('RETURNED_RESIDUAL_INVENTORY', finance=rate * inventory_value)
        annual = math.fsum((r['cost'] for r in ledger))
        receiver_dwell = nreceiver * h / trips - p['destination_swap_hours_per_trip']
        capacities = dict(annual_truck_hours=trips * cycle, annual_truck_hours_available=ntruck * h * avail, source_fill_hours_annual=trips * fill_h, source_swap_hours_annual=trips, source_bay_hours_available=nsource * h * avail, receiver_nominal_usable_stock_kg=nreceiver * u, receiver_one_day_required_kg=receiver_in / 365, receiver_service_hours_available=nreceiver * h, receiver_swap_hours_annual=trips, receiver_h2_discharge_dwell_hours_per_trailer=receiver_dwell, module_flow_kg_h=module_flow, module_limit_kg_h=300.0, compression_design_peak_bar=350.0, receiver_residual_bar=p['study_residual_bar_abs'])
        if receiver_dwell <= 0 or module_flow > 300 * (1 + 1e-12):
            raise ValueError('CAPACITY_CERTIFICATE_FAIL')
        return dict(base, status='EVALUATED_GH2_VTT_INDUSTRIAL_30BAR', upstream_h2_kg_y=upstream, chain_recovery=q / upstream, annual_true_h2_loss_kg_y=upstream - q, annual_transport_usd2024_y=annual, transport_unit_usd2024_kg=annual / q, complete_delivery_unit_usd2024_kg=(annual + upstream * cp) / q, component_ledger=ledger, mass_ledger=[dict(id='SOURCE_COMPRESSION', input=upstream, output=receiver_in, loss=upstream - receiver_in), dict(id='RECEIVER_HANDLING', input=receiver_in, output=q, loss=receiver_in - q)], design=dict(tractor_count=ntruck, trailer_count=ntrailer, source_trailers=nsource, road_trailers=ntruck, receiver_trailers=nreceiver, compression_modules=nm if active else 0, site_modules=nm, compression_design_kg_h=design_flow, compression_peak_kw=peak_kw, source_fill_hours_per_trailer=fill_h, annual_compression_kwh=annual_compression_kwh, compression_energy_specific_kwh_kg=energy['kwh_kg'], operating_logmean_pressure_bar=pmean, compression_stages_operating=energy['stages'], compression_stages_design=peak['stages'], roundtrips_y=trips, roundtrips_day=trips / 365, roundtrip_hours=cycle, driver_hours_y=trips * cycle, tractor_life_y=tractor_life, payload=cap), inventory=dict(residual_h2_kg=heel, startup_input_h2_kg=initial_in, startup_compression_kwh=initial_in * iw['kwh_kg'], recoverable_value_usd2024=inventory_value, annual_carrying_usd2024_y=rate * inventory_value, recurring_mass_loss=False, ordinary_working_cargo_finance_included=False), capacity_certificate=capacities, limitations=['STANDARDIZED_ANNUAL_REFERENCE_LOGISTICS_NOT_LOCAL_FEED', 'MODULAR_SCALE_EXTENSION_PROJECT_SPECIFIC_NOT_LITERATURE_DIRECT_RULE', 'NO_CONGESTION_SITE_PERMIT_OR_HOURLY_RENEWABLE_SUPPLY_CERTIFICATE'])
