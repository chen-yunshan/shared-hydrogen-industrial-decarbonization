from release_paths import release_root
from collections import defaultdict
from fractions import Fraction as F

def lookahead(needed, virtual, columns, p, *, width=16):
    if not needed:
        return needed
    active = {(u[0], *u[2:]) for u in needed}
    rank = {}
    lam = F(p.get('average_usd2024_kg', 0.0))
    for c in columns:
        u = virtual.get(c['key'])
        if u is None or (u[0], *u[2:]) not in active:
            continue
        score = (F(c['cost']) - lam) / F(c['beta'])
        if u not in rank or score < rank[u]:
            rank[u] = score
    grouped = defaultdict(list)
    for u, score in rank.items():
        grouped[u[0], *u[2:]].append((score, u))
    selected = set(needed)
    for group in sorted(active):
        selected.update((u for _, u in sorted(grouped[group])[:width]))
    return sorted(selected)
