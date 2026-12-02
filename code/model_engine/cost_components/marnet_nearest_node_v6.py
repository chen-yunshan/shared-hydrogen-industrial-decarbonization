from release_paths import release_root
from collections import OrderedDict
import hashlib
import json
import math
from pathlib import Path
import threading
import networkit as nk
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree
from reference_distance_v6 import digest
from land_domain_v6 import load_certified_catalog
HERE = Path(__file__).resolve().parent
ROOT = release_root()
S9 = ROOT / 'data/reference_model/network'
EDGE = S9 / 'marnet_edge_source_mapping.parquet'
PORT = S9 / 'port_physical_location_audit.parquet'
POLICY = HERE / 'marnet_nearest_node_policy.json'

def sha(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()

def gc(lon, lat, x, y):
    lon, lat, x, y = map(np.radians, (lon, lat, x, y))
    h = np.sin((lat - y) / 2) ** 2 + np.cos(lat) * np.cos(y) * np.sin((lon - x) / 2) ** 2
    return 2 * 6371.0088 * np.arctan2(np.sqrt(np.clip(h, 0, 1)), np.sqrt(np.maximum(0, 1 - h)))

def xyz(coords):
    lon, lat = (np.radians(coords[:, 0]), np.radians(coords[:, 1]))
    return np.column_stack((np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)))

