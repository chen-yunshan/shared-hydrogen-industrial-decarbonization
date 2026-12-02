from release_paths import release_root
from copy import deepcopy
import time, math
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
from multiprocessing import get_context
from sourcewise_A import split_problem, combine_verified as original_combine
from readiness import initialize
from tolerance_adapter import ToleranceAdapter

def combine_verified(api, problem, envelopes):
    from copy import copy
    view = copy(api)
    view.contract = dict(api.contract, A_optimality_epsilon_USD2024_per_kg=api.rule['absolute_usd_kg'])
    result = original_combine(view, problem, envelopes)
    if not 0 <= result['gap_usd2024_kg'] <= api.rule['relative'] * result['average_usd2024_kg']:
        raise ValueError('JOINT_RELATIVE_OPTIMALITY_GAP')
    result['optimality_revision'] = dict(regime=api.regime, **api.rule, per_demand_guarantee=False)
    return result
API = None

def init_worker(regime):
    global API
    _, _, base = initialize()
    from exact_memo import install
    install(base)
    API = ToleranceAdapter(base, regime)

def work(job):
    p, seconds, rss = job
    t = time.monotonic()
    cpu = time.process_time()
    result = API.solve_A(p, seconds=seconds, rss_gib=rss, max_iterations=160)
    return dict(envelope=result, wall_seconds=time.monotonic() - t, cpu_seconds=time.process_time() - cpu)

def solve(api, problem, *, regime, store, workers=8, seconds_per_source=900, rss_gib=4, guard=lambda **kw: None, boundary_guard=lambda: None):
    if not isinstance(api, ToleranceAdapter):
        api = ToleranceAdapter(api, regime)
    pieces = split_problem(problem)
    envelopes = {}
    pending = []
    for i, p in pieces.items():
        old = store.read(i)
        if old is not None:
            api.resume_completed(old, p)
            envelopes[i] = old
        else:
            pending.append((i, p))
    if pending:
        with ProcessPoolExecutor(max_workers=min(workers, len(pending)), mp_context=get_context('spawn'), initializer=init_worker, initargs=(regime,)) as pool:
            jobs = {pool.submit(work, (p, seconds_per_source, rss_gib)): i for i, p in pending}
            while jobs:
                ready, _ = wait(jobs, timeout=0.5, return_when=FIRST_COMPLETED)
                guard()
                for f in ready:
                    i = jobs.pop(f)
                    v = f.result()
                    env = v['envelope']
                    if not env.get('accepted'):
                        raise RuntimeError('A_SOURCE_UNCERTIFIED:' + i + ':' + env['status'])
                    env['engineering_timing'] = {k: v[k] for k in ('wall_seconds', 'cpu_seconds')}
                    store.commit(i, env)
                    envelopes[i] = env
                    boundary_guard()
                    print('A_SOURCE_COMMITTED ' + i + ' ' + str(v['wall_seconds']), flush=True)
    return combine_verified(api, problem, envelopes)
