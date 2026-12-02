from release_paths import release_root
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
VERSION = 'REFERENCE_DISTANCE_PROXY_ROAD_EXACT_MARNET_V6'
RADIUS_KM = 6371.0088
ROAD_FACTOR = 1.3
PIPE_FACTOR = 1.2
CODE_SHA256 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()

class DistanceContractError(ValueError):
    pass

def require(condition, message):
    if not condition:
        raise DistanceContractError(message)

def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()).hexdigest()

def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()

def is_hash(value):
    return isinstance(value, str) and len(value) == 64 and all((c in '0123456789abcdef' for c in value))

def endpoint(node_id, lon, lat):
    require(isinstance(node_id, str) and bool(node_id), 'ENDPOINT_ID_REQUIRED')
    require(not isinstance(lon, bool) and (not isinstance(lat, bool)), 'INVALID_COORDINATE')
    lon, lat = (float(lon), float(lat))
    require(math.isfinite(lon) and math.isfinite(lat) and (-180 <= lon <= 180) and (-90 <= lat <= 90), 'INVALID_COORDINATE')
    return {'node_id': node_id, 'lon_deg': lon, 'lat_deg': lat, 'coordinate_system': 'WGS84_LONGITUDE_LATITUDE'}

def validate_endpoint(value):
    require(isinstance(value, dict) and set(value) == {'node_id', 'lon_deg', 'lat_deg', 'coordinate_system'}, 'ENDPOINT_SCHEMA_MISMATCH')
    require(value == endpoint(value['node_id'], value['lon_deg'], value['lat_deg']), 'ENDPOINT_IDENTITY_MISMATCH')

def great_circle_km(a, b):
    validate_endpoint(a)
    validate_endpoint(b)
    lon1, lat1, lon2, lat2 = map(math.radians, (a['lon_deg'], a['lat_deg'], b['lon_deg'], b['lat_deg']))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * RADIUS_KM * math.asin(math.sqrt(min(1.0, max(0.0, h))))

