"""Single-writer, append-only cache and atomic reference-result checkpoints.

SQLite transactions publish a batch and its ordered records together. Scientific
payloads are never updated. No legacy checkpoint/cache import is implemented.
"""
import fcntl
import hashlib
import json
from pathlib import Path
import sqlite3
SCHEMA = 'V6_REFERENCE_RAW_CHECKPOINT_1'

def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)

def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()

class StoreError(ValueError):
    pass

class ReferenceStore:

    def __init__(self, directory, contract, *, validation_only):
        if validation_only is not True:
            raise StoreError('FORMAL_RELEASE_PENDING')
        required = {'method_id', 'code_sha256', 'schema_sha256', 'input_manifest_sha256', 'resource_policy_sha256'}
        if set(contract) != required:
            raise StoreError('INCOMPLETE_RUN_CONTRACT')
        if contract['method_id'] != 'GLOBAL_ACCESSIBILITY_REFERENCE_SCALE_RAW_PROXY_ROAD_V6_20260918':
            raise StoreError('OLD_METHOD_CHECKPOINT_REJECTED')
        for name in required - {'method_id'}:
            h = contract[name]
            if not isinstance(h, str) or len(h) != 64 or any((c not in '0123456789abcdef' for c in h)):
                raise StoreError('INVALID_RUN_HASH:' + name)
        self.directory = Path(directory).resolve()
        if not self.directory.is_dir():
            raise StoreError('ISOLATED_RUN_DIRECTORY_REQUIRED')
        self.lock = (self.directory / 'writer.lock').open('a+')
        try:
            fcntl.flock(self.lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self.lock.close()
            raise StoreError('SECOND_WRITER_REJECTED') from None
        self.db = None
        try:
            db_path = self.directory / 'checkpoint.sqlite'
            expected = (SCHEMA, canonical(contract))
            if db_path.exists():
                probe = sqlite3.connect(db_path.as_uri() + '?mode=ro', uri=True)
                try:
                    existing = probe.execute('SELECT schema_id,payload FROM contract WHERE id=1').fetchone()
                    if existing != expected:
                        raise StoreError('RUN_CONTRACT_CHANGED_OR_OLD_CHECKPOINT')
                except sqlite3.DatabaseError as exc:
                    raise StoreError('UNRECOGNISED_CHECKPOINT_NO_WRITE') from exc
                finally:
                    probe.close()
            self.db = sqlite3.connect(db_path, isolation_level=None, timeout=1)
            self.db.execute('PRAGMA journal_mode=WAL')
            self.db.execute('PRAGMA synchronous=FULL')
            self.db.execute('PRAGMA foreign_keys=ON')
            self.db.executescript('\n              CREATE TABLE IF NOT EXISTS contract (id INTEGER PRIMARY KEY CHECK(id=1), schema_id TEXT NOT NULL, payload TEXT NOT NULL);\n              CREATE TABLE IF NOT EXISTS batches (key TEXT PRIMARY KEY, input_hash TEXT NOT NULL, result_hash TEXT NOT NULL, count INTEGER NOT NULL);\n              CREATE TABLE IF NOT EXISTS results (batch_key TEXT NOT NULL, stable_key TEXT NOT NULL UNIQUE, payload TEXT NOT NULL, payload_hash TEXT NOT NULL,\n                FOREIGN KEY(batch_key) REFERENCES batches(key) DEFERRABLE INITIALLY DEFERRED);\n              CREATE TABLE IF NOT EXISTS primitives (kind TEXT NOT NULL, key TEXT NOT NULL, inputs TEXT NOT NULL, payload TEXT NOT NULL, payload_hash TEXT NOT NULL,\n                PRIMARY KEY(kind,key));\n            ')
            existing = self.db.execute('SELECT schema_id,payload FROM contract WHERE id=1').fetchone()
            if existing is None:
                self.db.execute('INSERT INTO contract VALUES (1,?,?)', expected)
            elif existing != expected:
                raise StoreError('RUN_CONTRACT_CHANGED_OR_OLD_CHECKPOINT')
            self.contract_hash = digest(contract)
        except Exception:
            self.close()
            raise

    def close(self):
        if self.db is not None:
            self.db.close()
            self.db = None
        if not self.lock.closed:
            fcntl.flock(self.lock.fileno(), fcntl.LOCK_UN)
            self.lock.close()

    def batch(self, key, input_hash, *, verify=True):
        result = self.db.execute('SELECT input_hash,result_hash,count FROM batches WHERE key=?', (key,)).fetchone()
        if result is None:
            return None
        if result[0] != input_hash:
            raise StoreError('BATCH_INPUT_CHANGED')
        if verify:
            count, h = (0, hashlib.sha256())
            for stable_key, payload, payload_hash in self.db.execute('SELECT stable_key,payload,payload_hash FROM results WHERE batch_key=? ORDER BY stable_key', (key,)):
                if hashlib.sha256(payload.encode()).hexdigest() != payload_hash:
                    raise StoreError('CHECKPOINT_PAYLOAD_HASH_FAIL')
                h.update(canonical([stable_key, payload_hash]).encode() + b'\n')
                count += 1
            if count != result[2] or h.hexdigest() != result[1]:
                raise StoreError('CHECKPOINT_ORDERED_BATCH_HASH_FAIL')
        return {'batch_key': key, 'input_hash': result[0], 'result_hash': result[1], 'count': result[2], 'status': 'ATOMIC_COMMITTED'}

    def commit_batch(self, key, input_hash, ordered_records):
        if not isinstance(key, str) or not key or (not isinstance(input_hash, str)) or (len(input_hash) != 64):
            raise StoreError('BATCH_IDENTITY_REQUIRED')
        old = self.batch(key, input_hash)
        if old is not None:
            return dict(old, existing_checkpoint_reused=True)
        self.db.execute('BEGIN IMMEDIATE')
        h, previous, count = (hashlib.sha256(), None, 0)
        try:
            for stable_key, record in ordered_records:
                if not isinstance(stable_key, str) or not stable_key or (previous is not None and stable_key <= previous):
                    raise StoreError('RECORDS_NOT_UNIQUE_STABLE_KEY_ORDER')
                payload = canonical(record)
                ph = hashlib.sha256(payload.encode()).hexdigest()
                self.db.execute('INSERT INTO results VALUES (?,?,?,?)', (key, stable_key, payload, ph))
                h.update(canonical([stable_key, ph]).encode() + b'\n')
                previous = stable_key
                count += 1
            self.db.execute('INSERT INTO batches VALUES (?,?,?,?)', (key, input_hash, h.hexdigest(), count))
            self.db.execute('COMMIT')
        except BaseException:
            self.db.execute('ROLLBACK')
            raise
        return self.batch(key, input_hash)

    def primitive(self, kind, full_inputs, payload=None):
        if kind not in ('EXACT_SEA_DISTANCE', 'REFERENCE_RAW'):
            raise StoreError('UNKNOWN_OR_LEGACY_CACHE_KIND')
        if not isinstance(full_inputs, dict) or not full_inputs:
            raise StoreError('EMPTY_CACHE_INPUTS')
        mandatory = {'identity_sha256', 'origin_port_id', 'destination_port_id'} if kind == 'EXACT_SEA_DISTANCE' else {'formula_dependency_hash', 'context', 'candidate'}
        if not mandatory <= full_inputs.keys():
            raise StoreError('INCOMPLETE_CACHE_DEPENDENCIES')
        if kind == 'EXACT_SEA_DISTANCE' and (not set(full_inputs) <= mandatory):
            raise StoreError('SEA_GEOGRAPHIC_CACHE_MUST_NOT_CONTAIN_COSTS')
        inputs = canonical(full_inputs)
        key = digest({'kind': kind, 'inputs': full_inputs})
        old = self.db.execute('SELECT inputs,payload,payload_hash FROM primitives WHERE kind=? AND key=?', (kind, key)).fetchone()
        if old:
            if old[0] != inputs or hashlib.sha256(old[1].encode()).hexdigest() != old[2]:
                raise StoreError('CACHE_IDENTITY_OR_CONTENT_CORRUPTION')
            if payload is not None and canonical(payload) != old[1]:
                raise StoreError('STABLE_KEY_FIELD_CONFLICT')
            return json.loads(old[1])
        if payload is None:
            return None
        text = canonical(payload)
        self.db.execute('INSERT INTO primitives VALUES (?,?,?,?,?)', (kind, key, inputs, text, hashlib.sha256(text.encode()).hexdigest()))
        return json.loads(text)
