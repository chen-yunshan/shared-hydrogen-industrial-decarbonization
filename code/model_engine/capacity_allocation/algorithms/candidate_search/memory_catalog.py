from release_paths import release_root
from collections import OrderedDict
from fine_master import virtual_columns
from exact_hull_integer import lower_hull
FIELDS = ('production_floor', 'transport_floor', 'beta_min', 'beta_max')

class MemoryCatalog:

    def __init__(self, parent, guard=lambda: None):
        self.parent = parent
        self.rows = {}
        self.units = 0
        for pair, items in parent.iter_groups():
            guard()
            self.rows[pair] = [(u, tuple((c[f] for f in FIELDS))) for u, c in items]
            self.units += len(items)
        self.hits = self.misses = 0
        self.hulls = {}

    def __getitem__(self, u):
        rows = [v for key, v in self.rows[u[:2]] if key == u]
        if len(rows) != 1:
            raise KeyError(u)
        return dict(zip(FIELDS, rows[0]))

    def iter_groups(self):
        for pair, items in self.rows.items():
            yield (pair, [(u, dict(zip(FIELDS, v))) for u, v in items])

    def hull(self, pair, items, S, D, priced):
        active = [(u, c) for u, c in items if u not in priced]
        signature = (S[pair[0]], D[pair[1]], tuple(((u, tuple((c[f] for f in FIELDS))) for u, c in active)))
        old = self.hulls.get(pair)
        if old is not None and old[0] == signature:
            self.hits += 1
            return old[1]
        self.misses += 1
        local = []
        mapping = {}
        for u, c in active:
            rows = virtual_columns(u, c, S[u[0]], D[u[1]])
            local.extend(rows)
            mapping.update(((r['key'], u) for r in rows))
        reduced, _ = lower_hull(local, verify=True)
        value = (reduced, {c['key']: mapping[c['key']] for c in reduced}, len(local))
        self.hulls[pair] = (signature, value)
        return value

def cached_master_module():
    from pathlib import Path
    import ast, types
    import stream_master
    path = Path(stream_master.__file__)
    tree = ast.parse(path.read_text())
    count = 0

    class CacheLoop(ast.NodeTransformer):

        def visit_For(self, node):
            nonlocal count
            if ast.unparse(node.target) == '(pair, items)' and ast.unparse(node.iter) == 'groups(certificates)':
                count += 1
                replacement = ast.parse('for pair, items in groups(certificates):\n    guard()\n    reduced, mapping, count = certificates.hull(pair, items, S, D, priced)\n    raw_count += count\n    columns.extend(reduced)\n    virtual.update(mapping)\n').body[0]
                return ast.copy_location(replacement, node)
            return self.generic_visit(node)
    tree = ast.fix_missing_locations(CacheLoop().visit(tree))
    if count != 1:
        raise ValueError('CACHE_MASTER_TRANSFORMATION_SITE')
    module = types.ModuleType('_i7_exact_cached_master')
    module.__file__ = str(path)
    exec(compile(tree, str(path), 'exec'), module.__dict__)
    return module