class ExactSeaDistances:

    def __init__(self, *, validation_only=True, root_cache_limit=8):
        if validation_only is not True:
            raise ValueError('ARCHIVED_GEOGRAPHY_VALIDATION_REQUIRED')
        if not isinstance(root_cache_limit, int) or not 1 <= root_cache_limit <= 32:
            raise ValueError('ROOT_CACHE_LIMIT')
        nk.setNumberOfThreads(1)
        policy = json.loads(POLICY.read_text())
        if sha(EDGE) != policy['source_edges_sha256'] or sha(PORT) != policy['source_port_audit_sha256']:
            raise ValueError('FROZEN_SEA_SOURCE_CHANGED')
        catalog = load_certified_catalog()
        ids = {p['node_id'] for p in catalog.ports}
        edges = pd.read_parquet(EDGE)
        ports = pd.read_parquet(PORT).set_index('record_id').loc[sorted(ids)].copy()
        if not ports.sea_access_eligible.all():
            raise ValueError('UNCERTIFIED_WATER_SIDE_PORT')
        points = np.round(np.concatenate((edges[['u_lon', 'u_lat']].to_numpy(dtype=float), edges[['v_lon', 'v_lat']].to_numpy(dtype=float))), 6)
        self.coords = np.unique(points, axis=0)
        lookup = {tuple(c): i for i, c in enumerate(self.coords)}
        self.graph = nk.Graph(len(self.coords), weighted=True, directed=False)
        self.edge_ids = {}
        for r in edges.sort_values('sea_edge_id').itertuples(index=False):
            u = lookup[round(float(r.u_lon), 6), round(float(r.u_lat), 6)]
            v = lookup[round(float(r.v_lon), 6), round(float(r.v_lat), 6)]
            w = float(r.length_km)
            if not math.isfinite(w) or w < 0:
                raise ValueError('INVALID_EDGE_WEIGHT')
            key = (min(u, v), max(u, v))
            if not self.graph.hasEdge(u, v):
                self.graph.addEdge(u, v, w)
                self.edge_ids[key] = str(r.sea_edge_id)
            elif w < self.graph.weight(u, v):
                self.graph.setWeight(u, v, w)
                self.edge_ids[key] = str(r.sea_edge_id)
        self.components = nk.components.ConnectedComponents(self.graph).run().getPartition()
        anchors = np.round(ports[['sea_anchor_lon', 'sea_anchor_lat']].to_numpy(dtype=float), 6)
        anchor_nodes = np.array([lookup[tuple(c)] for c in anchors])
        port_xy = ports[['longitude', 'latitude']].to_numpy(dtype=float)
        tree = cKDTree(xyz(self.coords))
        _, nearest = tree.query(xyz(port_xy), k=1, eps=0, workers=1)
        nearest_xy = self.coords[nearest]
        nearest_distance = gc(port_xy[:, 0], port_xy[:, 1], nearest_xy[:, 0], nearest_xy[:, 1])
        anchor_distance = gc(port_xy[:, 0], port_xy[:, 1], anchors[:, 0], anchors[:, 1])
        registered = ports.sea_connector_distance_km.to_numpy(dtype=float)
        tolerance = policy['comparison_tolerance_km']
        self.anchor_max_gap_km = float(np.max(np.abs(anchor_distance - nearest_distance)))
        self.connector_max_gap_km = float(np.max(np.abs(anchor_distance - registered)))
        if self.anchor_max_gap_km > tolerance or self.connector_max_gap_km > tolerance:
            raise ValueError('FROZEN_NEAREST_NODE_OR_CONNECTOR_CERTIFICATE_FAIL')
        self.anchors = {str(pid): int(n) for pid, n in zip(ports.index, anchor_nodes)}
        self.connectors = {str(pid): float(d) for pid, d in zip(ports.index, registered)}
        self.identity = {'edge_source_sha256': sha(EDGE), 'port_audit_sha256': sha(PORT), 'policy_sha256': 'c464c3e54b2d0deb38a21034b5ff104b71af43ca6f091f0b141af47f7ccb71a8', 'code_sha256': '44b5b2e0b969cc86c335d10b4e1645b2b2644c77204de928a207553b1953def2', 'attachment_rule': 'NEAREST_EXISTING_MARNET_NODE_NO_PROJECTION_VERTICES'}
        self.qualification_catalog_hash = catalog.catalog_hash
        self.identity_hash = digest(self.identity)
        self.roots = OrderedDict()
        self.distances = {}
        self.root_limit = root_cache_limit
        self.root_builds = 0
        self.hits = 0
        self.lock = threading.RLock()

    def query(self, origin, destination):
        if origin not in self.anchors or destination not in self.anchors:
            raise ValueError('PORT_NOT_CERTIFIED')
        with self.lock:
            key = (origin, destination)
            if key in self.distances:
                self.hits += 1
                return dict(self.distances[key])
            a, b = (self.anchors[origin], self.anchors[destination])
            result = {'schema': 'V6_EXACT_MARNET_DISTANCE_1', 'origin_port_id': origin, 'destination_port_id': destination, 'identity_sha256': self.identity_hash, 'attachment_rule': self.identity['attachment_rule'], 'origin_node': a, 'destination_node': b, 'origin_connector_km': self.connectors[origin], 'destination_connector_km': self.connectors[destination], 'units': 'km', 'validation_only': True, 'costs_or_production_fields_in_cache': False}
            if self.components.subsetOf(a) != self.components.subsetOf(b):
                result.update(status='UNREACHABLE', distance_km=None, network_distance_km=None, certificate='DIFFERENT_COMPLETE_FROZEN_MARNET_COMPONENTS')
            else:
                if b not in self.roots:
                    self.roots[b] = nk.distance.Dijkstra(self.graph, b, storePaths=False).run()
                    self.root_builds += 1
                    if len(self.roots) > self.root_limit:
                        self.roots.popitem(last=False)
                self.roots.move_to_end(b)
                middle = float(self.roots[b].distance(a))
                if not math.isfinite(middle) or middle > 1e+300:
                    raise RuntimeError('SEA_QUERY_UNRESOLVED_NOT_UNREACHABLE')
                result.update(status='REACHABLE', network_distance_km=middle, distance_km=self.connectors[origin] + middle + self.connectors[destination], certificate='EXACT_DIJKSTRA_FROZEN_SOURCE_WEIGHTED_GRAPH_NEAREST_NODE')
            result['stable_key'] = 'SEA-' + digest(result)
            self.distances[key] = dict(result)
            return result

    def accept_cached(self, row):
        if row.get('identity_sha256') != self.identity_hash or row.get('attachment_rule') != self.identity['attachment_rule']:
            raise ValueError('SEA_CACHE_ATTACHMENT_OR_GRAPH_IDENTITY_MISMATCH')
        raise ValueError('PERSISTENT_SEA_CACHE_IMPORT_REQUIRES_FINAL_ACCEPTED_MANIFEST')
