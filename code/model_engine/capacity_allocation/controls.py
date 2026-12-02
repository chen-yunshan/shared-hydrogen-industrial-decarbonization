from release_paths import release_root
import fcntl, hashlib, json, os, re
from pathlib import Path
from contextlib import contextmanager

def digest(x):
    return hashlib.sha256(json.dumps(x, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode()).hexdigest()

def fsyncdir(path):
    fd = os.open(path, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)

class AtomStore:

    def __init__(self, path, identity):
        self.path = Path(path)
        self.path.mkdir(parents=True, exist_ok=True)
        self.identity = identity
        self.locked = False

    @contextmanager
    def writer(self):
        with (self.path / 'writer.lock').open('a+') as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.locked = True
            try:
                yield self
            finally:
                self.locked = False
                fcntl.flock(f, fcntl.LOCK_UN)

    def target(self, key):
        if not re.fullmatch('[A-Za-z0-9_.-]+', key):
            raise ValueError('UNSAFE_ATOM_KEY')
        return self.path / (key + '.json')

    def read(self, key):
        p = self.target(key)
        if not p.exists():
            return None
        x = json.loads(p.read_text())
        if x['identity'] != self.identity:
            raise ValueError('CHECKPOINT_IDENTITY_MISMATCH')
        if x['payload_sha256'] != digest(x['payload']):
            raise ValueError('CHECKPOINT_HASH_MISMATCH')
        if x['key'] != key or x['schema'] != 'I7_ISOLATED_ATOM_1':
            raise ValueError('CHECKPOINT_SCHEMA_OR_KEY')
        return x['payload']

    def commit(self, key, payload, *, injected_failure=None):
        if not self.locked:
            raise RuntimeError('WRITER_LOCK_REQUIRED')
        if self.target(key).exists():
            raise FileExistsError('CERTIFIED_ATOM_IMMUTABLE')
        x = dict(schema='I7_ISOLATED_ATOM_1', key=key, identity=self.identity, payload=payload, payload_sha256=digest(payload))
        tmp = self.path / ('.' + key + '.' + str(os.getpid()) + '.pending')
        with tmp.open('x') as f:
            json.dump(x, f, ensure_ascii=False, sort_keys=True, allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        if injected_failure == 'BEFORE_PUBLISH':
            raise RuntimeError('INJECTED_CRASH_BEFORE_PUBLISH')
        os.link(tmp, self.target(key))
        fsyncdir(self.path)
        tmp.unlink()
        fsyncdir(self.path)
        return self.read(key)

class PressureGate:

    def __init__(self, policy):
        self.p = policy
        self.low_since = None
        self.psi_since = None

    def assess(self, snapshot, now):
        p = self.p
        g = 2 ** 30
        t = snapshot['task']
        available = snapshot['available_bytes'] / g
        if snapshot.get('oom_delta', 0) > 0:
            return 'ABORT_UNCOMMITTED_OOM'
        if t.get('VmRSS', 0) / g >= p['task_rss_hard_gib']:
            return 'ABORT_UNCOMMITTED_RSS'
        if t.get('VmSwap', 0) / g > p['task_swap_hard_gib']:
            return 'ABORT_UNCOMMITTED_TASK_SWAP'
        if snapshot['disk_free_bytes'] / g < p['disk_hard_gib']:
            return 'ABORT_UNCOMMITTED_DISK'
        self.low_since = (now if self.low_since is None else self.low_since) if available < p['host_available_hard_gib'] else None
        full = float(re.search('full avg10=([0-9.]+)', snapshot['psi']).group(1))
        self.psi_since = (now if self.psi_since is None else self.psi_since) if full >= p['psi_full_avg10_hard_percent'] else None
        if self.low_since is not None and now - self.low_since >= p['host_hard_duration_seconds']:
            return 'ABORT_UNCOMMITTED_HOST_MEMORY'
        if self.psi_since is not None and now - self.psi_since >= p['psi_hard_duration_seconds']:
            return 'ABORT_UNCOMMITTED_PSI'
        if t.get('VmRSS', 0) / g >= p['task_rss_soft_gib'] or available < p['host_available_soft_gib'] or snapshot['disk_free_bytes'] / g < p['disk_soft_gib']:
            return 'EXIT_AFTER_ATOMIC_CHECKPOINT'
        return 'CONTINUE'

def i10_account(certificate, proxy):
    p = certificate['problem']
    a = certificate['best']['accounting']
    out = []
    for i, S in sorted(p['supply_capacity_kg_y'].items()):
        g = a['upstream_by_supply_kg_y'][i]
        if not 0 <= g <= S:
            raise ValueError('I10_STRICT_CAPACITY')
        gp = proxy['gross_by_supply_kg_y'][i]
        out.append(dict(supply_id=i, available_kg_y=S, actual_gross_kg_y=g, unused_kg_y=S - g, utilization=g / S if S else None, proxy_gross_kg_y=gp, postroute_gross_reduction_kg_y=max(0.0, gp - g), rho=p['rho_by_supply'][i], classification='mixed_or_unresolved', classification_scope='ISOLATED_REPRESENTATIVE_NOT_GLOBAL_CAUSAL_DECOMPOSITION', formal_global_result=False))
    return dict(schema='I7_TASK4_I10_ACCOUNTING_1', supply_rows=out, delivered_by_demand_kg_y=a['delivered_by_demand_kg_y'], annual_transport_usd2024_y=a['annual_transport_usd2024_y'], annual_production_usd2024_y=a['annual_production_usd2024_y'], annual_complete_usd2024_y=a['annual_complete_usd2024_y'], no_global_cause_claim=True)
