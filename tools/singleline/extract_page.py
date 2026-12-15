"""Extract one SCE circuit-map page (vector PDF) for single-line drafting.

python extract_page.py <pdf> <page index 0-based> <out.json> [--to-ref s,ax,ay,bx,by]
  --to-ref: similarity transform into the reference page frame: x' = ax + s*(x - bx), y' = ay + s*(y - by)

Output (all coordinates in reference-page points):
  cloud: polygon of the red revision cloud
  conductors: [{pts, len, cover, ug}]  width-1.2 green/black strokes chained; ug = dashed (low coverage)
  poles: [x, y]       blue 0.72 circles
  boxes: [{c, w, h, quad}] black 0.48 rectangles / quads 3-14 pt
  triangles: [{c, pts, fill}] small filled triangles (potheads, arrows)
  labels / streetnames: glyph clusters (black / grey fills): centre, n glyphs, angle, bbox, id
  streets / rr: grey street and dark rail segments clipped to the cloud
"""
import sys, json, math, collections
import pymupdf, collections

pdf, pi, out = sys.argv[1], int(sys.argv[2]), sys.argv[3]
s, ax, ay, bx, by = 1.0, 0.0, 0.0, 0.0, 0.0
if '--to-ref' in sys.argv:
    s, ax, ay, bx, by = map(float, sys.argv[sys.argv.index('--to-ref') + 1].split(','))
def X(p): return (ax + s * (p[0] - bx), ay + s * (p[1] - by))

page = pymupdf.open(pdf)[pi]
dr = page.get_drawings()
def col(g, k):
    c = g.get(k); return tuple(round(v, 2) for v in c) if c else None

# --cloud-ref <json>: the scope polygon in the reference frame, for a sheet with no red cloud (Ash 00790, 2026-12-09:
# the full-size Ash map has no cloud; its scope is page 15's cloud). A json list of [x, y] or an extract with "cloud".
CLOUD_REF = None
if '--cloud-ref' in sys.argv:
    _c = json.load(open(sys.argv[sys.argv.index('--cloud-ref') + 1])); CLOUD_REF = [tuple(p) for p in (_c['cloud'] if isinstance(_c, dict) else _c)]
