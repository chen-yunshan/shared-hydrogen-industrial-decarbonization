from release_paths import release_root
from pathlib import Path
from types import FunctionType, SimpleNamespace, MethodType
from copy import deepcopy
import math
from readiness import record
from controls import digest

def current_rss_kib():
    for line in Path('/proc/self/status').read_text().splitlines():
        if line.startswith('VmRSS:'):
            return int(line.split()[1])
    raise RuntimeError('CURRENT_RSS_OBSERVATION_UNAVAILABLE')

def solve_A(self, problem, *, seconds=900.0, rss_gib=4.0, max_iterations=160, seed=None):
    if not math.isfinite(seconds) or seconds <= 0 or (not math.isfinite(rss_gib)) or (rss_gib <= 0) or (max_iterations <= 0):
        raise ValueError('INVALID_PREFROZEN_RESOURCE_BUDGET')
    if current_rss_kib() > rss_gib * 1024 ** 2:
        raise RuntimeError('UNRESOLVED_EXTERNAL_RESOURCE_CURRENT_WORKER_RSS')
    result = self.solver.solve(self.raw, deepcopy(problem), seconds=seconds, rss_gib=rss_gib, max_iterations=max_iterations, seed=seed)
    if not result['status'].startswith('CANDIDATE_PASS'):
        return dict(status=result['status'], accepted=False, certificate=result, formal_global_execution=False)
    if result['total_wall_seconds'] > seconds or current_rss_kib() > rss_gib * 1024 ** 2:
        return dict(status='UNRESOLVED_RESOURCE', accepted=False, certificate=result, formal_global_execution=False)
    envelope = self.wrap_verified(result)
    envelope['resource_enforcement'] = dict(worker='CURRENT_RSS', historical_peak='REPORT_ONLY', parent='LIVE_PROCESS_TREE_RSS_SWAP_PSI_OOM')
    return envelope

def install(api):
    old = api.solver.search
    resource = old.__globals__['resource']

    def usage(who):
        if who != resource.RUSAGE_SELF:
            raise ValueError('UNREGISTERED_RESOURCE_SCOPE')
        return SimpleNamespace(ru_maxrss=current_rss_kib())
    facade = SimpleNamespace(RUSAGE_SELF=resource.RUSAGE_SELF, getrusage=usage)
    api.solver.search = FunctionType(old.__code__, dict(old.__globals__, resource=facade), old.__name__, old.__defaults__, old.__closure__)
    api.solver.search.__kwdefaults__ = old.__kwdefaults__
    api.identity = digest(dict(parent=api.identity, current_RSS_policy=record(Path(__file__))))
    api.solve_A = MethodType(solve_A, api)
    return api
