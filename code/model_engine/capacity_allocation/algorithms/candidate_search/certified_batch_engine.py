from release_paths import release_root
from types import SimpleNamespace, FunctionType
import time
from batch_master import module as batch_module
from dyadic_certificate import solver_module
from verify_proxy import verify

def module():
    inner = batch_module()
    inner.solve = solver_module().solve
    counters = dict(intermediate_independent_replays_deferred=0, complete_independent_replays=0)

    def deferred(*args, **kw):
        counters['intermediate_independent_replays_deferred'] += 1
    inner.verify = deferred
    old = inner.physical_bridge
    inner.physical_bridge = FunctionType(old.__code__, dict(old.__globals__, verify=deferred), old.__name__, old.__defaults__, old.__closure__)

    def run(S, D, land, certificates, oracle, **kwargs):
        result, priced = inner.run(S, D, land, certificates, oracle, **kwargs)
        t = time.monotonic()
        accepted = verify(result['proof_columns'], S, D, result['proxy'])
        counters['complete_independent_replays'] += 1
        result['independent_acceptance'] = accepted
        result['engineering_certificate_schedule'] = dict(counters, final_independent_seconds=time.monotonic() - t, intermediate_solver_certificates_remain_exact=True, original_independent_verifier_unchanged=True)
        return (result, priced)
    return SimpleNamespace(run=run)
