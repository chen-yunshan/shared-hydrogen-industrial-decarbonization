from release_paths import release_root
from fractions import Fraction as F
import math
from affine_activation_bound import ActivationAffineBounder
from audit_activation_bound import AuditedActivationBounder
from conditional_cost_bounds import RouteBounder as Original

class FullActivationBounder(ActivationAffineBounder):

    def positive_activation_floor(self, U):
        super().positive_activation_floor(U)
        return self.activation

    def cell(self, lo, hi):
        alternative = super().cell(lo, hi)
        fixed = dict(lo=lo, hi=hi, slope=math.nextafter(self.cp * self.beta, -math.inf), intercept=self.activation, proof='INHERITED_FULL_POSITIVE_ACTIVATION_AND_PRODUCTION', coverage_upper=self.limit)
        if lo == 0:
            return fixed
        midpoint = (F(lo) + F(hi)) / 2
        return fixed if F(fixed['slope']) * midpoint + F(fixed['intercept']) >= F(alternative['slope']) * midpoint + F(alternative['intercept']) else alternative

class AuditedFullActivationBounder(FullActivationBounder, AuditedActivationBounder):

    def cell(self, lo, hi):
        result = super().cell(lo, hi)
        if result['proof'] == 'INHERITED_FULL_POSITIVE_ACTIVATION_AND_PRODUCTION':
            floor = Original.positive_activation_floor(self, self.limit)
            if result['intercept'] != floor or F(result['slope']) > F(self.cp) * F(self.beta):
                raise ValueError('FULL_ACTIVATION_SUPPORT_NOT_CERTIFIED')
        return result
