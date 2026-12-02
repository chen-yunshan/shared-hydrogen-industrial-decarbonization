"""Production evidence for the uniform annual operating-hours comparison."""
from pathlib import Path
from copy import deepcopy
from types import SimpleNamespace
import json
import csv

ROOT=Path(__file__).resolve().parents[1]

def validate_production_hours(production, hours):
    """Match supplied production records to the selected operating-hours case."""
    name = 'production_contracts.csv' if hours == 'baseline' else 'production_contracts_uniform_hours.csv'
    with (ROOT/'data/model_inputs'/name).open(encoding='utf-8-sig', newline='') as handle:
        expected = {(row['supply_id'], 'S1-'+row['scenario']+'-imputation'): float(row['equivalent_flh_y'])
                    for row in csv.DictReader(handle)}
    actual = {key: float(record['row']['equivalent_flh_y']) for key, record in production.inputs.records.items()}
    if actual != expected:
        raise ValueError('Production evidence does not match the selected '+hours+' operating-hours case')

class UniformProduction:
    def __init__(self):
        from reference_scale_search_v6 import fingerprint
        b=json.loads((ROOT/'data/model_inputs/production_evidence_uniform.json').read_text())
        self.outputs={(r['kernel_output']['supply_id'],r['kernel_output']['scenario']):r['kernel_output'] for r in b['production_evidence']}
        records={(r['input']['source_id'],r['input']['scenario']):r['input'] for r in b['production_evidence']}
        if len(self.outputs)!=286 or len(records)!=286:raise ValueError('Expected 286 production records')
        self.inputs=SimpleNamespace(records=records,catalog_hash=fingerprint([records[k] for k in sorted(records)]))
        self.identity=b['production_identity'];self.identity_hash=fingerprint(self.identity);self.lookups=0
    def evaluate(self,sid,sc):
        self.lookups+=1
        return deepcopy(self.outputs[sid,sc])

def replace_production(domain,previous,selector):
    from reference_scale_search_v6 import fingerprint
    from flow_domain import DomainResolver
    from selection_interface import SelectionInterface
    production=UniformProduction()
    if set(previous.outputs)!=set(production.outputs):raise ValueError('Production populations differ')
    identity=dict(operating_hours=3750,production=production.identity)
    domain.identity=dict(domain.identity,uniform_operating_hours=identity)
    selector.raw.dependency_hash=fingerprint(dict(parent=selector.raw.dependency_hash,uniform_operating_hours=identity))
    selector.P.domain=DomainResolver(selector.raw);selector.P.A=SelectionInterface(selector.raw)
    return domain,production,selector
