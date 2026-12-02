from pathlib import Path
from types import FunctionType
from fractions import Fraction as F
import math
import conditional_cost_bounds as inherited
from conditional_cost_bounds import I, iv, crf, down, up
from zero_face_activation_adapter import ZeroFaceBounder, AuditedZeroFaceBounder, ZeroFaceActivationAdapter
from readiness import record
from controls import digest
DIAMETERS = tuple(map(float, (*range(2, 21, 2), 24, 30, 36, 42)))

def designs(a, b):
    if a['pipe_km'] != b['pipe_km']:
        raise ValueError('PIPE_DISTANCE_CHANGED_WITHIN_CELL')
    nlo, nhi = (a['parallel_pipeline_count'], b['parallel_pipeline_count'])
    if not 1 <= nlo <= nhi or int(nlo) != nlo or int(nhi) != nhi:
        raise ValueError('PIPE_COUNT_DOMAIN')
    da, db = (a['standard_diameter_in'], b['standard_diameter_in'])
    if da not in DIAMETERS or db not in DIAMETERS:
        raise ValueError('UNREGISTERED_PIPE_STANDARD')
    if nlo == nhi:
        if da > db:
            raise ValueError('PIPE_DIAMETER_ORDER')
        ds = [v for v in DIAMETERS if da <= v <= db]
    else:
        ds = DIAMETERS
    return (I(nlo, nhi), ds)

def pipe_body_interval(a, b):
    n, ds = designs(a, b)
    m = a['pipe_km'] / 1.609344
    values = []
    labor = I(down(a['routine_labor_usd2022_y']), up(b['routine_labor_usd2022_y']))
    for value in ds:
        diam = iv(value)
        installed = n * (5605 * diam ** 1.41642 / m ** 0.06441 * (2.3562610229 / 1.5347122014) + 1.13 * 19211 * diam ** 0.85822 / m ** 0.04697 * (1.7428449381 / 1.288124733) + 95295 * diam ** 0.46152 * m ** 0.0307 * (1.1596858639 / 1.0952225131)) * m
        land = n * 72634 * diam ** (-0.07566) * m ** 1.05284 * (1.7428449381 / 1.288124733)
        values.append(((installed + land) * (crf(30) + 0.021) + 0.005 * installed + 1.5 * labor) * 1.071873)
    return I(min((v.l for v in values)), max((v.h for v in values)))

def pipe_interval(a, b):
    la = {r['id']: r['evidence'] for r in a['component_ledger']}
    lb = {r['id']: r['evidence'] for r in b['component_ledger']}
    return pipe_body_interval(la['PIPE_BODY'], lb['PIPE_BODY']) + inherited.conditioner_interval(la['COLOCATED_INLET_BOOST'], lb['COLOCATED_INLET_BOOST'])
_old = inherited.RouteBounder.transport_interval
transport_interval = FunctionType(_old.__code__, dict(_old.__globals__, pipe_interval=pipe_interval), _old.__name__, _old.__defaults__, _old.__closure__)

def coupled_cell(self, lo, hi, old):
    if lo <= 0 or self.ri['mode'] not in ('GH2_PIPELINE_NEW', 'LH2_SEA_CHAIN', 'NH3_SEA_CHAIN', 'LOHC_SEA_CHAIN'):
        return old
    f = transport_interval(self, lo, hi)
    guard = max(abs(f.l), abs(f.h)) * 1e-12 + 1e-07
    new = dict(lo=lo, hi=hi, slope=down(self.cp * self.beta), intercept=max(0.0, down(f.l - guard)), proof='DIAMETER_COUPLED_PIPE_INTERVAL', transport_interval=[f.l, f.h], annual_rounding_guard=guard)
    if all((F(new['slope']) * F(q) + F(new['intercept']) >= F(old['slope']) * F(q) + F(old['intercept']) for q in (lo, hi))):
        return new
    return old

class CoupledPipeBounder(ZeroFaceBounder):

    def cell(self, lo, hi):
        return coupled_cell(self, lo, hi, super().cell(lo, hi))

class AuditedCoupledPipeBounder(AuditedZeroFaceBounder):

    def cell(self, lo, hi):
        return coupled_cell(self, lo, hi, super().cell(lo, hi))

class CoupledPipeAdapter(ZeroFaceActivationAdapter):

    def __init__(self, base, regime):
        super().__init__(base, regime)
        self.solver.RouteBounder = CoupledPipeBounder
        self.verifier.RouteBounder = AuditedCoupledPipeBounder
        self.identity = digest(dict(parent=self.identity, correlated_discrete_pipe_bound=record(Path(__file__))))
