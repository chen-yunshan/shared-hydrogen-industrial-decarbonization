from release_paths import release_root
from copy import deepcopy
import bootstrap
from common import DEMAND, HERE, csv_rows, digest, sha
from reference_candidate_domain_v6 import ReferenceDomain as GeographicDomain
from reference_scale_search_v6 import fingerprint
PROCESS_SECTOR = {'ammonia_synthesis': 'ammonia', 'methanol_synthesis_route_unresolved': 'methanol', 'oil_refining': 'refining', 'coke_oven_gas': 'dri', 'energiron_natural_gas': 'dri', 'generic_gas_shaft': 'dri', 'hydrogen_in_use_unquantified': 'dri', 'midrex_natural_gas': 'dri'}
MODES = ('GH2_ROAD', 'LH2_ROAD', 'NH3_ROAD', 'LOHC_ROAD', 'GH2_PIPELINE_NEW', 'LH2_SEA_CHAIN', 'NH3_SEA_CHAIN', 'LOHC_SEA_CHAIN')

class Compatibility:

    def __init__(self):
        rows = csv_rows(DEMAND)
        self.rows = {r['demand_id']: r for r in rows}
        if len(rows) != 1148 or len(self.rows) != len(rows):
            raise ValueError('DEMAND_DOMAIN_SHAPE')
        for r in rows:
            if PROCESS_SECTOR.get(r['process_type']) != r['sector']:
                raise ValueError('UNRESOLVED_PROCESS_COMPATIBILITY:' + r['demand_id'])
        self.identity = dict(demand_sha256=sha(DEMAND), code_sha256=sha(HERE / 'domain.py'), policy='GLOBAL_MD_2_3_NO_NH3_CYCLE_FOR_AMMONIA_SYNTHESIS')

    def qualify(self, demand_id, mode):
        if mode not in MODES:
            raise ValueError('UNREGISTERED_MODE')
        r = self.rows[demand_id]
        allowed = not (r['process_type'] == 'ammonia_synthesis' and mode in ('NH3_ROAD', 'NH3_SEA_CHAIN'))
        value = dict(demand_id=demand_id, process_type=r['process_type'], mode=mode, allowed=allowed, status='ELIGIBLE_PROCESS' if allowed else 'physical_incompatible', reason='NO_CARRIER_CYCLE' if allowed else 'NH3_SYNTHESIS_TRANSPORT_CRACKING_RESYNTHESIS_FORBIDDEN', identity=self.identity)
        return dict(value, stable_key='COMPAT-' + digest(value))

class ReferenceDomain(GeographicDomain):

    def __init__(self, *, validation_only=True):
        super().__init__(validation_only=validation_only)
        self.compatibility = Compatibility()
        if set(self.demand_ids) != set(self.compatibility.rows):
            raise ValueError('GEOGRAPHY_PROCESS_DEMAND_JOIN')
        for d, row in self.compatibility.rows.items():
            node = self.catalog.nodes[d]
            if node['iso3'] != row['country_iso3'] or max((abs(node[k] - float(row[k])) for k in ('lon', 'lat'))) > 1e-09:
                raise ValueError('GEOGRAPHY_PROCESS_ENDPOINT_CHANGED')
        self.identity['process_compatibility'] = self.compatibility.identity
        self.identity['code_sha256'] = sha(HERE / 'domain.py')

    def blocks(self, supply_id, demand_id, boundary):
        for original in super().blocks(supply_id, demand_id, boundary):
            b = deepcopy(original)
            if b['kind'] == 'LAND':
                gate = self.compatibility.qualify(demand_id, b['mode'])
                if not gate['allowed']:
                    continue
                b['process_gate'] = gate
            else:
                allowed = [m for m in MODES if m.endswith('_SEA_CHAIN') and self.compatibility.qualify(demand_id, m)['allowed']]
                from native_transport_adapter_v6 import OPTIONS
                b['allowed_sea_modes'] = allowed
                b['process_gate_identity'] = self.compatibility.identity
                b['process_excluded_leaf_count'] = (7 - sum((len(OPTIONS[m]) for m in allowed))) * len(b['origin_access_options']) * len(b['destination_access_options'])
                b['logical_leaf_count'] -= b['process_excluded_leaf_count']
            b['block_key'] = 'RB-' + fingerprint({k: v for k, v in b.items() if k != 'block_key'})
            yield b

    def candidates(self, block, **kwargs):
        for candidate in super().candidates(block, **kwargs):
            if self.compatibility.qualify(block['demand_id'], candidate.route_inputs['mode'])['allowed']:
                yield candidate

    def eligibility_audit(self, demand_id):
        return [self.compatibility.qualify(demand_id, mode) for mode in MODES]
