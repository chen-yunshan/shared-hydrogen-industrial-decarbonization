from __future__ import annotations
from release_paths import release_root
from dataclasses import dataclass, asdict
from math import ceil, exp, log
from typing import Any, Dict, Iterable, List
WACC = 0.076
USD2022_TO_USD2024 = 1.071873
EUR2020_TO_USD2024 = 1.307
H2_LHV_KWH_KG = 33.3333

def crf(rate: float, life: float) -> float:
    if life <= 0:
        raise ValueError('life must be positive')
    return rate * (1 + rate) ** life / ((1 + rate) ** life - 1)

def _positive(value: float, name: str) -> float:
    value = float(value)
    if value < 0:
        raise ValueError('{0} must be non-negative'.format(name))
    return value

@dataclass
class Component:
    component_id: str
    source_ids: str
    input_flow_kg_y: float
    output_flow_kg_y: float
    recovery: float
    equipment_count: int
    capacity_basis: str
    capex_usd2024: float
    annualized_capital_usd2024_y: float
    fixed_om_usd2024_y: float
    variable_om_usd2024_y: float
    energy_usd2024_y: float
    other_usd2024_y: float
    annual_total_usd2024_y: float
    automotive_cost_usd2024_y: float = 0.0

def _component(component_id: str, source_ids: str, input_flow: float, output_flow: float, equipment_count: int, capacity_basis: str, capex: float, life: float, fom_rate: float=0.0, variable_om: float=0.0, energy: float=0.0, other: float=0.0) -> Component:
    annual_capital = capex * crf(WACC, life)
    fixed_om = capex * fom_rate
    total = annual_capital + fixed_om + variable_om + energy + other
    recovery = 1.0 if input_flow == 0 else output_flow / input_flow
    return Component(component_id, source_ids, input_flow, output_flow, recovery, int(equipment_count), capacity_basis, capex, annual_capital, fixed_om, variable_om, energy, other, total, 0.0)

def _add_capex(component: Component, added_capex: float, life: float, fom_rate: float, basis_suffix: str) -> Component:
    if 'HAMPP_2023_DATA' not in component.source_ids:
        component.source_ids += ';HAMPP_2023_DATA'
    component.capex_usd2024 += added_capex
    component.annualized_capital_usd2024_y += added_capex * crf(WACC, life)
    component.fixed_om_usd2024_y += added_capex * fom_rate
    component.annual_total_usd2024_y += added_capex * (crf(WACC, life) + fom_rate)
    component.capacity_basis += '; {0}'.format(basis_suffix)
    return component

def _result(mode_id: str, delivered_kg_y: float, components: Iterable[Component], **meta: Any) -> Dict[str, Any]:
    delivered_kg_y = float(delivered_kg_y)
    rows = [asdict(c) for c in components]
    total = sum((r['annual_total_usd2024_y'] for r in rows))
    input_flow = float(meta.pop('upstream_h2_equivalent_kg_y', rows[0]['input_flow_kg_y'] if rows else delivered_kg_y))
    return {'mode_id': mode_id, 'delivered_h2_kg_y': delivered_kg_y, 'upstream_h2_equivalent_kg_y': input_flow, 'chain_recovery': 1.0 if delivered_kg_y == 0 else delivered_kg_y / input_flow, 'annual_total_cost_usd2024_y': total, 'unit_transport_cost_usd2024_per_kg_h2': 0.0 if delivered_kg_y == 0 else total / delivered_kg_y, 'component_ledger': rows, **meta}

def _compressor_energy_kwh_per_kg(pin_atm: float, pout_atm: float, efficiency: float=0.88) -> float:
    if pout_atm <= pin_atm:
        return 0.0
    k = 1.41
    ratio_limit = 2.1
    stages = int(ceil(log(pout_atm / pin_atm) / log(ratio_limit)))
    stage_ratio = (pout_atm / pin_atm) ** (1 / stages)
    work_j_kg = stages * (k / (k - 1)) * (8.314 / 0.0020158) * 298.15
    work_j_kg *= stage_ratio ** ((k - 1) / k) - 1
    return work_j_kg / efficiency / 3600000.0 * 1.1

