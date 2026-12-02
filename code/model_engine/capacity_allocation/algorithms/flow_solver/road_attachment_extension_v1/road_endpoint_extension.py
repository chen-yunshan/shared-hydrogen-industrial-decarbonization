from floor_paths import FloorPaths

def bind():
    from road_model import build_runtime
    return build_runtime()

class ExtendedFloorPaths(FloorPaths):

    def __init__(self, domain, store, runtime, module, stderr_path, *, previous_stores=()):
        import pyarrow.parquet as pq
        from road_model import get_attachment_table
        super().__init__(domain, store, runtime, module, stderr_path)
        p=get_attachment_table()
        if sha(p) != runtime['attachment_registry_sha256']:
            raise ValueError('EXTENDED_SNAP_TABLE_HASH')
        self.attachments = {r['attachment_id']: r for r in pq.read_table(p).to_pylist()}
