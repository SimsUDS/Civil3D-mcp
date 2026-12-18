"""Vector text reader for SCE circuit-map PDFs (the map's text is outlined glyphs: the page has no text layer).

Every label on a sheet is set in one font, so every "5" is the same outline each time. The reader:
  1. takes every small filled path of the chosen fill colours (black labels, gray street names, ...) as a glyph;
  2. groups glyphs into text lines (proximity, then a straight-line fit for the line's angle);
  3. draws each glyph as a 24 x 24 bitmap in its LINE's frame (baseline horizontal, line height = box height), so the
     shape no longer depends on the label's rotation or position;
  4. matches each bitmap against glyph_dict.json (IoU); each line is tried in both reading directions (and all four
     for a lone glyph) and the direction with the best match wins;
  5. writes every line: text, per-glyph scores, centre, angle (degrees, drawing sense, readable), height, bbox.
Shapes the dictionary does not know are clustered and written to a contact sheet so each distinct shape is read ONCE
by eye (python glyph_reader.py ... --learn), then added to glyph_dict.json with --label.

python glyph_reader.py <pdf> <page0> <out.json> [--fills 0,0,0;0.18,0.18,0.18] [--dict glyph_dict.json]
                       [--learn sheet.png] [--review sheet.png [--review-n 48]] [--to-ref s,ax,ay,bx,by]
python glyph_reader.py --label <learn.json> <glyph_dict.json> "<chars in cluster order>"   (use ~ to skip a cluster)
"""
import json, math, re, sys, collections
import numpy as np
import fitz

N = 24                       # bitmap size
MATCH = 0.62                 # IoU below this = unknown glyph

def flatten(items):
    """subpaths (lists of points) of a filled path, curves flattened"""
    subs, cur, last = [], [], None
    def start(p):
        nonlocal cur
        if cur: subs.append(cur)
        cur = [p]
    for it in items:
        k = it[0]
        if k == "l":
            a, b = (it[1].x, it[1].y), (it[2].x, it[2].y)
            if last is None or math.dist(a, last) > 1e-3: start(a)
            cur.append(b); last = b
        elif k == "c":
            a, c1, c2, b = [(q.x, q.y) for q in it[1:5]]
            if last is None or math.dist(a, last) > 1e-3: start(a)
            for i in range(1, 7):
                t = i / 6; mt = 1 - t
                cur.append((mt ** 3 * a[0] + 3 * mt * mt * t * c1[0] + 3 * mt * t * t * c2[0] + t ** 3 * b[0],
                            mt ** 3 * a[1] + 3 * mt * mt * t * c1[1] + 3 * mt * t * t * c2[1] + t ** 3 * b[1]))
            last = b
        elif k == "re":
            r = it[1]; start((r.x0, r.y0)); cur += [(r.x1, r.y0), (r.x1, r.y1), (r.x0, r.y1)]; last = None
        elif k == "qu":
            q = it[1]; start((q.ul.x, q.ul.y)); cur += [(q.ur.x, q.ur.y), (q.lr.x, q.lr.y), (q.ll.x, q.ll.y)]; last = None
    if cur: subs.append(cur)
    return [s for s in subs if len(s) >= 3]

def raster(subs, frame):
    """even-odd fill of the subpaths on an N x N grid; frame = (origin, u, v, x0, x1, v0, v1): u along the baseline,
    v up; the box is [x0, x1] along u (glyph's own extent, centred in a square of side v1 - v0) by [v0, v1]"""
    o, u, v, x0, x1, v0, v1 = frame                    # glyph's own extent along u (x0..x1) and v (v0..v1)
    side = max(x1 - x0, v1 - v0, 1e-3) * 1.08; cx = (x0 + x1) / 2; cy = (v0 + v1) / 2
    g = (np.arange(N) + 0.5) / N
    U = cx - side / 2 + g * side                       # columns
    V = cy + side / 2 - g * side                       # rows, top first
    UU, VV = np.meshgrid(U, V)
    # grid points back in page coordinates
    PX = o[0] + UU * u[0] + VV * v[0]; PY = o[1] + UU * u[1] + VV * v[1]
    inside = np.zeros_like(PX, dtype=bool)
    for s in subs:
        a = np.array(s); b = np.roll(a, -1, axis=0)
        for (xa, ya), (xb, yb) in zip(a, b):
            if ya == yb: continue
            cond = (ya > PY) != (yb > PY)
            xi = xa + (PY - ya) * (xb - xa) / (yb - ya)
            inside ^= cond & (PX < xi)
    return inside

