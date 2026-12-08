"""Place circuit-map sheets in page 1's frame by laying their streets on each other (no hand anchors).

python register_streets.py <pdf> <out.json> [--pages 2,3,..] [--base 1]

Every sheet draws the same street grid (grey 0.75 strokes). For a sheet: start points are (a) its substation circle
on page 1's substation (the big purple circle) and (b) street names printed once on both sheets; scales tried are the
map scales SCE uses (1" = 100 ... 1000 ft, as a ratio to page 1's 1" = 400 ft). Each start is refined by ICP on the
street lines (nearest street point, trimmed least squares for scale + shift), and the start whose streets lie on the
placed streets best wins. Placed sheets join the reference, so later sheets can lean on any earlier one.
Writes {page: {"to_ref": "s,ax,ay,bx,by", "score": fraction of street points within 4 ref pt, "scale_ft_in": ...}}.
"""
import json, math, sys, re, collections
import numpy as np, fitz
from scipy.spatial import cKDTree
pdf, out = sys.argv[1], sys.argv[2]
arg = lambda k: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else None
doc = fitz.open(pdf); base = int(arg("--base") or 1)
pages = [int(x) for x in arg("--pages").split(",")] if arg("--pages") else [i + 1 for i in range(len(doc)) if i + 1 != base]
def streets(pg):
    pts = []
    for g in doc[pg - 1].get_drawings():
        c = g.get("color")
        if g["type"] != "s" or not c or tuple(round(v, 2) for v in c) != (0.75, 0.75, 0.75): continue
        for it in g["items"]:
            if it[0] != "l": continue
            a, b = (it[1].x, it[1].y), (it[2].x, it[2].y); L = math.dist(a, b)
            for k in range(int(L / 1.5) + 1):
                t = k / max(1, int(L / 1.5)); pts.append((a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])))
    return np.array(pts) if pts else np.zeros((0, 2))
def sub(pg):
    best = None
    for g in doc[pg - 1].get_drawings():
        f = g.get("fill"); r = g["rect"]
        if f and f[0] > 0.4 and f[2] > 0.6 and f[1] < 0.3 and r.width > 9 and abs(r.width - r.height) < 1:
            if best is None or r.width > best[1]: best = (((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2), r.width)
    return best[0] if best else None
SC = [100, 150, 200, 250, 300, 400, 500, 600, 800, 1000]
P1 = 400.0
REF_PTS = streets(base); tree = cKDTree(REF_PTS)
res = {base: {"to_ref": "1,0,0,0,0", "score": 1.0, "scale_ft_in": P1}}
SUB1 = sub(base)
from scipy.ndimage import gaussian_filter
PX = 1.0                                                         # raster cell, ref pt
def raster(Q, lo, shape):
    img = np.zeros(shape, dtype=np.float32)
    ij = np.floor((Q - lo) / PX).astype(int)
    ok = (ij[:, 0] >= 0) & (ij[:, 1] >= 0) & (ij[:, 0] < shape[1]) & (ij[:, 1] < shape[0])
    np.add.at(img, (ij[ok, 1], ij[ok, 0]), 1.0)
    return gaussian_filter(np.minimum(img, 1.0), 1.5)
def score_of(P, s, t, tolp=None):
    """cosine similarity of the two blurred street images over the sheet's footprint: a sheet shrunk into a dense
    mesh, or one sitting off the grid, scores low"""
    Q = P * s + t
    lo, hi = Q.min(0) - 5, Q.max(0) + 5
    shape = (int((hi[1] - lo[1]) / PX) + 1, int((hi[0] - lo[0]) / PX) + 1)
    if shape[0] * shape[1] > 9e6 or min(shape) < 10: return 0.0
    R = REF_PTS[(REF_PTS[:, 0] > lo[0]) & (REF_PTS[:, 0] < hi[0]) & (REF_PTS[:, 1] > lo[1]) & (REF_PTS[:, 1] < hi[1])]
    if len(R) < 30: return 0.0
    A, B = raster(Q, lo, shape), raster(R, lo, shape)
    return float((A * B).sum() / math.sqrt((A * A).sum() * (B * B).sum() + 1e-9))
def icp_t(P, s, t, iters=20, tol0=60.0):
    """shift only, at a fixed scale"""
    tol = tol0
    for _ in range(iters):
        d, j = tree.query(P * s + t); m = d < tol
        if m.sum() < 30: break
        t = (REF_PTS[j[m]] - P[m] * s).mean(0) if False else t + np.median(REF_PTS[j[m]] - (P[m] * s + t), axis=0)
        tol = max(3.0, tol * 0.7)
    return t
for pg in pages:
    P = streets(pg)
    if len(P) < 50: print(f"page {pg}: no streets"); continue
    sp = sub(pg)
    best = None
    if sp and SUB1:
        for s0 in np.exp(np.linspace(math.log(0.2), math.log(6.0), 90)):
            t = icp_t(P, s0, np.array(SUB1) - s0 * np.array(sp))
            sc_ = score_of(P, s0, t)
            if best is None or sc_ > best[2]: best = (s0, t, sc_)
        # refine the scale around the best, +-4 %
        s_b = best[0]
        for s0 in np.linspace(s_b * 0.96, s_b * 1.04, 41):
            t = icp_t(P, s0, best[1] + (s_b - s0) * np.array(sp))
            sc_ = score_of(P, s0, t)
            if sc_ > best[2]: best = (s0, t, sc_)
    if not best or best[2] < 0.25:
        print(f"page {pg}: no good fit (best {best[2] if best else 0:.2f})"); continue
    s, t, score = best
    # express as ref = A + s (p - B) with B = page centre
    B = P.mean(0); A = B * s + t
    res[pg] = {"to_ref": f"{s:.6g},{A[0]:.6g},{A[1]:.6g},{B[0]:.6g},{B[1]:.6g}", "score": round(score, 3), "scale_ft_in": round(s * P1)}
    print(f"page {pg}: 1\" = {s * P1:.0f} ft, {score:.0%} of its street points on the placed streets")
    REF_PTS = np.vstack([REF_PTS, P * s + t]); tree = cKDTree(REF_PTS)
json.dump(res, open(out, "w"), indent=1)
