from release_paths import release_root
from copy import deepcopy
from functools import lru_cache
import math
import sys
from allocation_paths import V2, T2
sys.path.insert(0, str(T2))
sys.path.append(str(V2))
from cal03_bounds import I, iv, down, up
MONOTONE = set('NH3_SYNTHESIS NH3_AIR_SEPARATION_UNIT NH3_ROAD_FLEET\nHCSAM_OPTION2_AMMONIA_CRACKING DBT_ROAD_WORKING_INVENTORY\nDBT_HYDROGENATION_PACKING DBT_ROAD_TRACTORS DBT_ROAD_TRAILERS_AND_PORTABLE_TANKS\nDBT_ROAD_BUFFER_TANKAGE DBT_DEHYDROGENATION DBT_PSA_PURIFICATION\nLH2_BULK_SHIP LH2_EXPORT_IMPORT_TERMINALS LH2_IMPORT_VAPORISATION LH2_LIQUEFACTION\nH2_LIQUEFACTION LH2_ROAD_VEHICLE_ONLY LH2_INDUSTRIAL_RECOVERY\nNH3_BOTH_PORT_PIPELINES_INFRASTRUCTURE NH3_ORIGIN_PORT_STORAGE NH3_PORT_AND_CANAL_FEES\nNH3_ROUNDTRIP_SHIP NH3_SHIP_PROPULSION_FUEL DBT_ROUNDTRIP_SHIPPING DBT_TOTAL_TANKAGE\nDBT_WORKING_INVENTORY O_LH2_TRUCKS D_LH2_TRUCKS O_NH3_TRUCKS D_NH3_TRUCKS\nO_DBT_ADDITIONAL_ROAD_OCCUPANCY D_DBT_ADDITIONAL_ROAD_OCCUPANCY\nO_DBT_ROAD_TRACTORS D_DBT_ROAD_TRACTORS O_DBT_ROAD_TRAILERS_AND_PORTABLE_TANKS\nD_DBT_ROAD_TRAILERS_AND_PORTABLE_TANKS'.split())

def crf(n):
    return 0.076 / -math.expm1(-n * math.log1p(0.076))

def imax(a, b):
    a, b = (iv(a), iv(b))
    return I(max(a.l, b.l), max(a.h, b.h))

def imin(a, b):
    a, b = (iv(a), iv(b))
    return I(min(a.l, b.l), min(a.h, b.h))

def counts(x):
    return I(max(1, math.ceil(x.l)), max(1, math.ceil(x.h)))

def eta(x):
    return (((8e-05 * x - 0.0015) * x + 0.0061) * x + 0.0311) * x + 0.7617

def verify_motor_order():
    from components.conditioning_low_power_v1.model import shaft_anchor
    lo = math.log(shaft_anchor())
    hi = math.log(16000 / 1.1)
    worst = math.inf
    efflo = math.inf
    for k in range(256):
        x = I(down(lo + (hi - lo) * k / 256), up(lo + (hi - lo) * (k + 1) / 256))
        e = eta(x)
        ed = ((0.00032 * x - 0.0045) * x + 0.0122) * x + 0.0311
        worst = min(worst, (e - ed).l)
        efflo = min(efflo, e.l)
    if worst <= 0 or efflo < 0.1:
        raise ValueError('MOTOR_ORDER_NOT_PROVED')
    return dict(eta_minus_log_derivative_lower=worst, efficiency_lower=efflo, cells=256)

