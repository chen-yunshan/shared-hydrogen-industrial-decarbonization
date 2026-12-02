from release_paths import release_root
from pathlib import Path
from fractions import Fraction as F
import sys, math
from readiness import record
from controls import digest
from affine_activation_bound import ActivationAffineBounder
from audit_activation_bound import AuditedActivationBounder
from conditional_cost_bounds import RouteBounder as Original, rows, crf, I, iv, eta
from affine_A_bound import down_fraction
from deficit_activation_adapter import DeficitActivationAdapter

def nh3_fixed_cracking_floor():
    modules = [m for m in list(sys.modules.values()) if m and hasattr(m, 'hcsam_option2_cracking') and hasattr(m, 'HCSAM_OPTION2')]
    if not modules:
        raise ValueError('FROZEN_HCSAM_COMPONENT_NOT_LOADED')
    fn = modules[0].hcsam_option2_cracking
    g = fn.__globals__
    p = g['HCSAM_OPTION2']
    capital = F(p['land_usd2022']) * F(g['crf'](g['STUDY_WACC'], p['life_y']))
    policies = sum((F(p[k]) for k in ('insurance_rate', 'property_tax_rate', 'permits_rate', 'plant_omr_rate')), F())
    annual = (capital + F(p['land_usd2022']) * policies + F(24 * 365) * F(p['labor_usd_h'])) * F(g['USD2022_TO_USD2024'])
    value = down_fraction(annual)
    value = math.nextafter(value - abs(value) * 1e-12 - 1e-07, -math.inf)
    return (value, dict(source=record(Path(g['__file__'])), constant_parameters=dict(p), exact_numerator=str(annual.numerator), exact_denominator=str(annual.denominator), omitted_nonnegative='Scaled equipment, throughput labor, electricity; one positive-flow crew and land only'))

def conditioner_fixed_floor(evidence):
    if not evidence['stage_blocks']:
        return 0.0
    from components.conditioning_low_power_v1.model import shaft_anchor
    shaft = iv(shaft_anchor())
    eff = eta(shaft.log())
    motor = shaft / eff * 1.1
    installed = iv(0.0)
    for block in evidence['stage_blocks']:
        count = block['stages']
        installed += 2 * 1962.2 * motor ** 0.8225 * (1.2 if count == 3 else 1.0) * (1.704186046511628 / 1.1045847176079735) * 2
    value = ((installed * 1.4 * (crf(15) + 0.021) + 0.04 * installed) * 1.071873).l
    return max(0.0, math.nextafter(value - abs(value) * 1e-12 - 1e-07, -math.inf))

class ZeroFaceBounder(ActivationAffineBounder):

    def positive_activation_floor(self, U):
        super().positive_activation_floor(U)
        self.extra = 0.0
        self.fixed_floor_proof = None
        if self.ri['mode'].startswith('NH3'):
            extra, proof = nh3_fixed_cracking_floor()
            ev = self.point(U)['component_evidence']
            ledger = rows(ev)
            if 'HCSAM_OPTION2_AMMONIA_CRACKING' not in ledger:
                raise ValueError('NO_CRACKING_COMPONENT_TO_BOUND')
            if extra > ledger['HCSAM_OPTION2_AMMONIA_CRACKING'][0]:
                raise ValueError('FIXED_CRACKING_FLOOR_EXCEEDS_POINT')
            pressure = 0.0
            if 'FINAL_30BAR_CONDITIONING' in ledger:
                pressure = conditioner_fixed_floor(ledger['FINAL_30BAR_CONDITIONING'][1])
                if pressure > ledger['FINAL_30BAR_CONDITIONING'][0]:
                    raise ValueError('FIXED_PRESSURE_FLOOR_EXCEEDS_POINT')
            self.extra = down_fraction(F(extra) + F(pressure))
            self.fixed_floor_proof = dict(proof, pressure_fixed_lower=pressure)
        self.full_floor = down_fraction(F(self.activation) + F(self.extra))
        return self.full_floor

    def cell(self, lo, hi):
        alternative = super().cell(lo, hi)
        fixed = dict(lo=lo, hi=hi, slope=math.nextafter(self.cp * self.beta, -math.inf), intercept=self.full_floor, proof='FROZEN_COMPONENT_ALL_POSITIVE_ACTIVATION_FLOOR', coverage_upper=self.limit)
        if all((F(fixed['slope']) * F(q) + F(fixed['intercept']) >= F(alternative['slope']) * F(q) + F(alternative['intercept']) for q in (lo, hi))):
            return fixed
        return alternative

class AuditedZeroFaceBounder(ZeroFaceBounder, AuditedActivationBounder):

    def cell(self, lo, hi):
        result = super().cell(lo, hi)
        if result['proof'] == 'FROZEN_COMPONENT_ALL_POSITIVE_ACTIVATION_FLOOR':
            original = Original.positive_activation_floor(self, self.limit)
            if result['intercept'] > down_fraction(F(original) + F(self.extra)) or F(result['slope']) > F(self.cp) * F(self.beta):
                raise ValueError('ALL_POSITIVE_COMPONENT_FLOOR_NOT_CERTIFIED')
        return result

class ZeroFaceActivationAdapter(DeficitActivationAdapter):

    def __init__(self, base, regime):
        super().__init__(base, regime)
        self.solver.RouteBounder = ZeroFaceBounder
        self.verifier.RouteBounder = AuditedZeroFaceBounder
        self.identity = digest(dict(parent=self.identity, code=record(Path(__file__))))
