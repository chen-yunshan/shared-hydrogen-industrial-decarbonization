"""Aggregate candidate supply from complete bilateral reference-cost results."""
from pathlib import Path
import argparse
import json
import pandas as pd
from potential_supply import add_context_rows

ROOT = Path(__file__).resolve().parents[2]

def read_table(path):
    return pd.read_parquet(path) if path.suffix == '.parquet' else pd.read_csv(path)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bilateral', required=True, type=Path)
    parser.add_argument('--production', required=True, type=Path)
    parser.add_argument('--demand', required=True, type=Path)
    parser.add_argument('--thresholds', type=Path, default=ROOT/'config/cost_thresholds.json')
    parser.add_argument('--output-directory', type=Path)
    parser.add_argument('--check-inputs', action='store_true')
    args = parser.parse_args()
    specification = json.loads(args.thresholds.read_text())
    bilateral = read_table(args.bilateral).rename(columns={'technology_imputation':'scenario_id','reference_cost_status':'i4_status','reference_cost_usd2024_kg':'i4_cost','minimum_tied_recovery':'i4_comin_min_recovery','minimum_certified':'i4_strict','tied_recovery_certified':'i4_tie_cert'})
    bilateral['i4_status']=bilateral['i4_status'].replace({'finite_cost':'PASS_MINIMUM_WITHIN_REGISTERED_TOLERANCE','no_eligible_route':'NO_ELIGIBLE_CANDIDATE_IN_REGISTERED_DOMAIN'})
    if args.production.suffix=='.json':
        evidence=json.loads(args.production.read_text())['production_evidence']
        nodes={r['node_id']:r for r in json.loads((ROOT/'data/reference_model/gateway_catalog.json').read_text())['nodes']}
        rows=[]
        for value in evidence:
            out=value['kernel_output'];row=value['input']['row'];node=nodes[out['supply_id']]
            rows.append(dict(scenario_id=out['scenario'].replace('S1-','').replace('-imputation',''),supply_id=out['supply_id'],model_available_kg_y=out['model_available_kg_y'],plant_gate_kg_y=out['plant_gate_kg_y'],iso3=row['iso3'],lon=node['lon'],lat=node['lat']))
        production=pd.DataFrame(rows)
    else:production=read_table(args.production).rename(columns={'technology_imputation':'scenario_id'})
    demand=read_table(args.demand)
    required={'scenario_id','technology_case','boundary_case','q_ref_net_kg_y','supply_id','demand_id','unresolved_count','i4_status','i4_strict','i4_tie_cert','i4_comin_min_recovery','i4_cost','stable_key'}
    if not required <= set(bilateral):raise ValueError('Missing bilateral reference-cost columns '+str(required-set(bilateral)))
    if demand['demand_id'].nunique()!=1148:raise ValueError('Expected 1148 facilities')
    if production['supply_id'].nunique()!=143:raise ValueError('Expected 143 supply projects')
    for key,group in bilateral.groupby(['scenario_id','boundary_case','q_ref_net_kg_y']):
        if len(group)!=143*1148 or group.duplicated(['supply_id','demand_id']).any():raise ValueError('Incomplete bilateral rectangle '+str(key))
    if args.check_inputs:
        print(json.dumps({'input_check':'passed','bilateral_rows':len(bilateral),'facilities':1148,'supply_projects':143,'aggregation_runs':0}))
        return
    if args.output_directory is None:parser.error('--output-directory is required when aggregating')
    frames = {'activation': [], 'i5d': [], 'i5s': []}
    audits = []
    for _, context in bilateral.groupby(['scenario_id', 'boundary_case', 'q_ref_net_kg_y'], sort=True):
        add_context_rows(context, production, demand, specification['thresholds_usd2024_kg'], specification['threshold_identity'], frames, audits)
    args.output_directory.mkdir(parents=True, exist_ok=False)
    names = {'activation': 'candidate_connections', 'i5d': 'facility_potential_supply', 'i5s': 'source_candidate_demand'}
    for key, name in names.items():
        table=pd.concat(frames[key],ignore_index=True).drop(columns=['stable_key','threshold_stable_key','source_bilateral_key','threshold_mask','nonconserving_potential_opportunity'],errors='ignore')
        table=table.rename(columns={'scenario_id':'technology_imputation','i4_min_delivered_cost_usd2024_kg':'reference_cost_usd2024_kg','eta_i4_cominimum_lower_bound':'minimum_tied_recovery'})
        if 'status' in table:table['status']=table['status'].replace({'PASS_CERTIFIED_POINT_VALUE':'connected','ZERO_NO_CERTIFIED_CATCHMENT_EDGE':'no_candidate_within_threshold'})
        if 'activation_status' in table:table['activation_status']=table['activation_status'].replace({'ENTERS_REGISTERED_CATCHMENT':'included_at_one_or_more_thresholds','CERTIFIED_OUTSIDE_ALL_REGISTERED_THRESHOLDS':'outside_all_thresholds'})
        table.to_parquet(args.output_directory/(name+'.parquet'),index=False)
    pd.DataFrame(audits).to_csv(args.output_directory/'aggregation_checks.csv', index=False)

if __name__ == '__main__':
    main()
