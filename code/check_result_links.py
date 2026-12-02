#!/usr/bin/env python3
"""Check plotted facility quantities against the archived model results."""
from pathlib import Path
import json
import numpy as np
import pandas as pd


def main():
    root = Path(__file__).resolve().parents[1]
    data = root/'data'
    ref = pd.read_parquet(data/'results/baseline/facility_reference_costs.parquet')
    selected = ref.loc[(ref.technology_imputation=='ALK') & (ref.boundary_case=='C1') & (ref.q_ref_net_kg_y==30_000_000)]
    figures = data/'figures'
    report=[]

    def compare(plot, result, fields, name):
        merged=plot.merge(result, on='demand_id', how='left', suffixes=('_plot','_result'), validate='one_to_one',indicator=True)
        assert merged['_merge'].eq('both').all(), name
        for c in fields:
            np.testing.assert_allclose(merged[c+'_plot'].to_numpy(float),merged[c+'_result'].to_numpy(float),
                                       rtol=2e-12,atol=1e-10,equal_nan=True,err_msg=name+' '+c)
        report.append({'comparison':name,'matched_facilities':len(merged),'fields':fields})

    compare(pd.read_csv(figures/'figure_2/all_facilities.csv'),selected,
            ['reference_cost_usd2024_kg','lon','lat'],'Figure 2 reference costs')
    potential=pd.read_parquet(data/'results/baseline/facility_potential_supply.parquet')
    potential=potential.loc[(potential.technology_imputation=='ALK') & (potential.boundary_case=='C1') &
                            (potential.q_ref_net_kg_y==30_000_000) & (potential.threshold_label=='p50')]
    compare(pd.read_csv(figures/'figure_3/connected_facilities.csv'),potential,
            ['reachable_supply_count','potential_deliverable_supply_kg_y','potential_supply_to_demand_ratio'],
            'Figure 3 candidate supply')
    allocation=pd.read_parquet(data/'results/baseline/facility_allocated_delivery.parquet')
    allocation=allocation.loc[(allocation.technology_imputation=='ALK') & (allocation.boundary_case=='C1')]
    compare(pd.read_csv(figures/'figure_4/all_facilities.csv'),allocation,
            ['actual_net_kg_y','average_delivery_usd2024_kg','demand_cap_kg_y'],'Figure 4 allocated service')
    out=root/'results'
    out.mkdir(exist_ok=True)
    (out/'result_link_checks.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))


if __name__=='__main__':
    main()
