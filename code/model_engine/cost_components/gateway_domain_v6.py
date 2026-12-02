from release_paths import release_root
from copy import deepcopy
import hashlib
import json
from pathlib import Path
from reference_distance_v6 import endpoint, great_circle_km, digest, is_hash
from c0_service_regions_v6 import land_gate, POLICY_SHA256 as REGION_POLICY_SHA
VERSION = 'DOMESTIC_COMPLETE_ROAD_PRIORITY_UNIQUE_FOREIGN_GC_V6'
CODE_SHA = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()

class GatewayDomainError(ValueError):
    pass

class GatewayCatalog:

    def __init__(self, catalog, expected_hash):
        if not is_hash(expected_hash) or digest(catalog) != expected_hash:
            raise GatewayDomainError('CATALOG_HASH_FAIL')
        if catalog['schema'] != 'V6_GATEWAY_QUALIFICATION_CATALOG_1' or catalog['policy'] != VERSION:
            raise GatewayDomainError('CATALOG_SCHEMA_POLICY')
        if catalog.get('gateway_executor_sha256') != '021fcde79b67e39a2b58dfb05ae177064614bf1b5151ccd9873e40dc6943714b':
            raise GatewayDomainError('STALE_GATEWAY_EXECUTOR')
        if catalog['road_graph_scope'] != 'COMPLETE_FROZEN_UNDIRECTED_OSM' or not is_hash(catalog['road_graph_sha256']):
            raise GatewayDomainError('COMPLETE_GRAPH_REQUIRED')
        if catalog['c0_region_policy_sha256'] != REGION_POLICY_SHA:
            raise GatewayDomainError('STALE_C0_POLICY')
        self.catalog_hash = expected_hash
        self.graph_hash = catalog['road_graph_sha256']
        self.nodes = {}
        self.ports = []
        for record in catalog['nodes']:
            r = deepcopy(record)
            nid = r['node_id']
            if nid in self.nodes:
                raise GatewayDomainError('DUPLICATE_NODE')
            endpoint(nid, r['lon'], r['lat'])
            if r['road_status'] not in ('CERTIFIED_COMPLETE_COMPONENT', 'INELIGIBLE_ENDPOINT', 'UNRESOLVED_RESOURCE'):
                raise GatewayDomainError('ROAD_STATUS')
            if r['road_status'] == 'CERTIFIED_COMPLETE_COMPONENT' and (not r['complete_component_id'].startswith('CFUG|' + self.graph_hash[:16] + '|')):
                raise GatewayDomainError('COMPONENT_GRAPH_IDENTITY')
            if not is_hash(r['source_evidence_hash']) or not r['landmass_id']:
                raise GatewayDomainError('NODE_CERTIFICATE_INCOMPLETE')
            if r['policy_sha256'] != REGION_POLICY_SHA:
                raise GatewayDomainError('NODE_REGION_POLICY')
            self.nodes[nid] = r
            if r['node_type'] == 'port' and r['formal_gateway_eligible']:
                self.ports.append(r)
        self.ports.sort(key=lambda p: p['node_id'])

    @staticmethod
    def road_state(a, b):
        if 'INELIGIBLE_ENDPOINT' in (a['road_status'], b['road_status']):
            return 'INELIGIBLE_ENDPOINT'
        if 'UNRESOLVED_RESOURCE' in (a['road_status'], b['road_status']):
            return 'UNRESOLVED_RESOURCE'
        return 'REACHABLE' if a['complete_component_id'] == b['complete_component_id'] else 'UNREACHABLE_DIFFERENT_COMPLETE_COMPONENT'

    def qualify(self, endpoint_id, boundary_case):
        ep = self.nodes[endpoint_id]
        if ep['node_type'] not in ('supply', 'demand') or boundary_case not in ('C0', 'C1'):
            raise GatewayDomainError('ENDPOINT_OR_BOUNDARY')
        domestic = [p for p in self.ports if p['iso3'] == ep['iso3']]
        if any((self.road_state(ep, p) == 'UNRESOLVED_RESOURCE' for p in domestic)):
            return {'status': 'UNRESOLVED_RESOURCE', 'endpoint_id': endpoint_id, 'rows': [], 'reason': 'DOMESTIC_PRIORITY_NOT_YET_CERTIFIED', 'catalog_hash': self.catalog_hash}
        chosen = [p for p in domestic if self.road_state(ep, p) == 'REACHABLE']
        role = 'DOMESTIC_ROAD_CONNECTED_PRIORITY'
        if boundary_case == 'C1':
            if not chosen:
                foreign = [p for p in self.ports if p['iso3'] != ep['iso3'] and p['landmass_id'] == ep['landmass_id']]
                if foreign:
                    origin = endpoint(ep['node_id'], ep['lon'], ep['lat'])
                    chosen = [min(foreign, key=lambda p: (great_circle_km(origin, endpoint(p['node_id'], p['lon'], p['lat'])), p['node_id']))]
                role = 'UNIQUE_FOREIGN_BACKUP'
        rows = []
        unresolved = []
        for p in chosen:
            road = self.road_state(ep, p)
            pipe = p['landmass_id'] == ep['landmass_id']
            if boundary_case == 'C0' and (not pipe) and (road not in ('REACHABLE', 'UNRESOLVED_RESOURCE')):
                continue
            gate = land_gate(ep, p, boundary_case)
            if gate.startswith('INELIGIBLE'):
                continue
            if gate.startswith('UNRESOLVED'):
                unresolved.append(p['node_id'])
                continue
            a = endpoint(ep['node_id'], ep['lon'], ep['lat'])
            b = endpoint(p['node_id'], p['lon'], p['lat'])
            gc = great_circle_km(a, b)
            row = {'endpoint_id': endpoint_id, 'port_id': p['node_id'], 'boundary_case': boundary_case, 'gateway_role': role, 'great_circle_km': gc, 'road_access_status': road, 'pipeline_access_eligible': pipe, 'road_reference_km': 1.3 * gc if road == 'REACHABLE' else None, 'pipeline_reference_km': 1.2 * gc if pipe else None, 'road_distance_basis': 'GC_X_1_30_NOT_I7_A_ACTUAL_ROUTE', 'port_reselected_after_mode_check': False, 'catalog_hash': self.catalog_hash, 'policy': VERSION}
            row['stable_key'] = 'GW-' + digest({k: row[k] for k in ('endpoint_id', 'port_id', 'boundary_case', 'catalog_hash', 'policy')})
            rows.append(row)
        return {'status': 'UNRESOLVED_C0_REGION' if unresolved else 'QUALIFIED' if rows else 'NO_ELIGIBLE_GATEWAY', 'endpoint_id': endpoint_id, 'boundary_case': boundary_case, 'rows': sorted(rows, key=lambda r: r['port_id']), 'unresolved_region_ports': sorted(unresolved), 'catalog_hash': self.catalog_hash, 'formal_global_scientific_result': False}