def gas_interval(a, b):
    g = next((m for m in sys.modules.values() if m and hasattr(m, 'GasRoadAssembly') and hasattr(m, 'payload') and hasattr(m, 'POLICY')))
    p = g.POLICY
    v = a['context']['inputs']
    q = I(a['net_h2_kg_y'], b['net_h2_kg_y'])
    d = v['road_km']
    pin = v['source_pressure_bar_abs']
    pe = v['origin_electricity_usd2024_kwh']
    pd = v['destination_electricity_usd2024_kwh']
    cp = v['plant_gate_lcoh_usd2024_kg']
    diesel = v['diesel_usd2024_l']
    cap = g.payload()
    u = cap['usable_kg']
    H = p['calendar_hours_y'] * p['truck_and_loading_bay_availability']
    receiver = q / (1 - p['receiver_loss_fraction'])
    upstream = receiver / (1 - p['compression_loss_fraction']) if pin < 350 else receiver
    trips = receiver / u
    cycle = 2 * d / p['speed_km_h'] + p['handling_hours_per_roundtrip']
    nt = counts(trips * cycle / H)
    nr = imax(nt, counts(receiver / 365 * p['receiver_nominal_storage_days'] / u))
    trail = nt * 2 + nr
    denom = H - trips * p['source_swap_hours_per_trip'] / nt
    design = upstream / denom if denom.l > 0 else I(down(upstream.l / H), up(upstream.h / (H * (1 - p['source_swap_hours_per_trip'] / cycle))))
    nm = counts(design / p['module_max_compressor_kg_h'])
    fx = p['usd2024_per_eur_reference']
    comp = g.compressor_capex_eur(1.0, pin, 350.0) * fx * nm ** 0.34 * design ** 0.66
    site = 1000000.0 * fx * (nm * imax(75 * nm, design) / 300) ** 0.5
    km = trips * 2 * d
    life = imin(p['tractor_max_life_y'], p['tractor_life_km'] * nt / km) if d else iv(p['tractor_max_life_y'])
    ann = I(down(crf(life.h)), up(crf(life.l)))
    tractors = nt * p['tractor_eur_reference'] * fx * ann
    trailers = trail * p['trailer_eur_reference'] * fx * (crf(15) + 0.02)
    pm = g.logmean(350.0, min(350.0, max(pin, p['study_residual_bar_abs'])))
    energy = upstream * g.work(pin, pm)['kwh_kg'] * pe + q * p['receiver_aux_kwh_per_net_kg'] * pd
    variable = km * (p['vehicle_variable_om_eur_km'] * fx + p['fuel_l_per_km'] * diesel) + trips * cycle * p['driver_eur_reference_h'] * fx
    initial = trail * cap['heel_kg'] / (1 - p['compression_loss_fraction']) if pin < p['study_residual_bar_abs'] else trail * cap['heel_kg']
    inventory = initial * (cp + g.work(pin, p['study_residual_bar_abs'])['kwh_kg'] * pe) * p['real_wacc']
    return comp * (crf(15) + 0.04) + site * crf(15) + tractors + trailers + energy + variable + inventory

def conditioner_interval(a, b):
    if not a['stage_blocks'] and (not b['stage_blocks']):
        return iv(0.0)
    from components.conditioning_low_power_v1.model import shaft_anchor
    ca = a['context']
    q = I(a['output_h2_kg_y'], b['output_h2_kg_y'])
    pin, pout, price = (ca['pin_bar_abs'], ca['pout_bar_abs'], ca['electricity'])
    stages = math.ceil(math.log(pout / pin) / math.log(2.1))
    ratio = (pout / pin) ** (1 / stages)
    k = 1.41
    per = 8.3144 / 2.0158 * 298.15 * k / (k - 1) * (ratio ** ((k - 1) / k) - 1) / (0.88 * 3600)
    installed = iv(0.0)
    energy = iv(0.0)
    for al, ah in zip(a['stage_blocks'], b['stage_blocks'], strict=True):
        count = al['stages']
        assert count == ah['stages']
        ts = q / 0.995 / 8760 * count * per
        lows = []
        highs = []
        el = []
        eh = []
        for n in range(al['operating_units'], ah['operating_units'] + 1):
            shaft = imax(ts / n, shaft_anchor())
            e = eta(shaft.log())
            e = I(max(e.l, 0.1), min(e.h, 1.0))
            motor = shaft / e * 1.1
            cap = (n + 1) * 1962.2 * motor ** 0.8225 * (1.2 if count == 3 else 1.0) * (1.704186046511628 / 1.1045847176079735) * 2
            en = ts / e * 8760
            lows.append(cap.l)
            highs.append(cap.h)
            el.append(en.l)
            eh.append(en.h)
        installed += I(min(lows), max(highs))
        energy += I(min(el), max(eh))
    total = installed * 1.4
    labor = 288 * (q / 365 / 100000) ** 0.25 * 40.32480888793533
    return (total * (crf(15) + 0.021) + 0.04 * installed + 1.5 * labor) * 1.071873 + energy * price