def _compression_storage(delivered_kg_y: float, electricity: float, pout_atm: float, prefix: str) -> Component:
    loss = 0.005
    input_flow = delivered_kg_y / (1 - loss)
    q_day = input_flow / 365
    e_kwh_kg = _compressor_energy_kwh_per_kg(20.0, pout_atm)
    power_kw = input_flow * e_kwh_kg / 8760
    operating = max(1, int(ceil(power_kw / 100.0)))
    total_units = operating + 1
    unit_power = power_kw / operating
    compressor_capex = total_units * (3758.2 * unit_power + 107562) * USD2022_TO_USD2024
    cylinder_kg = 20.346155417
    storage_units = max(1, int(ceil(q_day * 0.25 / cylinder_kg)))
    storage_capex = storage_units * cylinder_kg * 1200 * USD2022_TO_USD2024
    industrial_balance = (370029.2069 + 152304.5797) * USD2022_TO_USD2024
    capex = (compressor_capex + storage_capex + industrial_balance) * 1.2
    energy = input_flow * e_kwh_kg * electricity
    return _component('{0}_COMPRESSION_STORAGE'.format(prefix), 'HDSAM_V55', input_flow, delivered_kg_y, total_units + storage_units, '{0}+1 compressor modules; {1} HDSAM cylinders; 0.25 d buffer'.format(operating, storage_units), capex, 30, 0.01, energy=energy)

def _truck(component_id: str, source_ids: str, annual_cargo_out_kg: float, one_way_km: float, payload_out_kg: float, input_per_output: float, speed_kmh: float, load_h: float, unload_h: float, tractor_capex: float, trailer_capex: float, capex_currency_factor: float, diesel_usd_l: float, driver_usd_h: float, distance_om_usd_km: float, fuel_economy_km_l: float=2.550862099, availability: float=0.98, trailer_life: float=15) -> Component:
    if annual_cargo_out_kg <= 0:
        return _component(component_id, source_ids, 0, 0, 0, 'inactive', 0, trailer_life)
    roundtrip = 2 * one_way_km
    trips = annual_cargo_out_kg / payload_out_kg
    trip_h = load_h + unload_h + roundtrip / speed_kmh
    vehicle_h_y = availability * 365 * 24
    fleet = max(1, int(ceil(trips * trip_h / vehicle_h_y)))
    capex = fleet * (tractor_capex + trailer_capex) * capex_currency_factor
    capital = capex * crf(WACC, trailer_life)
    capital += fleet * tractor_capex * capex_currency_factor * (crf(WACC, 5) - crf(WACC, trailer_life))
    fixed_om = fleet * 5000 * capex_currency_factor
    labor = trips * trip_h * driver_usd_h * capex_currency_factor * 1.2
    fuel = trips * roundtrip / fuel_economy_km_l * diesel_usd_l
    distance_cost = trips * roundtrip * distance_om_usd_km * capex_currency_factor
    total = capital + fixed_om + labor + fuel + distance_cost
    return Component(component_id, source_ids, annual_cargo_out_kg * input_per_output, annual_cargo_out_kg, 1 / input_per_output, fleet, 'ceil(trips*cycle_hours/(0.98*8760)); trips={0:.8g}; cycle_h={1:.8g}'.format(trips, trip_h), capex, capital, fixed_om, labor + distance_cost, fuel, 0.0, total, 0.0)

