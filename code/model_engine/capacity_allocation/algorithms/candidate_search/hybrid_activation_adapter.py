from release_paths import release_root
import ast, sys, types, math
from fractions import Fraction as F
from pathlib import Path
from readiness import T3, record
from controls import digest
from tolerance_adapter import ToleranceAdapter, private_variant
from full_activation_bound import FullActivationBounder, AuditedFullActivationBounder
from affine_activation_bound import ActivationAffineBounder

class HybridActivationBounder(FullActivationBounder):

    def cell(self, lo, hi):
        alternative = ActivationAffineBounder.cell(self, lo, hi)
        fixed = dict(lo=lo, hi=hi, slope=math.nextafter(self.cp * self.beta, -math.inf), intercept=self.activation, proof='INHERITED_FULL_POSITIVE_ACTIVATION_AND_PRODUCTION', coverage_upper=self.limit)
        midpoint = (F(lo) + F(hi)) / 2
        return fixed if F(fixed['slope']) * midpoint + F(fixed['intercept']) >= F(alternative['slope']) * midpoint + F(alternative['intercept']) else alternative

class AuditedHybridBounder(HybridActivationBounder, AuditedFullActivationBounder):

    def cell(self, lo, hi):
        result = super().cell(lo, hi)
        from audit_activation_bound import AuditedActivationBounder
        from conditional_cost_bounds import RouteBounder
        AuditedActivationBounder.cell(self, lo, hi)
        if result['proof'] == 'INHERITED_FULL_POSITIVE_ACTIVATION_AND_PRODUCTION':
            floor = RouteBounder.positive_activation_floor(self, self.limit)
            if result['intercept'] != floor or F(result['slope']) > F(self.cp) * F(self.beta):
                raise ValueError('FULL_ACTIVATION_SUPPORT_NOT_CERTIFIED')
        return result

def private_hybrid(filename, role, rule):
    base = private_variant(filename, role, rule)
    tree = ast.parse((T3 / filename).read_text())
    sites = []
    replacements = {int(line): text for line, text in base.transformation_receipt['sites']}

    class Change(ast.NodeTransformer):

        def visit_Compare(self, node):
            if node.lineno in replacements:
                return ast.copy_location(ast.parse(replacements[node.lineno], mode='eval').body, node)
            return self.generic_visit(node)

        def visit_ImportFrom(self, node):
            if role == 'solver' and node.module == 'certified_outer_search':
                return ast.copy_location(ast.Pass(), node)
            return node

        def visit_If(self, node):
            text = ast.unparse(node)
            if text in ("if lo == 0:\n    c['intercept'] = floor[k]", "if lo == 0:\n    a['intercept'] = floors[k]", "if c['lo'] == 0:\n    fresh['intercept'] = floors[k]"):
                sites.append(node.lineno)
                return ast.copy_location(ast.Pass(), node)
            return self.generic_visit(node)
    tree = ast.fix_missing_locations(Change().visit(tree))
    if len(sites) != 1:
        raise ValueError('HYBRID_BOUND_OVERRIDE_SITE_MISMATCH')
    name = '_i7_hybrid_' + role + '_' + digest(rule)[:12]
    module = types.ModuleType(name)
    module.__file__ = str(T3 / filename)
    module.ABS_GAP = rule['absolute_usd_kg']
    module.REL_GAP = rule['relative']
    sys.modules[name] = module
    exec(compile(tree, module.__file__, 'exec'), module.__dict__)
    module.transformation_receipt = dict(tolerance=base.transformation_receipt, removed_intercept_overwrite=sites, ast_sha256=digest(ast.dump(tree, include_attributes=False)))
    return module

class HybridActivationAdapter(ToleranceAdapter):

    def __init__(self, base, regime):
        super().__init__(base, regime)
        search = private_hybrid('certified_outer_search.py', 'search', self.rule)
        self.solver = private_hybrid('conditional_raw_solver.py', 'solver', self.rule)
        self.verifier = private_hybrid('verify_conditional_certificate.py', 'verifier', self.rule)
        self.solver.search = search.search
        self.solver.RouteBounder = HybridActivationBounder
        self.verifier.RouteBounder = AuditedHybridBounder
        self.identity = digest(dict(parent=self.identity, code=record(Path(__file__)), dependencies=[record(Path(__file__).with_name(n)) for n in ('full_activation_bound.py', 'affine_activation_bound.py', 'audit_activation_bound.py')], transformations=[m.transformation_receipt for m in (search, self.solver, self.verifier)]))
