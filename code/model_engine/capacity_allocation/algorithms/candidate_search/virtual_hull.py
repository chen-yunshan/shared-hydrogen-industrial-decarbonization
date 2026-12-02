from release_paths import release_root
from collections import defaultdict
from fractions import Fraction as F
from bisect import bisect_left

def lower_hull(columns, *, verify=False):
    groups = defaultdict(list)
    for c in columns:
        groups[c['supply_id'], c['demand_id']].append(c)
    kept = []
    counts = []
    for pair, rows in sorted(groups.items()):
        ordered = sorted(rows, key=lambda c: (c['beta'], c['cost'], c['key']))
        points = []
        for c in ordered:
            if not points or c['beta'] != points[-1][0]:
                points.append((F(c['beta']), F(c['cost']), c))
        hull = []
        for p in points:
            while len(hull) > 1:
                a, b = hull[-2:]
                cross = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
                if cross > 0:
                    break
                hull.pop()
            hull.append(p)
        if verify:
            xx = [p[0] for p in hull]
            for c in rows:
                x, y = (F(c['beta']), F(c['cost']))
                k = bisect_left(xx, x)
                if k < len(xx) and xx[k] == x:
                    bound = hull[k][1]
                else:
                    if not 0 < k < len(xx):
                        raise ValueError('HULL_ENDPOINT_COVERAGE')
                    a, b = hull[k - 1:k + 1]
                    bound = a[1] + (b[1] - a[1]) * (x - a[0]) / (b[0] - a[0])
                if bound > y:
                    raise ValueError('HULL_NOT_A_LOWER_RELAXATION')
        kept.extend((p[2] for p in hull))
        counts.append((pair, len(rows), len(hull)))
    return (kept, counts)