def gh2_road(x_kg_y: float, road_km: float, origin_electricity_usd_kwh: float=0.05, destination_electricity_usd_kwh: float=0.05, diesel_usd_l: float=1.2, **_: Any) -> Dict[str, Any]:
    x = _positive(x_kg_y, 'x_kg_y')
    d = _positive(road_km, 'road_km')
    if x == 0:
        return _result('GH2_ROAD', 0, [])
    receiver_loss = 0.002
    truck_out = x / (1 - receiver_loss)
    source_out = truck_out / 0.8302633113
    c1 = _compression_storage(source_out, origin_electricity_usd_kwh, 350.0, 'GH2')
    c2 = _truck('GH2_TUBE_TRAILER', 'HDSAM_V55', truck_out, d, 795.5021201, 1 / 0.8302633113, 65, 3.0, 1.5, 162953.9335, 873380.9658, USD2022_TO_USD2024, diesel_usd_l, 25.0, 0.063 + 0.07 + 0.05)
    receiver_capex = max(1, ceil(x / 365 / 20.346155417)) * 20.346155417 * 1200 * USD2022_TO_USD2024
    c3 = _component('INDUSTRIAL_GH2_RECEIVER', 'HDSAM_V55', truck_out, x, max(1, ceil(x / 365 / 20.346155417)), 'HDSAM industrial buffer cylinders', receiver_capex, 30, 0.01, energy=x * 0.05 * destination_electricity_usd_kwh)
    return _result('GH2_ROAD', x, [c1, c2, c3], road_km=d)

def _liquefaction(output_lh2_kg_y: float, electricity: float, component_id: str='H2_LIQUEFACTION') -> Component:
    recovery = 0.995
    input_h2 = output_lh2_kg_y / recovery
    q_tpd = input_h2 / 365 / 1000
    trains = max(1, int(ceil(q_tpd / 200.0)))
    train_tpd = q_tpd / trains
    capex = trains * 1000000 * 5.6 * train_tpd ** 0.8 * 1.1 * USD2022_TO_USD2024
    e = 13.382 * train_tpd ** (-0.1)
    energy = input_h2 * e * electricity
    return _component(component_id, 'HDSAM_V55;DOE_LH2_2022', input_h2, output_lh2_kg_y, trains, '{0} parallel trains at {1:.8g} t/d each'.format(trains, train_tpd), capex, 20, 0.025, energy=energy)

def lh2_road(x_kg_y: float, road_km: float, origin_electricity_usd_kwh: float=0.05, destination_electricity_usd_kwh: float=0.05, diesel_usd_l: float=1.2, **_: Any) -> Dict[str, Any]:
    x = _positive(x_kg_y, 'x_kg_y')
    d = _positive(road_km, 'road_km')
    if x == 0:
        return _result('LH2_ROAD', 0, [])
    truck_out = x / 0.95
    c1 = _liquefaction(truck_out, origin_electricity_usd_kwh)
    c2 = _truck('LH2_TANKER', 'HDSAM_V55;JRC_DELIVERY_2022', truck_out, d, 3300 * 0.95, 1 / 0.95, 65, 3, 3.5, 115000, 630000, EUR2020_TO_USD2024, diesel_usd_l, 26.07075461, 0.06 + 0.07 + 0.05)
    q_kw = x * H2_LHV_KWH_KG / 8760
    capex = q_kw * 143.64 * EUR2020_TO_USD2024
    c3 = _component('LH2_INDUSTRIAL_RECEIVER', 'JRC_DELIVERY_2022;IRENA_TRADE_2022', truck_out, x, 1, 'one vaporiser train sized at actual H2 flow', capex, 20, 0.025, energy=x * 0.6 * destination_electricity_usd_kwh)
    return _result('LH2_ROAD', x, [c1, c2, c3], road_km=d)

def _nh3_synthesis(nh3_out_kg_y: float, electricity: float, component_id: str='NH3_SYNTHESIS') -> Component:
    h2_in = nh3_out_kg_y * 0.178
    kw_nh3 = nh3_out_kg_y * 5.1666 / 8760
    capex = kw_nh3 * 1297.43 * EUR2020_TO_USD2024
    energy = nh3_out_kg_y * (1.2777 + 0.825 * 0.4) * electricity
    return _component(component_id, 'HCSAM_2024_BETA;HAMPP_2023_DATA', h2_in, nh3_out_kg_y, 1, 'actual-flow Haber-Bosch train', capex, 30, 0.03, variable_om=nh3_out_kg_y * 5.1666 / 1000 * 0.02 * EUR2020_TO_USD2024, energy=energy)

