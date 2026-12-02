from release_paths import release_root
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
from multiprocessing import get_context
from compact_source_problem import split_problem, combine_verified
from tolerance_sourcewise import work
from current_rss_sourcewise import init_worker
from current_rss_A import install
from tolerance_adapter import ToleranceAdapter

def execute_pending(pending, *, pool, workers, submit, accept, guard, boundary_guard):
    todo = iter(pending)
    active = {}
    soft = None

    def fill():
        while len(active) < workers:
            try:
                item = next(todo)
            except StopIteration:
                return
            active[submit(pool, item)] = item
    boundary_guard()
    fill()
    try:
        while active:
            ready, _ = wait(active, timeout=0.5, return_when=FIRST_COMPLETED)
            guard()
            for future in ready:
                item = active.pop(future)
                accept(item, future.result())
                if soft is None:
                    try:
                        boundary_guard()
                    except RuntimeError as error:
                        if not str(error).startswith('SAFE_RESOURCE_PAUSE_'):
                            raise
                        soft = error
            if soft is None:
                fill()
        if soft is not None:
            raise soft
    except BaseException:
        for future in active:
            future.cancel()
        raise

def solve(api, problem, *, regime, store, workers=8, seconds_per_source=900, rss_gib=4, guard=lambda **kw: None, boundary_guard=lambda: None, diagnostic_store=None):
    if not isinstance(api, ToleranceAdapter):
        api = ToleranceAdapter(api, regime)
    api = install(api)
    pieces = split_problem(problem)
    envelopes = {}
    pending = []
    unresolved = []
    if diagnostic_store is None:
        raise ValueError('ISOLATED_UNRESOLVED_SOURCE_STORE_REQUIRED')
    for i, p in pieces.items():
        old = store.read(i)
        if old is not None:
            api.resume_completed(old, p)
            envelopes[i] = old
        else:
            pending.append((i, p))
    if pending:

        def submit(pool, item):
            return pool.submit(work, (item[1], seconds_per_source, rss_gib))

        def accept(item, value):
            i = item[0]
            envelope = value['envelope']
            envelope['engineering_timing'] = {k: value[k] for k in ('wall_seconds', 'cpu_seconds')}
            if not envelope.get('accepted'):
                diagnostic_store.commit(i, envelope)
                unresolved.append(i)
                print('A_SOURCE_UNRESOLVED_RETAINED ' + i + ' ' + envelope['status'], flush=True)
                return
            store.commit(i, envelope)
            envelopes[i] = envelope
            print('A_SOURCE_COMMITTED ' + i + ' ' + str(value['wall_seconds']), flush=True)
        with ProcessPoolExecutor(max_workers=min(workers, len(pending)), mp_context=get_context('spawn'), initializer=init_worker, initargs=(regime,)) as pool:
            execute_pending(pending, pool=pool, workers=workers, submit=submit, accept=accept, guard=guard, boundary_guard=boundary_guard)
    if unresolved:
        raise RuntimeError('A_SOURCES_UNRESOLVED:' + ','.join(sorted(unresolved)))
    return combine_verified(api, problem, envelopes)
