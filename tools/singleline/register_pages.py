"""Place every circuit-map sheet in page 1's frame (no hand anchors).

python register_pages.py <pdf> <text dir> <out.json> [--base 1] [--scale 15=1407,2=..] [--pages ..]

  scale     the sheet's own "SCALE: nnn" (glyph_reader text), as a ratio to the base sheet's; index sheets print none,
            so their scale comes from --scale (read off the drawn scale bar: ft per inch)
  start     (a) its substation circle on the base sheet's; (b) every street name and device number printed once on
            both this sheet and a placed one
  refine    shift-only ICP of its grey street lines onto the placed sheets' streets, at the fixed scale (a free scale
            collapses the sheet into a dense patch of grid), then a +-2 % scale polish
  score     fraction of its street points within 3 ref pt of placed streets; the best start wins
Sheets are placed best-first, and each placed sheet joins the reference. Writes {page: {"to_ref": "s,ax,ay,bx,by",
"scale": ft/in, "score": .., "start": ..}}: the --to-ref string extract_page / auto_inventory / glyph_reader take.
"""
import json, math, sys, re, os, collections
import numpy as np, fitz
from scipy.spatial import cKDTree
pdf, tdir, out = sys.argv[1], sys.argv[2], sys.argv[3]
arg = lambda k: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else None
doc = fitz.open(pdf); base = int(arg("--base") or 1)
pages = [int(x) for x in arg("--pages").split(",")] if arg("--pages") else [i + 1 for i in range(len(doc))]
manual = {int(k): float(v) for k, v in (x.split("=") for x in (arg("--scale") or "").split(",") if x)}
TXT = {pg: json.load(open(os.path.join(tdir, f"p{pg}_text_page.json")))["lines"] for pg in pages if os.path.exists(os.path.join(tdir, f"p{pg}_text_page.json"))}
def scale_of(pg):
    if pg in manual: return manual[pg]
    for r in TXT.get(pg, []):
        if "SCALE" not in r["text"]: continue
        m = re.search(r"SCALE:?\s*(\d+)", r["text"])
        if m: return float(m.group(1))
        nxt = min((x for x in TXT[pg] if re.fullmatch(r"\d{2,4}", x["text"]) and 0 < x["c"][0] - r["c"][0] < 25 and abs(x["c"][1] - r["c"][1]) < 2),
                  key=lambda x: x["c"][0] - r["c"][0], default=None)
        if nxt: return float(nxt["text"])
    return None
def streets(pg):
    pts = []
    for g in doc[pg - 1].get_drawings():
        c = g.get("color")
        if g["type"] != "s" or not c or tuple(round(v, 2) for v in c) != (0.75, 0.75, 0.75): continue
        for it in g["items"]:
            if it[0] != "l": continue
            a, b = (it[1].x, it[1].y), (it[2].x, it[2].y); n = max(1, int(math.dist(a, b) / 1.0))
            pts += [(a[0] + k / n * (b[0] - a[0]), a[1] + k / n * (b[1] - a[1])) for k in range(n + 1)]
    return np.array(pts) if pts else np.zeros((0, 2))