def _nh3_cracking(nh3_in_kg_y: float, h2_out_kg_y: float, electricity: float, natural_gas_usd_gj: float, component_id: str='NH3_CRACKING') -> Component:
    tpd = nh3_in_kg_y / 365 / 1000
    scale = max(tpd, 1e-09) / 1000
    capex_2022 = (21446952.6 + 6334500 + 31771095.82) * scale ** 0.6
    capex = capex_2022 * USD2022_TO_USD2024 * 1.05
    electricity_cost = h2_out_kg_y * 3.453 * electricity
    ng_gj = h2_out_kg_y * 0.5
    energy = electricity_cost + ng_gj * natural_gas_usd_gj
    return _component(component_id, 'HCSAM_2024_BETA', nh3_in_kg_y, h2_out_kg_y, 1, 'Option-1 actual NH3 flow {0:.8g} t/d'.format(tpd), capex, 30, 0.05, energy=energy)

def nh3_road(x_kg_y: float, road_km: float, origin_electricity_usd_kwh: float=0.05, destination_electricity_usd_kwh: float=0.05, diesel_usd_l: float=1.2, natural_gas_usd_gj: float=10.0, **_: Any) -> Dict[str, Any]:
    x = _positive(x_kg_y, 'x_kg_y')
    d = _positive(road_km, 'road_km')
    if x == 0:
        return _result('NH3_ROAD', 0, [])
    nh3_delivered = x / 0.1678
    nh3_loaded = nh3_delivered / 0.95
    c1 = _nh3_synthesis(nh3_loaded, origin_electricity_usd_kwh)
    c2 = _truck('NH3_ROAD_FLEET', 'HCSAM_2024_BETA', nh3_delivered, d, 22673.1535431, 1 / 0.95, 70, 3, 3.5, 115000, 94950, USD2022_TO_USD2024, diesel_usd_l, 26.07075461, 0.06 + 0.07 + 0.05)
    c3 = _nh3_cracking(nh3_delivered, x, destination_electricity_usd_kwh, natural_gas_usd_gj)
    return _result('NH3_ROAD', x, [c1, c2, c3], road_km=d)

def _lohc_hydrogenation(h2_loaded_kg_y: float, electricity: float, component_id: str='LOHC_HYDROGENATION') -> Component:
    reference = 100000000.0
    capex_eur = 60000000 * (h2_loaded_kg_y / reference) ** 0.6
    dbt_inventory = max(h2_loaded_kg_y / 365 * 3 * 15.3, 33000)
    capex_eur += dbt_inventory * 1.5
    energy = h2_loaded_kg_y * (1.332 / 3.6) * electricity
    return _component(component_id, 'JRC_DELIVERY_2022;IRENA_TRADE_2022', h2_loaded_kg_y, h2_loaded_kg_y, 1, 'JRC 100 kt/y reference, 0.6 scaling; 3-day DBT inventory', capex_eur * EUR2020_TO_USD2024, 20, 0.015, energy=energy)

def _lohc_dehydrogenation(h2_loaded_kg_y: float, h2_out_kg_y: float, electricity: float, heat_usd_gj: float, component_id: str='LOHC_DEHYDROGENATION') -> Component:
    q_day = h2_out_kg_y / 365
    if q_day < 1000:
        capex_eur = 4000000
        sizing = 'JRC minimum 1 t-H2/d plant operated below nameplate'
    else:
        capex_eur = 60000000 * (h2_out_kg_y / 100000000) ** 0.6
        sizing = 'JRC 100 kt/y reference with 0.6 scaling'
    energy = h2_out_kg_y * 3.6 * electricity + h2_out_kg_y * 0.0412 * heat_usd_gj
    return _component(component_id, 'JRC_DELIVERY_2022;IRENA_TRADE_2022', h2_loaded_kg_y, h2_out_kg_y, 1, sizing, capex_eur * EUR2020_TO_USD2024, 20, 0.015, energy=energy)