def pipe_body_interval(a, b):
    nlo, nhi = (a['parallel_pipeline_count'], b['parallel_pipeline_count'])
    dlo, dhi = (a['standard_diameter_in'], b['standard_diameter_in']) if nlo == nhi else (2.0, 42.0)
    diam = I(dlo, dhi)
    n = I(nlo, nhi)
    m = a['pipe_km'] / 1.609344
    installed = n * (5605 * diam ** 1.41642 / m ** 0.06441 * (2.3562610229 / 1.5347122014) + 1.13 * 19211 * diam ** 0.85822 / m ** 0.04697 * (1.7428449381 / 1.288124733) + 95295 * diam ** 0.46152 * m ** 0.0307 * (1.1596858639 / 1.0952225131)) * m
    land = n * 72634 * diam ** (-0.07566) * m ** 1.05284 * (1.7428449381 / 1.288124733)
    labor = I(down(a['routine_labor_usd2022_y']), up(b['routine_labor_usd2022_y']))
    return ((installed + land) * (crf(30) + 0.021) + 0.005 * installed + 1.5 * labor) * 1.071873

def pipe_interval(a, b):
    la = {r['id']: r['evidence'] for r in a['component_ledger']}
    lb = {r['id']: r['evidence'] for r in b['component_ledger']}
    return pipe_body_interval(la['PIPE_BODY'], lb['PIPE_BODY']) + conditioner_interval(la['COLOCATED_INLET_BOOST'], lb['COLOCATED_INLET_BOOST'])

def heel_interval(a, b):
    sa, sb = (a['retained_inventory_kg'], b['retained_inventory_kg'])
    va = a['annual_inventory_carrying_usd2024_y'] / sa
    vb = b['annual_inventory_carrying_usd2024_y'] / sb
    return I(down(sa * min(va, vb)), up(sb * max(va, vb)))

def rows(ev):
    answer = {}
    for r in ev['component_ledger']:
        key = r.get('id', r.get('component_id'))
        value = r.get('cost', r.get('annual_usd2024_y', r.get('annual_total_usd2024_y')))
        evidence = r.get('evidence', r.get('source_evidence', r))
        answer[key] = (value, evidence)
    return answer

