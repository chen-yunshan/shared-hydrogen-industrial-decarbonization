"""Evaluate the archived delivery-cost model or search eligible reference routes."""
from pathlib import Path
import argparse
import hashlib
import importlib.util
import json
import sys
ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / 'code/model_engine'
sys.dont_write_bytecode = True

def prepare_imports():
    for relative in ['', 'cost_components', 'gas_transport', 'delivery_cost', 'facility_domain', 'reference_search']:
        path = str(ENGINE / relative)
        if path not in sys.path:
            sys.path.append(path)

def cost_model():
    prepare_imports()
    from executor import create_executor
    return create_executor()

def build_transport_executor():
    return cost_model()

def reference_model(hours="baseline", pipeline_case="baseline", production_evidence=None):
    prepare_imports()
    from transport_integrity import verify_files
    from domain import ReferenceDomain
    from ref_common import FrozenProduction
    from sea_matrix import Stage1SeaMatrix
    from core_table import CoreBoundTable
    from bounded_search import ExactDualBoundedSearch
    from clone_backend import install
    verify_files(include_reference=True)
    raw = cost_model()
    install(True)
    domain = ReferenceDomain()
    production = FrozenProduction(production_evidence)
    if hours == 'uniform3750' and production_evidence is None:
        from uniform_production import UniformProduction
        production = UniformProduction()
    from uniform_production import validate_production_hours
    validate_production_hours(production, 'uniform' if hours == 'uniform3750' else 'baseline')
    sea = Stage1SeaMatrix(ROOT / 'data/reference_model/sea_distances')
    bounds = CoreBoundTable(ROOT / 'data/reference_model/marine_lower_bounds', expected_raw_dependency_hash=raw.dependency_hash)
    access = None
    if pipeline_case != 'baseline':
        from pipeline_overlay import apply_pipeline_case
        from pipeline_sensitivity import policy
        domain, raw, access = apply_pipeline_case(domain, raw, policy(pipeline_case))
    search = ExactDualBoundedSearch(domain, production, raw, sea, bounds, access)
    return (domain, production, raw, sea, search)

def reference_context(technology, boundary, facility, scale, production, raw, sea, domain):
    from reference_execution_session_v6 import stage1_context
    policy = ENGINE / 'cost_components/c0_service_region_policy.json'
    return stage1_context(scenario={'ALK': 'S1-ALK-imputation', 'PEM': 'S1-PEM-imputation'}[technology], boundary=boundary, demand_id=facility, q_ref_net_kg_y=scale * 1000000, raw_dependency_hash=raw.dependency_hash, production_catalog=production.inputs, distance_identity={'sea': sea.identity, 'land': domain.land.identities, 'compatibility': domain.compatibility.identity}, c0_policy_hash=hashlib.sha256(policy.read_bytes()).hexdigest())

