import math
from dataclasses import dataclass

def down(x):
    return math.nextafter(x, -math.inf)

def up(x):
    return math.nextafter(x, math.inf)

@dataclass
class I:
    l: float
    h: float

    def __add__(a, b):
        b = iv(b)
        return I(down(a.l + b.l), up(a.h + b.h))
    __radd__ = __add__

    def __neg__(a):
        return I(-a.h, -a.l)

    def __sub__(a, b):
        return a + -iv(b)

    def __rsub__(a, b):
        return iv(b) + -a

    def __mul__(a, b):
        b = iv(b)
        v = [a.l * b.l, a.l * b.h, a.h * b.l, a.h * b.h]
        return I(down(min(v)), up(max(v)))
    __rmul__ = __mul__

    def __truediv__(a, b):
        b = iv(b)
        assert b.l > 0 or b.h < 0, ('INTERVAL_ZERO_DIVISOR', b)
        return a * I(down(1 / b.h), up(1 / b.l))

    def __rtruediv__(a, b):
        return iv(b) / a

    def __pow__(a, p):
        assert a.l > 0 or (a.l >= 0 and p > 0), ('INTERVAL_POWER', a, p)
        v = [a.l ** p, a.h ** p]
        return I(down(min(v)), up(max(v)))

    def log(a):
        assert a.l > 0
        return I(down(math.log(a.l) - 1e-14), up(math.log(a.h) + 1e-14))

    def exp(a):
        return I(down(math.exp(a.l) * (1 - 1e-14)), up(math.exp(a.h) * (1 + 1e-14)))

def iv(x):
    return x if isinstance(x, I) else I(float(x), float(x))

@dataclass
class J:
    v: I
    d: I

    def __add__(a, b):
        b = jet(b)
        return J(a.v + b.v, a.d + b.d)
    __radd__ = __add__

    def __neg__(a):
        return J(-a.v, -a.d)

    def __sub__(a, b):
        return a + -jet(b)

    def __rsub__(a, b):
        return jet(b) + -a

    def __mul__(a, b):
        b = jet(b)
        return J(a.v * b.v, a.d * b.v + a.v * b.d)
    __rmul__ = __mul__

    def __truediv__(a, b):
        b = jet(b)
        return J(a.v / b.v, (a.d * b.v - a.v * b.d) / (b.v * b.v))

    def __rtruediv__(a, b):
        return jet(b) / a

    def __pow__(a, p):
        return J(a.v ** p, p * a.v ** (p - 1) * a.d)

    def log(a):
        return J(a.v.log(), a.d / a.v)

    def exp(a):
        v = a.v.exp()
        return J(v, v * a.d)

def jet(x):
    return x if isinstance(x, J) else J(iv(x), iv(0))

def maximum(a, b):
    a, b = (jet(a), jet(b))
    if a.v.l >= b.v.h:
        return a
    if b.v.l >= a.v.h:
        return b
    return J(I(max(a.v.l, b.v.l), max(a.v.h, b.v.h)), I(min(a.d.l, b.d.l), max(a.d.h, b.d.h)))

def minimum(a, b):
    return -maximum(-jet(a), -jet(b))

def crf(n):
    return 0.076 / (1 - (-math.log1p(0.076) * jet(n)).exp())