class VerifiedDistanceCatalog:

    def __init__(self, catalog, expected_sha256):
        require(is_hash(expected_sha256) and digest(catalog) == expected_sha256, 'CATALOG_CONTENT_HASH_FAIL')
        require(catalog.get('schema') == 'V6_GEOGRAPHIC_CERTIFICATE_CATALOG_1', 'CATALOG_SCHEMA_FAIL')
        self.catalog_hash = expected_sha256
        self._catalog = deepcopy(catalog)
        self._identities = deepcopy(catalog['identities'])
        required = {'complete_osm_source_hash', 'road_filter_hash', 'road_weight_hash', 'road_snap_rule_hash', 'complete_component_hash', 'landmass_hash', 'marnet_network_hash', 'marnet_snap_rule_hash'}
        require(set(self._identities) == required and all((is_hash(v) for v in self._identities.values())), 'GEOGRAPHIC_IDENTITIES_INCOMPLETE')
        require(catalog.get('road_graph_direction') == 'UNDIRECTED', 'ROAD_GRAPH_MUST_BE_UNDIRECTED')
        require(catalog.get('component_coverage') == 'COMPLETE_FROZEN_OSM_SOURCE', 'TRUNCATED_COMPONENT_CERTIFICATE')
        self._nodes = {}
        for row in catalog['endpoints']:
            validate_endpoint(row['endpoint'])
            node_id = row['endpoint']['node_id']
            require(node_id not in self._nodes, 'DUPLICATE_ENDPOINT')
            require(is_hash(row['source_evidence_hash']), 'ENDPOINT_SOURCE_EVIDENCE_REQUIRED')
            require(row['road_status'] in ('CERTIFIED_SNAP', 'UNRESOLVED_RESOURCE', 'INELIGIBLE_ENDPOINT'), 'ROAD_ENDPOINT_STATUS_INVALID')
            if row['road_status'] == 'CERTIFIED_SNAP':
                require(isinstance(row['complete_road_component_id'], str) and bool(row['complete_road_component_id']), 'COMPLETE_ROAD_COMPONENT_ID_REQUIRED')
                require(is_hash(row['snap_evidence_hash']), 'SNAP_CERTIFICATE_REQUIRED')
            require(row['land_status'] in ('CERTIFIED_LANDMASS', 'UNRESOLVED_RESOURCE', 'INELIGIBLE_ENDPOINT'), 'LAND_ENDPOINT_STATUS_INVALID')
            if row['land_status'] == 'CERTIFIED_LANDMASS':
                require(isinstance(row['landmass_id'], str) and bool(row['landmass_id']), 'LANDMASS_ID_REQUIRED')
            self._nodes[node_id] = deepcopy(row)
        self._sea = {}
        for row in catalog['sea_distances']:
            require(row['distance_type'] == 'EXACT_MARNET_NAVIGABLE_WITH_CERTIFIED_PORT_CONNECTORS', 'SEA_PROXY_OR_AMBIGUOUS_DISTANCE_FORBIDDEN')
            require(row['units'] == 'km', 'SEA_DISTANCE_UNIT_FAIL')
            require(row['network_hash'] == self._identities['marnet_network_hash'] and row['snap_rule_hash'] == self._identities['marnet_snap_rule_hash'], 'SEA_NETWORK_IDENTITY_FAIL')
            require(is_hash(row['source_evidence_hash']), 'SEA_EXACTNESS_CERTIFICATE_REQUIRED')
            a, b = (row['export_port'], row['import_port'])
            self._node(a)
            self._node(b)
            key = (digest(a), digest(b))
            require(key not in self._sea, 'DUPLICATE_SEA_CACHE_KEY')
            require(row['status'] in ('REACHABLE', 'UNREACHABLE', 'UNRESOLVED_RESOURCE'), 'SEA_STATUS_INVALID')
            if row['status'] == 'REACHABLE':
                require(row['exact_shortest_path_certified'] is True, 'SEA_EXACTNESS_REQUIRED')
                require(isinstance(row['distance_km'], (float, int)) and (not isinstance(row['distance_km'], bool)) and math.isfinite(row['distance_km']) and (row['distance_km'] >= 0), 'SEA_DISTANCE_INVALID')
            else:
                require(row['distance_km'] is None, 'NONREACHABLE_DISTANCE_MUST_BE_NULL')
                if row['status'] == 'UNREACHABLE':
                    require(row['unreachable_certificate_scope'] == 'COMPLETE_FROZEN_MARNET_NETWORK', 'TRUNCATED_SEA_UNREACHABILITY_FORBIDDEN')
            self._sea[key] = deepcopy(row)

    def _node(self, endpoint_value):
        validate_endpoint(endpoint_value)
        record = self._nodes.get(endpoint_value['node_id'])
        require(record is not None and record['endpoint'] == endpoint_value, 'ENDPOINT_COORDINATE_OR_ID_NOT_CERTIFIED')
        return record

    def land_distance(self, a, b, mode):
        require(mode in ('ROAD_REFERENCE', 'PIPELINE_REFERENCE'), 'OLD_EXACT_ROAD_DISTANCE_NOT_REFERENCE_INPUT')
        aa, bb = (self._node(a), self._node(b))
        road = mode == 'ROAD_REFERENCE'
        status_field, accepted = ('road_status', 'CERTIFIED_SNAP') if road else ('land_status', 'CERTIFIED_LANDMASS')
        component_field = 'complete_road_component_id' if road else 'landmass_id'
        distance_type = 'SPHERICAL_GC_X_1_30' if road else 'SPHERICAL_GC_X_1_20'
        result = {'schema': 'V6_REFERENCE_DISTANCE_RESULT_1', 'mode': mode, 'origin': a, 'destination': b, 'distance_type': distance_type, 'units': 'km', 'distance_km': None, 'geographic_catalog_hash': self.catalog_hash, 'identities': deepcopy(self._identities), 'formula': {'radius_km': RADIUS_KM, 'factor': ROAD_FACTOR if road else PIPE_FACTOR, 'kernel': 'SPHERICAL_HAVERSINE', 'code_sha256': CODE_SHA256}, 'political_and_gateway_eligibility_evaluated': False, 'is_actual_osm_route_distance': False}
        if any((row[status_field] == 'INELIGIBLE_ENDPOINT' for row in (aa, bb))):
            result.update(status='INELIGIBLE_ENDPOINT', certificate='FROZEN_ENDPOINT_ELIGIBILITY')
        elif any((row[status_field] != accepted for row in (aa, bb))):
            result.update(status='UNRESOLVED_RESOURCE', certificate='COMPONENT_OR_ENDPOINT_CERTIFICATION_INCOMPLETE')
        elif aa[component_field] != bb[component_field]:
            result.update(status='UNREACHABLE' if road else 'INELIGIBLE_PIPELINE_LANDMASS', certificate='DIFFERENT_COMPLETE_UNDIRECTED_ROAD_COMPONENTS' if road else 'DIFFERENT_FROZEN_LANDMASSES')
        else:
            gc = great_circle_km(a, b)
            result.update(status='REACHABLE', great_circle_km=gc, distance_km=gc * (ROAD_FACTOR if road else PIPE_FACTOR), certificate='SAME_COMPLETE_COMPONENT_REFERENCE_DISTANCE_NOT_SHORTEST_ROUTE' if road else 'SAME_FROZEN_LANDMASS_STANDARDIZED_NEW_PIPELINE')
        result['distance_key'] = digest(result)
        return result

    def sea_distance(self, export_port, import_port):
        self._node(export_port)
        self._node(import_port)
        row = self._sea.get((digest(export_port), digest(import_port)))
        if row is None:
            return {'status': 'UNRESOLVED_RESOURCE', 'reason': 'CERTIFIED_EXACT_SEA_DISTANCE_NOT_LOADED', 'distance_km': None, 'geographic_catalog_hash': self.catalog_hash}
        result = deepcopy(row)
        result['geographic_catalog_hash'] = self.catalog_hash
        result['distance_key'] = digest(result)
        result['ordered_edges_or_geometry_required_for_reference_I4'] = False
        return result

def assemble_distance_identity(land_origin, sea, land_destination):
    require(land_origin['destination'] == sea['export_port'] and land_destination['origin'] == sea['import_port'], 'PORT_LEG_ENDPOINT_MISMATCH')
    rows = (land_origin, sea, land_destination)
    require(all((row['status'] == 'REACHABLE' for row in rows)), 'UNRESOLVED_OR_INELIGIBLE_ROUTE_LEG')
    require(len({row['geographic_catalog_hash'] for row in rows}) == 1, 'MIXED_GEOGRAPHIC_CATALOGS')
    return {'distance_identity_hash': digest([row['distance_key'] for row in rows]), 'origin_access_km': land_origin['distance_km'], 'sea_km': sea['distance_km'], 'destination_access_km': land_destination['distance_km'], 'distance_evidence_keys': [row['distance_key'] for row in rows], 'formal_route_candidate_or_cost_certified': False}
