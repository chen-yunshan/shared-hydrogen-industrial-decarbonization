from release_paths import release_root
import itertools, heapq, time, math
from dataclasses import asdict
from types import SimpleNamespace
import numpy as np
from direct_leaf import LeafBuilder
from group_bounds import GroupBounds

class ODIndex:

    def __init__(self, d, prod, api, sea, sid, jid, scenario, boundary, *, bounds=None, seconds=600, guard=lambda: None):
        from actual_raw import digest
        from native_transport_adapter_v6 import OPTIONS
        self.digest = digest
        self.options = OPTIONS
        self.d = d
        self.prod = prod
        self.api = api
        self.sea = sea
        self.sid = sid
        self.jid = jid
        self.scenario = scenario
        self.boundary = boundary
        self.guard = guard
        self.t = time.monotonic()
        self.seconds = seconds
        self.bounds = bounds or GroupBounds(api)
        self.production = prod.evaluate(sid, scenario)
        self.S = self.production['model_available_kg_y']
        self.D = float(d.compatibility.rows[jid]['model_demand_kg_y'])
        self.cp = self.production['lcoh_full_usd2024_kg']
        self.ctx = SimpleNamespace(stage=1, demand_id=jid, boundary_case=boundary, scenario_id=scenario)
        self.builder = LeafBuilder(d, self.ctx, self.production, prod.identity_hash, sea.identity_hash, cache_entries=512)
        self.blocks = []
        self.branches = {}
        self.land = []
        self.logical = 0
        self.unreachable = 0
        self.requests = {}
        self.prices = {}
        self.evidence = {}
        self.completed = {}
        self.roots = {}
        self.heap_serial = 0
        for block in d.blocks(sid, jid, boundary):
            self.check()
            self.logical += block['logical_leaf_count']
            if block['kind'] == 'LAND':
                self.land.append(block)
                continue
            cert = sea.query(block['origin_gateway']['port_id'], block['destination_gateway']['port_id'])
            if cert['status'] == 'UNREACHABLE':
                if cert.get('certificate') != 'DIFFERENT_COMPLETE_FROZEN_MARNET_COMPONENTS':
                    raise ValueError('UNCERTIFIED_UNREACHABLE')
                self.unreachable += block['logical_leaf_count']
                continue
            if cert['status'] != 'REACHABLE':
                raise ValueError('UNRESOLVED_MARINE_PHYSICS')
            k = len(self.blocks)
            self.blocks.append((block, cert))
            for mode, a, b in itertools.product(block['allowed_sea_modes'], block['origin_access_options'], block['destination_access_options']):
                self.branches.setdefault((mode, a[0], b[0]), []).append((k, a[1], b[1], cert['distance_km']))
        for key, rows in list(self.branches.items()):
            self.branches[key] = (np.array([r[0] for r in rows], dtype=np.int64), np.array([r[1:] for r in rows], dtype=np.float64))

    def check(self):
        self.guard()
        if time.monotonic() - self.t > self.seconds:
            raise RuntimeError('UNRESOLVED_RESOURCE_HIERARCHICAL_OD')

    def request(self, b, cert, c):
        bk = b['block_key']
        if bk not in self.evidence:
            self.evidence[bk] = self.digest(dict(block=b, certificate=cert))
        return dict(schema='I7_ACTUAL_RAW_REQUEST_1', stage=1, scenario_id=self.scenario, boundary_case=self.boundary, net_h2_kg_y=1.0, candidate=asdict(c), route_evidence=dict(status='CERTIFIED_PHYSICAL', evidence_sha256=self.evidence[bk], route_identity_sha256=c.route_inputs['route_identity_sha256']))

    def materialize(self, index, mode, vessel, a, b):
        block, cert = self.blocks[index]
        c = self.builder.get(index, block, cert, mode, vessel, a, b)
        return self.request(block, cert, c)

    def evaluate(self, r):
        key = r['candidate']['candidate_id']
        if key not in self.prices:
            self.check()
            p = self.api.price(r, supply_kg_y=self.S, demand_kg_y=self.D)
            if p['status'] != 'READY_CERTIFIED_PROXY_COST_INPUT':
                raise ValueError('UNRESOLVED_COST_DOMAIN:' + str(p))
            self.requests[key] = r
            self.prices[key] = p
        return key

    def columns(self, keys):
        return [dict(key=k, supply_id=self.sid, demand_id=self.jid, cost=self.prices[k]['proxy_cost_usd2024_kg'], beta=1 / self.prices[k]['proxy_recovery'], cap=self.prices[k]['net_capacity_kg_y']) for k in sorted(keys)]

    def land_columns(self):
        kept = []
        for block in self.land:
            for c in self.d.candidates(block, context=self.ctx, production_result=self.production, production_contract_sha256=self.prod.identity_hash):
                kept.append(self.evaluate(self.request(block, block['certificate'], c)))
        return self.columns(kept)

    def node(self, branch, ids, vessels):
        mode, a, b = branch
        _, dd = self.branches[branch]
        cert = self.bounds.interval(mode, vessels, a, b, dd[ids], self.S, self.D, self.cp)
        self.heap_serial += 1
        return (cert['lower'], self.heap_serial, ids, vessels, cert)

    def root(self, branch):
        if branch not in self.roots:
            ids = np.arange(len(self.branches[branch][0]), dtype=np.int64)
            self.roots[branch] = self.node(branch, ids, tuple(self.options[branch[0]]))
        return self.roots[branch]

    def price_branch(self, branch):
        if branch in self.completed:
            return self.completed[branch]
        self.check()
        mode, a, b = branch
        block_indices, dd = self.branches[branch]
        heap = [self.root(branch)]
        total = len(block_indices) * len(self.options[mode])
        best = None
        winner = None
        expanded = 0
        splits = 0
        pruned = 0
        min_remaining = None
        trace = []
        while heap:
            self.check()
            if best is not None and heap[0][0] > best[0]:
                min_remaining = heap[0][0]
                pruned = sum((len(n[2]) * len(n[3]) for n in heap))
                break
            lb, serial, ids, vessels, certificate = heapq.heappop(heap)
            if len(ids) == 1 and len(vessels) == 1:
                index = int(block_indices[int(ids[0])])
                r = self.materialize(index, mode, vessels[0], a, b)
                k = self.evaluate(r)
                cost = self.prices[k]['proxy_cost_usd2024_kg']
                ri = r['candidate']['route_inputs']
                expanded += 1
                if lb > cost:
                    raise ValueError('GROUP_BOUND_EXCEEDS_REAL_COST:' + str((lb, cost, certificate)))
                rank = (cost, ri['export_port_id'], ri['import_port_id'], k)
                if best is None or rank < best:
                    best = rank
                    winner = index
                continue
            if len(ids) > 1:
                axis = int(np.argmax(np.ptp(dd[ids], axis=0)))
                order = ids[np.argsort(dd[ids, axis], kind='stable')]
                mid = len(order) // 2
                children = [(order[:mid], vessels), (order[mid:], vessels)]
            else:
                mid = len(vessels) // 2
                children = [(ids, vessels[:mid]), (ids, vessels[mid:])]
            if sum((len(x) * len(v) for x, v in children)) != len(ids) * len(vessels):
                raise ValueError('GROUP_PARTITION_COVERAGE')
            for x, v in children:
                heapq.heappush(heap, self.node(branch, x, v))
            splits += 1
        if best is None or expanded + pruned != total:
            raise ValueError('BRANCH_COVERAGE_NOT_CLOSED')
        block, cert = self.blocks[winner]
        pair = (block['origin_gateway']['port_id'], block['destination_gateway']['port_id'])
        group = (self.sid, self.jid, mode, a, b)
        bid = 'BR-' + self.digest(group)
        gid = 'GW-' + self.digest(dict(branch=group, pair=pair))
        kept = []
        for vessel in self.options[mode]:
            r = self.materialize(winner, mode, vessel, a, b)
            k = self.evaluate(r)
            self.requests[k]['candidate']['route_inputs'].update(gateway_branch_id=bid, gateway_id=gid)
            kept.append(k)
        gateway = dict(supply_id=self.sid, demand_id=self.jid, branch_id=bid, mode=mode, gateway_id=gid, export_port_id=pair[0], import_port_id=pair[1], origin_access=a, destination_access=b, all_port_candidates_count=total, minimum_price=best[0])
        proof = dict(branch_id=bid, logical_count=total, expanded_for_minimum=expanded, certified_by_lower_bound=pruned, minimum_remaining_lower=min_remaining, winner_cost=best[0], winner_key=best[3], group_splits=splits, stop_rule='ALL_REMAINING_GROUP_LOWER_STRICTLY_ABOVE_INCUMBENT_OR_EXHAUSTED', root_certificate=self.root(branch)[4])
        out = dict(columns=self.columns(kept), gateway=gateway, certificate=proof)
        self.completed[branch] = out
        return out

    def finish(self):
        land = self.land_columns()
        cols = list(land)
        gateways = []
        certificates = []
        for branch in sorted(self.branches):
            r = self.price_branch(branch)
            cols.extend(r['columns'])
            gateways.append(r['gateway'])
            certificates.append(r['certificate'])
        if len(land) + sum((c['logical_count'] for c in certificates)) + self.unreachable != self.logical:
            raise ValueError('WHOLE_OD_COVERAGE')
        keys = sorted((c['key'] for c in cols))
        return dict(columns=sorted(cols, key=lambda c: c['key']), requests={k: self.requests[k] for k in keys}, prices={k: self.prices[k] for k in keys}, gateways=gateways, supplies={self.sid: self.S}, demands={self.jid: self.D}, bounds=self.bounds.stats(), coverage=dict(complete=True, unresolved_count=0, logical_leaves=self.logical, raw_evaluated_leaves=len(self.prices), certified_unreachable_leaves=self.unreachable, branch_certificates=certificates, all_branches_priced=True, threshold_deletion=False, old_scientific_results_used=False, elapsed_seconds=time.monotonic() - self.t, search_certificate_schema='COMPLETE_PORT_GROUP_PARTITION_1'))

def price_od(d, p, api, sea, sid, jid, scenario, boundary, *, seconds=600, bounds=None, guard=lambda: None):
    return ODIndex(d, p, api, sea, sid, jid, scenario, boundary, seconds=seconds, bounds=bounds, guard=guard).finish()
