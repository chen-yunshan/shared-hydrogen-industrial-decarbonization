from release_paths import release_root
import copy, dataclasses, functools, pickle, sys
ORIGINAL_ASDICT = dataclasses.asdict
ATOMIC = (str, int, float, bool, bytes, type(None))

def fast_asdict(obj):
    if not dataclasses.is_dataclass(obj) or isinstance(obj, type):
        raise TypeError('asdict() should be called on dataclass instances')

    def walk(x):
        if type(x) in ATOMIC:
            return x
        if dataclasses.is_dataclass(x) and (not isinstance(x, type)):
            return {f.name: walk(getattr(x, f.name)) for f in dataclasses.fields(x)}
        if type(x) is dict:
            return {walk(k): walk(v) for k, v in x.items()}
        if type(x) is list:
            return [walk(v) for v in x]
        if type(x) is tuple:
            return tuple((walk(v) for v in x))
        return copy.deepcopy(x)
    return walk(obj)

def exact_clone(obj, memo=None):
    if memo is not None:
        return copy.deepcopy(obj, memo)
    return pickle.loads(pickle.dumps(obj, protocol=5))

def install():
    from reference_scale_search_v6 import Context
    if not getattr(Context, '_task3_cached_identity', False):
        getter = Context.stable_key.fget
        Context.stable_key = property(functools.lru_cache(maxsize=2048)(getter))
        Context._task3_cached_identity = True
    changed = []
    for name, module in list(sys.modules.items()):
        path = getattr(module, '__file__', '') or ''
        if '/code/model_engine/' not in path:
            continue
        if getattr(module, 'asdict', None) is ORIGINAL_ASDICT:
            module.asdict = fast_asdict
            changed.append(name)
    import liquefaction_currency_repair_v6, nh3_asu
    liquefaction_currency_repair_v6.deepcopy = exact_clone
    nh3_asu.deepcopy = exact_clone
    return changed
