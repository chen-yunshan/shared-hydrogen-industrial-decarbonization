from release_paths import release_root
from collections import OrderedDict
import json

def clone_tree(value):
    t = type(value)
    if t is dict:
        return {k: clone_tree(v) for k, v in value.items()}
    if t is list:
        return [clone_tree(v) for v in value]
    if t is tuple:
        return tuple((clone_tree(v) for v in value))
    if t in (str, int, float, bool, type(None)):
        return value
    raise TypeError('UNREGISTERED_CACHE_TREE_TYPE:' + t.__name__)

class ExactMemo:

    def __init__(self, raw, *, entries=256, max_bytes=16 * 1024 ** 2):
        if entries <= 0 or max_bytes <= 0:
            raise ValueError('INVALID_CACHE_BUDGET')
        self.original = raw.evaluate
        self.dependency_hash = raw.dependency_hash
        self.raw = raw
        self.entries, self.max_bytes = (entries, max_bytes)
        self.cache = OrderedDict()
        self.bytes = 0
        self.calls = self.hits = self.misses = self.evictions = 0

    def __call__(self, request):
        if self.raw.dependency_hash != self.dependency_hash:
            raise ValueError('CACHE_DEPENDENCY_CHANGED')
        key = json.dumps([self.dependency_hash, request], ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
        self.calls += 1
        if key in self.cache:
            self.hits += 1
            value, size = self.cache.pop(key)
            self.cache[key] = (value, size)
            return clone_tree(value)
        self.misses += 1
        value = self.original(request)
        if value['status'] in ('EVALUATED_ACTUAL_RAW', 'INACTIVE_ZERO_FLOW'):
            snapshot = clone_tree(value)
            size = len(key.encode()) + len(json.dumps(snapshot, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode())
            if size <= self.max_bytes:
                while self.cache and (len(self.cache) >= self.entries or self.bytes + size > self.max_bytes):
                    _, (_, old_size) = self.cache.popitem(last=False)
                    self.bytes -= old_size
                    self.evictions += 1
                self.cache[key] = (snapshot, size)
                self.bytes += size
        return value

    def stats(self):
        return dict(calls=self.calls, hits=self.hits, misses=self.misses, evictions=self.evictions, entries=len(self.cache), serialized_bytes=self.bytes, max_bytes=self.max_bytes, hit_rate=self.hits / self.calls if self.calls else 0.0)

def install(api, **budget):
    raw = api.raw
    if isinstance(raw.evaluate, ExactMemo):
        raise ValueError('DUPLICATE_MEMO_INSTALLATION')
    memo = ExactMemo(raw, **budget)
    raw.evaluate = memo
    return memo