def lohc_road(x_kg_y: float, road_km: float, origin_electricity_usd_kwh: float=0.05, destination_electricity_usd_kwh: float=0.05, diesel_usd_l: float=1.2, heat_usd_gj: float=15.0, **_: Any) -> Dict[str, Any]:
    x = _positive(x_kg_y, 'x_kg_y')
    d = _positive(road_km, 'road_km')
    if x == 0:
        return _result('LOHC_ROAD', 0, [])
    h2_loaded = x / (0.999 * 0.99)
    dbt_loaded = h2_loaded * 15.3
    c1 = _lohc_hydrogenation(h2_loaded, origin_electricity_usd_kwh)
    c2 = _truck('LOHC_ROAD_ROUNDTRIP', 'JRC_DELIVERY_2022', dbt_loaded, d, 33000, 1.00013, 50, 1, 1, 115000, 60000 + 2 * 20000, EUR2020_TO_USD2024, diesel_usd_l, 26.07075461, 0.62 + 1.35)
    c2.energy_usd2024_y = 0.0
    c2.annual_total_usd2024_y = c2.annualized_capital_usd2024_y + c2.fixed_om_usd2024_y + c2.variable_om_usd2024_y + c2.other_usd2024_y
    c3 = _lohc_dehydrogenation(h2_loaded, x, destination_electricity_usd_kwh, heat_usd_gj)
    return _result('LOHC_ROAD', x, [c1, c2, c3], road_km=d)

def _panhandle_diameter(q_kg_day: float, km: float) -> tuple[float, float]:
    flow = q_kg_day / 0.0024
    miles = km / 1.609
    raw = exp(0.2016 * (log(flow) / 0.51 + log(0.06897 ** 0.961 * miles * 536.4 * 1.0349534603 / (999.6 ** 2 - 705.6 ** 2)) - 19.916))
    if raw < 20:
        standard = max(2, int(ceil(raw / 2.0) * 2))
    elif raw < 24:
        standard = 24
    elif raw < 30:
        standard = 30
    elif raw < 36:
        standard = 36
    else:
        standard = 42
    return (raw, float(standard))

def gh2_pipeline_new(x_kg_y: float, pipe_km: float | None=None, road_km: float | None=None, origin_electricity_usd_kwh: float=0.05, **_: Any) -> Dict[str, Any]:
    x = _positive(x_kg_y, 'x_kg_y')
    d = _positive(pipe_km if pipe_km is not None else road_km or 0.0, 'pipe_km')
    if x == 0:
        return _result('GH2_PIPELINE_NEW', 0, [])
    if d <= 0:
        raise ValueError('positive pipe_km required for a positive pipeline flow')
    recovery = 0.979 ** (d / 1000.0)
    pipe_in = x / recovery
    c1 = _compression_storage(pipe_in, origin_electricity_usd_kwh, 68.0, 'PIPELINE_SOURCE')
    total_q_day = pipe_in / 365
    raw_total, _ = _panhandle_diameter(total_q_day, d)
    lines = 1
    raw_d, diam = _panhandle_diameter(total_q_day, d)
    while raw_d > 42.0:
        lines += 1
        raw_d, diam = _panhandle_diameter(total_q_day / lines, d)
    miles = d / 1.609344
    material_u = 5605 * diam ** 0.41642 / miles ** 0.06441 * (2.3562610229 / 1.5347122014)
    misc_u = 1.13 * 19211 / diam ** 0.14178 / miles ** 0.04697 * (1.7428449381 / 1.288124733)
    labor_u = 95295 / diam ** 0.53848 * miles ** 0.0307 * (1.1596858639 / 1.0952225131)
    land = 72634 / diam ** 1.07566 * miles ** 0.05284 * miles * diam * (1.7428449381 / 1.288124733)
    capex = lines * ((material_u + misc_u + labor_u) * miles * diam + land)
    capex *= USD2022_TO_USD2024
    c2 = _component('NEW_H2_PIPE', 'HDSAM_V55', pipe_in, x, lines, '{0} parallel line(s); total-flow raw={1:.8g} in; per-line raw={2:.8g} in; standard={3:.0f} in'.format(lines, raw_total, raw_d, diam), capex, 30, 0.021, energy=0.0)
    c3 = _component('PIPELINE_INDUSTRIAL_RECEIVER', 'HDSAM_V55', x, x, 1, '48-atm outlet exceeds 20-atm industrial gate; no recompression', 0, 30)
    return _result('GH2_PIPELINE_NEW', x, [c1, c2, c3], pipe_km=d, raw_diameter_in=raw_total, per_line_raw_diameter_in=raw_d, standard_diameter_in=diam, parallel_pipeline_count=lines)

