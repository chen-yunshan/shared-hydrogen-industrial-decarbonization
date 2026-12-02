from release_paths import release_root
from copy import deepcopy
import hashlib
import itertools
import json
from pathlib import Path
from land_domain_v6 import DirectLandDomain, MODES as LAND_MODES, load_certified_catalog
from native_transport_adapter_v6 import OPTIONS
from reference_scale_search_v6 import Candidate, fingerprint
HERE = Path(__file__).resolve().parent
UTILITY = HERE / 'transport_utility_scope_resolution.json'

class DomainError(ValueError):
    pass

class ReferenceDomain:

    def __init__(self, *, validation_only):
        if validation_only is not True:
            raise DomainError('FORMAL_GLOBAL_RELEASE_PENDING')
        self.catalog = load_certified_catalog()
        self.land = DirectLandDomain(self.catalog)
        self.gateway_cache = {}
        self.utility = json.loads(UTILITY.read_text())
        self.utility_sha = hashlib.sha256(UTILITY.read_bytes()).hexdigest()
        self.identity = {'schema': 'V6_EXHAUSTIVE_REFERENCE_ROUTE_DOMAIN_1', 'catalog_sha256': self.catalog.catalog_hash, 'code_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), 'land_dependencies': self.land.identities, 'all_vessel_options': {mode: list(v) for mode, v in OPTIONS.items() if mode.endswith('_SEA_CHAIN')}}
        self.supply_ids = tuple(sorted((k for k, n in self.catalog.nodes.items() if n['node_type'] == 'supply')))
        self.demand_ids = tuple(sorted((k for k, n in self.catalog.nodes.items() if n['node_type'] == 'demand')))

    def gateways(self, node_id, boundary):
        key = (node_id, boundary)
        if key not in self.gateway_cache:
            value = self.catalog.qualify(node_id, boundary)
            if value['status'].startswith('UNRESOLVED'):
                raise DomainError('UNRESOLVED_CANDIDATE_QUALIFICATION:' + node_id)
            self.gateway_cache[key] = value
        return deepcopy(self.gateway_cache[key])

    @staticmethod
    def access(row):
        if row['road_access_status'] == 'UNRESOLVED_RESOURCE':
            raise DomainError('UNRESOLVED_RESOURCE_NOT_ROAD_UNREACHABLE')
        modes = []
        if row['road_access_status'] == 'REACHABLE':
            modes.extend([('CARRIER_ROAD', row['road_reference_km']), ('GH2_ROAD', row['road_reference_km'])])
        if row['pipeline_access_eligible']:
            modes.append(('GH2_PIPELINE_NEW', row['pipeline_reference_km']))
        return tuple(modes)

    def blocks(self, supply_id, demand_id, boundary):
        if supply_id not in self.supply_ids or demand_id not in self.demand_ids or boundary not in ('C0', 'C1'):
            raise DomainError('DOMAIN_ENDPOINT_OR_BOUNDARY')
        source, destination = (self.catalog.nodes[supply_id], self.catalog.nodes[demand_id])
        if boundary == 'C0' and source['iso3'] != destination['iso3']:
            return
        for mode in LAND_MODES:
            certificate = self.land.qualify(supply_id, demand_id, boundary, mode)
            if certificate['status'].startswith('UNRESOLVED'):
                raise DomainError('UNRESOLVED_DIRECT_QUALIFICATION:' + certificate['status'])
            if certificate['status'] == 'REACHABLE':
                block = {'kind': 'LAND', 'supply_id': supply_id, 'demand_id': demand_id, 'boundary_case': boundary, 'mode': mode, 'certificate': certificate, 'logical_leaf_count': 1}
                block['block_key'] = 'RB-' + fingerprint(block)
                yield block
        origins = self.gateways(supply_id, boundary)['rows']
        destinations = self.gateways(demand_id, boundary)['rows']
        for origin in origins:
            oa = self.access(origin)
            for destination in destinations:
                da = self.access(destination)
                if not oa or not da:
                    continue
                block = {'kind': 'SEA_PORT_PAIR', 'supply_id': supply_id, 'demand_id': demand_id, 'boundary_case': boundary, 'origin_gateway': origin, 'destination_gateway': destination, 'origin_access_options': oa, 'destination_access_options': da, 'logical_leaf_count': 7 * len(oa) * len(da), 'sea_reachability_not_yet_queried': True}
                block['block_key'] = 'RB-' + fingerprint(block)
                yield block

    def candidates(self, block, *, context, production_result, production_contract_sha256, sea_certificate=None, sea_identity_sha256=None):
        if (context.stage, context.demand_id, context.boundary_case, context.scenario_id) != (1, block['demand_id'], block['boundary_case'], production_result['scenario']):
            raise DomainError('CANDIDATE_CONTEXT_OR_TECHNOLOGY_MISMATCH')
        if block.get('block_key') != 'RB-' + fingerprint({k: v for k, v in block.items() if k != 'block_key'}):
            raise DomainError('CANDIDATE_BLOCK_MUTATED')
        if production_result['supply_id'] != block['supply_id']:
            raise DomainError('WRONG_PRODUCTION_NODE')
        cp = production_result['lcoh_full_usd2024_kg']
        common = {'schema': 'V6_RAW_REFERENCE_ROUTE_INPUT_1', 'supply_id': block['supply_id'], 'demand_id': block['demand_id'], 'production_contract_sha256': production_contract_sha256, 'electricity_usd2024_kwh': self.utility['electricity_usd2024_per_kwh'], 'power_contracts': {k: self.utility_sha for k in ('SUPPLY', 'EXPORT_PORT', 'IMPORT_PORT', 'DEMAND')}, 'source_pressure_bar_absolute': 30.0, 'demand_pressure_bar_absolute': 30.0, 'diesel_usd2024_l': self.utility['road_diesel_usd2024_l']}
        if block['kind'] == 'LAND':
            inputs = dict(common, mode=block['mode'], direct_distance_km=block['certificate']['distance_km'], route_identity_sha256=fingerprint(block['certificate']))
            yield Candidate('RC-' + fingerprint({'block_key': block['block_key'], 'mode': block['mode']}), block['supply_id'], cp, inputs)
            return
        if block['kind'] != 'SEA_PORT_PAIR':
            raise DomainError('UNKNOWN_BLOCK')
        origin, destination = (block['origin_gateway']['port_id'], block['destination_gateway']['port_id'])
        if sea_certificate is None or sea_identity_sha256 is None:
            raise DomainError('EXACT_SEA_CERTIFICATE_REQUIRED')
        if (sea_certificate.get('origin_port_id'), sea_certificate.get('destination_port_id'), sea_certificate.get('identity_sha256')) != (origin, destination, sea_identity_sha256):
            raise DomainError('SEA_CERTIFICATE_IDENTITY_MISMATCH')
        if sea_certificate.get('status') == 'UNREACHABLE':
            if sea_certificate.get('certificate') != 'DIFFERENT_COMPLETE_FROZEN_MARNET_COMPONENTS':
                raise DomainError('UNSUPPORTED_UNREACHABLE_CERTIFICATE')
            return
        if sea_certificate.get('status') != 'REACHABLE':
            raise DomainError('SEA_RESOURCE_UNRESOLVED_NOT_UNREACHABLE')
        if sea_certificate.get('attachment_rule') != 'NEAREST_EXISTING_MARNET_NODE_NO_PROJECTION_VERTICES' or sea_certificate.get('units') != 'km':
            raise DomainError('SEA_DISTANCE_BOUNDARY')
        for mode in sorted((k for k in OPTIONS if k.endswith('_SEA_CHAIN'))):
            for vessel, oa, da in itertools.product(OPTIONS[mode], block['origin_access_options'], block['destination_access_options']):
                geometry = {'block_key': block['block_key'], 'origin_access': oa, 'destination_access': da, 'sea_certificate': sea_certificate}
                inputs = dict(common, mode=mode, export_port_id=origin, import_port_id=destination, origin_access=oa[0], destination_access=da[0], vessel_id=vessel, origin_access_km=oa[1], destination_access_km=da[1], sea_km=sea_certificate['distance_km'], route_identity_sha256=fingerprint(geometry))
                cid = 'RC-' + fingerprint({'block_key': block['block_key'], 'mode': mode, 'vessel': vessel, 'origin_access': oa[0], 'destination_access': da[0]})
                yield Candidate(cid, block['supply_id'], cp, inputs)
