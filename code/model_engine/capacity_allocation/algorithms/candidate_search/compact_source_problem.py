from release_paths import release_root
from copy import deepcopy
import math
from types import FunctionType
import sourcewise_A as original

def split_problem(problem):
    targets = {}
    ods = {}
    requests = {}
    for od in problem['frozen_od']:
        i, j = (od['supply_id'], od['demand_id'])
        if (i, j) in targets:
            raise ValueError('DUPLICATE_FROZEN_OD')
        if od['proxy_net_kg_y'] <= 0:
            raise ValueError('NONPOSITIVE_FROZEN_SUPPORT')
        targets[i, j] = od['proxy_net_kg_y']
        ods.setdefault(i, []).append(od)
    for j, D in problem['demand_cap_kg_y'].items():
        if math.fsum((q for (i, k), q in targets.items() if k == j)) > D:
            raise ValueError('DECOMPOSITION_PROXY_TARGET_DEMAND_CAP')
    for r in problem['candidate_requests']:
        requests.setdefault(r['candidate']['supply_id'], []).append(r)
    return {i: deepcopy(dict(problem, candidate_requests=requests.get(i, []), frozen_od=ods[i], supply_capacity_kg_y={i: problem['supply_capacity_kg_y'][i]}, rho_by_supply={i: problem['rho_by_supply'][i]})) for i in sorted(ods)}

def clone(fn, **replacements):
    namespace = dict(fn.__globals__, **replacements)
    result = FunctionType(fn.__code__, namespace, fn.__name__, fn.__defaults__, fn.__closure__)
    result.__kwdefaults__ = fn.__kwdefaults__
    return result
joint_combine = clone(original.combine_verified, split_problem=split_problem)
from tolerance_sourcewise import combine_verified as tolerance_combine
combine_verified = clone(tolerance_combine, original_combine=joint_combine)
