from release_paths import release_root
from collections import OrderedDict
from dataclasses import asdict, is_dataclass
import json, pickle
from exact_memo import clone_tree

def normalize(x):
    if is_dataclass(x):
        return asdict(x)
    return x

class ComponentMemo:

    def __init__(self, obj, name, *, max_bytes=8 * 1024 ** 2, entries=512):
        self.obj = obj
        self.name = name
        self.original = getattr(obj, name)
        self.deps = json.dumps(getattr(obj, 'dependencies', getattr(obj, 'dependency_hash', None)), sort_keys=True, allow_nan=False)
        if self.deps == 'null':
            raise ValueError('COMPONENT_DEPENDENCY_REQUIRED')
        self.limit = max_bytes
        self.entries = entries
        self.cache = OrderedDict()
        self.bytes = 0
        self.calls = self.hits = self.misses = self.evictions = 0

    def __call__(self, *args, **kwargs):
        deps = json.dumps(getattr(self.obj, 'dependencies', getattr(self.obj, 'dependency_hash', None)), sort_keys=True, allow_nan=False)
        if deps != self.deps:
            raise ValueError('COMPONENT_DEPENDENCY_CHANGED')
        key = json.dumps([self.deps, [normalize(a) for a in args], kwargs], sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
        self.calls += 1
        if key in self.cache:
            self.hits += 1
            self.cache.move_to_end(key)
            return pickle.loads(self.cache[key][0])
        self.misses += 1
        answer = self.original(*args, **kwargs)
        snapshot = pickle.dumps(answer, protocol=5)
        size = len(key.encode()) + len(snapshot)
        if size <= self.limit:
            while self.cache and (len(self.cache) >= self.entries or self.bytes + size > self.limit):
                _, (_, n) = self.cache.popitem(last=False)
                self.bytes -= n
                self.evictions += 1
            self.cache[key] = (snapshot, size)
            self.bytes += size
        return answer

    def stats(self):
        return dict(calls=self.calls, hits=self.hits, misses=self.misses, evictions=self.evictions, bytes=self.bytes, entries=len(self.cache))

def install(api):
    k = api.raw.kernel
    objects = [(k.sea.base.native, 'options'), (k.carrier.base.native, 'options'), (k.gas, 'evaluate'), (k.sea.base.gas, 'evaluate')]
    seen = set()
    result = []
    for obj, name in objects:
        if (id(obj), name) in seen:
            continue
        seen.add((id(obj), name))
        memo = ComponentMemo(obj, name)
        setattr(obj, name, memo)
        result.append(memo)
    from exact_memo import ExactMemo
    old = api.raw.evaluate
    if not isinstance(old, ExactMemo):
        raise ValueError('EXPECTED_SEALED_ENGINEERING_MEMO')
    api.raw.evaluate = old.original
    raw_memo = ComponentMemo(api.raw, 'evaluate', max_bytes=16 * 1024 ** 2, entries=256)
    api.raw.evaluate = raw_memo
    result.append(raw_memo)
    return result