def iou(a, b):
    i = np.logical_and(a, b).sum(); u_ = np.logical_or(a, b).sum()
    return i / u_ if u_ else 0.0

_DS = {}
def _stack(D):
    k = id(D)
    if k not in _DS:
        _DS[k] = (np.stack([p for c, p, pf in D]), np.array([pf for c, p, pf in D]), [c for c, p, pf in D])
    return _DS[k]
def shifted_iou(bm, P):
    """best IoU of bm against every prototype in P (K x N x N), allowing a 1-pixel shift either way"""
    best = np.zeros(len(P))
    pad = np.pad(bm, 1)
    for dy in (0, 1, 2):
        for dx in (0, 1, 2):
            sb = pad[dy:dy + N, dx:dx + N]
            inter = (P & sb).sum((1, 2)); uni = (P | sb).sum((1, 2))
            best = np.maximum(best, np.where(uni > 0, inter / np.maximum(uni, 1), 0))
    return best
def best_char(bm, feat, D):
    P, F, C = _stack(D)
    sc_all = shifted_iou(bm, P) - 0.6 * np.abs(F[:, 0] - feat[0]) - 0.6 * np.abs(F[:, 1] - feat[1])
    order = np.argsort(-sc_all)
    scored = [(sc_all[k], C[k], P[k]) for k in order[:12]]
    s1, c1, p1 = scored[0]
    rival = next((z for z in scored[1:] if z[1] != c1), None)
    if rival and s1 - rival[0] < 0.08:
        s2, c2, p2 = rival
        diff = p1 ^ p2                                  # pixels that tell the two characters apart
        if diff.sum() >= 4:
            agree1 = (bm[diff] == p1[diff]).mean(); agree2 = (bm[diff] == p2[diff]).mean()
            if agree2 > agree1: return s2, c2
    return s1, c1

