from release_paths import release_root
from copy import deepcopy
import math
from bounded_pricing import price_od
from flow_bounds_v2 import FlowBounds
from proxy_lp_v2 import solve as solve_P
from verify_proxy import verify as verify_P

def price_scope(d, prod, api, sea, sids, dids, scenario, boundary, *, store, global_scope=False, seconds_per_od=600, guard=lambda **kw: None):
    from actual_raw import digest
    sids = sorted(sids)
    dids = sorted(dids)
    if len(sids) != len(set(sids)) or len(dids) != len(set(dids)):
        raise ValueError('DUPLICATE_SCOPE_ENDPOINT')
    if global_scope and (sids != sorted(d.supply_ids) or dids != sorted(d.demand_ids)):
        raise ValueError('GLOBAL_SCOPE_NOT_COMPLETE')
    bounds = FlowBounds(api)
    refs = []
    counts = dict(logical_leaves=0, raw_evaluated_leaves=0, certified_unreachable_leaves=0, columns=0)
    for i in sids:
        for j in dids:
            guard(atomic_boundary=True)
            key = 'PRICE_' + digest([boundary, scenario, i, j])
            bank = store.read(key)
            if bank is None:
                bank = price_od(d, prod, api, sea, i, j, scenario, boundary, seconds=seconds_per_od, bounds=bounds, guard=guard)
                store.commit(key, bank)
            if not bank['coverage']['complete'] or bank['coverage']['unresolved_count']:
                raise ValueError('UNCERTIFIED_PRICING_CHECKPOINT')
            if set(bank['supplies']) != {i} or set(bank['demands']) != {j}:
                raise ValueError('PRICE_ATOM_ENDPOINTS')
            refs.append(dict(supply_id=i, demand_id=j, key=key, payload_sha256=digest(bank)))
            for field in ('logical_leaves', 'raw_evaluated_leaves', 'certified_unreachable_leaves'):
                counts[field] += bank['coverage'][field]
            counts['columns'] += len(bank['columns'])
    return dict(schema='I7_COMPLETE_SCOPE_PRICE_INDEX_1', domain_identity=d.identity, scenario=scenario, boundary=boundary, supply_ids=sids, demand_ids=dids, global_scope=global_scope, atoms=refs, counts=counts, coverage=dict(complete=True, unresolved_count=0, endpoint_scope_complete=True, all_marine_branches_priced=True, no_I5_I6_threshold=True, no_I4_winner_import=True), formal_global_result=False)

def materialize_bank(index, store, *, positive_pairs=None):
    from actual_raw import digest
    output = dict(columns=[], requests={}, prices={}, gateways=[], supplies={}, demands={}, coverage=index['coverage'])
    for ref in index['atoms']:
        if positive_pairs is not None and (ref['supply_id'], ref['demand_id']) not in positive_pairs:
            continue
        b = store.read(ref['key'])
        if b is None or digest(b) != ref['payload_sha256']:
            raise ValueError('PRICING_INDEX_CHECKPOINT_MISMATCH')
        for kind in ('supplies', 'demands'):
            for k, v in b[kind].items():
                if k in output[kind] and output[kind][k] != v:
                    raise ValueError('SHARED_CAPACITY_CONFLICT')
                output[kind][k] = v
        output['columns'].extend(b['columns'])
        output['gateways'].extend(b['gateways'])
        for kind in ('requests', 'prices'):
            if set(output[kind]) & set(b[kind]):
                raise ValueError('CANDIDATE_KEY_COLLISION')
            output[kind].update(b[kind])
    output['columns'].sort(key=lambda r: r['key'])
    return output

def solve_priced_scope(index, store):
    from actual_raw import digest
    columns = []
    S = {}
    D = {}
    for ref in index['atoms']:
        b = store.read(ref['key'])
        if b is None or digest(b) != ref['payload_sha256']:
            raise ValueError('PRICE_CHECKPOINT_HASH')
        columns.extend(b['columns'])
        for values, addition in ((S, b['supplies']), (D, b['demands'])):
            for key, value in addition.items():
                if key in values and values[key] != value:
                    raise ValueError('SHARED_CAPACITY_CONFLICT')
                values[key] = value
    if set(S) != set(index['supply_ids']) or set(D) != set(index['demand_ids']):
        raise ValueError('SCOPE_CAPACITY_COVERAGE')
    result = solve_P(columns, S, D, coverage=index['coverage'])
    independent = verify_P(columns, S, D, result)
    positive_keys = set(result['flows'])
    positive_pairs = {(r['supply_id'], r['demand_id']) for r in columns if r['key'] in positive_keys}
    bank = materialize_bank(index, store, positive_pairs=positive_pairs)
    bank['supplies'] = S
    bank['demands'] = D
    return (result, independent, bank)