def evaluate_delivery(request):
    """Evaluate a specified route, without a geographic route search."""
    raw = cost_model()
    from reference_scale_search_v6 import Context, Candidate, fingerprint, objective_cost
    from raw_eight_mode_interface_v6 import MODES
    from sea_access_assembly_v6 import SITES
    technology = request['technology_imputation']
    scenario = {'ALK': 'S1-ALK-imputation', 'PEM': 'S1-PEM-imputation'}[technology]
    h = fingerprint(request)
    context = Context(1, scenario, technology, request['boundary'], request['facility_id'], request['reference_scale_kt_y'] * 1000000, raw.dependency_hash, h, h, h, h)
    route = dict(request['route'])
    if route['mode'] not in MODES:
        raise ValueError('Unknown transport mode')
    if set(request['electricity_usd2024_kwh']) != set(SITES):
        raise ValueError('Electricity prices require SUPPLY, EXPORT_PORT, IMPORT_PORT and DEMAND')
    route.update(schema='V6_RAW_REFERENCE_ROUTE_INPUT_1', supply_id=request['supply_id'], demand_id=request['facility_id'], production_contract_sha256=h, electricity_usd2024_kwh=request['electricity_usd2024_kwh'], power_contracts={site: h for site in SITES}, source_pressure_bar_absolute=30.0, demand_pressure_bar_absolute=30.0, diesel_usd2024_l=request['diesel_usd2024_l'], route_identity_sha256=h)
    candidate = Candidate('route-' + h, request['supply_id'], request['production_cost_usd2024_kg'], route)
    result = raw(context, candidate)
    output = dict(status=result['status'], mode=route['mode'], facility_id=request['facility_id'], supply_id=request['supply_id'], technology_imputation=technology, boundary=request['boundary'], reference_scale_kt_y=request['reference_scale_kt_y'])
    if result['status'] == 'EVALUATED_RAW':
        output.update(net_delivery_kg_y=result['net_delivery_kg_y'], plant_gate_input_kg_y=result['upstream_h2_kg_y'], transport_cost_usd2024_kg=objective_cost(context, candidate, result, 'I3'), delivery_cost_usd2024_kg=objective_cost(context, candidate, result, 'I4'), route_recovery=result['route_recovery'], component_ledger=result['component_evidence'])
    else:
        output['reason'] = result.get('reason')
    return output

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check-inputs', action='store_true', help='Verify packaged files and initialise models without evaluating routes')
    parser.add_argument('--reference', action='store_true', help='Include the reference-search inputs in checks, or run a reference search')
    parser.add_argument('--production-evidence', type=Path, help='Production JSON generated by run_production.py; defaults to archived evidence')
    parser.add_argument('--hours', choices=['baseline', 'uniform3750'], default='baseline')
    parser.add_argument('--pipeline-case', choices=['baseline', 'joint_stress'], default='baseline')
    parser.add_argument('--request', type=Path, help='JSON describing one complete delivery route')
    parser.add_argument('--technology', choices=['ALK', 'PEM'], default='ALK')
    parser.add_argument('--boundary', choices=['C0', 'C1'], default='C1')
    parser.add_argument('--reference-scale', type=int, choices=[10, 30, 100], default=30, help='Net reference flow in kt/year')
    parser.add_argument('--facility', action='append', help='Facility identifier; repeat to select multiple facilities')
    parser.add_argument('--supply', action='append', help='Supply identifier; defaults to all eligible sources')
    parser.add_argument('--output', type=Path, default=ROOT / 'results/reference_costs/results.jsonl')
    args = parser.parse_args()
    if args.request and (args.hours != 'baseline' or args.pipeline_case != 'baseline'):
        parser.error('Scenario switches are used with --reference, not a supplied route request')
    if args.hours != 'baseline' and args.pipeline_case != 'baseline':
        parser.error('The operating-hour and pipeline comparisons are separate scenarios')
    if (args.hours != 'baseline' or args.pipeline_case != 'baseline') and args.reference_scale != 30:
        parser.error('Reference-cost sensitivity comparisons use 30 kt/year')
    if args.check_inputs:
        prepare_imports()
        from transport_integrity import verify_files
        report = verify_files(include_reference=args.reference)
        if args.reference:
            domain, production, raw, sea, search = reference_model(args.hours,args.pipeline_case,args.production_evidence)
            report.update(facilities=len(domain.demand_ids), supply_projects=len(domain.supply_ids), production_cases=len(production.outputs), ports=len(sea.ports))
        else:
            cost_model()
        report.update(status='passed', route_evaluations=0, model_calculations=0)
        print(json.dumps(report, indent=2))
        return
    if args.request:
        result = evaluate_delivery(json.loads(args.request.read_text()))
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + '\n')
        return
    if not (args.reference and args.facility):
        parser.error('Use --check-inputs, --request, or --reference with --facility')
    domain, production, raw, sea, search = reference_model(args.hours,args.pipeline_case,args.production_evidence)
    for facility in args.facility:
        if facility not in domain.demand_ids:
            raise ValueError('Unknown facility ' + facility)
    supplies = args.supply or domain.supply_ids
    if not set(supplies).issubset(domain.supply_ids):
        raise ValueError('Unknown supply project')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x') as out:
        for facility in args.facility:
            ctx = reference_context(args.technology, args.boundary, facility, args.reference_scale, production, raw, sea, domain)
            for supply in supplies:
                result = search.run(ctx, supply)
                row = dict(facility_id=facility, supply_id=supply, technology_imputation=args.technology, boundary=args.boundary, reference_scale_kt_y=args.reference_scale, operating_hours=args.hours, pipeline_case=args.pipeline_case, transport_minimum=result['answers']['I3'], delivery_minimum=result['answers']['I4'], transport_route=result['winner_evidence']['I3'], delivery_route=result['winner_evidence']['I4'])
                out.write(json.dumps(row, allow_nan=False) + '\n')
if __name__ == '__main__':
    main()
