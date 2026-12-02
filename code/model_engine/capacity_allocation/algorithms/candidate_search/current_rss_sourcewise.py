from release_paths import release_root
from types import FunctionType
import tolerance_sourcewise as baseline
from tolerance_adapter import ToleranceAdapter
from current_rss_A import install

def init_worker(regime):
    baseline.init_worker(regime)
    baseline.API = install(baseline.API)

def solve(api, problem, *, regime, **kwargs):
    if not isinstance(api, ToleranceAdapter):
        api = ToleranceAdapter(api, regime)
    api = install(api)
    original = baseline.solve
    call = FunctionType(original.__code__, dict(original.__globals__, init_worker=init_worker), original.__name__, original.__defaults__, original.__closure__)
    call.__kwdefaults__ = original.__kwdefaults__
    return call(api, problem, regime=regime, **kwargs)