def physical_identity(cert):
    if cert['status'] != 'CERTIFIED_PHYSICAL':
        raise ValueError('UNCERTIFIED_PHYSICAL_INPUT')
    if cert.get('schema') == 'I7_COMPLETE_GRAPH_ORDERED_LU_PATH_1':
        r = cert['response']
        return dict(graph=cert['graph_sha256'], attachments=cert['runtime_attachment_registry_sha256'], origin=cert['origin'], destination=cert['destination'], distance=cert['distance_km'], ordered_path=r['physical_path_digest'], original_weight_upper=r['upper_attachment_graph_distance_km'], lower=r['lower_attachment_graph_distance_km_downward'], index=cert['index_sha256'])
    if cert.get('schema') == 'I7_EXACT_MARNET_ORDERED_PATH_1':
        return dict(identity=cert['certificate']['identity_sha256'], certificate=cert['certificate'], path=cert['path_sha256'])
    if 'geometry' in cert:
        return dict(graph=cert['graph_sha256'], origin=cert['origin'], destination=cert['destination'], distance=cert['distance_km'], geometry=cert['geometry'], reverse=cert['reverse_order'])
    raise ValueError('UNREGISTERED_ROUTE_CERTIFICATE_SCHEMA')

def actual_problem(bank, P, roads, sea_paths):
    from actual_raw import digest
    contributions = {}
    for k, q in P['flows'].items():
        ri = bank['requests'][k]['candidate']['route_inputs']
        contributions.setdefault((ri['supply_id'], ri['demand_id']), []).append(q)
    targets = {pair: math.fsum(qs) for pair, qs in contributions.items()}
    frozen = []
    requests = []
    paths = {}
    for (i, j), q in sorted(targets.items()):
        gateways = [{k: g[k] for k in ('branch_id', 'mode', 'gateway_id', 'export_port_id', 'import_port_id')} for g in bank['gateways'] if (g['supply_id'], g['demand_id']) == (i, j)]
        frozen.append(dict(supply_id=i, demand_id=j, proxy_net_kg_y=q, frozen_gateways=gateways))
    for k, r0 in sorted(bank['requests'].items()):
        r = deepcopy(r0)
        ri = r['candidate']['route_inputs']
        pair = (ri['supply_id'], ri['demand_id'])
        if pair not in targets:
            continue
        evidence = []
        legs = []
        if ri['mode'].endswith('_ROAD'):
            legs = [('direct_distance_km', pair[0], pair[1])]
        elif ri['mode'].endswith('_SEA_CHAIN'):
            if ri['origin_access'] != 'GH2_PIPELINE_NEW':
                legs.append(('origin_access_km', pair[0], ri['export_port_id']))
            if ri['destination_access'] != 'GH2_PIPELINE_NEW':
                legs.append(('destination_access_km', ri['import_port_id'], pair[1]))
            sc = sea_paths.get(ri['export_port_id'], ri['import_port_id'])
            identity = physical_identity(sc)
            if sc['distance_km'] != ri['sea_km']:
                raise ValueError('MARINE_DISTANCE_CHANGED_P_TO_A')
            paths[digest(identity)] = sc
            evidence.append(identity)
        for field, a, b in legs:
            cert = roads.get(a, b)
            if cert['status'] != 'CERTIFIED_PHYSICAL':
                raise RuntimeError('BLOCKED_TRUE_ROUTE:' + str(cert))
            identity = physical_identity(cert)
            ri[field] = cert['distance_km']
            evidence.append(identity)
            paths[digest(identity)] = cert
        proxy = ri['route_identity_sha256']
        ri['route_identity_sha256'] = digest(dict(proxy_identity=proxy, actual=evidence, route_inputs=ri))
        r['route_evidence'] = dict(status='CERTIFIED_PHYSICAL', evidence_sha256=digest(dict(proxy=r['route_evidence'], actual=evidence)), route_identity_sha256=ri['route_identity_sha256'])
        r['net_h2_kg_y'] = targets[pair]
        requests.append(r)
    if not requests:
        return (None, paths)
    first = requests[0]
    return (dict(schema='I7_FIXED_SUPPORT_RAW_PROBLEM_1', stage=1, scenario_id=first['scenario_id'], boundary_case=first['boundary_case'], candidate_requests=requests, supply_capacity_kg_y=bank['supplies'], demand_cap_kg_y=bank['demands'], rho_by_supply={i: 1.0 for i in bank['supplies']}, frozen_od=frozen), paths)
