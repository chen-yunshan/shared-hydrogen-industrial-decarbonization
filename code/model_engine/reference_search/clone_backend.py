from release_paths import release_root
import copy

def clone(value, memo=None):
    t = type(value)
    if t in (str, int, float, bool, type(None), bytes):
        return value
    if memo is None:
        memo = {}
    ident = id(value)
    if ident in memo:
        return memo[ident]
    if t is dict:
        result = {}
        memo[ident] = result
        for k, v in value.items():
            result[clone(k, memo)] = clone(v, memo)
        return result
    if t is list:
        result = []
        memo[ident] = result
        result.extend((clone(v, memo) for v in value))
        return result
    return copy.deepcopy(value, memo)

def install(enabled):
    import copy, liquefaction_currency_repair_v6, nh3_asu
    fn = clone if enabled else copy.deepcopy
    liquefaction_currency_repair_v6.deepcopy = fn
    nh3_asu.deepcopy = fn

def native_stats(raw):
    output = {}
    for name, obj in [('sea', raw.sea.base.native.base), ('carrier', raw.carrier.base.native.base)]:
        output[name] = dict(hits=obj.hits, misses=obj.misses, entries=len(obj.cache), max_entries=obj.max_cache_entries)
    return output
