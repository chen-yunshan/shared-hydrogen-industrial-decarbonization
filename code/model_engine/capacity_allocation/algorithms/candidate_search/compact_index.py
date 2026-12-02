from release_paths import release_root
import time, itertools
from collections import OrderedDict
from types import SimpleNamespace
import numpy as np
from hierarchy import ODIndex
from direct_leaf import LeafBuilder
from group_bounds import GroupBounds

class LazyBlocks:

    def __init__(self, owner, origins, dests, oi, di, modes):
        self.owner = owner
        self.origins = origins
        self.dests = dests
        self.oi = oi
        self.di = di
        self.modes = modes
        self.cache = OrderedDict()

    def __len__(self):
        return len(self.oi)

    def __getitem__(self, index):
        index = int(index)
        if index in self.cache:
            self.cache.move_to_end(index)
            return self.cache[index]
        from reference_scale_search_v6 import fingerprint
        d = self.owner.d
        o = self.origins[int(self.oi[index])]
        t = self.dests[int(self.di[index])]
        oa = d.access(o)
        da = d.access(t)
        m = sum((len(self.owner.options[x]) for x in self.modes))
        block = dict(kind='SEA_PORT_PAIR', supply_id=self.owner.sid, demand_id=self.owner.jid, boundary_case=self.owner.boundary, origin_gateway=o, destination_gateway=t, origin_access_options=oa, destination_access_options=da, logical_leaf_count=m * len(oa) * len(da), sea_reachability_not_yet_queried=True, allowed_sea_modes=self.modes, process_gate_identity=d.compatibility.identity, process_excluded_leaf_count=(7 - m) * len(oa) * len(da))
        block['block_key'] = 'RB-' + fingerprint(block)
        cert = self.owner.sea.query(o['port_id'], t['port_id'])
        if cert['status'] != 'REACHABLE':
            raise ValueError('COMPACT_COMPONENT_MISMATCH')
        value = (block, cert)
        self.cache[index] = value
        while len(self.cache) > 512:
            self.cache.popitem(last=False)
        return value

class CompactODIndex(ODIndex):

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
        if boundary == 'C0' and d.catalog.nodes[sid]['iso3'] != d.catalog.nodes[jid]['iso3']:
            return
        for block in d.blocks(sid, jid, boundary):
            if block['kind'] != 'LAND':
                break
            self.land.append(block)
            self.logical += 1
        origins = [r for r in d.gateways(sid, boundary)['rows'] if d.access(r)]
        dests = [r for r in d.gateways(jid, boundary)['rows'] if d.access(r)]
        if not origins or not dests:
            return
        modes = [m for m in ('LH2_SEA_CHAIN', 'NH3_SEA_CHAIN', 'LOHC_SEA_CHAIN') if d.compatibility.qualify(jid, m)['allowed']]
        oa = [dict(d.access(r)) for r in origins]
        da = [dict(d.access(r)) for r in dests]
        ports_o = np.array([sea.index[r['port_id']] for r in origins])
        ports_d = np.array([sea.index[r['port_id']] for r in dests])
        oi = np.repeat(np.arange(len(origins)), len(dests))
        di = np.tile(np.arange(len(dests)), len(origins))
        count = np.array([len(r) for r in oa])[oi] * np.array([len(r) for r in da])[di] * sum((len(OPTIONS[m]) for m in modes))
        valid = sea.components[ports_o[oi]] == sea.components[ports_d[di]]
        self.logical += int(np.sum(count))
        self.unreachable = int(np.sum(count[~valid]))
        oi = oi[valid]
        di = di[valid]
        self.blocks = LazyBlocks(self, origins, dests, oi, di, modes)
        if not len(oi):
            return
        ds = sea.connectors[ports_o[oi]] + sea.middle[ports_o[oi], ports_d[di]] + sea.connectors[ports_d[di]]
        if not np.all(np.isfinite(ds)):
            raise ValueError('COMPACT_SEA_MATRIX_INCOMPLETE')
        kinds = ('CARRIER_ROAD', 'GH2_ROAD', 'GH2_PIPELINE_NEW')
        for mode, a, b in itertools.product(sorted(modes), kinds, kinds):
            x = np.array([r.get(a, np.nan) for r in oa])[oi]
            y = np.array([r.get(b, np.nan) for r in da])[di]
            ids = np.flatnonzero(np.isfinite(x) & np.isfinite(y))
            if len(ids):
                self.branches[mode, a, b] = (ids, np.stack((x[ids], y[ids], ds[ids]), axis=1))

def price_od(d, p, api, sea, sid, jid, scenario, boundary, *, seconds=600, bounds=None, guard=lambda: None):
    return CompactODIndex(d, p, api, sea, sid, jid, scenario, boundary, seconds=seconds, bounds=bounds, guard=guard).finish()
