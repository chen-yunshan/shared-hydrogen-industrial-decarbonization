from release_paths import release_root
from types import FunctionType
from memory_catalog import MemoryCatalog
from stream_master import groups
from certified_batch_engine import module
import stream_diagnostics

class InterventionView:

    def __init__(self, base, source, factor):
        self.base = base
        self.source = source
        self.factor = factor

    def change(self, u, c):
        field = 'production_floor' if self.factor == 'production' else 'transport_floor'
        return dict(c, **{field: 0.0}) if u[0] == self.source else c

    def __getitem__(self, u):
        return self.change(u, self.base[u])

    def iter_groups(self):
        for pair, items in self.base.iter_groups():
            yield (pair, [(u, self.change(u, c)) for u, c in items])

    def hull(self, pair, items, S, D, priced):
        return self.base.hull(pair, items, S, D, priced)

def consumer(base):

    def run(S, D, land, certificates, oracle, **kwargs):
        view = InterventionView(base, certificates.source, certificates.factor)
        return module().run(S, D, land, view, oracle, **kwargs)
    original = stream_diagnostics.diagnose_one
    return FunctionType(original.__code__, dict(original.__globals__, run=run), original.__name__, original.__defaults__, original.__closure__)

def diagnose_one(source, factor, S, D, land, certificates, oracle, components, *, initial=None, guard=lambda: None):

    class Parent:

        def iter_groups(self):
            return groups(certificates)

        def __getitem__(self, u):
            return certificates[u]
    base = MemoryCatalog(Parent(), guard)
    return consumer(base)(source, factor, S, D, land, certificates, oracle, components, initial=initial, guard=guard)

def diagnose(source, network, baseline, guard=lambda: None):
    if not hasattr(network, 'i10_bound_cache'):
        network.i10_bound_cache = MemoryCatalog(network.catalog, guard)
    original = stream_diagnostics.diagnose
    fn = FunctionType(original.__code__, dict(original.__globals__, diagnose_one=consumer(network.i10_bound_cache)), original.__name__, original.__defaults__, original.__closure__)
    return fn(source, network, baseline, guard=guard)
