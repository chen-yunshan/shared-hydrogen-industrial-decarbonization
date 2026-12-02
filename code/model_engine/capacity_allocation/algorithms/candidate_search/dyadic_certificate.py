from release_paths import release_root
from fractions import Fraction as F
import importlib.util, sys
import proxy_lp_v2

def dyad(value):
    n, d = value.as_integer_ratio() if isinstance(value, float) else (value.numerator, value.denominator)
    if d <= 0 or d & d - 1:
        raise ValueError('NON_DYADIC_CERTIFICATE_INPUT')
    return (int(n), int(d).bit_length() - 1)

def add(a, b):
    n, e = a
    m, f = b
    return ((n << f - e) + m, f) if f > e else (n + (m << e - f), e)

def lower_certificate(c, A, b, E, e, U, y, z):
    yy = [F(min(0.0, float(v))) for v in y]
    zz = [F(float(v)) for v in z]
    red = [dyad(v) for v in c]
    for matrix, dual in ((A, yy), (E, zz)):
        dd = [dyad(v) for v in dual]
        m = matrix.tocoo()
        for i, j, a in zip(m.row, m.col, m.data):
            n, ex = dd[int(i)]
            if not n:
                continue
            an, ae = float(a).as_integer_ratio()
            ae = ae.bit_length() - 1
            red[int(j)] = add(red[int(j)], (-n * an, ex + ae))
    total = (0, 0)
    for (n, ex), u in zip(red, U):
        if n >= 0:
            continue
        un, ue = dyad(u * proxy_lp_v2.SCALE)
        total = add(total, (n * un, ex + ue))
    low = sum((v * r for v, r in zip(yy, b)), F()) + sum((v * r for v, r in zip(zz, e)), F())
    low += F(total[0], (1 << total[1]) * proxy_lp_v2.SCALE)
    return (low, dict(lower_fraction=[low.numerator, low.denominator], inequality_duals=[float(v) for v in yy], equality_duals=[float(v) for v in zz], certificate_basis='EXACT_RATIONAL_ORIGINAL_INPUTS_FINITE_BOX_DUAL_CORRECTION'))

def solver_module():
    name = '_private_unchanged_lp_with_dyadic_certificate'
    spec = importlib.util.spec_from_file_location(name, proxy_lp_v2.__file__)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.lower_certificate = lower_certificate
    return m
