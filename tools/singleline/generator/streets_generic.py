# Generic street pass (2026-12-01, reviewer on page 15: 1607 raw street pieces, median 24 ft, both edge lines of major
# streets kept, no 7 ft roads; Ash's whole job has 307 pieces, median 221 ft). exec()'d by page_part with
#   STREET_SEGS  [(a, b)] street pieces in drawing feet (doubled strokes already removed)
#   CABLES       [[pts]] this sheet's drawn runs (drawing feet)
# and returns STREET_LINES: clean polylines (one centreline per street; where a cable follows the street, the street
# is a road 7 ft off the cable on the street's side, and its own lines there are dropped).
def _unit(a, b):
    L = math.dist(a, b) or 1e-9; return ((b[0] - a[0]) / L, (b[1] - a[1]) / L), L
def _proj(p, a, u): return (p[0] - a[0]) * u[0] + (p[1] - a[1]) * u[1]
def street_pass(STREET_SEGS, CABLES, band=(2.0, 24.0), road_off=7.0):
    segs = [(a, b) for a, b in STREET_SEGS if math.dist(a, b) > 0.5]
    # 1. two edge lines of one street -> their centreline over the overlap
    used = [False] * len(segs); out = []
    grid = collections.defaultdict(list)
    for k, (a, b) in enumerate(segs):
        for t in (0, 0.5, 1): grid[(int((a[0] + t * (b[0] - a[0])) // 30), int((a[1] + t * (b[1] - a[1])) // 30))].append(k)
    for i, (a, b) in enumerate(segs):
        if used[i]: continue
        u, L = _unit(a, b); best = None
        m = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        for j in {j for dx in (-1, 0, 1) for dy in (-1, 0, 1) for j in grid[(int(m[0] // 30) + dx, int(m[1] // 30) + dy)]}:
            if j == i or used[j]: continue
            c, d = segs[j]; v, L2 = _unit(c, d)
            if abs(u[0] * v[1] - u[1] * v[0]) > 0.05: continue
            off = abs((c[0] - a[0]) * u[1] - (c[1] - a[1]) * u[0])
            if not band[0] < off < band[1]: continue
            t0, t1 = sorted((_proj(c, a, u), _proj(d, a, u)))
            lo, hi = max(0, t0), min(L, t1)
            if hi - lo < 0.5 * min(L, L2): continue
            if best is None or off < best[0]: best = (off, j, lo, hi)
        if best:
            off, j, lo, hi = best; c, d = segs[j]
            n = (-u[1], u[0]); sgn = 1 if (c[0] - a[0]) * n[0] + (c[1] - a[1]) * n[1] > 0 else -1
            h = sgn * off / 2
            out.append(((a[0] + u[0] * lo + n[0] * h, a[1] + u[1] * lo + n[1] * h), (a[0] + u[0] * hi + n[0] * h, a[1] + u[1] * hi + n[1] * h)))
            # what sticks out past the overlap stays as single lines
            if lo > 2: out.append((a, (a[0] + u[0] * lo, a[1] + u[1] * lo)))
            if hi < L - 2: out.append(((a[0] + u[0] * hi, a[1] + u[1] * hi), b))
            used[i] = used[j] = True
        else: out.append((a, b))
    # 2. chain pieces end to end (ends within 1.5 ft, turning less than 30 deg) into polylines
    chains = [[a, b] for a, b in out]
    def dirn(ch, end): (p, q) = (ch[1], ch[0]) if end == 0 else (ch[-2], ch[-1]); return _unit(p, q)[0]
    merged = True
    while merged:
        merged = False
        ends = collections.defaultdict(list)
        for k, ch in enumerate(chains):
            if ch is None: continue
            for e in (0, -1): ends[(round(ch[e][0] / 3), round(ch[e][1] / 3))].append((k, e))
        for k, ch in enumerate(chains):
            if ch is None: continue
            for e in (0, -1):
                key = (round(ch[e][0] / 3), round(ch[e][1] / 3)); cand = []
                for dx in (-1, 0, 1):
                    for dy in (-1, 0, 1): cand += ends.get((key[0] + dx, key[1] + dy), [])
                for k2, e2 in cand:
                    if k2 == k or chains[k2] is None or math.dist(ch[e], chains[k2][e2]) > 1.5: continue
                    d1, d2 = dirn(ch, e), dirn(chains[k2], e2)
                    if -(d1[0] * d2[0] + d1[1] * d2[1]) < math.cos(math.radians(30)): continue
                    a_ = ch if e == -1 else ch[::-1]; b_ = chains[k2] if e2 == 0 else chains[k2][::-1]
                    chains[k] = a_ + b_[1:]; chains[k2] = None; merged = True; break
                if merged: break
            if merged: break
    chains = [ch for ch in chains if ch]
    # 3. clean like the runs, drop slivers
    chains = [_clean(ch, eps=2.0, short=3.0) for ch in chains]
    chains = [ch for ch in chains if sum(math.dist(a, b) for a, b in zip(ch, ch[1:])) >= 12]
    # 4. a street a cable follows (parallel within 25 ft for 60+ ft) becomes a road 7 ft off the cable
    cab = [(a, b) for ch in CABLES for a, b in zip(ch, ch[1:]) if math.dist(a, b) > 20]
    roads, keep = [], []
    for ch in chains:
        rest = []
        for a, b in zip(ch, ch[1:]):
            u, L = _unit(a, b); hit = None
            for c, d in cab:
                v, L2 = _unit(c, d)
                if abs(u[0] * v[1] - u[1] * v[0]) > 0.08: continue
                off = (a[0] - c[0]) * v[1] - (a[1] - c[1]) * v[0]
                if not 3 < abs(off) < 25: continue
                t0, t1 = sorted((_proj(a, c, v), _proj(b, c, v))); lo, hi = max(0, t0), min(L2, t1)
                if hi - lo < 60: continue
                hit = (c, v, -1 if off > 0 else 1, lo, hi); break
            if hit:
                c, v, sg, lo, hi = hit; n = (v[1] * -sg, -v[0] * -sg)
                # the road sits on the street's side of the cable, 7 ft off
                sd = 1 if (a[0] - c[0]) * (-v[1]) + (a[1] - c[1]) * v[0] > 0 else -1
                nn = (-v[1] * sd, v[0] * sd)
                p0 = (c[0] + v[0] * lo + nn[0] * road_off, c[1] + v[1] * lo + nn[1] * road_off)
                p1 = (c[0] + v[0] * hi + nn[0] * road_off, c[1] + v[1] * hi + nn[1] * road_off)
                roads.append([p0, p1])
                if rest: keep.append(rest); rest = []
            else:
                rest = rest + [a, b] if not rest else rest + [b]
        if rest: keep.append(rest)
    # merge road pieces that line up into one road each
    roads = [_clean(r, eps=1.0, short=3.0) for r in roads]
    return [k for k in keep if sum(math.dist(a, b) for a, b in zip(k, k[1:])) >= 12] + roads
