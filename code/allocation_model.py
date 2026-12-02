"""Capacity-constrained delivery and conditional transport-cost allocation."""
from pathlib import Path
import argparse
import hashlib
import importlib.util
import json
import os
import sys
from types import SimpleNamespace
from copy import deepcopy

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT/'code/model_engine'
BASE = ENGINE/'capacity_allocation'
SEARCH = BASE/'algorithms/candidate_search'
ROUTES = BASE/'algorithms/flow_solver'
PREVIOUS = BASE/'algorithms/component_cache'
ACTIVE = {'hours':'baseline','pipeline':'baseline','output':None,'production_evidence':None}

def prepare_imports():
    from transport_model import prepare_imports as transport_imports
    transport_imports()
    for p in (ENGINE,BASE/'numerical_bounds',SEARCH,PREVIOUS,ROUTES,BASE,ENGINE/'conditional_allocation',ENGINE/'actual_delivery'):
        if str(p) not in sys.path:sys.path.append(str(p))

def source_identity():
    h=hashlib.sha256()
    for directory in ('actual_delivery','conditional_allocation','capacity_allocation'):
        for p in sorted((ENGINE/directory).rglob('*.py')):
            h.update(p.relative_to(ENGINE).as_posix().encode());h.update(p.read_bytes())
    for name in ('allocation_model.py','allocation_run.py','pipeline_sensitivity.py','uniform_production.py'):
        p=ROOT/'code'/name;h.update(name.encode());h.update(p.read_bytes())
    return h.hexdigest()

def production_identity():
    _,production,_=initialize()
    return production.identity

def initialize():
    prepare_imports()
    from domain import ReferenceDomain
    from ref_common import FrozenProduction
    spec=importlib.util.spec_from_file_location('allocation_selector',ENGINE/'conditional_allocation/entry.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    domain,production,selector=ReferenceDomain(),FrozenProduction(ACTIVE['production_evidence']),module.ConditionalSelector()
    if ACTIVE['hours']=='uniform' and not ACTIVE['production_evidence']:
        from uniform_production import replace_production
        domain,production,selector=replace_production(domain,production,selector)
    from uniform_production import validate_production_hours
    validate_production_hours(production, ACTIVE['hours'])
    if ACTIVE['pipeline']!='baseline':
        from pipeline_sensitivity import initialize_with,policy
        domain,production,selector=initialize_with(lambda:(domain,production,selector),policy(ACTIVE['pipeline']))
    from flow_domain import DomainResolver
    from selection_interface import SelectionInterface
    selector.P.domain=DomainResolver(selector.raw);selector.P.A=SelectionInterface(selector.raw)
    return domain,production,selector

def execution_contract():
    return json.loads((ROOT/'config/allocation.json').read_text())

def load_state(run):
    prepare_imports()
    from controls import digest
    run=Path(run).resolve();launch=json.loads((run/'launch_contract.json').read_text());c=execution_contract()
    if launch['execution_contract']!=c or launch['model_identity']!=source_identity():
        raise ValueError('The model or configuration has changed since this run started')
    if launch.get('production_identity') != production_identity():
        raise ValueError('Production inputs differ from this allocation run')
    if launch['scenario'] not in c['scenarios'] or launch['boundary'] not in c['boundaries']:
        raise ValueError('Unknown allocation configuration')
    return run,launch,c,dict(schema='I7_OPTIMIZED_LAZY_ATOMS_1',launch_sha256=digest(launch))

def configure(output,hours='baseline',pipeline='baseline',production_evidence=None):
    ACTIVE.update(output=str(Path(output).resolve()),hours=hours,pipeline=pipeline,production_evidence=str(Path(production_evidence).resolve()) if production_evidence else None)
    os.environ['HYDROGEN_ALLOCATION_OPTIONS']=json.dumps(ACTIVE)
    prepare_imports()
    import optimized_pipeline,repair_sourcewise,benchmark
    if getattr(optimized_pipeline,'_public_case',None) != (hours,pipeline):
        if pipeline != 'baseline':
            import coupled_pipe_bound as bound,conditional_cost_bounds as inherited
            from pipeline_sensitivity import pipeline_interval,policy
            p=policy(pipeline); original_interval=bound.pipe_body_interval
            def interval(a,b):return pipeline_interval(p,original_interval,bound,a,b)
            bound.pipe_body_interval=interval;inherited.pipe_body_interval=interval
        optimized_pipeline._public_case=(hours,pipeline)
    optimized_pipeline.contract=execution_contract
    optimized_pipeline.load_state=load_state
    optimized_pipeline.selected_solve=repair_sourcewise.solve_sources
    optimized_pipeline.initialize=initialize
    optimized_pipeline.ROOT_CACHE=Path(output)/'candidate_bounds'
    benchmark.initialize=initialize
    return optimized_pipeline

def check_inputs():
    prepare_imports()
    from transport_integrity import verify_files
    report=verify_files(include_reference=True)
    domain,production,selector=initialize()
    assert len(domain.supply_ids)==143 and len(domain.demand_ids)==1148 and len(production.outputs)==286
    assert (ROOT/'data/allocation_model/logical_domain_census.csv').is_file()
    import optimized_pipeline,repair_sourcewise,root_census
    optimized_pipeline.baseline_driver()
    from coupled_pipe_bound import CoupledPipeAdapter
    CoupledPipeAdapter(selector,'tight')
    from certified_batch_engine import module as allocation_solver_module
    from fused_price import FusedPrice
    allocation_solver_module()
    FusedPrice(selector)
    report.update(supply_projects=143,facilities=1148,production_cases=286,allocation_selector=type(selector).__name__,model_evaluations=0)
    try:
        from road_model import check_inputs as road_inputs
        report['roads']=road_inputs()
    except ImportError:
        report['roads']='Road component is not installed'
        raise
    return report

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check-inputs',action='store_true')
    parser.add_argument('--production-evidence',type=Path,help='Optional production JSON generated from the input data')
    parser.add_argument('--technology',choices=['ALK','PEM'],default='ALK')
    parser.add_argument('--boundary',choices=['C0','C1'],default='C1')
    parser.add_argument('--hours',choices=['baseline','uniform'],default='baseline')
    parser.add_argument('--pipeline',choices=['baseline','capital_stress','distance_stress','joint_stress'],default='baseline')
    parser.add_argument('--output-directory',type=Path,default=ROOT/'results/capacity_allocation')
    args=parser.parse_args()
    if args.hours=='uniform' and args.pipeline!='baseline':parser.error('Combined operating-hours and pipeline stress was not evaluated')
    pipeline=configure(args.output_directory,args.hours,args.pipeline,args.production_evidence)
    if args.check_inputs:
        print(json.dumps(check_inputs(),indent=2));return
    from allocation_run import prepare_bounds,prepare_run,export_results
    prepare_bounds(args.output_directory)
    run=prepare_run(args.output_directory,args.technology,args.boundary)
    for phase in execution_contract()['phase_order']:
        pipeline.execute_phase(run,phase)
    export_results(run)
    print(json.dumps({'output_directory':str(run),'completed_phases':execution_contract()['phase_order']}))

if os.environ.get('HYDROGEN_ALLOCATION_OPTIONS') and __name__!='__main__':
    options=json.loads(os.environ['HYDROGEN_ALLOCATION_OPTIONS'])
    configure(options['output'],options['hours'],options['pipeline'],options.get('production_evidence'))
if __name__=='__main__':
    sys.modules['allocation_model']=sys.modules[__name__]
    main()
