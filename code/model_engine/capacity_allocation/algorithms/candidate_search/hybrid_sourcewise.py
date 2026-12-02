from release_paths import release_root
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
import time
from readiness import initialize
from compact_source_problem import split_problem, combine_verified
from bounded_sourcewise import execute_pending
from tolerance_adapter import ToleranceAdapter
from current_rss_A import install as current_rss
API = None

def init_worker(regime):
    global API
    _, _, base = initialize()
    from exact_memo import install
    from zero_face_activation_adapter import ZeroFaceActivationAdapter
    install(base)
    API = current_rss(ZeroFaceActivationAdapter(base, regime))

def work(job):
    problem, seconds, rss, nodes = job
    t = time.monotonic()
    cpu = time.process_time()
    envelope = API.solve_A(problem, seconds=seconds, rss_gib=rss, max_iterations=nodes // 32)
    return dict(envelope=envelope, wall_seconds=time.monotonic() - t, cpu_seconds=time.process_time() - cpu)

class ProofRegistry:

    def __init__(self, base, regime, allow_previous=False):
        from zero_face_activation_adapter import ZeroFaceActivationAdapter
        self.selected = current_rss(ZeroFaceActivationAdapter(base, regime))
        self.raw = self.selected.raw
        self.contract = self.selected.contract
        self.rule = self.selected.rule
        self.regime = regime
        self.legacy = base if allow_previous else None
        self.verifiers = {self.selected.identity: self.selected}
        if allow_previous:
            old = ToleranceAdapter(base, regime)
            self.verifiers[old.identity] = old

    def resume_completed(self, envelope, problem):
        identity = envelope.get('execution_bound_contract_sha256')
        if identity is None and self.legacy is not None:
            return self.legacy.resume_completed(envelope, problem)
        if identity not in self.verifiers:
            raise ValueError('UNREGISTERED_MIXED_BOUND_CERTIFICATE')
        return self.verifiers[identity].resume_completed(envelope, problem)

def solve_sources(base, problem, *, regime, store, diagnostic_store, existing=None, allow_previous=False, workers=8, seconds_per_source=900, rss_gib=4, max_nodes=25600, guard=lambda: None, boundary_guard=lambda: None):
    pieces = split_problem(problem)
    envelopes = dict(existing or {})
    pending = []
    unresolved = []
    registry = ProofRegistry(base, regime, allow_previous=allow_previous)
    if set(envelopes) - set(pieces):
        raise ValueError('REUSED_SOURCE_OUTSIDE_PROBLEM')
    for i, piece in pieces.items():
        if i in envelopes:
            continue
        old = store.read(i)
        if old is not None:
            envelopes[i] = old
        else:
            pending.append((i, piece))
    if pending:

        def submit(pool, item):
            return pool.submit(work, (item[1], seconds_per_source, rss_gib, max_nodes))

        def accept(item, value):
            i = item[0]
            envelope = value['envelope']
            envelope['engineering_timing'] = {k: value[k] for k in ('wall_seconds', 'cpu_seconds')}
            if not envelope.get('accepted'):
                diagnostic_store.commit(i, envelope)
                unresolved.append(i)
                print('A_SOURCE_UNRESOLVED_RETAINED ' + i + ' ' + envelope['status'], flush=True)
            else:
                store.commit(i, envelope)
                envelopes[i] = envelope
                print('A_SOURCE_COMMITTED ' + i + ' ' + str(value['wall_seconds']), flush=True)
        with ProcessPoolExecutor(max_workers=min(workers, len(pending)), mp_context=get_context('spawn'), initializer=init_worker, initargs=(regime,)) as pool:
            execute_pending(pending, pool=pool, workers=workers, submit=submit, accept=accept, guard=guard, boundary_guard=boundary_guard)
    if unresolved:
        return dict(status='UNRESOLVED_A_SOURCE_BUDGET', unresolved=sorted(unresolved), accepted_count=len(envelopes), formal=False)
    return combine_verified(registry, problem, envelopes)
