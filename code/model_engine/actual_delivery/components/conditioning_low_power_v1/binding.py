from release_paths import release_root
from copy import copy, deepcopy
import hashlib
from pathlib import Path
from types import FunctionType, MethodType
from .model import conditioner, dependencies

def bind_function(fn, replacements):
    namespace = dict(fn.__globals__)
    namespace.update(replacements)
    result = FunctionType(fn.__code__, namespace, fn.__name__, fn.__defaults__, fn.__closure__)
    result.__kwdefaults__ = fn.__kwdefaults__
    return result

def build(old):
    from pipeline_chain_v6 import evaluate_pipeline
    from nh3_asu import AssemblyOverlay, digest
    deps = dependencies()
    deps[str(Path(__file__))] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    pipe = bind_function(evaluate_pipeline, {'conditioner': conditioner})

    def assembly(overlay, sea):
        obj = copy(overlay.base)
        obj.dependencies = deepcopy(obj.dependencies)
        obj.dependencies['active_low_power_extension'] = deps
        obj.evaluate = MethodType(bind_function(type(obj).evaluate, {'conditioner': conditioner, 'evaluate_pipeline': pipe}), obj)
        return AssemblyOverlay(obj, sea=sea)

    class LowPowerExecutor:

        def __call__(self, context, candidate):
            return self.call(context, candidate)
    new = LowPowerExecutor()
    new.__dict__.update(old.__dict__)
    new.carrier = assembly(old.carrier, False)
    new.sea = assembly(old.sea, True)
    new.dependencies = deepcopy(old.dependencies)
    new.dependencies.update(active_low_power_extension=deps, carrier_road=new.carrier.dependencies, sea=new.sea.dependencies)
    new.dependency_hash = digest(new.dependencies)
    new.call = MethodType(bind_function(type(old).__call__, {'evaluate_pipeline': pipe}), new)
    return new
