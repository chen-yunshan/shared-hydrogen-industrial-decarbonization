from release_paths import release_root
from dataclasses import asdict
import hashlib
import json
import math
from pathlib import Path
import sys
from nh3_asu import AssemblyOverlay, POLICY, digest
HERE = Path(__file__).resolve().parent
GH2 = HERE.parent / 'gas_transport'
sys.dont_write_bytecode = True
if str(GH2) not in sys.path:
    sys.path.append(str(GH2))
from adapter import raw_executor

def _build_executor():
    raw = raw_executor()
    raw.carrier = AssemblyOverlay(raw.carrier, sea=False)
    raw.sea = AssemblyOverlay(raw.sea, sea=True)
    raw.dependencies.update(release_id=POLICY['release_id'], carrier_road=raw.carrier.dependencies, sea=raw.sea.dependencies, release_code={n: hashlib.sha256((HERE / n).read_bytes()).hexdigest() for n in ('executor.py', 'nh3_asu.py', 'policy.json', 'schema.json', 'cache.py')})
    raw.dependency_hash = digest(raw.dependencies)
    return raw

def create_executor():
    from transport_integrity import verify_files
    verify_files()
    return _build_executor()

def evaluate_request(raw, request):
    from reference_scale_search_v6 import Context, Candidate, objective_cost
    from raw_eight_mode_interface_v6 import MODES
    from sea_access_assembly_v6 import SITES
    if request.get('schema') != 'EIGHT_MODE_REQUEST_V1' or set(request) != {'schema', 'context', 'candidate'}:
        raise ValueError('REQUEST_SCHEMA')
    ctx = dict(request['context'])
    c = request['candidate']
    r = c['route_inputs']
    if 'formula_dependency_hash' in ctx and ctx['formula_dependency_hash'] != raw.dependency_hash:
        raise ValueError('STALE_FORMULA_HASH')
    ctx['formula_dependency_hash'] = raw.dependency_hash
    context = Context(**ctx)
    candidate = Candidate(**c)
    if r.get('mode') not in MODES:
        raise ValueError('MODE')
    if r.get('demand_id') != context.demand_id:
        raise ValueError('DEMAND_ID')
    if not isinstance(ctx['stage'], int) or isinstance(ctx['stage'], bool):
        raise ValueError('STAGE')

    def number(v):
        return not isinstance(v, bool) and isinstance(v, (int, float)) and math.isfinite(v) and (v >= 0)
    if not number(candidate.production_usd2024_per_kg_gate) or not number(r['diesel_usd2024_l']):
        raise ValueError('PRICE')
    if set(r['electricity_usd2024_kwh']) != set(SITES) or not all((number(v) for v in r['electricity_usd2024_kwh'].values())):
        raise ValueError('POWER_PRICES')
    if r['mode'].endswith('_SEA_CHAIN'):
        if any((r[k] not in ('CARRIER_ROAD', 'GH2_ROAD', 'GH2_PIPELINE_NEW') for k in ('origin_access', 'destination_access'))):
            raise ValueError('ACCESS_MODE')
        distances = ('origin_access_km', 'sea_km', 'destination_access_km')
    else:
        distances = ('direct_distance_km',)
    if not all((number(r[k]) for k in distances)):
        raise ValueError('DISTANCE')
    result = raw(context, candidate)
    result.update(release_id=POLICY['release_id'], request_hash=digest(request), evaluation_scope='route_cost', cache_key=digest({'release': POLICY['release_id'], 'dependencies': raw.dependency_hash, 'context': asdict(context), 'candidate': asdict(candidate)}))
    if result['status'] == 'EVALUATED_RAW':
        result['transport_unit_usd2024_kg'] = objective_cost(context, candidate, result, 'I3')
        result['complete_delivery_unit_usd2024_kg'] = objective_cost(context, candidate, result, 'I4')
    return result
