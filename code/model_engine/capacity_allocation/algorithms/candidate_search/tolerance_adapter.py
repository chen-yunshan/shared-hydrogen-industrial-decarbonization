from release_paths import release_root
import ast, copy, sys, types, math
from contextlib import contextmanager
from pathlib import Path
from readiness import T3, record
from controls import digest
from conditional_adapter import ConditionalBoundAdapter
RULES = {'tight': {'relative': 0.001, 'absolute_usd_kg': 0.01}, 'moderate': {'relative': 0.005, 'absolute_usd_kg': 0.02}}

def private_variant(filename, role, rule):
    source = (T3 / filename).read_text()
    tree = ast.parse(source)
    changes = []

    def same(a, b):
        return ast.dump(a, include_attributes=False) == ast.dump(ast.parse(b, mode='eval').body, include_attributes=False)

    class Revise(ast.NodeTransformer):

        def visit_Compare(self, node):
            text = None
            if role == 'search' and same(node, "lower >= best['cost'] - 1e-8"):
                text = "lower >= best['cost'] - min(ABS_GAP, REL_GAP * max(0., lower))"
            if role == 'verifier' and same(node, 'total >= F(upper) - F(1e-8)'):
                text = 'total >= F(upper) - min(F(ABS_GAP), F(REL_GAP) * F(upper))'
            if role == 'verifier' and same(node, '0 <= gap <= 1e-8'):
                text = '0 <= gap <= min(ABS_GAP, REL_GAP * upper)'
            if text:
                changes.append((node.lineno, text))
                return ast.copy_location(ast.parse(text, mode='eval').body, node)
            return self.generic_visit(node)

        def visit_ImportFrom(self, node):
            if role == 'solver' and node.module == 'certified_outer_search':
                changes.append((node.lineno, 'use private search callable'))
                return ast.copy_location(ast.Pass(), node)
            return node
    tree = ast.fix_missing_locations(Revise().visit(tree))
    expected = {'search': 1, 'verifier': 2, 'solver': 1}[role]
    if len(changes) != expected:
        raise ValueError('OPTIMALITY_PATCH_SITE_MISMATCH')
    name = '_i7_optimality_' + role + '_' + digest(rule)[:12]
    module = types.ModuleType(name)
    module.__file__ = str(T3 / filename)
    module.ABS_GAP = rule['absolute_usd_kg']
    module.REL_GAP = rule['relative']
    sys.modules[name] = module
    exec(compile(tree, module.__file__, 'exec'), module.__dict__)
    module.transformation_receipt = dict(source=record(T3 / filename), sites=changes, transformed_ast_sha256=digest(ast.dump(tree, include_attributes=False)))
    return module

class ToleranceAdapter(ConditionalBoundAdapter):

    def __init__(self, baseline, regime):
        super().__init__(baseline)
        self.regime = regime
        self.rule = dict(RULES[regime])
        if not all((math.isfinite(v) and v > 0 for v in self.rule.values())):
            raise ValueError('INVALID_OPTIMALITY_CONTRACT')
        from affine_activation_bound import ActivationAffineBounder
        from audit_activation_bound import AuditedActivationBounder
        search = private_variant('certified_outer_search.py', 'search', self.rule)
        self.solver = private_variant('conditional_raw_solver.py', 'solver', self.rule)
        self.verifier = private_variant('verify_conditional_certificate.py', 'verifier', self.rule)
        self.solver.search = search.search
        self.solver.RouteBounder = ActivationAffineBounder
        self.verifier.RouteBounder = AuditedActivationBounder
        self.patch_receipt = [m.transformation_receipt for m in (search, self.solver, self.verifier)]
        self.identity = digest(dict(parent=self.identity, rule=self.rule, code=record(Path(__file__)), sites=self.patch_receipt))

    def wrap_verified(self, result):
        envelope = super().wrap_verified(result)
        envelope['optimality_revision'] = dict(regime=self.regime, **self.rule, denominator='positive feasible average complete delivered cost', scope='each independent fixed-support supply cluster', not_a_per_demand_error_certificate=True)
        return envelope
