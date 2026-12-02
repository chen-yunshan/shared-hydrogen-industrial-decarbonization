from release_paths import release_root
from collections import OrderedDict

class LeafBuilder:

    def __init__(self, domain, context, production, production_hash, sea_identity, *, cache_entries=0):
        from reference_scale_search_v6 import Candidate, fingerprint
        from native_transport_adapter_v6 import OPTIONS
        self.Candidate = Candidate
        self.hash = fingerprint
        self.options = OPTIONS
        self.d = domain
        self.ctx = context
        self.p = production
        self.ph = production_hash
        self.sea = sea_identity
        self.validated = set()
        self.cache = OrderedDict()
        self.limit = cache_entries
        self.hits = 0
        self.built = 0
        self.common = {'schema': 'V6_RAW_REFERENCE_ROUTE_INPUT_1', 'supply_id': production['supply_id'], 'demand_id': context.demand_id, 'production_contract_sha256': production_hash, 'electricity_usd2024_kwh': domain.utility['electricity_usd2024_per_kwh'], 'power_contracts': {k: domain.utility_sha for k in ('SUPPLY', 'EXPORT_PORT', 'IMPORT_PORT', 'DEMAND')}, 'source_pressure_bar_absolute': 30.0, 'demand_pressure_bar_absolute': 30.0, 'diesel_usd2024_l': domain.utility['road_diesel_usd2024_l']}

    def get(self, index, block, cert, mode, vessel, a, b):
        if index not in self.validated:
            c = self.ctx
            p = self.p
            if (c.stage, c.demand_id, c.boundary_case, c.scenario_id) != (1, block['demand_id'], block['boundary_case'], p['scenario']):
                raise ValueError('CANDIDATE_CONTEXT_OR_TECHNOLOGY_MISMATCH')
            if block['block_key'] != 'RB-' + self.hash({k: v for k, v in block.items() if k != 'block_key'}):
                raise ValueError('CANDIDATE_BLOCK_MUTATED')
            if p['supply_id'] != block['supply_id'] or block['kind'] != 'SEA_PORT_PAIR':
                raise ValueError('DIRECT_LEAF_SCOPE')
            if (cert.get('origin_port_id'), cert.get('destination_port_id'), cert.get('identity_sha256')) != (block['origin_gateway']['port_id'], block['destination_gateway']['port_id'], self.sea):
                raise ValueError('SEA_CERTIFICATE_IDENTITY_MISMATCH')
            if cert.get('status') != 'REACHABLE' or cert.get('attachment_rule') != 'NEAREST_EXISTING_MARNET_NODE_NO_PROJECTION_VERTICES' or cert.get('units') != 'km':
                raise ValueError('SEA_CERTIFICATE_BOUNDARY')
            self.validated.add(index)
        if mode not in block['allowed_sea_modes'] or vessel not in self.options[mode]:
            raise ValueError('INELIGIBLE_DIRECT_LEAF')
        oa = next((x for x in block['origin_access_options'] if x[0] == a))
        da = next((x for x in block['destination_access_options'] if x[0] == b))
        key = (index, mode, vessel, a, b)
        if key in self.cache:
            self.hits += 1
            self.cache.move_to_end(key)
            return self.cache[key]
        geometry = {'block_key': block['block_key'], 'origin_access': oa, 'destination_access': da, 'sea_certificate': cert}
        inputs = dict(self.common, mode=mode, export_port_id=block['origin_gateway']['port_id'], import_port_id=block['destination_gateway']['port_id'], origin_access=oa[0], destination_access=da[0], vessel_id=vessel, origin_access_km=oa[1], destination_access_km=da[1], sea_km=cert['distance_km'], route_identity_sha256=self.hash(geometry))
        cid = 'RC-' + self.hash({'block_key': block['block_key'], 'mode': mode, 'vessel': vessel, 'origin_access': oa[0], 'destination_access': da[0]})
        answer = self.Candidate(cid, block['supply_id'], self.p['lcoh_full_usd2024_kg'], inputs)
        self.built += 1
        if self.limit:
            self.cache[key] = answer
            while len(self.cache) > self.limit:
                self.cache.popitem(last=False)
        return answer
