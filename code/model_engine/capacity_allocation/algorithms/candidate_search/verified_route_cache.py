from release_paths import release_root

def binding(reader):
    if hasattr(reader, 'runtime'):
        keys = ('complete_graph_sha256', 'index_sha256', 'binary_sha256', 'attachment_registry_sha256', 'runtime_attachment_registry_sha256')
        return ('road',) + tuple((reader.runtime[k] for k in keys))
    if hasattr(reader, 'matrix'):
        return ('sea', reader.matrix.identity_hash)
    raise ValueError('UNBOUND_PHYSICAL_READER')

class VerifiedRouteCache:

    def __init__(self, reader):
        self.reader = reader
        self.identity = binding(reader)
        self.cache = {}
        self.hits = 0

    def get(self, origin, destination):
        if binding(self.reader) != self.identity:
            raise ValueError('PHYSICAL_READER_IDENTITY_CHANGED')
        key = (origin, destination)
        if key in self.cache:
            self.hits += 1
            self.reader.hits += 1
            return self.cache[key]
        result = self.reader.get(origin, destination)
        if result.get('status') == 'CERTIFIED_PHYSICAL':
            self.cache[key] = result
        return result

def prepare(original, bank, P, roads, sea):
    import json
    road_cache = VerifiedRouteCache(roads)
    sea_cache = VerifiedRouteCache(sea)
    result = original(bank, P, road_cache, sea_cache)
    print(json.dumps(dict(event='VERIFIED_ROUTE_MEMORY_REUSE', road_verified_once=len(road_cache.cache), sea_verified_once=len(sea_cache.cache), duplicate_road_reads_avoided=road_cache.hits, duplicate_sea_reads_avoided=sea_cache.hits)), flush=True)
    return result
