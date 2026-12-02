from release_paths import release_root
from pathlib import Path
import sys, time
HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
sys.path.insert(0, str(BASE))
from readiness import initialize, REF
STATE = None

def initialize_worker():
    global STATE
    d, prod, api = initialize()
    from exact_memo import install
    from flow_bounds_v2 import FlowBounds
    from sea_matrix import Stage1SeaMatrix
    install(api)
    STATE = (d, prod, api, Stage1SeaMatrix(release_root() / 'data/reference_model/sea_distances'), FlowBounds(api))

def price_worker(task):
    from bounded_pricing import price_od
    d, prod, api, sea, bounds = STATE
    sid, jid, scenario, boundary, seconds = task
    return price_od(d, prod, api, sea, sid, jid, scenario, boundary, seconds=seconds, bounds=bounds)
