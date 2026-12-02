from release_paths import release_root
from fractions import Fraction as F
from pathlib import Path
import ast, types
import stream_master

def saturated_witness(physical, S, columns):
    if not physical or physical.get('branch') != 'SUPPLY_SATURATED_COST_FIRST':
        return False
    bykey = {c['key']: c for c in columns}
    gross = sum((F(bykey[k]['beta']) * F(q) for k, q in physical['max_gross_witness'].items()), F())
    return 0 <= sum(map(F, S.values()), F()) - gross <= F(1)

def lookahead(needed, virtual, columns, p, *, width=16):
    if not needed:
        return needed
    active = {(u[0], *u[2:]) for u in needed}
    rank = {}
    lam = F(p.get('average_usd2024_kg', 0.0))
    for c in columns:
        u = virtual.get(c['key'])
        if u is None:
            continue
        group = (u[0], *u[2:])
        if group not in active:
            continue
        score = (F(c['cost']) - lam) / F(c['beta'])
        if u not in rank or score < rank[u]:
            rank[u] = score
    selected = set(needed)
    for group in sorted(active):
        choices = sorted(((score, u) for u, score in rank.items() if (u[0], *u[2:]) == group))
        selected.update((u for _, u in choices[:width]))
    return sorted(selected)

def module():
    path = Path(stream_master.__file__)
    tree = ast.parse(path.read_text())
    sites = dict(cache=0, witness=0, batch=0)

    class Transform(ast.NodeTransformer):

        def visit_For(self, node):
            if ast.unparse(node.target) == '(pair, items)' and ast.unparse(node.iter) == 'groups(certificates)':
                sites['cache'] += 1
                return ast.copy_location(ast.parse('for pair, items in groups(certificates):\n    guard()\n    reduced, mapping, count = certificates.hull(pair, items, S, D, priced)\n    raw_count += count\n    columns.extend(reduced)\n    virtual.update(mapping)\n').body[0], node)
            return self.generic_visit(node)

        def visit_If(self, node):
            if ast.unparse(node.test) == 'realkeys and last_real_keys != realkeys':
                sites['witness'] += 1
                node.test = ast.parse('realkeys and last_real_keys != realkeys and not saturated_witness(physical,S,columns)', mode='eval').body
            return self.generic_visit(node)

        def visit_Assign(self, node):
            if len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) and (node.targets[0].id == 'needed') and isinstance(node.value, ast.Call):
                if ast.unparse(node.value).startswith('sorted({virtual[k]'):
                    sites['batch'] += 1
                    return [node, ast.copy_location(ast.parse('needed=lookahead(needed,virtual,columns,p)').body[0], node)]
            return self.generic_visit(node)
    tree = ast.fix_missing_locations(Transform().visit(tree))
    if sites != {'cache': 1, 'witness': 1, 'batch': 1}:
        raise ValueError('BATCH_TRANSFORMATION_SITE:' + str(sites))
    result = types.ModuleType('_finite_exact_batched_master')
    result.__file__ = str(path)
    from indexed_lookahead import lookahead as same_order_indexed
    result.saturated_witness = saturated_witness
    result.lookahead = same_order_indexed
    exec(compile(tree, str(path), 'exec'), result.__dict__)
    return result
