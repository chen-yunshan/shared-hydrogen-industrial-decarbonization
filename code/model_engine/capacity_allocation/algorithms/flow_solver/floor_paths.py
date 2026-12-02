from release_paths import release_root
from pathlib import Path
import hashlib, importlib.util, json, math, os, struct, sys, time
from types import SimpleNamespace
HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
ROOT = release_root()
ENGINE = ROOT / 'data/roads'

class VerifiedHashes:

    def __init__(self):
        self.records = {}

    def __call__(self, path):
        p = Path(path).resolve()
        st = p.stat()
        identity = (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
        old = self.records.get(str(p))
        if old and old['stat'] == identity:
            return old['sha256']
        with p.open('rb') as f:
            h = hashlib.file_digest(f, 'sha256').hexdigest()
        if p.stat().st_ctime_ns != st.st_ctime_ns:
            raise ValueError('HASH_INPUT_CHANGED_DURING_READ')
        self.records[str(p)] = dict(stat=identity, sha256=h, bytes=st.st_size)
        return h

def bind_runtime():
    from road_model import build_runtime
    module, runtime = build_runtime()
    return (module, runtime, VerifiedHashes())

class FloorPaths:

    def __init__(self, domain, store, runtime, module, stderr_path):
        self.d = domain
        self.store = store
        self.runtime = runtime
        self.module = module
        self.stderr = Path(stderr_path)
        self.service = None
        self.hits = self.queries = 0
        self.query_seconds = 0.0
        self.max_gap_km = 0.0
        self.tolerance = module.DISTANCE_CROSS_ENGINE_TOLERANCE_KM
        if domain.catalog.graph_hash != runtime['complete_graph_sha256']:
            raise ValueError('CURRENT_ROAD_GRAPH_IDENTITY')

    def close(self):
        if self.service is not None:
            self.service.close()

    @staticmethod
    def att(node):
        return ('PORT|' if node.startswith('NGA_') else 'EP|') + node

    def get(self, origin, destination):
        from actual_raw import digest
        a, b = (self.att(origin), self.att(destination))
        nodes = self.d.catalog.nodes
        if origin not in nodes or destination not in nodes:
            raise ValueError('UNFROZEN_ENDPOINT')
        if nodes[origin]['complete_component_id'] != nodes[destination]['complete_component_id']:
            return dict(status='UNREACHABLE', certificate='DIFFERENT_COMPLETE_UNDIRECTED_COMPONENTS', graph_sha256=self.runtime['complete_graph_sha256'], origin=origin, destination=destination)
        if a not in self.runtime['attachment_map'] or b not in self.runtime['attachment_map']:
            return dict(status='UNRESOLVED_RESOURCE', reason='OUTSIDE_CERTIFIED_ATTACHMENT_COVERAGE', origin=origin, destination=destination)
        key = 'ROAD_PATH_' + digest(dict(origin=origin, destination=destination, index=self.runtime['index_sha256'], attachments=self.runtime['runtime_attachment_registry_sha256']))
        old = self.store.read(key)
        if old is not None:
            self.verify(old)
            self.hits += 1
            return old
        if self.service is None:
            self.service = self.module.PersistentExactFloorCHService(self.runtime, self.stderr)
        request = dict(op='query', request_id=key, origin_attachment_id=a, destination_attachment_id=b, repeats=1, include_path=True, include_raw_edge_weights=True)
        response = self.service.query(request)
        if response['status'] == 'EXACT_NO_PATH_IN_COMPLETE_FROZEN_GRAPH':
            raise ValueError('SAME_COMPONENT_NO_PATH_CONTRADICTION')
        from_floor = response['upper_attachment_graph_distance_km']
        import pyarrow.parquet as pq
        if not hasattr(self, 'attachments'):
            from road_model import get_attachment_table
            p = get_attachment_table()
            h = VerifiedHashes()(p)
            if h != self.runtime['attachment_registry_sha256']:
                raise ValueError('ATTACHMENT_SOURCE_IDENTITY')
            self.attachments = {r['attachment_id']: r for r in pq.read_table(p).to_pylist()}
        for att, node in ((a, origin), (b, destination)):
            r = self.attachments[att]
            if max((abs(r[k] - nodes[node][k]) for k in ('lon', 'lat'))) > 1e-09:
                raise ValueError('ENDPOINT_CHANGED')
        off_a = float(self.attachments[a]['off_network_access_km'])
        off_b = float(self.attachments[b]['off_network_access_km'])
        result = dict(schema='I7_COMPLETE_GRAPH_ORDERED_LU_PATH_1', status='CERTIFIED_PHYSICAL', origin=origin, destination=destination, distance_km=from_floor + off_a + off_b, origin_connector_km=off_a, destination_connector_km=off_b, response=response, graph_sha256=self.runtime['complete_graph_sha256'], index_sha256=self.runtime['index_sha256'], binary_sha256=self.runtime['binary_sha256'], attachment_registry_sha256=self.runtime['attachment_registry_sha256'], runtime_attachment_registry_sha256=self.runtime['runtime_attachment_registry_sha256'], inherited_distance_tolerance_km=self.tolerance, scientific_distance='ORIGINAL_DOUBLE_PATH_FSUM_U_NOT_INTEGER_FLOOR_L', path_materialization='physical_path_nodes and original raw weights; frozen source index binds edge lineage', no_old_costs_or_flow=True)
        self.verify(result)
        self.store.commit(key, result)
        self.queries += 1
        self.query_seconds += float(response['query_seconds'])
        self.max_gap_km = max(self.max_gap_km, float(response['upper_minus_lower_km']))
        return result

    def verify(self, result):
        r = result['response']
        rt = self.runtime
        scale = rt['weight_scale_units_per_km']
        if result['index_sha256'] != rt['index_sha256'] or result['graph_sha256'] != rt['complete_graph_sha256'] or result['runtime_attachment_registry_sha256'] != rt['runtime_attachment_registry_sha256']:
            raise ValueError('ROAD_PATH_IDENTITY')
        units = int(r['lower_attachment_graph_weight_units'])
        if units != int(r['lower_physical_graph_weight_units']) + int(r['source_connector_floor_units']) + int(r['target_connector_floor_units']):
            raise ValueError('LOWER_WEIGHT_DECOMPOSITION')
        lower = float(r['lower_attachment_graph_distance_km_downward'])
        upper = float(r['upper_attachment_graph_distance_km'])
        n, d = lower.as_integer_ratio()
        if n * scale > units * d or not 0 <= upper - lower <= self.tolerance:
            raise ValueError('INHERITED_LU_PRECISION_GATE')
        physical = r['physical_path_nodes']
        weights = r['raw_graph_edge_weights_km']
        if not physical or physical[0] != r['selected_source_node'] or physical[-1] != r['selected_target_node'] or (len(weights) != len(physical) - 1):
            raise ValueError('PHYSICAL_PATH_STRUCTURE')
        if self.module._floor_service_physical_path_digest(physical) != r['physical_path_digest']:
            raise ValueError('PATH_DIGEST')
        connectors = []
        for node, selected, returned_runtime in ((result['origin'], r['selected_source_node'], r['origin_attachment_runtime_node']), (result['destination'], r['selected_target_node'], r['destination_attachment_runtime_node'])):
            att = rt['attachment_map'][self.att(node)]
            if int(att['runtime_node']) != int(returned_runtime):
                raise ValueError('ATTACHMENT_RUNTIME_NODE')
            options = [v for v in att['connectors'] if int(v['physical_node']) == int(selected)]
            if len(options) != 1:
                raise ValueError('FROZEN_CONNECTOR_SELECTION')
            connectors.append(options[0]['_authoritative_raw_weight_km'])
        replay = math.fsum([connectors[0], *map(float, weights), connectors[1]])
        if abs(replay - upper) > 1e-09 or not all((math.isfinite(v) and v >= 0 for v in weights)):
            raise ValueError('ORIGINAL_DOUBLE_UPPER_REPLAY')
        if result['distance_km'] != upper + result['origin_connector_km'] + result['destination_connector_km']:
            raise ValueError('OFFNETWORK_DISTANCE_ACCOUNTING')
        return True
