"""Candidate-source counts, potential delivery and shared-source links."""
from __future__ import annotations
import hashlib
import json
from typing import Any
import numpy as np
import pandas as pd
THRESHOLD_LABELS = ('p10', 'p25', 'p50', 'p75', 'p90', 'p95')
MINIMUM = 'PASS_MINIMUM_WITHIN_REGISTERED_TOLERANCE'
EMPTY = 'NO_ELIGIBLE_CANDIDATE_IN_REGISTERED_DOMAIN'
POINT_PASS = 'PASS_CERTIFIED_POINT_VALUE'
ZERO = 'ZERO_NO_CERTIFIED_CATCHMENT_EDGE'

def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)

def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode('utf-8')).hexdigest()

def stable_key(prefix: str, identity: dict[str, Any]) -> str:
    return prefix + '-' + digest(identity)

def output_key(prefix, scenario, boundary, scale, label, node_field, node_id):
    return stable_key(prefix, {'scenario_id': scenario, 'boundary_case': boundary, 'q_ref_net_kg_y': int(scale), 'threshold_label': label, node_field: node_id})

def add_context_rows(context: pd.DataFrame, production: pd.DataFrame, demands: pd.DataFrame, thresholds: dict[str, float], threshold_key: str, frames: dict[str, list[pd.DataFrame]], audits: list[dict]) -> None:
    scenario = str(context['scenario_id'].iloc[0])
    technology = str(context['technology_case'].iloc[0])
    boundary = str(context['boundary_case'].iloc[0])
    scale = int(context['q_ref_net_kg_y'].iloc[0])
    supply = production[production['scenario_id'] == scenario].sort_values('supply_id', kind='mergesort').reset_index(drop=True)
    demand = demands.sort_values('demand_id', kind='mergesort').reset_index(drop=True)
    supply_ids = supply['supply_id'].tolist()
    demand_ids = demand['demand_id'].tolist()
    ns, nd = (len(supply_ids), len(demand_ids))
    if ns != 143 or nd != 1148 or len(context) != ns * nd:
        raise ValueError('CONTEXT_RECTANGLE_MISMATCH')
    if context.duplicated(['supply_id', 'demand_id']).any():
        raise ValueError('DUPLICATE_BILATERAL_KEY')
    if int(context['unresolved_count'].sum()) != 0:
        raise ValueError('BLOCKED_NOT_ESTIMABLE_UNRESOLVED_EDGE_PRESENT')
    if not set(context['i4_status']).issubset({MINIMUM, EMPTY}):
        raise ValueError('UNREGISTERED_BILATERAL_STATUS')
    passed = context['i4_status'] == MINIMUM
    if not context.loc[passed, 'i4_strict'].astype(bool).all() or not context.loc[passed, 'i4_tie_cert'].astype(bool).all():
        raise ValueError('UNCERTIFIED_BILATERAL_MINIMUM_OR_EFFICIENCY')
    eta_pass = context.loc[passed, 'i4_comin_min_recovery'].to_numpy(dtype=np.float64)
    if len(eta_pass) and (not np.all(np.isfinite(eta_pass)) or np.any(eta_pass <= 0) or np.any(eta_pass > 1)):
        raise ValueError('INVALID_CONSERVATIVE_EFFICIENCY')
    si_map = {value: idx for idx, value in enumerate(supply_ids)}
    di_map = {value: idx for idx, value in enumerate(demand_ids)}
    si = context['supply_id'].map(si_map).to_numpy(dtype=np.int64)
    di = context['demand_id'].map(di_map).to_numpy(dtype=np.int64)
    if np.any(si < 0) or np.any(di < 0):
        raise ValueError('NODE_DOMAIN_MISMATCH')
    cost = np.full((ns, nd), np.inf, dtype=np.float64)
    eta = np.full((ns, nd), np.nan, dtype=np.float64)
    pass_array = passed.to_numpy()
    cost[si[pass_array], di[pass_array]] = context.loc[passed, 'i4_cost'].to_numpy(dtype=np.float64)
    eta[si[pass_array], di[pass_array]] = eta_pass
    supply_amount = supply['model_available_kg_y'].to_numpy(dtype=np.float64)
    demand_amount = demand['model_demand_kg_y'].to_numpy(dtype=np.float64)
    if not np.allclose(supply['model_available_kg_y'], supply['plant_gate_kg_y'], rtol=0, atol=0):
        raise ValueError('STAGE1_SUPPLY_GATE_AVAILABLE_MISMATCH')
    if not np.all(supply_amount > 0) or not np.all(demand_amount > 0):
        raise ValueError('NONPOSITIVE_SUPPLY_OR_DEMAND')
    activation = context.loc[passed, ['stable_key', 'supply_id', 'scenario_id', 'technology_case', 'boundary_case', 'demand_id', 'q_ref_net_kg_y', 'i4_cost', 'i4_comin_min_recovery']].copy()
    activation = activation.rename(columns={'stable_key': 'source_bilateral_key', 'i4_cost': 'i4_min_delivered_cost_usd2024_kg', 'i4_comin_min_recovery': 'eta_i4_cominimum_lower_bound'})
    mask = np.zeros(len(activation), dtype=np.uint8)
    activation_cost = activation['i4_min_delivered_cost_usd2024_kg'].to_numpy(dtype=np.float64)
    first_rank = np.full(len(activation), 6, dtype=np.int8)
    for rank, label in enumerate(THRESHOLD_LABELS):
        flag = activation_cost <= thresholds[label]
        activation['in_' + label] = flag
        mask |= flag.astype(np.uint8) << rank
        first_rank[(first_rank == 6) & flag] = rank
    activation['threshold_mask'] = mask
    activation['first_included_threshold'] = [THRESHOLD_LABELS[x] if x < 6 else 'ABOVE_P95' for x in first_rank]
    activation['activation_status'] = np.where(mask > 0, 'ENTERS_REGISTERED_CATCHMENT', 'CERTIFIED_OUTSIDE_ALL_REGISTERED_THRESHOLDS')
    activation['threshold_stable_key'] = threshold_key
    activation['stable_key'] = [stable_key('CATCH', {'source_bilateral_key': key, 'threshold_stable_key': threshold_key}) for key in activation['source_bilateral_key']]
    frames['activation'].append(activation.sort_values('source_bilateral_key', kind='mergesort'))
    for label in THRESHOLD_LABELS:
        p = thresholds[label]
        w = np.isfinite(cost) & (cost <= p)
        n_supply = w.sum(axis=0).astype(np.int64)
        n_demand = w.sum(axis=1).astype(np.int64)
        deliverable = np.where(w, supply_amount[:, None] * eta, 0.0).sum(axis=0, dtype=np.float64)
        i5_ratio = deliverable / demand_amount
        demand_market = np.where(w, demand_amount[None, :], 0.0).sum(axis=1, dtype=np.float64)
        source_market = np.where(w, demand_amount[None, :] / eta, 0.0).sum(axis=1, dtype=np.float64)
        demand_status = np.where(n_supply > 0, POINT_PASS, ZERO)
        supply_status = np.where(n_demand > 0, POINT_PASS, ZERO)
        common = {'scenario_id': scenario, 'technology_case': technology, 'boundary_case': boundary, 'q_ref_net_kg_y': scale, 'threshold_label': label, 'threshold_usd2024_kg': p, 'threshold_stable_key': threshold_key}
        dframe = demand[['demand_id', 'country_iso3', 'sector', 'lon', 'lat', 'model_demand_kg_y']].copy()
        for key, value in common.items():
            dframe[key] = value
        dframe['reachable_supply_count'] = n_supply
        dframe['potential_deliverable_supply_kg_y'] = deliverable
        dframe['potential_supply_to_demand_ratio'] = i5_ratio
        dframe['status'] = demand_status
        dframe['nonconserving_potential_opportunity'] = True
        dframe['stable_key'] = [output_key('I5D', scenario, boundary, scale, label, 'demand_id', value) for value in demand_ids]
        frames['i5d'].append(dframe)
        sframe = supply[['supply_id', 'iso3', 'lon', 'lat', 'model_available_kg_y']].copy().rename(columns={'iso3': 'country_iso3'})
        for key, value in common.items():
            sframe[key] = value
        sframe['reachable_demand_count'] = n_demand
        sframe['potential_demand_kg_y'] = demand_market
        sframe['potential_source_equivalent_demand_kg_y'] = source_market
        sframe['status'] = supply_status
        sframe['stable_key'] = [output_key('I5S', scenario, boundary, scale, label, 'supply_id', value) for value in supply_ids]
        frames['i5s'].append(sframe)
        audits.append({**common, 'certified_finite_bilateral_count': int(passed.sum()), 'certified_empty_bilateral_count': int((~passed).sum()), 'unresolved_bilateral_count': 0, 'catchment_edge_count': int(w.sum()), 'reachable_demand_count': int((n_supply > 0).sum()), 'reachable_supply_count': int((n_demand > 0).sum()), 'status': 'PASS_CERTIFIED_I5_AGGREGATION'})