def _carrier_truck_only(carrier: str, carrier_out_kg_y: float, distance: float, diesel: float) -> Component:
    if carrier == 'LH2':
        return _truck('LH2_ACCESS_TANKER', 'HDSAM_V55;JRC_DELIVERY_2022', carrier_out_kg_y, distance, 3300 * 0.95, 1 / 0.95, 65, 3, 3.5, 115000, 630000, EUR2020_TO_USD2024, diesel, 26.07075461, 0.18)
    if carrier == 'NH3':
        return _truck('NH3_ACCESS_TANKER', 'HCSAM_2024_BETA', carrier_out_kg_y, distance, 22673.1535431, 1 / 0.95, 70, 3, 3.5, 115000, 94950, USD2022_TO_USD2024, diesel, 26.07075461, 0.18)
    if carrier == 'LOHC':
        c = _truck('LOHC_ACCESS_TANKER_RETURN', 'JRC_DELIVERY_2022', carrier_out_kg_y, distance, 33000, 1.00013, 50, 1, 1, 115000, 100000, EUR2020_TO_USD2024, diesel, 26.07075461, 1.97)
        c.energy_usd2024_y = 0.0
        c.annual_total_usd2024_y = c.annualized_capital_usd2024_y + c.fixed_om_usd2024_y + c.variable_om_usd2024_y
        return c
    raise ValueError(carrier)

def _ship(component_id: str, carrier_mass_kg_y: float, sea_km: float, capacity_t: float, capex_native: float, currency_factor: float, life: float, fom: float, speed: float, loading_h_total: float, energy_mwh_km: float, ship_fuel_usd_gj: float, source_ids: str, return_cargo: bool=False) -> Component:
    cycle_h = 2 * sea_km / speed + loading_h_total
    trips = carrier_mass_kg_y / (capacity_t * 1000)
    fleet = max(1, int(ceil(trips * cycle_h / (0.9 * 8760))))
    capex = fleet * capex_native * currency_factor
    voyage_energy = trips * 2 * sea_km * energy_mwh_km * 3.6 * ship_fuel_usd_gj
    if return_cargo:
        basis = 'round trip with depleted carrier return; trips={0:.8g}; cycle_h={1:.8g}'.format(trips, cycle_h)
    else:
        basis = 'round trip; trips={0:.8g}; cycle_h={1:.8g}'.format(trips, cycle_h)
    return _component(component_id, source_ids, carrier_mass_kg_y, carrier_mass_kg_y, fleet, basis, capex, life, fom, energy=voyage_energy)

def _access_component(mode: str, carrier: str, h2_flow: float, carrier_flow: float, distance: float, electricity: float, diesel: float, side: str) -> Component:
    if distance == 0:
        return _component('{0}_ACCESS_ZERO'.format(side), 'STUDY_BOUNDARY', h2_flow, h2_flow, 0, 'co-located with port', 0, 30)
    if mode == 'CARRIER_ROAD':
        c = _carrier_truck_only(carrier, carrier_flow, distance, diesel)
    elif mode == 'GH2_ROAD':
        sub = gh2_road(h2_flow, distance, electricity, electricity, diesel)
        c = _component('{0}_ACCESS_GH2_ROAD'.format(side), 'HDSAM_V55', h2_flow, h2_flow, sum((r['equipment_count'] for r in sub['component_ledger'])), 'complete GH2-road access subchain', 0, 30, other=sub['annual_total_cost_usd2024_y'])
    elif mode == 'GH2_PIPELINE_NEW':
        sub = gh2_pipeline_new(h2_flow, distance, origin_electricity_usd_kwh=electricity)
        c = _component('{0}_ACCESS_NEW_PIPE'.format(side), 'HDSAM_V55', h2_flow, h2_flow, sum((r['equipment_count'] for r in sub['component_ledger'])), 'complete new-pipeline access subchain', 0, 30, other=sub['annual_total_cost_usd2024_y'])
    else:
        raise ValueError('unsupported access mode {0}'.format(mode))
    c.component_id = '{0}_{1}'.format(side, c.component_id)
    return c

