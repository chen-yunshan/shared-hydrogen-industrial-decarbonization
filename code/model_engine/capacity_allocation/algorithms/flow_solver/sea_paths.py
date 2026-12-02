from release_paths import release_root
import math, time
from collections import OrderedDict

class SeaPaths:

    def __init__(self, matrix, store, *, previous_stores=()):
        self.matrix = matrix
        self.store = store
        self.source = None
        self.roots = OrderedDict()
        self.previous_stores = previous_stores
        self.hits = self.queries = 0
        self.load_seconds = 0.0
        self.query_seconds = 0.0

    def get(self, origin, destination):
        from actual_raw import digest
        cert = self.matrix.query(origin, destination)
        key = 'SEA_PATH_' + digest(dict(origin=origin, destination=destination, identity=self.matrix.identity_hash))
        old = self.store.read(key)
        if old is not None:
            self.verify(old, cert)
            self.hits += 1
            return old
        for store in self.previous_stores:
            old = store.read(key)
            if old is not None:
                self.verify(old, cert)
                self.hits += 1
                return old
        if cert['status'] == 'UNREACHABLE':
            return dict(status='UNREACHABLE', certificate=cert, path_nodes=[], path_edges=[])
        if cert['status'] != 'REACHABLE':
            raise RuntimeError('UNRESOLVED_RESOURCE_SEA')
        if self.source is None:
            from marnet_nearest_node_v6 import ExactSeaDistances
            t = time.monotonic()
            self.source = ExactSeaDistances(validation_only=True, root_cache_limit=1)
            if self.source.identity_hash != self.matrix.identity_hash:
                raise ValueError('SEA_GEOMETRY_IDENTITY_MISMATCH')
            self.load_seconds = time.monotonic() - t
        import networkit as nk
        g = self.source.graph
        a, b = (cert['origin_node'], cert['destination_node'])
        t = time.monotonic()
        if b not in self.roots:
            self.roots[b] = nk.distance.Dijkstra(g, b, storePaths=True).run()
            while len(self.roots) > 2:
                self.roots.popitem(last=False)
        self.roots.move_to_end(b)
        runner = self.roots[b]
        nodes = [a] if a == b else list(reversed(runner.getPath(a)))
        if not nodes or nodes[0] != a or nodes[-1] != b:
            raise ValueError('SEA_PATH_ENDPOINTS')
        distance = float(runner.distance(a))
        if distance != cert['network_distance_km']:
            raise ValueError('SEA_EXACT_MATRIX_DISTANCE_CHANGED')
        edges = [dict(sequence=n, u=int(u), v=int(v), source_edge_id=self.source.edge_ids[min(u, v), max(u, v)], length_km=float(g.weight(u, v)), u_lon=float(self.source.coords[u][0]), u_lat=float(self.source.coords[u][1]), v_lon=float(self.source.coords[v][0]), v_lat=float(self.source.coords[v][1])) for n, (u, v) in enumerate(zip(nodes, nodes[1:]))]
        elapsed = time.monotonic() - t
        self.query_seconds += elapsed
        self.queries += 1
        result = dict(schema='I7_EXACT_MARNET_ORDERED_PATH_1', status='CERTIFIED_PHYSICAL', certificate=cert, path_nodes=nodes, path_edges=edges, path_sha256=digest(dict(nodes=nodes, edges=edges)), distance_km=cert['distance_km'], query_seconds=elapsed, source_identity=self.source.identity, no_old_costs_or_flow=True)
        self.verify(result, cert)
        self.store.commit(key, result)
        return result

    @staticmethod
    def verify(result, cert):
        from actual_raw import digest
        if result['certificate'] != cert or result['status'] != 'CERTIFIED_PHYSICAL':
            raise ValueError('SEA_PATH_CERTIFICATE_BINDING')
        nodes = result['path_nodes']
        edges = result['path_edges']
        if nodes[0] != cert['origin_node'] or nodes[-1] != cert['destination_node'] or len(edges) != len(nodes) - 1:
            raise ValueError('SEA_PATH_STRUCTURE')
        for n, e in enumerate(edges):
            if (e['sequence'], e['u'], e['v']) != (n, nodes[n], nodes[n + 1]) or not math.isfinite(e['length_km']) or e['length_km'] < 0:
                raise ValueError('SEA_PATH_EDGE')
        if digest(dict(nodes=nodes, edges=edges)) != result['path_sha256']:
            raise ValueError('SEA_PATH_CONTENT_HASH')
        if abs(math.fsum((e['length_km'] for e in edges)) - cert['network_distance_km']) > 1e-06:
            raise ValueError('SEA_PATH_DISTANCE_REPLAY')
        if result['distance_km'] != cert['distance_km']:
            raise ValueError('SEA_FULL_DISTANCE')
        return True