def sub(pg):
    best = None
    for g in doc[pg - 1].get_drawings():
        f = g.get("fill"); r = g["rect"]
        if f and f[0] > 0.4 and f[2] > 0.6 and f[1] < 0.3 and r.width > 9 and abs(r.width - r.height) < 1:
            if best is None or r.width > best[1]: best = (((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2), r.width)
    return best[0] if best else None
LAB = re.compile(r"(\d{5,8}E|[PVMXJ]\d{7}|(GS|OS|BF|FI)\d{4,5})")
def names(pg):
    c = collections.defaultdict(list)
    for r in TXT.get(pg, []):
        t = r["text"].strip()
        if "?" in t or len(t) < 5: continue
        if (r["fill"] == [0.18, 0.18, 0.18] and abs(r["ang"]) % 90 < 1) or (r["fill"] == [0.0, 0.0, 0.0] and LAB.fullmatch(t)):
            c[t].append(tuple(r["c"]))
    return {t: v[0] for t, v in c.items() if len(v) == 1}
s1 = scale_of(base) or 400.0
placed = {base: (1.0, np.zeros(2))}
REF_PTS = streets(base); tree = cKDTree(REF_PTS)
REF_NAMES = {t: p for t, p in names(base).items()}
DEVRE = re.compile(r"(\d{5,8}E|[PVMXJ]\d{7}|(GS|OS|BF|FI)\d{4,5})")
def label_gap(pg, s, t):
    """median distance between this sheet's device numbers and the same numbers on placed sheets (street grids repeat
    block by block, so the street fit alone can lock on one block over: page 15, page 2 vs 3)"""
    d = [np.linalg.norm(np.array(REF_NAMES[k]) - (np.array(p) * s + t)) for k, p in names(pg).items() if DEVRE.fullmatch(k) and k in REF_NAMES]
    return (float(np.median(d)), len(d)) if len(d) >= 3 else (None, len(d))
SUB1 = sub(base)
res = {base: {"to_ref": "1,0,0,0,0", "scale": s1, "score": 1.0, "start": "base"}}
def icp_t(P, s, t, iters=25, tol0=30.0):
    tol = tol0
    for _ in range(iters):
        d, j = tree.query(P * s + t); m = d < tol
        if m.sum() < 30: return t, 0.0
        t = t + np.median(REF_PTS[j[m]] - (P[m] * s + t), axis=0); tol = max(3.0, tol * 0.75)
    d, _ = tree.query(P * s + t)
    over = d < 40.0                                            # the part of the sheet that overlaps placed sheets
    if over.sum() < 200: return t, 0.0
    return t, float((d < 3.0).sum() / over.sum())
todo = [pg for pg in pages if pg != base]
STREETS = {pg: streets(pg) for pg in todo}
SAMPLE = {pg: P[::4] for pg, P in STREETS.items()}                  # a quarter of the points to choose the start
while todo:
    best_pg = None
    for pg in todo:
        sc = scale_of(pg); P = SAMPLE[pg]
        if not sc or len(P) < 50: continue
        s = sc / s1
        starts = []
        sp = sub(pg)
        if sp is not None and SUB1 is not None: starts.append(("substation", np.array(SUB1) - s * np.array(sp)))
        nm = [(t_, np.array(REF_NAMES[t_]) - s * np.array(p_)) for t_, p_ in names(pg).items() if t_ in REF_NAMES]
        # starts that agree with each other first: a shift many names point to is likely right
        nm.sort(key=lambda z: -sum(1 for w in nm if np.linalg.norm(w[1] - z[1]) < 25))
        starts += nm[:12]
        best = None
        for why, t0 in starts:
            t, score = icp_t(P, s, t0)
            g, n = label_gap(pg, s, t)
            if g is not None: score -= max(0.0, g - 8.0) / 40.0          # numbers disagree: likely one block off
            if why == "substation": score += 0.03                            # the substation is a true anchor
            if best is None or score > best[2]: best = (why, t, score)
        if best and (best_pg is None or best[2] > best_pg[3]): best_pg = (pg, s, best[1], best[2], best[0])
    if not best_pg or best_pg[3] < 0.25:
        for pg in todo: print(f"page {pg}: NOT placed (scale {scale_of(pg)}, best start score {best_pg[3] if best_pg and best_pg[0] == pg else 'n/a'})")
        break
    pg, s, t, score, why = best_pg
    P = STREETS[pg]
    t, score = icp_t(P, s, t, iters=10, tol0=10.0)
    for s2 in np.linspace(s * 0.98, s * 1.02, 21):                 # polish the scale a little
        t2, sc2 = icp_t(P, s2, t, iters=10, tol0=10.0)
        if sc2 > score: s, t, score = s2, t2, sc2
    B = P.mean(0); A = B * s + t
    res[pg] = {"to_ref": f"{s:.6g},{A[0]:.6g},{A[1]:.6g},{B[0]:.6g},{B[1]:.6g}", "scale": round(s * s1, 1), "score": round(score, 3), "start": why}
    print(f"page {pg}: 1\" = {s * s1:.0f} ft, {score:.0%} of its streets on placed streets (start: {why})", flush=True)
    REF_PTS = np.vstack([REF_PTS, P * s + t]); tree = cKDTree(REF_PTS)
    for t_, p_ in names(pg).items(): REF_NAMES.setdefault(t_, tuple(np.array(p_) * s + t))
    todo.remove(pg)
json.dump(res, open(out, "w"), indent=1)
