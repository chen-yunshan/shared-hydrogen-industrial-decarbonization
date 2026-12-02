from release_paths import release_root
import hashlib
import json
from pathlib import Path
import sys
from gh2_model import GasRoadAssembly, digest
HERE = Path(__file__).resolve().parent
BASE = HERE.parent / 'cost_components'

def inherited():
    if str(BASE) not in sys.path:
        sys.path.append(str(BASE))

def raw_executor():
    inherited()
    from raw_eight_mode_interface_v6 import DevelopmentRawExecutor
    old = DevelopmentRawExecutor(validation_only=True)
    gas = GasRoadAssembly()
    old.gas = gas
    old.sea.gas = gas
    old.sea.dependencies['active_GH2_replacement'] = gas.dependencies
    old.dependencies['active_GH2_replacement'] = gas.dependencies
    old.dependencies['adapter_sha256'] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    old.dependency_hash = digest(old.dependencies)
    return old