class Bounder:

    def __init__(self):
        from native_transport_adapter_v6 import load_verified_native
        load_verified_native()
        import sys
        self.gh = next((m for m in sys.modules.values() if m and hasattr(m, 'GasRoadAssembly') and hasattr(m, 'payload') and hasattr(m, 'POLICY')))
        from pipeline_body_v6 import DIAMETER
        from liquefaction_currency_repair_v6 import FACTOR
        from components.conditioning_low_power_v1.model import shaft_anchor, efficiency
        self.diameter = DIAMETER
        self.currency = FACTOR
        self.shaft_floor = shaft_anchor()
        self.efficiency = efficiency

    def count(self, x):
        x = jet(x)
        l = max(1, math.ceil(x.v.l))
        h = max(1, math.ceil(x.v.h))
        self.fixed &= l == h
        return J(I(l, h), iv(0))

    def gas(self, q, d):
        p = self.gh.POLICY
        cap = self.gh.payload()
        u = cap['usable_kg']
        H = 8760 * 0.8
        beta = 1 / 0.998 / 0.995
        trips = q / (0.998 * u)
        cycle = 2 * d / 65 + 2
        nt = self.count(trips * cycle / H)
        nr = maximum(nt, self.count(q / (0.998 * 365 * u)))
        trail = nt * 2 + nr
        denom = H - trips / nt
        if denom.v.l <= 0:
            design = J(I(down(q.v.l * beta / H), up(q.v.h * beta / (H * (1 - 1 / cycle)))), iv(0))
            self.fixed = False
        else:
            design = beta * q / denom
        nm = self.count(design / 300)
        module = design / nm
        coeff = self.gh.compressor_capex_eur(1.0, 30.0, 350.0) * 1.307
        comp = coeff * nm ** 0.34 * design ** 0.66
        site = nm * 1000000.0 * (maximum(75.0, module) / 300) ** 0.5 * 1.307
        annual_km = trips * 2 * d
        life = minimum(8.0, 1500000.0 * nt / annual_km) if d else jet(8.0)
        life = maximum(life, min(8.0, 1500000.0 / (H * 2 * d / cycle))) if d else life
        tractor = nt * p['tractor_eur_reference'] * 1.307 * crf(life)
        trcost = trail * p['trailer_eur_reference'] * 1.307 * (crf(15.0) + 0.02)
        pm = self.gh.logmean(350.0, p['study_residual_bar_abs'])
        energy = q * beta * self.gh.work(30.0, pm)['kwh_kg'] * 0.05
        variable = annual_km * (0.1 * 1.307 + 0.45 * 1.2) + trips * cycle * 26.5 * 1.307 + q * 0.05 * 0.05
        inventory = trail * cap['heel_kg'] / 0.995 * (3.0 + self.gh.work(30.0, p['study_residual_bar_abs'])['kwh_kg'] * 0.05) * 0.076
        return comp * (crf(15.0) + 0.04) + site * crf(15.0) + tractor + trcost + energy + variable + inventory + 3 * beta * q

    def liquid(self, q, d):
        upstream = q / 0.95 / 0.995
        tpd = upstream / 365 / 1000
        assert tpd.v.h < 200, 'CAL03_LIQUEFIER_SINGLE_TRAIN_SCOPE'
        cap = 1000000.0 * 5.6 * tpd ** 0.8 * 1.1 * 1.071873 * self.currency
        liquid = cap * (crf(20.0) + 0.025) + upstream * 13.382 * tpd ** (-0.1) * 0.05
        trips = q / (3300 * 0.95 * 0.95)
        cycle = 6.5 + 2 * d / 65
        nt = self.count(trips * cycle / (0.98 * 8760))
        truck = nt * 1.307 * (115000 * crf(5.0) + 630000 * crf(15.0) + 5000)
        truck += trips * (cycle * 26.07075461 * 1.307 * 1.2 + 2 * d / 2.550862099 * 1.2 + 2 * d * 0.18 * 1.307)
        recovery = q * 33.3333 / 8760 * 143.64 * 1.307 * (crf(20.0) + 0.025) + q * 0.6 * 0.05
        inventory = nt * (3300 * (1 - 0.95)) / 0.995 * (3.0 + 13.382 * tpd ** (-0.1) * 0.05) * 0.076
        return liquid + truck + recovery + inventory + upstream * 3.0

    def pipeline(self, q, d, forced_diameter=None):
        pin = q / 0.979 ** (d / 1000)
        g = pin / 0.995
        dl = self.diameter(max(pin.v.l, 1e-30) / 365, d)
        dh = self.diameter(pin.v.h / 365, d)
        assert dh[0] < 42.0, 'CAL03_SINGLE_PIPE_SCOPE'
        if forced_diameter is None and dl[1] != dh[1]:
            rows = [self.pipeline(q, d, diam) for diam in (2, 4, 6, 8, 10, 12, 14, 16, 18, 20, 24, 30, 36, 42) if dl[1] <= diam <= dh[1]]
            self.fixed = False
            return J(I(min((r.v.l for r in rows)), max((r.v.h for r in rows))), I(min((r.d.l for r in rows)), max((r.d.h for r in rows))))
        diam = jet(forced_diameter if forced_diameter is not None else dl[1])
        miles = d / 1.609344
        material = 5605 * diam ** 0.41642 / miles ** 0.06441 * (2.3562610229 / 1.5347122014)
        misc = 1.13 * 19211 / diam ** 0.14178 / miles ** 0.04697 * (1.7428449381 / 1.288124733)
        labor = 95295 / diam ** 0.53848 * miles ** 0.0307 * (1.1596858639 / 1.0952225131)
        installed = (material + misc + labor) * miles * diam
        land = 72634 * diam ** (-0.07566) * miles ** 1.05284 * (1.7428449381 / 1.288124733)
        routine = 8320 * (pin / 365 / 100000) ** 0.25 * 40.32480888793533
        body = ((installed + land) * (crf(30.0) + 0.021) + 0.005 * installed + 1.5 * routine) * 1.071873
        stages = math.ceil(math.log(68.901 / 30) / math.log(2.1))
        assert stages == 2
        ratio = (68.901 / 30) ** (1 / stages)
        k = 1.41
        shaft_per = 8.3144 / 2.0158 * 298.15 * k / (k - 1) * (ratio ** ((k - 1) / k) - 1) / (0.88 * 3600)
        total_shaft = g / 8760 * stages * shaft_per
        assert total_shaft.v.h * 1.1 / (16000 * 0.9) < 2
        shaft = maximum(total_shaft / 2, self.shaft_floor)
        logshaft = shaft.log()
        eff = (((8e-05 * logshaft - 0.0015) * logshaft + 0.0061) * logshaft + 0.0311) * logshaft + 0.7617
        eff.v = I(down(self.efficiency(shaft.v.l) - 1e-13), up(self.efficiency(shaft.v.h) + 1e-13))
        motor = shaft / eff * 1.1
        assert motor.v.h < 16000
        installed_comp = 3 * 1962.2 * motor ** 0.8225 * (1.704186046511628 / 1.1045847176079735) * 2
        total_comp = 1.4 * installed_comp
        labor_comp = 288 * (pin / 365 / 100000) ** 0.25 * 40.32480888793533
        comp = (total_comp * (crf(15.0) + 0.021) + 0.04 * installed_comp + 1.5 * labor_comp) * 1.071873
        comp += total_shaft / eff * 8760 * 0.05
        return body + comp + 3 * g

    def evaluate(self, mode, d, lo, hi):
        assert 0 <= lo <= hi
        self.fixed = True
        q = J(I(max(lo, 1e-30), hi), iv(1))
        f = {'GH2_ROAD': self.gas, 'LH2_ROAD': self.liquid, 'GH2_PIPELINE_NEW': self.pipeline}[mode](q, d)
        return (f, self.fixed and lo > 0)

    def cell(self, mode, d, lo, hi):
        beta = {'GH2_ROAD': 1 / 0.998 / 0.995, 'LH2_ROAD': 1 / 0.95 / 0.995, 'GH2_PIPELINE_NEW': 1 / 0.979 ** (d / 1000) / 0.995}[mode]
        if lo == 0:
            if mode == 'GH2_ROAD':
                floor = 180000 * 1.307 * 0.076 / (1 - 1.076 ** (-8)) + 3 * 420000 * 1.307 * (0.076 / (1 - 1.076 ** (-15)) + 0.02) + 500000.0 * 1.307 * 0.076 / (1 - 1.076 ** (-15))
            elif mode == 'LH2_ROAD':
                floor = 1.307 * (115000 * 0.076 / (1 - 1.076 ** (-5)) + 630000 * 0.076 / (1 - 1.076 ** (-15)) + 5000)
            else:
                miles = d / 1.609344
                diam = 2.0
                installed = (5605 * diam ** 0.41642 / miles ** 0.06441 * (2.3562610229 / 1.5347122014) + 1.13 * 19211 / diam ** 0.14178 / miles ** 0.04697 * (1.7428449381 / 1.288124733) + 95295 / diam ** 0.53848 * miles ** 0.0307 * (1.1596858639 / 1.0952225131)) * miles * diam
                land = 72634 * 42 ** (-0.07566) * miles ** 1.05284 * (1.7428449381 / 1.288124733)
                floor = ((installed + land) * (0.076 / (1 - 1.076 ** (-30)) + 0.021) + 0.005 * installed) * 1.071873
            return dict(lo=lo, hi=hi, slope=3 * beta, intercept=floor * (1 - 1e-12), fixed_branch=False)
        f, fixed = self.evaluate(mode, d, lo, hi)
        if fixed:
            mid = (lo + hi) / 2
            point, _ = self.evaluate(mode, d, mid, mid)
            slope = (f.d.l + f.d.h) / 2
            guard = max(abs(f.v.l), abs(f.v.h)) * 1e-12 + 1e-08
            intercept = point.v.l - slope * mid - (f.d.h - f.d.l) * (hi - lo) / 4 - guard
        else:
            slope = 3 * beta
            intercept = f.v.l - slope * hi - max(abs(f.v.l), abs(f.v.h)) * 1e-12 - 1e-08
        return dict(lo=lo, hi=hi, slope=slope, intercept=intercept, fixed_branch=fixed, interval_cost=[f.v.l, f.v.h], interval_derivative=[f.d.l, f.d.h])