def load_glyphs(page, fills):
    G = []
    for d in page.get_drawings():
        f = d.get("fill")
        if not f or d.get("color") or d["type"] not in ("f", "fs"): continue
        f = tuple(round(x, 2) for x in f)
        if f not in fills: continue
        r = d["rect"]
        if not (0.25 < max(r.width, r.height) < 6.5): continue
        if len(d["items"]) == 3 and all(it[0] == "l" for it in d["items"]) and max(r.width, r.height) > 2:
            continue                                   # a filled triangle (pothead / arrow), not a letter
        subs = flatten(d["items"])
        if not subs: continue
        pts = [p for s in subs for p in s]
        G.append({"subs": subs, "c": ((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2), "r": (r.x0, r.y0, r.x1, r.y1),
                  "h": max(r.width, r.height), "fill": f, "pts": pts})
    return G

def merge_fragments(G):            # not used: it joined kerned letters (R A in ORANGE) and letters touching lines
    """Some sheets draw each small letter as several touching fill pieces (stair-stepped outlines). Pieces of one
    colour whose boxes overlap or touch (gap < 0.02 pt) are one letter."""
    par = list(range(len(G)))
    def f(i):
        while par[i] != i: par[i] = par[par[i]]; i = par[i]
        return i
    grid = collections.defaultdict(list)
    for i, g in enumerate(G): grid[(int(g["c"][0] // 2), int(g["c"][1] // 2))].append(i)
    for i, g in enumerate(G):
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for j in grid.get((int(g["c"][0] // 2) + dx, int(g["c"][1] // 2) + dy), []):
                    if j <= i or G[j]["fill"] != g["fill"]: continue
                    a, b = g["r"], G[j]["r"]
                    if max(a[0], b[0]) - min(a[2], b[2]) < 0.02 and max(a[1], b[1]) - min(a[3], b[3]) < 0.02:
                        # touching boxes are one letter only if the pieces themselves touch (not just neighbours' boxes)
                        if min(math.dist(p, q) for p in g["pts"][::2] for q in G[j]["pts"][::2]) < 0.06:
                            par[f(i)] = f(j)
    out = collections.defaultdict(list)
    for i in range(len(G)): out[f(i)].append(G[i])
    M = []
    for parts in out.values():
        if len(parts) == 1: M.append(parts[0]); continue
        x0 = min(p["r"][0] for p in parts); y0 = min(p["r"][1] for p in parts)
        x1 = max(p["r"][2] for p in parts); y1 = max(p["r"][3] for p in parts)
        M.append({"subs": [s_ for p in parts for s_ in p["subs"]], "c": ((x0 + x1) / 2, (y0 + y1) / 2), "r": (x0, y0, x1, y1),
                  "h": max(x1 - x0, y1 - y0), "fill": parts[0]["fill"], "pts": [q for p in parts for q in p["pts"]]})
    return M

def group_lines(G, D=None):
    """union glyphs closer than 1.1 x the larger glyph size (same fill); then split groups into straight lines"""
    par = list(range(len(G)))
    def f(i):
        while par[i] != i: par[i] = par[par[i]]; i = par[i]
        return i
    grid = collections.defaultdict(list)
    for i, g in enumerate(G): grid[(int(g["c"][0] // 4), int(g["c"][1] // 4))].append(i)
    for i, g in enumerate(G):
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for j in grid.get((int(g["c"][0] // 4) + dx, int(g["c"][1] // 4) + dy), []):
                    if j <= i or G[j]["fill"] != g["fill"]: continue
                    # gap between boxes, not centres
                    a, b = g["r"], G[j]["r"]
                    gx = max(0, max(a[0], b[0]) - min(a[2], b[2])); gy = max(0, max(a[1], b[1]) - min(a[3], b[3]))
                    if math.hypot(gx, gy) < 0.55 * max(g["h"], G[j]["h"], 1.6): par[f(i)] = f(j)
    groups = collections.defaultdict(list)
    for i in range(len(G)): groups[f(i)].append(i)
    lines = []
    for ids in groups.values():
        lines += split_rows(G, ids, D)
    singles = [l for l in lines if len(l) == 1]; multi = [l for l in lines if len(l) > 1]
    for l in singles:
        g = G[l[0]]; best = None
        for m in multi:
            if G[m[0]]["fill"] != g["fill"]: continue
            th = pca_angle([G[i]["c"] for i in m]); u = (math.cos(th), math.sin(th))
            hs = sorted(G[i]["h"] for i in m); H = hs[len(hs) // 2]
            o = G[m[0]]["c"]
            along = [(G[i]["c"][0] - o[0]) * u[0] + (G[i]["c"][1] - o[1]) * u[1] for i in m]
            t = (g["c"][0] - o[0]) * u[0] + (g["c"][1] - o[1]) * u[1]
            off = abs((g["c"][0] - o[0]) * -u[1] + (g["c"][1] - o[1]) * u[0])
            gap = min(abs(t - max(along)), abs(t - min(along)))
            if off < 0.3 * H and gap < 1.6 * H and abs(g["h"] - H) < 0.35 * H and (best is None or gap < best[0]): best = (gap, m)
        if best: best[1].append(l[0])
        else: multi.append(l)
    return multi

def pca_angle(P):
    cx = sum(p[0] for p in P) / len(P); cy = sum(p[1] for p in P) / len(P)
    sxx = sum((p[0] - cx) ** 2 for p in P); syy = sum((p[1] - cy) ** 2 for p in P); sxy = sum((p[0] - cx) * (p[1] - cy) for p in P)
    return 0.5 * math.atan2(2 * sxy, sxx - syy)

def split_rows(G, ids, D=None):
    """a stacked label (P# over PME#) is two lines: split by the coordinate across the text direction"""
    if len(ids) < 3: return [ids]
    hs = sorted(G[i]["h"] for i in ids); H = hs[len(hs) // 2]
    def rows_at(th):
        nx, ny = -math.sin(th), math.cos(th); ux, uy = math.cos(th), math.sin(th)
        across = sorted((G[i]["c"][0] * nx + G[i]["c"][1] * ny, i) for i in ids)
        rows, cur = [], [across[0]]
        for a in across[1:]:
            if a[0] - cur[-1][0] > 0.7 * H: rows.append(cur); cur = [a]
            else: cur.append(a)
        rows.append(cur)
        # text rows have letters about one letter height apart, centre to centre; the columns of a stacked label do
        # not (their "letters" are a line spacing apart)
        def step(r):
            t = sorted(G[i]["c"][0] * ux + G[i]["c"][1] * uy for _, i in r)
            d = sorted(b - a for a, b in zip(t, t[1:]))
            return d[len(d) // 2] if d else 0
        clean = all(step(r) < 1.1 * H for r in rows if len(r) >= 2) and any(len(r) >= 2 for r in rows)
        return rows, clean
    cands = []
    for k, th in enumerate((pca_angle([G[i]["c"] for i in ids]), 0.0, math.pi / 2)):
        rows, clean = rows_at(th)
        cands.append(((not clean, len(rows), k), rows))
    cands.sort(key=lambda c: c[0])
    rows = cands[0][1]
    if D:
        # the spacing rule is the default; the dictionary overrides it only when its split reads poorly and another
        # reads clearly better (a stack split into columns reads as noise). Lone letters are discounted: they can be
        # tried in any orientation and score too well.
        def readscore(rs):
            return sum((read_line(G, [i for _, i in r], D)[0] - (0.2 if len(r) == 1 else 0)) * len(r) for r in rs) / len(ids)
        s0 = readscore(rows)
        if s0 < 0.75:
            alt = max(((readscore(r_), r_) for _k, r_ in cands[1:]), key=lambda z: z[0], default=None)
            if alt and alt[0] > s0 + 0.1: rows = alt[1]
    if len(rows) == 1: return [ids]
    out = []
    for r in rows: out += split_rows(G, [i for _, i in r]) if len(r) >= 3 and len(r) < len(ids) else [[i for _, i in r]]
    return out

def frames_for(G, ids, theta):
    """per-glyph raster frames for a line read along direction theta (radians, page coordinates: y down)"""
    u = (math.cos(theta), math.sin(theta)); v = (math.sin(theta), -math.cos(theta))     # v = 'up' for upright text
    o = G[ids[0]]["c"]
    def proj(p): return ((p[0] - o[0]) * u[0] + (p[1] - o[1]) * u[1], (p[0] - o[0]) * v[0] + (p[1] - o[1]) * v[1])
    allv = [proj(p)[1] for i in ids for p in G[i]["pts"]]
    v0, v1 = min(allv), max(allv)
    if v1 - v0 < 1.0: c = (v0 + v1) / 2; v0, v1 = c - 0.5, c + 0.5
    out = []
    for i in ids:
        pp = [proj(p) for p in G[i]["pts"]]; us = [p[0] for p in pp]; vs = [p[1] for p in pp]
        feat = ((max(vs) - min(vs)) / (v1 - v0), ((max(vs) + min(vs)) / 2 - v0) / (v1 - v0))   # rel height, rel centre
        out.append((min(us), max(us), (o, u, v, min(us), max(us), min(vs), max(vs)), i, feat))
    out.sort(key=lambda z: z[0])
    return out, v1 - v0

def read_line(G, ids, D):
    th0 = pca_angle([G[i]["c"] for i in ids]) if len(ids) > 1 else 0.0
    if len(ids) > 1:
        # PCA of centres is unreliable for 2-3 glyphs that differ in height: refine with the glyph boxes' long axis
        pass
    cands = [th0, th0 + math.pi] if len(ids) > 1 else [0.0, math.pi / 2, math.pi, -math.pi / 2]
    best = None
    def upright(th): return math.cos(th) > 0.05 or (abs(math.cos(th)) <= 0.05 and math.sin(th) < 0)   # reads L->R or up
    def attempt(th):
        nonlocal best
        r = read_at(G, ids, D, th)
        # 0 6 9 8 ... read the same upside down ("0906" / "9060"): on a near tie the upright reading wins
        if best is None or r[0] > best[0] + 0.02 or (abs(r[0] - best[0]) <= 0.02 and upright(th) and not upright(best[1])):
            best = r
    for th in cands: attempt(th)
    if D and (best[0] < 0.85 or len(ids) <= 4):              # centres of a few letters give a rough angle: refine it
        base = best[1]
        for k in (-4, -3, -2, -1, 1, 2, 3, 4): attempt(base + math.radians(2.5 * k))
    return best

def read_at(G, ids, D, th):
    if True:
        fr, H = frames_for(G, ids, th)
        chars, scores, bms = [], [], []
        prev = None
        gaps = sorted(max(0.0, b[0] - a[1]) for a, b in zip(fr, fr[1:]))
        mg = gaps[len(gaps) // 4] if gaps else 0.0                       # the line's normal letter gap (lower quartile:
                                                                          # narrow 1 and / widen the median)
        got = []
        for x0, x1, frame, i, feat in fr:
            bm = raster(G[i]["subs"], frame); bms.append((bm, feat))
            sc, ch = best_char(bm, feat, D) if D else (0.0, "?")
            got.append((x0, x1, ch if sc >= MATCH else "?", sc))
        # word spaces, decided once the letters are known: narrow letters (1 I /) carry wide side bearings
        NARROW = "1I/:.("
        for k, (x0, x1, ch, sc) in enumerate(got):
            if k:
                gap = x0 - got[k - 1][1]
                thr = 0.3 * H if len(gaps) < 3 else max(0.3 * H, mg + 0.25 * H)
                thr += 0.18 * H * ((ch in NARROW) + (got[k - 1][2] in NARROW))
                if gap > thr: chars.append(" ")
            chars.append(ch); scores.append(sc)
        mean = sum(scores) / len(scores)
        return (mean, th, "".join(chars), scores, bms, fr, H)

def main():
    if sys.argv[1] == "--label":
        learn, dpath, chars = sys.argv[2], sys.argv[3], sys.argv[4]
        L = json.load(open(learn)); Dj = json.load(open(dpath)) if __import__("os").path.exists(dpath) else {"glyphs": []}
        assert len(chars) == len(L["clusters"]), f"{len(chars)} chars for {len(L['clusters'])} clusters"
        for ch, cl in zip(chars, L["clusters"]):
            if ch == "~": continue
            Dj["glyphs"].append({"char": ch, "bitmap": cl["bitmap"], "feat": cl["feat"]})
        json.dump(Dj, open(dpath, "w")); print(f"{dpath}: {len(Dj['glyphs'])} prototypes"); return
    pdf, pi, out = sys.argv[1], int(sys.argv[2]), sys.argv[3]
    arg = lambda k, d=None: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else d
    fills = {tuple(float(x) for x in f.split(",")) for f in arg("--fills", "0,0,0;0.18,0.18,0.18").split(";")}
    D = []
    import os
    dpath_ = arg("--dict", os.path.join(os.path.dirname(os.path.abspath(__file__)), "glyph_dict.json"))   # beside this script
    if not os.path.exists(dpath_): sys.exit(f"glyph dictionary {dpath_} not found")   # (Richman: a silent miss read nothing)
    D = [(g["char"], np.array(g["bitmap"], dtype=bool), g["feat"]) for g in json.load(open(dpath_))["glyphs"]]
    S, AX, AY, BX, BY = map(float, arg("--to-ref", "1,0,0,0,0").split(","))
    ref = lambda p: (AX + S * (p[0] - BX), AY + S * (p[1] - BY))
    page = fitz.open(pdf)[pi]
    G = load_glyphs(page, fills)
    lines = group_lines(G, D)
    res, unknown = [], []
    for ids in lines:
        mean, th, text, scores, bms, fr, H = read_line(G, ids, D)
        # readable angle in drawing sense (y up): page angle th (y down) -> -th
        ang = (-math.degrees(th)) % 360
        P = [G[i]["c"] for i in ids]
        c = (sum(p[0] for p in P) / len(P), sum(p[1] for p in P) / len(P))
        letters, k_, sp = [], 0, False            # per letter: char, page position, reference position, space before
        for ch in text:
            if ch == " ": sp = True; continue
            gi = fr[k_][3]; gc = G[gi]["c"]; k_ += 1
            letters.append([ch, round(gc[0], 3), round(gc[1], 3), [round(v, 3) for v in ref(gc)], sp]); sp = False
        res.append({"text": text, "score": round(min(scores), 3), "mean": round(mean, 3), "c": [round(v, 3) for v in c],
                    "letters": letters,
                    "c_ref": [round(v, 3) for v in ref(c)], "ang": round(ang, 1), "h": round(H, 2),
                    "fill": G[ids[0]]["fill"], "n": len(ids),
                    "bbox": [round(min(G[i]["r"][0] for i in ids), 2), round(min(G[i]["r"][1] for i in ids), 2),
                             round(max(G[i]["r"][2] for i in ids), 2), round(max(G[i]["r"][3] for i in ids), 2)]})
        for (bm, feat), sc, (x0, x1, frame, i, _f) in zip(bms, [s for s, ch in zip(scores, text) if ch != " "], fr):
            # learn from upright lines, or from any line whose reading direction is settled by its other letters
            if sc < float(arg("--learn-below", MATCH)) and len(ids) > 1 and                     ((abs(math.sin(th)) < 0.2 and math.cos(th) > 0) or (D and mean > 0.7)):
                unknown.append((bm, feat, G[i], len(res) - 1))
    # device-name look-alikes the glyph shapes cannot tell apart: there is no CS device, a C before S#### is a G (Hunt GS4802)
    for r_ in res:
        r_["text"] = re.sub(r"\bCS(\d{4})\b", r"GS\1", r_["text"])
    json.dump({"page": pi, "lines": res}, open(out, "w"), indent=1)
    known = sum(1 for r in res if "?" not in r["text"])
    print(f"{len(G)} glyphs in {len(res)} lines; fully read: {known}; unknown glyphs: {sum(r['text'].count('?') for r in res)}")
    if arg("--review"):
        # the eye's job after decoding: check the least certain lines, each crop titled with what was read
        import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
        worst = sorted(res, key=lambda r: r["score"])[:int(arg("--review-n", "48"))]
        cols = 6; rows = math.ceil(len(worst) / cols) or 1
        fig, axs = plt.subplots(rows, cols, figsize=(cols * 3.0, rows * 1.6)); axs = np.atleast_1d(axs).ravel()
        for ax, r in zip(axs, worst):
            x0, y0, x1, y1 = r["bbox"]
            pix = page.get_pixmap(clip=fitz.Rect(x0 - 1.5, y0 - 1.5, x1 + 1.5, y1 + 1.5), matrix=fitz.Matrix(10, 10))
            ax.imshow(np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n))
            ax.set_title(f"{r['text']}  ({r['score']:.2f})", fontsize=8, color="red" if "?" in r["text"] else "black")
        for ax in axs: ax.axis("off")
        plt.tight_layout(); plt.savefig(arg("--review"), dpi=80)
        print(f"review sheet: {len(worst)} least certain lines -> {arg('--review')}")
    if arg("--learn"):
        # cluster the unknown shapes; one prototype per cluster
        cl = []
        for bm, feat, g, li in unknown:
            for c in cl:
                if iou(bm, c["bm"]) > 0.78 and abs(feat[0] - c["feat"][0]) < 0.25 and abs(feat[1] - c["feat"][1]) < 0.25:
                    c["n"] += 1; c["ex"].append((g, li)); break
            else: cl.append({"bm": bm, "feat": feat, "n": 1, "ex": [(g, li)]})
        cl.sort(key=lambda c: -c["n"])
        lj = arg("--learn").rsplit(".", 1)[0] + ".json"
        json.dump({"clusters": [{"n": c["n"], "bitmap": c["bm"].astype(int).tolist(), "feat": [round(v, 3) for v in c["feat"]],
                                 "example_line": res[c["ex"][0][1]]["text"]} for c in cl]}, open(lj, "w"))
        import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
        cols = 10; rows = math.ceil(len(cl) / cols) or 1
        fig, axs = plt.subplots(rows * 2, cols, figsize=(cols * 1.5, rows * 2.6)); axs = np.atleast_2d(axs)
        for k, c in enumerate(cl):
            a1, a2 = axs[2 * (k // cols), k % cols], axs[2 * (k // cols) + 1, k % cols]
            a1.imshow(~c["bm"], cmap="gray"); a1.set_title(f"{k}  x{c['n']}  h{c['feat'][0]:.2f}", fontsize=8)
            g = c["ex"][0][0]; x0, y0, x1, y1 = g["r"]; pad = 4.0
            pix = page.get_pixmap(clip=fitz.Rect(x0 - pad, y0 - pad * 0.5, x1 + pad, y1 + pad * 0.5), matrix=fitz.Matrix(12, 12))
            a2.imshow(np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n))
            a2.add_patch(plt.Rectangle((pad * 12 - 2, pad * 6 - 2), (x1 - x0) * 12 + 4, (y1 - y0) * 12 + 4, fill=False, ec="red", lw=1))
        for ax in axs.ravel(): ax.axis("off")
        plt.tight_layout(); plt.savefig(arg("--learn"), dpi=70)
        print(f"{len(cl)} distinct unknown shapes -> {arg('--learn')} / {lj}")

if __name__ == "__main__":
    main()
