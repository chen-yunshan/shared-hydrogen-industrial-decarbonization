from release_paths import release_root
from fractions import Fraction as F
import math
from affine_activation_bound import ActivationAffineBounder
from conditional_cost_bounds import RouteBounder as Original

class AuditedActivationBounder(ActivationAffineBounder):

    def prepare(self):
        super().prepare()
        if getattr(self, '_support_audited', False):
            return
        cells = self.unit_cover
        assert cells and cells[0]['lo'] == 0.0 and (cells[-1]['hi'] == self.limit)
        activation = Original.positive_activation_floor(self, self.limit)
        m = F(self.unit_floor)
        b = F(self.intercept)
        for n, c in enumerate(cells):
            assert c['lo'] < c['hi']
            if n:
                assert cells[n - 1]['hi'] == c['lo']
            if c['lo'] == 0:
                lower = activation
            else:
                interval = Original.transport_interval(self, c['lo'], c['hi'])
                guard = max(abs(interval.l), abs(interval.h)) * 1e-12 + 1e-07
                lower = max(activation, math.nextafter(interval.l - guard, -math.inf))
            assert c['lower'] == lower
            assert b + max(m * F(c['lo']), m * F(c['hi'])) <= F(lower)
        self._support_audited = True
