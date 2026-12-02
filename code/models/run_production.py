"""Evaluate production costs from the archived project and electricity inputs."""
from pathlib import Path
import argparse
import csv
import json
import hashlib
from production import donor_weights, electricity_proxy, evaluate_production, uniform_hours_contracts
from compression import compressor_design

ROOT = Path(__file__).resolve().parents[2]

def read_csv(path):
    with Path(path).open(encoding='utf-8-sig', newline='') as handle:
        return list(csv.DictReader(handle))

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hours', choices=['baseline', 'uniform'], default='baseline')
    parser.add_argument('--input-directory', type=Path, default=ROOT/'data/model_inputs')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--check-inputs', action='store_true')
    args = parser.parse_args()
    name = 'production_contracts.csv' if args.hours == 'baseline' else 'production_contracts_uniform_hours.csv'
    archived = read_csv(args.input_directory/name)
    contracts = read_csv(args.input_directory/'production_contracts.csv')
    if args.hours == 'uniform':
        contracts=uniform_hours_contracts(contracts)
        for row,reference in zip(contracts,archived):
            if row != reference:raise ValueError('Uniform-hours inputs differ from the archived scenario')
    parameters = {r['technology_effective']: r for r in read_csv(args.input_directory/'electrolyser_parameters.csv')}
    energy = {r['supply_id']: r for r in read_csv(args.input_directory/'electricity_components.csv')}
    assert len(contracts) == 286 and len({r['supply_id'] for r in contracts}) == 143
    assert {'ALK', 'PEM'} <= set(parameters) and len(energy) == 143
    assert {(r['supply_id'],r['scenario']) for r in contracts} == {(i,s) for i in energy for s in ('ALK','PEM')}
    for row in contracts:
        row['warnings'] = ''
        assert row['technology'] in parameters
    if args.check_inputs:
        print(json.dumps({'projects':143,'production_records':286,'input_check':'passed','model_evaluations':0}))
        return
    if args.output is None:
        parser.error('--output is required when computing')
    weights = donor_weights(contracts, energy)
    results = []
    evidence = []
    for row in contracts:
        power = electricity_proxy(row, energy[row['supply_id']], weights[row['scenario']])
        value = evaluate_production(row, parameters[row['technology']], power, compressor_design, diagnostic_only=True)
        for key in ('version', 'diagnostic_only', 'status'):
            value.pop(key, None)
        value['power_contract'] = {k:power[k] for k in ('price_usd2024_kwh','weights')}
        results.append({'supply_id': row['supply_id'], 'technology_imputation': row['scenario'], **value})
        clean_row=dict(row);clean_row.pop('warnings',None)
        scenario='S1-'+row['scenario']+'-imputation'
        clean_row['scenario']=scenario
        inp={'source_id':row['supply_id'],'scenario':scenario,'row':clean_row,'parameters':parameters[row['technology']],'power':dict(value['power_contract'],supply_id=row['supply_id'],scenario=scenario)}
        kernel={k:value[k] for k in ('supply_id','lcoh_full_usd2024_kg','input_gross_kg_y','plant_gate_kg_y','model_available_kg_y','annual_component_costs_usd2024_y')}
        kernel.update(scenario=scenario,technology_effective=row['technology'])
        evidence.append({'input':inp,'kernel_output':kernel})
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x', encoding='utf-8') as handle:
        records=sorted([x['input'] for x in evidence],key=lambda x:(x['source_id'],x['scenario']))
        identity=hashlib.sha256(json.dumps(records,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
        json.dump({'production_evidence':evidence,'production_identity':{'input_catalog_sha256':identity,'operating_hours':args.hours},'electricity_weights':weights}, handle, indent=2)

if __name__ == '__main__':
    main()