def sea_chain(carrier: str, x_kg_y: float, origin_access_mode: str, origin_access_km: float, sea_km: float, destination_access_mode: str, destination_access_km: float, origin_electricity_usd_kwh: float=0.05, destination_electricity_usd_kwh: float=0.05, diesel_usd_l: float=1.2, ship_fuel_usd_gj: float=15.0, natural_gas_usd_gj: float=10.0, heat_usd_gj: float=15.0, **_: Any) -> Dict[str, Any]:
    x = _positive(x_kg_y, 'x_kg_y')
    sea = _positive(sea_km, 'sea_km')
    od = _positive(origin_access_km, 'origin_access_km')
    dd = _positive(destination_access_km, 'destination_access_km')
    mode_id = '{0}_SEA_CHAIN'.format(carrier)
    if x == 0:
        return _result(mode_id, 0, [])
    if sea <= 0:
        raise ValueError('positive sea_km required')
    if carrier == 'LH2':
        voyage_days = sea / 26.0 / 24
        voyage_recovery = (1 - 0.002) ** voyage_days
        transfer_recovery = 0.98 ** 2
        lh2_ship_load = x / voyage_recovery / transfer_recovery
        origin_h2 = lh2_ship_load / 0.995
        carrier_flow = lh2_ship_load
        export = _liquefaction(lh2_ship_load, origin_electricity_usd_kwh, 'LH2_EXPORT_BLOCK')
        lh2_storage_mwh = lh2_ship_load / 365 * 3 * H2_LHV_KWH_KG / 1000
        _add_capex(export, lh2_storage_mwh * 750.08 * EUR2020_TO_USD2024, 30, 0.02, 'dedicated export terminal: 3-day LH2 storage')
        ship = _ship('LH2_SHIP', lh2_ship_load, sea, 8700, 380000000, EUR2020_TO_USD2024, 20, 0.04, 26, 96, 0.413, ship_fuel_usd_gj, 'JRC_DELIVERY_2022;HAMPP_2023_DATA')
        q_kw = x * H2_LHV_KWH_KG / 8760
        imp = _component('LH2_IMPORT_BLOCK', 'JRC_DELIVERY_2022;IRENA_TRADE_2022', lh2_ship_load * voyage_recovery * 0.98, x, 1, 'import storage, transfer and vaporisation', q_kw * 143.64 * EUR2020_TO_USD2024, 20, 0.025, energy=x * 0.6 * destination_electricity_usd_kwh)
        _add_capex(imp, x / 365 * 3 * H2_LHV_KWH_KG / 1000 * 750.08 * EUR2020_TO_USD2024, 30, 0.02, 'dedicated import terminal: 3-day LH2 storage')
    elif carrier == 'NH3':
        nh3_ship_load = x / 0.1678
        origin_h2 = nh3_ship_load * 0.178
        carrier_flow = nh3_ship_load
        export = _nh3_synthesis(nh3_ship_load, origin_electricity_usd_kwh, 'NH3_EXPORT_BLOCK')
        nh3_storage_mwh = nh3_ship_load / 365 * 3 * 5.1666 / 1000
        _add_capex(export, nh3_storage_mwh * 161.93 * EUR2020_TO_USD2024, 20, 0.02, 'dedicated export terminal: 3-day NH3 storage/liquefaction')
        ship = _ship('NH3_SHIP', nh3_ship_load, sea, 55250, 130000000, USD2022_TO_USD2024, 25, 0.03, 37, 96, 0.5675, ship_fuel_usd_gj, 'HCSAM_2024_BETA;HAMPP_2023_DATA')
        imp = _nh3_cracking(nh3_ship_load, x, destination_electricity_usd_kwh, natural_gas_usd_gj, 'NH3_IMPORT_BLOCK')
        _add_capex(imp, nh3_storage_mwh * 161.93 * EUR2020_TO_USD2024, 20, 0.02, 'dedicated import terminal: 3-day NH3 storage/liquefaction')
    elif carrier == 'LOHC':
        h2_loaded = x / (0.999 * 0.99)
        carrier_flow = h2_loaded * 15.3
        origin_h2 = h2_loaded
        export = _lohc_hydrogenation(h2_loaded, origin_electricity_usd_kwh, 'LOHC_EXPORT_BLOCK')
        lohc_storage_t = carrier_flow / 365 * 3 / 1000
        _add_capex(export, lohc_storage_t * (149.27 + 132.26) * EUR2020_TO_USD2024, 30, 0.0625, 'dedicated export terminal: loaded and depleted DBT storage')
        ship = _ship('LOHC_SHIP', carrier_flow, sea, 75000, 31700578.34, EUR2020_TO_USD2024, 15, 0.05, 27.8, 96, 0.2428, ship_fuel_usd_gj, 'JRC_DELIVERY_2022;HAMPP_2023_DATA', True)
        imp = _lohc_dehydrogenation(h2_loaded, x, destination_electricity_usd_kwh, heat_usd_gj, 'LOHC_IMPORT_BLOCK')
        _add_capex(imp, lohc_storage_t * (149.27 + 132.26) * EUR2020_TO_USD2024, 30, 0.0625, 'dedicated import terminal: loaded and depleted DBT storage')
    else:
        raise ValueError(carrier)
    origin_access_carrier = carrier_flow if origin_access_mode == 'CARRIER_ROAD' else origin_h2
    dest_access_carrier = carrier_flow if destination_access_mode == 'CARRIER_ROAD' else x
    oa = _access_component(origin_access_mode, carrier, origin_h2, origin_access_carrier, od, origin_electricity_usd_kwh, diesel_usd_l, 'ORIGIN')
    da = _access_component(destination_access_mode, carrier, x, dest_access_carrier, dd, destination_electricity_usd_kwh, diesel_usd_l, 'DESTINATION')
    physical_components = [export, oa] if origin_access_mode == 'CARRIER_ROAD' else [oa, export]
    physical_components += [ship]
    physical_components += [da, imp] if destination_access_mode == 'CARRIER_ROAD' else [imp, da]
    return _result(mode_id, x, physical_components, sea_km=sea, upstream_h2_equivalent_kg_y=origin_h2, physical_sequence='conversion precedes carrier access; recovery follows carrier access', origin_access_mode=origin_access_mode, destination_access_mode=destination_access_mode, origin_access_km=od, destination_access_km=dd)

def evaluate(mode_id: str, **kwargs: Any) -> Dict[str, Any]:
    functions = {'GH2_ROAD': gh2_road, 'LH2_ROAD': lh2_road, 'NH3_ROAD': nh3_road, 'LOHC_ROAD': lohc_road, 'GH2_PIPELINE_NEW': gh2_pipeline_new, 'LH2_SEA_CHAIN': lambda **x: sea_chain('LH2', **x), 'NH3_SEA_CHAIN': lambda **x: sea_chain('NH3', **x), 'LOHC_SEA_CHAIN': lambda **x: sea_chain('LOHC', **x)}
    if mode_id not in functions:
        raise KeyError('unknown mode_id {0}'.format(mode_id))
    return functions[mode_id](**kwargs)
SUPPORTED_MODES = tuple(['GH2_ROAD', 'LH2_ROAD', 'NH3_ROAD', 'LOHC_ROAD', 'GH2_PIPELINE_NEW', 'LH2_SEA_CHAIN', 'NH3_SEA_CHAIN', 'LOHC_SEA_CHAIN'])
