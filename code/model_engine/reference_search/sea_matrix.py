from release_paths import release_root
from pathlib import Path
import hashlib, json, time
import numpy as np
from reference_distance_v6 import digest

class Stage1SeaMatrix:

    def __init__(self, directory, *, build=False, ports=None):
        self.directory = Path(directory)
        if build:
            if ports is None:
                raise ValueError('STAGE1_PORT_SET_REQUIRED')
            self._build(tuple(sorted(set(ports))))
        self.metadata = json.loads((self.directory / 'metadata.json').read_text())
        self.ports = tuple(self.metadata['ports'])
        self.index = {p: i for i, p in enumerate(self.ports)}
        self.nodes = np.load(self.directory / 'anchor_nodes.npy', mmap_mode='r')
        self.connectors = np.load(self.directory / 'connectors_km.npy', mmap_mode='r')
        self.components = np.load(self.directory / 'components.npy', mmap_mode='r')
        self.middle = np.load(self.directory / 'middle_km.npy', mmap_mode='r')
        for name in ('anchor_nodes.npy', 'connectors_km.npy', 'components.npy', 'middle_km.npy'):
            if self._sha(self.directory / name) != self.metadata['files'][name]:
                raise ValueError('SEA_MATRIX_CACHE_HASH_MISMATCH:' + name)
        self.identity = self.metadata['source_identity']
        self.identity_hash = self.metadata['source_identity_hash']
        self.qualification_catalog_hash = self.metadata['qualification_catalog_hash']
        self.hits = 0
        self.root_builds = self.metadata['unique_anchor_roots']

    @staticmethod
    def _sha(path):
        with Path(path).open('rb') as f:
            return hashlib.file_digest(f, 'sha256').hexdigest()

    def _build(self, ports):
        import networkit as nk
        from marnet_nearest_node_v6 import ExactSeaDistances
        self.directory.mkdir(parents=True, exist_ok=False)
        source = ExactSeaDistances(validation_only=True, root_cache_limit=1)
        if any((p not in source.anchors for p in ports)):
            raise ValueError('UNCERTIFIED_STAGE1_PORT')
        nodes = np.array([source.anchors[p] for p in ports], dtype=np.int64)
        connectors = np.array([source.connectors[p] for p in ports], dtype=np.float64)
        components = np.array([source.components.subsetOf(int(n)) for n in nodes], dtype=np.int64)
        middle = np.full((len(ports), len(ports)), np.nan, dtype=np.float64)
        started = time.monotonic()
        root_builds = 0
        for root in sorted(set(map(int, nodes))):
            algorithm = nk.distance.Dijkstra(source.graph, root, storePaths=False).run()
            root_builds += 1
            columns = np.flatnonzero(nodes == root)
            component = source.components.subsetOf(root)
            valid = np.flatnonzero(components == component)
            values = np.fromiter((float(algorithm.distance(int(nodes[i]))) for i in valid), dtype=np.float64, count=len(valid))
            for j in columns:
                middle[valid, j] = values
        np.save(self.directory / 'anchor_nodes.npy', nodes, allow_pickle=False)
        np.save(self.directory / 'connectors_km.npy', connectors, allow_pickle=False)
        np.save(self.directory / 'components.npy', components, allow_pickle=False)
        np.save(self.directory / 'middle_km.npy', middle, allow_pickle=False)
        files = {n: self._sha(self.directory / n) for n in ('anchor_nodes.npy', 'connectors_km.npy', 'components.npy', 'middle_km.npy')}
        metadata = {'schema': 'TASK3_STAGE1_EXACT_MARNET_MATRIX_1', 'ports': list(ports), 'port_count': len(ports), 'unique_anchor_roots': root_builds, 'build_wall_seconds': time.monotonic() - started, 'source_identity': source.identity, 'source_identity_hash': source.identity_hash, 'qualification_catalog_hash': source.qualification_catalog_hash, 'distance_storage': 'float64 exact output of unchanged NetworKit Dijkstra; no rounding', 'query_semantics': 'unchanged connectors and V6_EXACT_MARNET_DISTANCE_1 record', 'files': files, 'formal_science_results': False}
        (self.directory / 'metadata.json').write_text(json.dumps(metadata, ensure_ascii=False, sort_keys=True, indent=2) + '\n')

    def query(self, origin, destination):
        try:
            i, j = (self.index[origin], self.index[destination])
        except KeyError as exc:
            raise ValueError('PORT_NOT_IN_FROZEN_STAGE1_MATRIX') from exc
        a, b = (int(self.nodes[i]), int(self.nodes[j]))
        result = {'schema': 'V6_EXACT_MARNET_DISTANCE_1', 'origin_port_id': origin, 'destination_port_id': destination, 'identity_sha256': self.identity_hash, 'attachment_rule': self.identity['attachment_rule'], 'origin_node': a, 'destination_node': b, 'origin_connector_km': float(self.connectors[i]), 'destination_connector_km': float(self.connectors[j]), 'units': 'km', 'validation_only': True, 'costs_or_production_fields_in_cache': False}
        if int(self.components[i]) != int(self.components[j]):
            result.update(status='UNREACHABLE', distance_km=None, network_distance_km=None, certificate='DIFFERENT_COMPLETE_FROZEN_MARNET_COMPONENTS')
        else:
            value = float(self.middle[i, j])
            if not np.isfinite(value):
                raise RuntimeError('SEA_MATRIX_FINITE_DISTANCE_MISSING')
            result.update(status='REACHABLE', network_distance_km=value, distance_km=float(self.connectors[i]) + value + float(self.connectors[j]), certificate='EXACT_DIJKSTRA_FROZEN_SOURCE_WEIGHTED_GRAPH_NEAREST_NODE')
        result['stable_key'] = 'SEA-' + digest(result)
        self.hits += 1
        return result
