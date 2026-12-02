from release_paths import release_root
import json, os, zlib
from controls import AtomStore, digest, fsyncdir

class PackedAtomStore(AtomStore):

    def target(self, key):
        return super().target(key).with_suffix('.json.zlib')

    def read(self, key):
        p = self.target(key)
        if not p.exists():
            return None
        try:
            x = json.loads(zlib.decompress(p.read_bytes()))
        except (ValueError, zlib.error) as e:
            raise ValueError('CHECKPOINT_COMPRESSION_OR_JSON_FAIL') from e
        if x['identity'] != self.identity:
            raise ValueError('CHECKPOINT_IDENTITY_MISMATCH')
        if x['payload_sha256'] != digest(x['payload']):
            raise ValueError('CHECKPOINT_HASH_MISMATCH')
        if x['key'] != key or x['schema'] != 'I7_LOSSLESS_PACKED_ATOM_1':
            raise ValueError('CHECKPOINT_SCHEMA_OR_KEY')
        return x['payload']

    def commit(self, key, payload, *, injected_failure=None):
        if not self.locked:
            raise RuntimeError('WRITER_LOCK_REQUIRED')
        if self.target(key).exists():
            raise FileExistsError('CERTIFIED_ATOM_IMMUTABLE')
        x = dict(schema='I7_LOSSLESS_PACKED_ATOM_1', key=key, identity=self.identity, payload=payload, payload_sha256=digest(payload))
        serialized = json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()
        packed = zlib.compress(serialized, level=1)
        tmp = self.path / ('.' + key + '.' + str(os.getpid()) + '.pending')
        with tmp.open('xb') as f:
            f.write(packed)
            f.flush()
            os.fsync(f.fileno())
        if injected_failure == 'BEFORE_PUBLISH':
            raise RuntimeError('INJECTED_CRASH_BEFORE_PUBLISH')
        os.link(tmp, self.target(key))
        fsyncdir(self.path)
        tmp.unlink()
        fsyncdir(self.path)
        return self.read(key)
