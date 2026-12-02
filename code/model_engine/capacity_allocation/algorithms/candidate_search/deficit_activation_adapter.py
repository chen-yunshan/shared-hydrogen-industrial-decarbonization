from release_paths import release_root
from pathlib import Path
from fractions import Fraction as F
import ast, types, sys, math
from readiness import T3, record
from controls import digest
from hybrid_activation_adapter import HybridActivationAdapter, HybridActivationBounder
from affine_activation_bound import ActivationAffineBounder
from audit_activation_bound import AuditedActivationBounder
from conditional_cost_bounds import RouteBounder as Original

class DominantActivationBounder(HybridActivationBounder):

    def cell(self, lo, hi):
        alternative = ActivationAffineBounder.cell(self, lo, hi)
        if lo > 0:
            local = Original.cell(self, lo, hi)
            if all((F(local['slope']) * F(q) + F(local['intercept']) >= F(alternative['slope']) * F(q) + F(alternative['intercept']) for q in (lo, hi))):
                alternative = local
        fixed = dict(lo=lo, hi=hi, slope=math.nextafter(self.cp * self.beta, -math.inf), intercept=self.activation, proof='INHERITED_FULL_POSITIVE_ACTIVATION_AND_PRODUCTION', coverage_upper=self.limit)
        dominates = all((F(fixed['slope']) * F(q) + F(fixed['intercept']) >= F(alternative['slope']) * F(q) + F(alternative['intercept']) for q in (lo, hi)))
        return fixed if dominates else alternative

class AuditedDominantBounder(DominantActivationBounder, AuditedActivationBounder):

    def cell(self, lo, hi):
        result = super().cell(lo, hi)
        if result['proof'] == 'INHERITED_FULL_POSITIVE_ACTIVATION_AND_PRODUCTION':
            floor = Original.positive_activation_floor(self, self.limit)
            if result['intercept'] != floor or F(result['slope']) > F(self.cp) * F(self.beta):
                raise ValueError('FULL_ACTIVATION_SUPPORT_NOT_CERTIFIED')
        return result

def search_variant(rule):
    source = T3 / 'certified_outer_search.py'
    tree = ast.parse(source.read_text())
    sites = []

    class Change(ast.NodeTransformer):

        def visit_Compare(self, node):
            if ast.unparse(node) == "lower >= best['cost'] - 1e-08":
                sites.append(('approved_optimality', node.lineno))
                return ast.copy_location(ast.parse("lower >= best['cost'] - min(ABS_GAP, REL_GAP * max(0., lower))", mode='eval').body, node)
            return self.generic_visit(node)

        def visit_If(self, node):
            if ast.unparse(node) == "if lo == 0:\n    a['intercept'] = floors[k]":
                sites.append(('already_audited_bounder_intercept', node.lineno))
                return ast.copy_location(ast.Pass(), node)
            return self.generic_visit(node)

        def visit_Assign(self, node):
            if ast.unparse(node) == "deficit = point['annual_transport_usd2024_y'] - c['intercept']":
                sites.append(('full_affine_deficit_priority', node.lineno))
                return ast.copy_location(ast.parse("deficit = point['annual_transport_usd2024_y'] + bounders[k].cp * bounders[k].beta * q - (c['slope'] * q + c['intercept'])").body[0], node)
            return self.generic_visit(node)
    tree = ast.fix_missing_locations(Change().visit(tree))
    if len(sites) != 3:
        raise ValueError('DEFICIT_SEARCH_PATCH_SITE_MISMATCH:' + repr(sites))
    name = '_i7_actual_deficit_search_' + digest(rule)[:12]
    module = types.ModuleType(name)
    module.__file__ = str(source)
    module.ABS_GAP = rule['absolute_usd_kg']
    module.REL_GAP = rule['relative']
    sys.modules[name] = module
    exec(compile(tree, str(source), 'exec'), module.__dict__)
    module.receipt = dict(original=record(source), sites=sites, ast_sha256=digest(ast.dump(tree, include_attributes=False)))
    return module

class DeficitActivationAdapter(HybridActivationAdapter):

    def __init__(self, base, regime):
        super().__init__(base, regime)
        search = search_variant(self.rule)
        self.solver.search = search.search
        self.solver.RouteBounder = DominantActivationBounder
        self.verifier.RouteBounder = AuditedDominantBounder
        self.identity = digest(dict(parent=self.identity, code=record(Path(__file__)), search=search.receipt))
