from release_paths import release_root
import heapq, math
from compact_index import CompactODIndex

class FlatCompactIndex(CompactODIndex):

    def price_branch(self, branch):
        if branch in self.completed:
            return self.completed[branch]
        mode, a, b = branch
        block_ids, dd = self.branches[branch]
        heap = []
        for index, row in zip(block_ids, dd):
            for vessel in self.options[mode]:
                route = dict(mode=mode, vessel_id=vessel, origin_access=a, destination_access=b, origin_access_km=float(row[0]), destination_access_km=float(row[1]), sea_km=float(row[2]), electricity_usd2024_kwh=self.d.utility['electricity_usd2024_per_kwh'], diesel_usd2024_l=self.d.utility['road_diesel_usd2024_l'])
                heap.append((self.bounds.lower(route, self.S, self.D, self.cp), int(index), vessel))
        heapq.heapify(heap)
        total = len(heap)
        best = None
        winner = None
        expanded = 0
        remaining = None
        while heap:
            self.check()
            if best is not None and heap[0][0] > best[0]:
                remaining = heap[0][0]
                break
            lower, index, vessel = heapq.heappop(heap)
            request = self.materialize(index, mode, vessel, a, b)
            key = self.evaluate(request)
            route = request['candidate']['route_inputs']
            cost = self.prices[key]['proxy_cost_usd2024_kg']
            expanded += 1
            if lower > cost:
                raise ValueError('FLAT_BOUND_EXCEEDS_COST')
            rank = (cost, route['export_port_id'], route['import_port_id'], key)
            if best is None or rank < best:
                best = rank
                winner = index
        if best is None or expanded + len(heap) != total:
            raise ValueError('FLAT_BRANCH_COVERAGE')
        block, _ = self.blocks[winner]
        pair = (block['origin_gateway']['port_id'], block['destination_gateway']['port_id'])
        group = (self.sid, self.jid, mode, a, b)
        bid = 'BR-' + self.digest(group)
        gid = 'GW-' + self.digest(dict(branch=group, pair=pair))
        kept = []
        for vessel in self.options[mode]:
            r = self.materialize(winner, mode, vessel, a, b)
            key = self.evaluate(r)
            self.requests[key]['candidate']['route_inputs'].update(gateway_branch_id=bid, gateway_id=gid)
            kept.append(key)
        gateway = dict(supply_id=self.sid, demand_id=self.jid, branch_id=bid, mode=mode, gateway_id=gid, export_port_id=pair[0], import_port_id=pair[1], origin_access=a, destination_access=b, all_port_candidates_count=total, minimum_price=best[0])
        certificate = dict(branch_id=bid, logical_count=total, expanded_for_minimum=expanded, certified_by_lower_bound=len(heap), minimum_remaining_lower=remaining, winner_cost=best[0], winner_key=best[3], stop_rule='ALL_REMAINING_LOWER_STRICTLY_ABOVE_INCUMBENT_OR_EXHAUSTED')
        result = dict(columns=self.columns(kept), gateway=gateway, certificate=certificate)
        self.completed[branch] = result
        return result

def price_od(d, p, api, sea, sid, jid, scenario, boundary, *, seconds=600, bounds=None, guard=lambda: None):
    return FlatCompactIndex(d, p, api, sea, sid, jid, scenario, boundary, seconds=seconds, bounds=bounds, guard=guard).finish()
