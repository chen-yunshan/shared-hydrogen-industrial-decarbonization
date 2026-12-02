from release_paths import release_root
import importlib.util
import sys
from common import BASE, PROD, COST, HERE, sha, verify_dependencies, verify_release
sys.dont_write_bytecode = True
for directory in (PROD, BASE, COST):
    if str(directory) not in sys.path:
        sys.path.append(str(directory))

def module(name, path):
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, path)
        obj = importlib.util.module_from_spec(spec)
        sys.modules[name] = obj
        spec.loader.exec_module(obj)
    return sys.modules[name]

def raw_executor(*, validation=False):
    verify_dependencies()
    old = module('hydrogen_delivery_cost', COST / 'executor.py')
    return old._build_executor()

def production_kernel():
    from production_kernel import ProductionCostKernel
    return ProductionCostKernel(validation_only=True)
