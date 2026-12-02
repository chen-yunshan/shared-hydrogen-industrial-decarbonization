from release_paths import release_root
import heapq, itertools, time
from dataclasses import asdict
from types import SimpleNamespace
from flow_bounds import FlowBounds

def price_od(d, prod, api, sea, sid, jid, scenario, boundary, *, seconds=180.0, bounds=None, guard=lambda: None):
    from actual_raw import digest
    from native_transport_adapter_v6 import OPTIONS
    t = time.monotonic()
    bounds = bounds or FlowBounds(api)
    production = prod.evaluate(sid, scenario)
    S = production['model_available_kg_y']
    D = float(d.compatibility.rows[jid]['model_demand_kg_y'])
    cp = production['lcoh_full_usd2024_kg']
    ctx = SimpleNamespace(stage=1, demand_id=jid, boundary_case=boundary, scenario_id=scenario)
    blocks = []
    heaps = {}
    requests = {}
    priced = {}
    certs = []
    logical = 0
    unreachable = 0
    heap_count = 0

    def check():
        guard()
        if time.monotonic() - t > seconds:
            raise RuntimeError('UNRESOLVED_RESOURCE_COMPLETE_BRANCH_PRICING')

    def request(b, cert, c):
        return dict(schema='I7_ACTUAL_RAW_REQUEST_1', stage=1, scenario_id=scenario, boundary_case=boundary, net_h2_kg_y=1.0, candidate=asdict(c), route_evidence=dict(status='CERTIFIED_PHYSICAL', evidence_sha256=digest(dict(block=b, certificate=cert)), route_identity_sha256=c.route_inputs['route_identity_sha256']))

    def evaluate(r):
        k = r['candidate']['candidate_id']
        if k not in priced:
            check()
            z = api.price(r, supply_kg_y=S, demand_kg_y=D)
            if z['status'] != 'READY_CERTIFIED_PROXY_COST_INPUT':
                raise RuntimeError('UNRESOLVED_BRANCH_CANDIDATE:' + str(z))
            requests[k] = r
            priced[k] = z
        return k

    def materialize(index, mode, vessel, a, b):
        block, cert = blocks[index]
        for c in d.candidates(block, context=ctx, production_result=production, production_contract_sha256=prod.identity_hash, sea_certificate=cert, sea_identity_sha256=sea.identity_hash):
            ri = c.route_inputs
            if (ri['mode'], ri['vessel_id'], ri['origin_access'], ri['destination_access']) == (mode, vessel, a, b):
                return request(block, cert, c)
        raise ValueError('MATERIALIZATION_DOMAIN_MISMATCH')
    kept = []
    for block in d.blocks(sid, jid, boundary):
        check()
        logical += block['logical_leaf_count']
        if block['kind'] == 'LAND':
            for c in d.candidates(block, context=ctx, production_result=production, production_contract_sha256=prod.identity_hash):
                kept.append(evaluate(request(block, block['certificate'], c)))
            continue
        cert = sea.query(block['origin_gateway']['port_id'], block['destination_gateway']['port_id'])
        if cert['status'] == 'UNREACHABLE':
            if cert.get('certificate') != 'DIFFERENT_COMPLETE_FROZEN_MARNET_COMPONENTS':
                raise ValueError('UNCERTIFIED_UNREACHABLE')
            unreachable += block['logical_leaf_count']
            continue
        if cert['status'] != 'REACHABLE':
            raise RuntimeError('UNRESOLVED_MARINE_PHYSICS')
        index = len(blocks)
        blocks.append((block, cert))
        for mode in sorted(block['allowed_sea_modes']):
            for vessel, oa, da in itertools.product(OPTIONS[mode], block['origin_access_options'], block['destination_access_options']):
                ri = dict(mode=mode, vessel_id=vessel, origin_access=oa[0], origin_access_km=oa[1], destination_access=da[0], destination_access_km=da[1], sea_km=cert['distance_km'], electricity_usd2024_kwh=d.utility['electricity_usd2024_per_kwh'], diesel_usd2024_l=d.utility['road_diesel_usd2024_l'])
                lower = bounds.lower(ri, S, D, cp)
                heaps.setdefault((mode, oa[0], da[0]), []).append((lower, index, vessel))
                heap_count += 1
    frozen = []
    pruned = 0
    for (mode, a, b), heap in sorted(heaps.items()):
        heapq.heapify(heap)
        total = len(heap)
        best = None
        winner = None
        expanded = 0
        min_remaining = None
        while heap:
            check()
            if best is not None and heap[0][0] > best[0]:
                min_remaining = heap[0][0]
                pruned += len(heap)
                break
            lb, index, vessel = heapq.heappop(heap)
            r = materialize(index, mode, vessel, a, b)
            k = evaluate(r)
            expanded += 1
            ri = r['candidate']['route_inputs']
            cost = priced[k]['proxy_cost_usd2024_kg']
            if lb > cost:
                raise ValueError('BOUND_VIOLATION_AT_EXPANDED_LEAF')
            rank = (cost, ri['export_port_id'], ri['import_port_id'], k)
            if best is None or rank < best:
                best = rank
                winner = (index, k)
        if winner is None:
            raise ValueError('BRANCH_WITHOUT_WINNER')
        index, k = winner
        ri = requests[k]['candidate']['route_inputs']
        pair = (ri['export_port_id'], ri['import_port_id'])
        group = (sid, jid, mode, a, b)
        bid = 'BR-' + digest(group)
        gid = 'GW-' + digest(dict(branch=group, pair=pair))
        frozen.append(dict(supply_id=sid, demand_id=jid, branch_id=bid, mode=mode, gateway_id=gid, export_port_id=pair[0], import_port_id=pair[1], origin_access=a, destination_access=b, all_port_candidates_count=total, minimum_price=best[0]))
        for vessel in OPTIONS[mode]:
            r = materialize(index, mode, vessel, a, b)
            key = evaluate(r)
            requests[key]['candidate']['route_inputs'].update(gateway_branch_id=bid, gateway_id=gid)
            kept.append(key)
        certs.append(dict(branch_id=bid, logical_count=total, expanded_for_minimum=expanded, certified_by_lower_bound=total - expanded, minimum_remaining_lower=min_remaining, winner_cost=best[0], winner_key=best[3], stop_rule='ALL_REMAINING_LOWER_STRICTLY_ABOVE_INCUMBENT_OR_EXHAUSTED'))
    columns = []
    for k in sorted(kept):
        z = priced[k]
        columns.append(dict(key=k, supply_id=sid, demand_id=jid, cost=z['proxy_cost_usd2024_kg'], beta=1 / z['proxy_recovery'], cap=z['net_capacity_kg_y']))
    if heap_count + len([k for k in kept if not requests[k]['candidate']['route_inputs']['mode'].endswith('_SEA_CHAIN')]) + unreachable != logical:
        raise ValueError('LOGICAL_COVERAGE_MISMATCH')
    coverage = dict(complete=True, unresolved_count=0, logical_leaves=logical, raw_evaluated_leaves=len(priced), certified_unreachable_leaves=unreachable, branch_certificates=certs, all_branches_priced=True, threshold_deletion=False, old_scientific_results_used=False, elapsed_seconds=time.monotonic() - t)
    return dict(columns=columns, requests={k: requests[k] for k in sorted(kept)}, prices={k: priced[k] for k in sorted(kept)}, gateways=frozen, supplies={sid: S}, demands={jid: D}, coverage=coverage, bounds=bounds.stats())
