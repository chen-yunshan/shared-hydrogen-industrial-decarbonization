from release_paths import release_root
from fractions import Fraction as F
import math
from conditional_cost_bounds import RouteBounder as Original

def down_fraction(v):
    x = float(v)
    return math.nextafter(x, -math.inf) if F(x) > v else x

class AffineRouteBounder(Original):

    def positive_activation_floor(self, U):
        self.limit = U
        self.activation = super().positive_activation_floor(U) if U > 0 else 0.0
        self.unit_floor = None
        self.unit_cover = None
        return 0.0

    def prepare(self):
        if self.unit_floor is not None:
            return
        U = self.limit
        if U <= 0:
            self.unit_floor = 0.0
            self.unit_cover = []
            return
        cuts = sorted(set([U * j / 16 for j in range(1, 17)] + [U / 2 ** j for j in range(1, 25)]))
        if not cuts[0] > 0:
            raise ValueError('UNRESOLVED_AFFINE_BOUND_FLOAT_DOMAIN')
        candidates = [F(self.activation) / F(cuts[0])]
        proof = [dict(lo=0.0, hi=cuts[0], lower=self.activation, basis='INHERITED_ALL_POSITIVE_ACTIVATION_FLOOR')]
        for lo, hi in zip(cuts, cuts[1:]):
            v = self.transport_interval(lo, hi)
            guard = max(abs(v.l), abs(v.h)) * 1e-12 + 1e-07
            lower = max(0.0, math.nextafter(v.l - guard, -math.inf))
            candidates.append(F(lower) / F(hi))
            proof.append(dict(lo=lo, hi=hi, lower=lower, basis='INHERITED_COMPONENT_INTERVAL'))
        self.unit_floor = max(0.0, down_fraction(min(candidates)))
        self.unit_cover = proof

    def cell(self, lo, hi):
        if not 0 <= lo < hi <= self.limit:
            raise ValueError('AFFINE_CELL_OUTSIDE_FROZEN_LIMIT')
        self.prepare()
        cp = math.nextafter(self.cp * self.beta, -math.inf)
        slope = down_fraction(F(cp) + F(self.unit_floor))
        line = dict(lo=lo, hi=hi, slope=slope, intercept=0.0, proof='COMPLETE_INTERVAL_COVER_UNIT_TRANSPORT_FLOOR', transport_unit_floor=self.unit_floor, coverage_upper=self.limit)
        if lo == 0:
            return line
        if hi <= self.unit_cover[0]['hi']:
            return line
        old = super().cell(lo, hi)
        midpoint = (F(lo) + F(hi)) / 2
        return line if F(slope) * midpoint >= F(old['slope']) * midpoint + F(old['intercept']) else old