cloud = None if CLOUD_REF else next(g for g in dr if col(g, 'color') == (0.86, 0.2, 0.15) and round(g.get('width') or 0) == 2)
# Symbol scale k (2026-12-01, ASH 4KV overview sheet): small-scale sheets draw every symbol ~2.5-3.5x smaller and every
# line as a 0.12 hairline, so line weight says nothing. k = this sheet's pole-circle size / a normal sheet's (3.7 pt);
# all size limits scale by k, and with k < 0.8 cables are found by colour and chaining, not by line weight.
_pc = sorted(g['rect'].width for g in dr if col(g, 'color') == (0, 0.58, 1) and g['type'] == 's' and abs(g['rect'].width - g['rect'].height) < 0.3 and g['rect'].width > 0.5)
K = float(sys.argv[sys.argv.index('--sym') + 1]) if '--sym' in sys.argv else (round(_pc[len(_pc) // 2] / 3.7, 3) if _pc else 1.0)
if 0.8 <= K <= 1.25: K = 1.0                 # a normal sheet: keep the tuned limits exactly
ANYW = K < 0.8
print(f"symbol scale k = {K}" + (" (cables by colour, any line weight)" if ANYW else ""))
poly = CLOUD_REF or [X((it[1].x, it[1].y)) for it in cloud['items']]
def inside(pt):
    x, y = pt; c = False; n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]; x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1: c = not c
    return c
def near_cloud(pt, tol):
    n = len(poly)
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]; dx, dy = b[0] - a[0], b[1] - a[1]; L2 = dx * dx + dy * dy or 1e-9
        t = max(0, min(1, ((pt[0] - a[0]) * dx + (pt[1] - a[1]) * dy) / L2))
        if math.dist(pt, (a[0] + t * dx, a[1] + t * dy)) < tol: return True
    return False
def clip(a, b, step=0.5):
    L = math.dist(a, b); n = max(1, int(L / step)); res = []; cur = None
    for i in range(n + 1):
        t = i / n; q = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
        if inside(q):
            cur = [q, q] if cur is None else [cur[0], q]
        else:
            if cur and math.dist(*cur) > 0.3: res.append(cur)
            cur = None
    if cur and math.dist(*cur) > 0.3: res.append(cur)
    return res
def segs_of(g):
    for it in g['items']:
        if it[0] == 'l': yield X((it[1].x, it[1].y)), X((it[2].x, it[2].y))
        elif it[0] == 'c': yield X((it[1].x, it[1].y)), X((it[4].x, it[4].y))
        elif it[0] == 're':
            r = it[1]; c = [X((r.x0, r.y0)), X((r.x1, r.y0)), X((r.x1, r.y1)), X((r.x0, r.y1))]
            for i in range(4): yield c[i], c[(i + 1) % 4]

# Hops: the PDF draws a conductor jumping another as its own stroke of ~12 short segments forming a semicircle.
# Record each hop (chord ends + apex) and put a straight chord in its place, so the conductor chains straight
# through the crossing; the generator redraws the hop as a clean polyline bulge.
def hop_of(g):
    P = [X((it[1].x, it[1].y)) for it in g['items'] if it[0] == 'l'] + [X((g['items'][-1][2].x, g['items'][-1][2].y))] \
        if all(it[0] == 'l' for it in g['items']) else None
    if not P or len(P) < 7: return None
    a, b = P[0], P[-1]; chord = math.dist(a, b)
    if not (2.0 * s < chord < 8.0 * s): return None
    path = sum(math.dist(P[i], P[i + 1]) for i in range(len(P) - 1))
    if not (1.3 < path / chord < 1.85): return None
    apex = max(P, key=lambda q: abs((b[0] - a[0]) * (a[1] - q[1]) - (a[0] - q[0]) * (b[1] - a[1])))
    return {'a': a, 'b': b, 'apex': apex}

# On hairline sheets every symbol outline is stroked like a cable, so take the symbols out first (Kevin, page 15:
# PD circles, ring markers and closed-switch X strokes were being chained into cable runs):
#   ring markers   small polygons of 6+ straight pieces (the ring's inner shape, ~0.5 pt)
#   PD/PS circles  20+ piece polygons whose points sit at one radius
#   X arms         two short single strokes crossing each other near both their middles
#   box interiors  strokes whose middle lies inside a small black box (switch ways, transformer fuse marks)
SYMBOL_STROKE = set()
if ANYW:
    singles = []
    for gi, g in enumerate(dr):
        if g['type'] != 's' or col(g, 'color') not in ((0, 1, 0), (0, 0, 0)): continue
        kinds_ = [it[0] for it in g['items']]; r = g['rect']; n_l = kinds_.count('l')
        if n_l >= 6 and n_l == len(kinds_) and max(r.width, r.height) < 2.5 * K: SYMBOL_STROKE.add(gi); continue
        # half-wave strokes of an S-curve (line fuse SGL_BLF, or a primary meter's fuse): 12+ pieces, ~3.4k x 1.4k
        if n_l >= 12 and n_l == len(kinds_) and 2.5 * K < max(r.width, r.height) < 4.5 * K and 0.8 * K < min(r.width, r.height) < 2.0 * K:
            SYMBOL_STROKE.add(gi); continue
        if n_l >= 20 and abs(r.width - r.height) < 0.6:
            c0 = ((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)
            rr = [math.dist((it[1].x, it[1].y), c0) for it in g['items'] if it[0] == 'l']
            if rr and max(rr) - min(rr) < 0.1 * max(rr): SYMBOL_STROKE.add(gi); continue
        # the ">>" elbow chevrons: one stroke of two short pieces meeting at a point (Kevin, page 15 P5735796 took a
        # chevron for its cable)
        if kinds_ == ['l', 'l']:
            (p1, p2), (p3, p4) = [((it[1].x, it[1].y), (it[2].x, it[2].y)) for it in g['items']]
            if math.dist(p2, p3) < 0.05 and 0.6 * K < math.dist(p1, p2) < 3.2 * K and 0.6 * K < math.dist(p3, p4) < 3.2 * K                     and 0.4 * K < math.dist(p1, p4) < 1.9 * max(math.dist(p1, p2), math.dist(p3, p4)):
                SYMBOL_STROKE.add(gi); continue
        if len(kinds_) == 1 and kinds_[0] == 'l':
            a_, b_ = (g['items'][0][1].x, g['items'][0][1].y), (g['items'][0][2].x, g['items'][0][2].y)
            if 1.2 * K < math.dist(a_, b_) < 10 * K: singles.append((gi, a_, b_))
    def _x(p, q, r_, t_):
        d = (q[0] - p[0]) * (t_[1] - r_[1]) - (q[1] - p[1]) * (t_[0] - r_[0])
        if abs(d) < 1e-9: return None
        u = ((r_[0] - p[0]) * (t_[1] - r_[1]) - (r_[1] - p[1]) * (t_[0] - r_[0])) / d
        v = ((r_[0] - p[0]) * (q[1] - p[1]) - (r_[1] - p[1]) * (q[0] - p[0])) / d
        return u, v
    grid_ = collections.defaultdict(list)
    for e in singles:
        m = ((e[1][0] + e[2][0]) / 2, (e[1][1] + e[2][1]) / 2); grid_[(int(m[0] // 5), int(m[1] // 5))].append(e)
    for e in singles:
        m = ((e[1][0] + e[2][0]) / 2, (e[1][1] + e[2][1]) / 2)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for f_ in grid_.get((int(m[0] // 5) + dx, int(m[1] // 5) + dy), ()):
                    if f_[0] <= e[0]: continue
                    uv = _x(e[1], e[2], f_[1], f_[2])
                    if uv and 0.25 < uv[0] < 0.75 and 0.25 < uv[1] < 0.75: SYMBOL_STROKE.update((e[0], f_[0]))
                    # an open pole switch's "| |": two equal parallel strokes side by side, close together
                    L1, L2 = math.dist(e[1], e[2]), math.dist(f_[1], f_[2])
                    m1 = ((e[1][0] + e[2][0]) / 2, (e[1][1] + e[2][1]) / 2); m2 = ((f_[1][0] + f_[2][0]) / 2, (f_[1][1] + f_[2][1]) / 2)
                    dm = math.dist(m1, m2)
                    if 0.2 * K < dm < 4.5 * K and abs(L1 - L2) < 0.3 * max(L1, L2):
                        u1 = ((e[2][0] - e[1][0]) / L1, (e[2][1] - e[1][1]) / L1); u2 = ((f_[2][0] - f_[1][0]) / L2, (f_[2][1] - f_[1][1]) / L2)
                        if abs(u1[0] * u2[1] - u1[1] * u2[0]) < 0.1 and abs(((m2[0] - m1[0]) * u1[0] + (m2[1] - m1[1]) * u1[1]) / dm) < 0.3:
                            SYMBOL_STROKE.update((e[0], f_[0]))
    boxes_r = [g['rect'] for g in dr if g['type'] == 's' and col(g, 'color') == (0, 0, 0) and len(g['items']) == 1
               and g['items'][0][0] in ('re', 'qu') and 3 * K < min(g['rect'].width, g['rect'].height) < 14 * K and max(g['rect'].width, g['rect'].height) < 45 * K]
    for gi, g in enumerate(dr):
        if gi in SYMBOL_STROKE or g['type'] != 's' or col(g, 'color') not in ((0, 1, 0), (0, 0, 0)): continue
        r = g['rect']; m = ((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)
        if any(b.x0 < m[0] < b.x1 and b.y0 < m[1] < b.y1 for b in boxes_r) and max(r.width, r.height) < 14 * K: SYMBOL_STROKE.add(gi)
    print(f"symbol strokes kept out of the cables: {len(SYMBOL_STROKE)}")
cs = []; hops = []; CS_GREEN = []
for gi, g in enumerate(dr):
    if gi in SYMBOL_STROKE: continue
    kinds_ = [it[0] for it in g['items']]
    is_shape = (len(kinds_) == 1 and kinds_[0] in ('re', 'qu')) or (kinds_ and all(k_ == 'c' for k_ in kinds_) and len(kinds_) == 4)
    if g['type'] == 's' and col(g, 'color') in ((0, 1, 0), (0, 0, 0)) and             (round(g.get('width') or 0, 2) == 1.2 or (ANYW and not is_shape and max(g['rect'].width, g['rect'].height) > 0.05)):
        h = hop_of(g); gr = col(g, 'color') == (0, 1, 0)
        if h and inside(h['apex']):
            hops.append(h); cs.append((h['a'], h['b'])); CS_GREEN.append(gr); continue
        for a, b in segs_of(g):
            if math.dist(a, b) > 0.01 and inside(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)): cs.append((a, b)); CS_GREEN.append(gr)

def chains(segs, tol):
    used = [False] * len(segs); res = []
    G_ = collections.defaultdict(list)
    for j_, (a_, b_) in enumerate(segs):
        for p_ in (a_, b_): G_[(int(p_[0] // tol), int(p_[1] // tol))].append(j_)
    def cand(tip):
        out = set()
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1): out.update(G_.get((int(tip[0] // tol) + dx, int(tip[1] // tol) + dy), ()))
        return out
    for i in range(len(segs)):
        if used[i]: continue
        used[i] = True; ch = [segs[i][0], segs[i][1]]; cover = math.dist(*segs[i])
        L0 = math.dist(*segs[i]); ticks = 1 if L0 < 1.0 * s * K else 0; dashes = 1 if L0 > 2.0 * s * K else 0
        for fwd in (True, False):
            while True:
                tip = ch[-1] if fwd else ch[0]; prev = ch[-2] if fwd else ch[1]; best = None
                for j in sorted(cand(tip)):
                    if used[j]: continue
                    a, b = segs[j]
                    for nr, o in ((a, b), (b, a)):
                        d = math.dist(nr, tip)
                        if d > tol: continue
                        ux, uy = tip[0] - prev[0], tip[1] - prev[1]; vx, vy = o[0] - nr[0], o[1] - nr[1]
                        if not fwd: ux, uy = -ux, -uy
                        nu, nv = math.hypot(ux, uy), math.hypot(vx, vy)
                        cos = (ux * vx + uy * vy) / (nu * nv) if nu > 0.05 and nv > 0.05 else 1
                        score = d + (1 - cos) * 3
                        if best is None or score < best[0]: best = (score, j, nr, o)
                if not best: break
                _, j, nr, o = best; used[j] = True; cover += math.dist(nr, o)
                Lj = math.dist(nr, o); ticks += Lj < 1.0 * s * K; dashes += Lj > 2.0 * s * K
                if fwd: ch += ([nr, o] if math.dist(nr, tip) > 0.05 else [o])
                else: ch[:0] = ([o, nr] if math.dist(nr, tip) > 0.05 else [o])
        L = sum(math.dist(ch[k], ch[k + 1]) for k in range(len(ch) - 1))
        res.append((ch, cover / L if L else 1, ticks, dashes))
    return res

# green = the sheet's own circuit; black = other circuits (each drawn from its own sheet). Chained apart, never mixed.
conductors = []
for green in (True, False):
    for ch, cov, ticks, dashes in chains([sg for sg, gg in zip(cs, CS_GREEN) if gg == green], 2.6 * s * K):
        L = sum(math.dist(ch[k], ch[k + 1]) for k in range(len(ch) - 1))
        if L < (2 if K >= 0.8 else 4.0 * s * K): continue
        conductors.append({'pts': ch, 'len': round(L, 1), 'cover': round(cov, 2), 'ug': cov < 0.93, 'ticks': ticks, 'dashes': dashes, 'green': green})

poles = []
for g in dr:
    if col(g, 'color') == (0, 0.58, 1) and g['type'] == 's':
        r = g['rect']
        if 2.5 * K < r.width < 5 * K and 2.5 * K < r.height < 5 * K:
            c = X((r.x0 + r.width / 2, r.y0 + r.height / 2))
            if inside(c) and not any(math.dist(c, p) < 1 for p in poles): poles.append(c)

dots = []
for g in dr:
    if (col(g, 'fill') == (0, 0, 0) or col(g, 'color') == (0, 0, 0)) and len(g['items']) == 4 and all(it[0] == 'c' for it in g['items']):
        r = g['rect']
        if 1.3 * K < r.width < 2.6 * K and 1.3 * K < r.height < 2.6 * K:
            c = X(((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2))
            if inside(c): dots.append(c)

boxes = []
def _line_box(g):
    # a box drawn as 4-5 separate straight lines (Roma A/B pads P5303505-10) whose corners are square: its rectangle
    its = g['items']
    if not (4 <= len(its) <= 5 and all(it[0] == 'l' for it in its)): return None
    r = g['rect']
    for it in its:
        a, b = it[1], it[2]
        if not (abs(a.x - b.x) < 0.15 or abs(a.y - b.y) < 0.15): return None
        on = lambda p: min(abs(p.x - r.x0), abs(p.x - r.x1)) < 0.15 or min(abs(p.y - r.y0), abs(p.y - r.y1)) < 0.15
        if not (on(a) and on(b)): return None
    if sum(math.dist((it[1].x, it[1].y), (it[2].x, it[2].y)) for it in its) < 1.85 * (r.width + r.height): return None
    return r
for g in dr:
    if g['type'] == 's' and col(g, 'color') == (0, 0, 0) and (round(g.get('width') or 0, 2) == 0.48 or ANYW):
        r = _line_box(g)
        if r is not None and 3 * K < min(r.width, r.height) and max(r.width, r.height) < 14 * K:
            pts = [X((r.x0, r.y0)), X((r.x1, r.y1))]
            c = ((pts[0][0] + pts[1][0]) / 2, (pts[0][1] + pts[1][1]) / 2)
            if inside(c) or near_cloud(c, 20 * s * K): boxes.append({'c': c, 'w': r.width * s, 'h': r.height * s, 'quad': False, 'wide': False, 'lines': True})
for g in dr:
    if g['type'] == 's' and col(g, 'color') == (0, 0, 0) and (round(g.get('width') or 0, 2) == 0.48 or ANYW) and len(g['items']) == 1 and g['items'][0][0] in ('re', 'qu'):
        r = g['rect']
        # 4- and 5-way gear switch bodies are up to ~45K long (reviewer: GS2818 20.8 pt, GS5700, GS4379/4380 were
        # never extracted, losing their switch, vault, caps, ties and way cables); 'wide' ones only feed the switches
        if 3 * K < min(r.width, r.height) < 14 * K and max(r.width, r.height) < 45 * K:
            q = g['items'][0][1]
            if g['items'][0][0] == 're':
                pts = [X((q.x0, q.y0)), X((q.x1, q.y1))]
            else:
                pts = [X((pp.x, pp.y)) for pp in (q.ul, q.ur, q.lr, q.ll)]
            c = (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))
            # a vault on the red cloud line is still drawn (reviewer: GS4380, GS4379, GS0137, GS2812 sit on the cloud
            # edge and were dropped, leaving their way cables hanging)
            if inside(c) or near_cloud(c, 20 * s * K): boxes.append({'c': c, 'w': r.width * s, 'h': r.height * s, 'quad': g['items'][0][0] == 'qu', 'wide': max(r.width, r.height) >= 14 * K})

tris = []
for g in dr:
    if g['type'] == 'f' and col(g, 'fill') in ((0, 0, 0), (0, 1, 0)) and len(g['items']) == 3 and all(it[0] == 'l' for it in g['items']):
        r = g['rect']
        if 2 * K < max(r.width, r.height) < 7 * K:
            pts = [X((it[1].x, it[1].y)) for it in g['items']]
            c = (sum(p[0] for p in pts) / 3, sum(p[1] for p in pts) / 3)
            if inside(c): tris.append({'c': c, 'pts': pts, 'fill': col(g, 'fill')})

def clusters(fill, gap):
    G = [g['rect'] for g in dr if g['type'] == 'f' and col(g, 'fill') == fill and g['rect'].width < 6 and g['rect'].height < 6]
    cen = [X(((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)) for r in G]
    par = list(range(len(G)))
    def f(i):
        while par[i] != i:
            par[i] = par[par[i]]; i = par[i]
        return i
    idx = collections.defaultdict(list)
    for i, c in enumerate(cen): idx[(int(c[0] // 4), int(c[1] // 4))].append(i)
    for i, c in enumerate(cen):
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for j in idx.get((int(c[0] // 4) + dx, int(c[1] // 4) + dy), []):
                    if j > i and math.dist(c, cen[j]) < gap: par[f(i)] = f(j)
    cl = collections.defaultdict(list)
    for i in range(len(G)): cl[f(i)].append(i)
    res = []
    for ids in cl.values():
        P = [cen[i] for i in ids]; cx = sum(p[0] for p in P) / len(P); cy = sum(p[1] for p in P) / len(P)
        if not inside((cx, cy)): continue
        sxx = sum((p[0] - cx) ** 2 for p in P); syy = sum((p[1] - cy) ** 2 for p in P); sxy = sum((p[0] - cx) * (p[1] - cy) for p in P)
        ang = 0.5 * math.degrees(math.atan2(2 * sxy, sxx - syy)) if len(P) > 2 else 0
        res.append({'c': (cx, cy), 'n': len(P), 'ang': round(ang, 1),
                    'bbox': [min(p[0] for p in P), min(p[1] for p in P), max(p[0] for p in P), max(p[1] for p in P)]})
    res.sort(key=lambda c: (round(c['c'][1] / 12), c['c'][0]))
    for i, c in enumerate(res): c['id'] = i
    return res

labels = clusters((0, 0, 0), 3.2 * s)
streetnames = clusters((0.18, 0.18, 0.18), 3.2 * s)
streets, rr = [], []
for g in dr:
    if g['type'] != 's': continue
    if col(g, 'color') == (0.75, 0.75, 0.75):
        for a, b in segs_of(g): streets += clip(a, b)
    elif col(g, 'color') == (0.24, 0.26, 0.36):
        for a, b in segs_of(g): rr += clip(a, b)

# the dots of a dotted UG run: zero-length strokes (round caps print a dot) in a cable colour. Not cable themselves;
# the generator uses them to bridge the run's gaps (Kevin, page 15: V5476301's ". . ." left two loose ends)
ugdots = []
for g in dr:
    if g['type'] == 's' and col(g, 'color') in ((0, 1, 0), (0, 0, 0)) and len(g['items']) == 1 and g['items'][0][0] == 'l':
        it = g['items'][0]
        if math.dist((it[1].x, it[1].y), (it[2].x, it[2].y)) < 0.05:
            c = X((it[1].x, it[1].y))
            if inside(c): ugdots.append(c)
json.dump({'ugdots': ugdots, 'cloud': poly, 'dots': dots, 'hops': hops, 'conductors': conductors, 'poles': poles, 'boxes': boxes, 'triangles': tris,
           'labels': labels, 'streetnames': streetnames, 'streets': streets, 'rr': rr}, open(out, 'w'))
print(f"hops {len(hops)}, conductors {len(conductors)} (ug {sum(c['ug'] for c in conductors)}), poles {len(poles)}, boxes {len(boxes)}, "
      f"triangles {len(tris)}, label clusters {len(labels)}, street names {len(streetnames)}, streets {len(streets)}, rr {len(rr)}")
