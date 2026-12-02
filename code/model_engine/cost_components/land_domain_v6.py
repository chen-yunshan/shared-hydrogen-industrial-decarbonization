from release_paths import release_root
from copy import deepcopy
import hashlib
import json
from pathlib import Path
from gateway_domain_v6 import GatewayCatalog
from c0_service_regions_v6 import land_gate
from reference_distance_v6 import digest, endpoint, great_circle_km
HERE = Path(__file__).resolve().parent
CATALOG = '../../../data/reference_model/gateway_catalog.json'
CATALOG_HASH = 'efc5caaf08582c7356d17dbfe6559eb5afd3678f86d3c0cbc787021002192e05'
ROAD_MODES = ('GH2_ROAD', 'LH2_ROAD', 'NH3_ROAD', 'LOHC_ROAD')
MODES = ROAD_MODES + ('GH2_PIPELINE_NEW',)

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def load_certified_catalog():
    return GatewayCatalog(json.loads((HERE / CATALOG).read_text()), CATALOG_HASH)

class DirectLandDomain:

    def __init__(self, catalog):
        if not isinstance(catalog, GatewayCatalog):
            raise ValueError('CERTIFIED_CATALOG_REQUIRED')
        self._nodes = deepcopy(catalog.nodes)
        self.identities = {'catalog_sha256': catalog.catalog_hash, 'complete_road_graph_sha256': catalog.graph_hash, 'executor_sha256': sha(Path(__file__)), 'reference_formula_sha256': sha(HERE / 'reference_distance_v6.py'), 'c0_gate_sha256': sha(HERE / 'c0_service_regions_v6.py')}

    def qualify(self, supply_id, demand_id, boundary_case, mode):
        if mode not in MODES or boundary_case not in ('C0', 'C1'):
            raise ValueError('MODE_OR_BOUNDARY')
        a = self._nodes[supply_id]
        b = self._nodes[demand_id]
        if a['node_type'] != 'supply' or b['node_type'] != 'demand':
            raise ValueError('SUPPLY_DEMAND_ROLES')
        road = mode in ROAD_MODES
        gate = land_gate(a, b, boundary_case)
        result = {'schema': 'V6_DIRECT_LAND_ELIGIBILITY_1', 'supply_id': supply_id, 'demand_id': demand_id, 'mode': mode, 'boundary_case': boundary_case, 'identities': deepcopy(self.identities), 'distance_km': None, 'units': 'km', 'distance_type': 'SPHERICAL_GC_X_1_30' if road else 'SPHERICAL_GC_X_1_20', 'is_actual_osm_route_distance': False, 'formal_global_indicator_result': False, 'political_service_gate': gate}
        if gate.startswith(('INELIGIBLE', 'UNRESOLVED')):
            result.update(status=gate, certificate='C0_COUNTRY_AND_LAND_SERVICE_REGION')
        elif road:
            state = GatewayCatalog.road_state(a, b)
            status = 'UNREACHABLE' if state == 'UNREACHABLE_DIFFERENT_COMPLETE_COMPONENT' else state
            result.update(status=status, certificate='COMPLETE_FROZEN_UNDIRECTED_COMPONENTS_AND_ENDPOINTS', origin_complete_component=a['complete_component_id'], destination_complete_component=b['complete_component_id'])
        else:
            result.update(status='REACHABLE' if a['landmass_id'] == b['landmass_id'] else 'INELIGIBLE_PIPELINE_LANDMASS', certificate='FROZEN_LANDMASS_STANDARDIZED_NEW_PIPELINE', origin_landmass=a['landmass_id'], destination_landmass=b['landmass_id'])
        if result['status'] == 'REACHABLE':
            gc = great_circle_km(endpoint(a['node_id'], a['lon'], a['lat']), endpoint(b['node_id'], b['lon'], b['lat']))
            result.update(great_circle_km=gc, distance_km=gc * (1.3 if road else 1.2))
        result['stable_key'] = 'LAND-' + digest(result)
        return result