class RouteBounder:

    def __init__(self, raw, request):
        from flow_domain import mass_input
        self.raw = raw
        self.request = deepcopy(request)
        self.ri = request['candidate']['route_inputs']
        self.beta = mass_input(1.0, self.ri)
        self.cp = request['candidate']['production_usd2024_per_kg_gate']
        self.motor_proof = verify_motor_order()
        self.point = lru_cache(maxsize=256)(self._point)

    def _point(self, q):
        r = deepcopy(self.request)
        r['net_h2_kg_y'] = q
        x = self.raw.evaluate(r)
        if x['status'] != 'EVALUATED_ACTUAL_RAW':
            raise ValueError('BOUND_POINT_UNRESOLVED:' + x['status'])
        if x['upstream_h2_kg_y'] > 44775000.0 * (1 + 1e-12):
            raise ValueError('BOUND_OUTSIDE_STAGE1_GROSS_SCOPE')
        return x

    def transport_interval(self, lo, hi):
        if not 0 < lo <= hi:
            raise ValueError('POSITIVE_INTERVAL_REQUIRED')
        x, y = (self.point(lo), self.point(hi))
        a, b = (x['component_evidence'], y['component_evidence'])
        m = self.ri['mode']
        if m == 'GH2_ROAD':
            return gas_interval(a, b)
        if m == 'GH2_PIPELINE_NEW':
            return pipe_interval(a, b)
        ra, rb = (rows(a), rows(b))
        if set(ra) != set(rb):
            raise ValueError('COST_LEDGER_BRANCH_CHANGED')
        for ev in (a, b):
            for key, (_, r) in rows(ev).items():
                if 'LIQUEFACTION' in key and r['equipment_count'] != 1:
                    raise ValueError('MULTITRAIN_BOUND_NOT_REGISTERED')
            if m.startswith('LOHC'):
                native = ev.get('native_marine_evidence', {})
                if native.get('process_design_h2_kg_y', 0) > 100000000.0:
                    raise ValueError('DBT_SCALE_BOUND_NOT_REGISTERED')
        acc = iv(0.0)
        for key, (val, ea) in ra.items():
            valb, eb = rb[key]
            if key in ('FINAL_30BAR_CONDITIONING', 'COLOCATED_INLET_BOOST'):
                part = conditioner_interval(ea, eb)
            elif key in ('O_H2_ACCESS', 'D_H2_ACCESS'):
                part = gas_interval(ea, eb) if 'VTT' in ea.get('status', '') else pipe_interval(ea, eb)
            elif key.endswith('_LH2_HEEL_FINANCE'):
                part = heel_interval(ea, eb)
            elif key in MONOTONE:
                if val > valb + max(abs(valb) * 1e-12, 1e-08):
                    raise ValueError('MONOTONE_LEDGER_REGRESSION:' + key)
                part = I(down(val), up(valb))
            else:
                raise ValueError('UNCLASSIFIED_COST_COMPONENT:' + key)
            acc += part
        if m == 'LH2_ROAD':
            acc += heel_interval(a['inventory'], b['inventory'])
        return acc

    def cell(self, lo, hi):
        if not 0 <= lo < hi:
            raise ValueError('CELL_DOMAIN')
        slope = self.cp * self.beta
        if lo == 0:
            return dict(lo=lo, hi=hi, slope=down(slope), intercept=0.0, proof='NONNEGATIVE_TRANSPORT_ZERO_FACE')
        f = self.transport_interval(lo, hi)
        guard = max(abs(f.l), abs(f.h)) * 1e-12 + 1e-07
        return dict(lo=lo, hi=hi, slope=down(slope), intercept=max(0.0, down(f.l - guard)), proof='SOURCE_COMPONENT_INTERVAL', transport_interval=[f.l, f.h], annual_rounding_guard=guard)

    def positive_activation_floor(self, U):
        x = self.point(U)
        ev = x['component_evidence']
        m = self.ri['mode']
        if m == 'GH2_ROAD':
            g = next((z for z in sys.modules.values() if z and hasattr(z, 'payload') and hasattr(z, 'POLICY') and hasattr(z, 'GasRoadAssembly')))
            p = g.POLICY
            v = p['usd2024_per_eur_reference']
            floor = v * (p['tractor_eur_reference'] * crf(p['tractor_max_life_y']) + 3 * p['trailer_eur_reference'] * (crf(15) + 0.02) + 500000.0 * crf(15))
        elif m == 'GH2_PIPELINE_NEW':
            body = next((z['evidence'] for z in ev['component_ledger'] if z['id'] == 'PIPE_BODY'))
            miles = iv(body['pipe_km']) / 1.609344
            installed = (5605 * iv(2.0) ** 1.41642 / miles ** 0.06441 * (2.3562610229 / 1.5347122014) + 1.13 * 19211 * iv(2.0) ** 0.85822 / miles ** 0.04697 * (1.7428449381 / 1.288124733) + 95295 * iv(2.0) ** 0.46152 * miles ** 0.0307 * (1.1596858639 / 1.0952225131)) * miles
            land = 72634 * iv(42.0) ** (-0.07566) * miles ** 1.05284 * (1.7428449381 / 1.288124733)
            floor = (((installed + land) * (crf(30) + 0.021) + 0.005 * installed) * 1.071873).l
        elif m == 'LH2_ROAD':
            z = next((z for z in ev['component_ledger'] if z['component_id'] == 'LH2_ROAD_VEHICLE_ONLY'))
            floor = (z['annualized_capital_usd2024_y'] + z['fixed_om_usd2024_y']) / z['equipment_count']
        else:
            key = {'NH3_ROAD': 'NH3_ROAD_FLEET', 'LOHC_ROAD': 'DBT_ROAD_TRACTORS', 'LH2_SEA_CHAIN': 'LH2_BULK_SHIP', 'NH3_SEA_CHAIN': 'NH3_ROUNDTRIP_SHIP', 'LOHC_SEA_CHAIN': 'DBT_ROUNDTRIP_SHIPPING'}[m]
            z = rows(ev)[key][1]
            floor = (z['annualized_capital_reporting_currency_y'] + z['fixed_om_reporting_currency_y']) / z['equipment_count']
        return max(0.0, down(floor * (1 - 1e-12) - 1e-07))
