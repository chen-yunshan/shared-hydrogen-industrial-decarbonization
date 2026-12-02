from release_paths import release_root
from collections import defaultdict
from bisect import bisect_left
from fractions import Fraction

def ratio(value):
    if isinstance(value, int):
        return (value, 1)
    if isinstance(value, float):
        return value.as_integer_ratio()
    return Fraction(value).as_integer_ratio()

def lower_hull(columns, *, verify=False):
    groups = defaultdict(list)
    for c in columns:
        groups[c['supply_id'], c['demand_id']].append(c)
    kept = []
    counts = []
    for pair, rows in sorted(groups.items()):
        ordered = sorted(rows, key=lambda c: (c['beta'], c['cost'], c['key']))
        xr = {c['beta']: ratio(c['beta']) for c in rows}
        yr = {c['cost']: ratio(c['cost']) for c in rows}
        dx = max((d for _, d in xr.values()))
        dy = max((d for _, d in yr.values()))
        if any((dx % d for _, d in xr.values())) or any((dy % d for _, d in yr.values())):
            raise ValueError('NON_DYADIC_RELAXATION_INPUT')
        xx = {v: n * (dx // d) for v, (n, d) in xr.items()}
        yy = {v: n * (dy // d) for v, (n, d) in yr.items()}
        points = []
        for c in ordered:
            x = xx[c['beta']]
            if not points or x != points[-1][0]:
                points.append((x, yy[c['cost']], c))
        hull = []
        for p in points:
            while len(hull) > 1:
                a, b = hull[-2:]
                if (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]) > 0:
                    break
                hull.pop()
            hull.append(p)
        if verify:
            abscissae = [p[0] for p in hull]
            for c in rows:
                x, y = (xx[c['beta']], yy[c['cost']])
                k = bisect_left(abscissae, x)
                if k < len(hull) and hull[k][0] == x:
                    valid = hull[k][1] <= y
                else:
                    if not 0 < k < len(hull):
                        raise ValueError('HULL_ENDPOINT_COVERAGE')
                    a, b = hull[k - 1:k + 1]
                    span = b[0] - a[0]
                    valid = a[1] * span + (b[1] - a[1]) * (x - a[0]) <= y * span
                if not valid:
                    raise ValueError('HULL_NOT_A_LOWER_RELAXATION')
        kept.extend((p[2] for p in hull))
        counts.append((pair, len(rows), len(hull)))
    return (kept, counts)
