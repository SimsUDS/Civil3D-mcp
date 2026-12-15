"""Street model: the map's gray street edge lines -> one named centreline per street (reference units, y down).

    python streets.py <extract.json> <text.json> <out streets.json> --pdf <pdf> --page <n> --to-ref <s,ax,ay,bx,by> [--review <png>]

1. dedupe   the PDF strokes every street line twice
2. edges    chain the pieces into edge polylines (ends within 0.4, turning < 40 deg); curves stay whole
3. pair     two edge polylines that run side by side 2.5-14 apart over at least half the shorter -> centreline =
            midpoints over the overlap. An edge with no partner stays a single line (private drive, one-sided street)
4. chain    centreline pieces that line up across an intersection (gap <= 16, turning < 25 deg) become one street
5. names    each gray street-name label goes to the nearest street running in its direction (within 12): the name
            is normalised to Ash's form (N LEMON ST., E CHAPMAN AVE.); a street keeps every label the map prints on it
Nothing here knows about cables; roads.py decides where each street is drawn.
"""
import json, math, sys, re, collections, argparse, os


def dist(a, b): return math.hypot(a[0] - b[0], a[1] - b[1])
def unit(a, b):
    L = dist(a, b) or 1e-9; return ((b[0] - a[0]) / L, (b[1] - a[1]) / L)
def plen(P): return sum(dist(a, b) for a, b in zip(P, P[1:]))


def proj(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]; L2 = dx * dx + dy * dy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2))
    f = (a[0] + t * dx, a[1] + t * dy); return dist(p, f), t, f


def poly_proj(p, P):
    best = None; s0 = 0.0
    for i, (a, b) in enumerate(zip(P, P[1:])):
        d, t, f = proj(p, a, b)
        if best is None or d < best[0]: best = (d, i, f, s0 + t * dist(a, b), unit(a, b))
        s0 += dist(a, b)
    return best


def simplify(P, tol):
    if len(P) < 3: return P
    a, b = P[0], P[-1]; L = dist(a, b) or 1e-9; dm, k = 0, 0
    for i in range(1, len(P) - 1):
        d = abs((b[0] - a[0]) * (a[1] - P[i][1]) - (a[0] - P[i][0]) * (b[1] - a[1])) / L
        if d > dm: dm, k = d, i
    if dm <= tol: return [a, b]
    return simplify(P[:k + 1], tol)[:-1] + simplify(P[k:], tol)


def chain(pieces, tol, max_turn):
    """join polylines end to end: ends within tol, turning less than max_turn degrees; longest joins first."""
    ch = [list(p) for p in pieces]
    cosmax = math.cos(math.radians(max_turn))
    while True:
        best = None
        for i in range(len(ch)):
            if ch[i] is None: continue
            for j in range(i + 1, len(ch)):
                if ch[j] is None: continue
                for ei in (0, -1):
                    for ej in (0, -1):
                        g = dist(ch[i][ei], ch[j][ej])
                        if g > tol: continue
                        A = ch[i] if ei == -1 else ch[i][::-1]; B = ch[j] if ej == 0 else ch[j][::-1]
                        u = unit(A[-2], A[-1]); v = unit(B[0], B[1]) if g < 1e-6 else unit(A[-1], B[0])
                        v2 = unit(B[0], B[1])
                        if u[0] * v2[0] + u[1] * v2[1] < cosmax: continue
                        sc = g - 0.01 * (plen(A) + plen(B))
                        if best is None or sc < best[0]: best = (sc, i, j, A, B, g)
        if not best: break
        _, i, j, A, B, g = best
        ch[i] = A + (B[1:] if g < 1e-6 else B); ch[j] = None
    return [c for c in ch if c]


NAME_FIX = [(r"\bAVE$", "AVE."), (r"AV$", " AVE."), (r"\bAV\b", "AVE."), (r"\bST$", "ST."), (r"\bDR$", "DR."), (r"\bPL$", "PL."), (r"\bLN$", "LN."),
            (r"\bWY$", "WAY."), (r"\bCIR\s?([EW])$", r"CIR. \1"), (r"\bCT$", "CT."), (r"\bBLVD$", "BLVD.")]


KNOWN = None


def known_name(s):
    """a street name read one letter wrong, put right from the names seen on every sheet (NEWFLL AV -> NEWELL AV)"""
    global KNOWN
    if KNOWN is None:
        f = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "street_names.json")
        KNOWN = set(json.load(open(f))) if os.path.exists(f) else set()
    if s in KNOWN or len(s) < 7: return s
    hit = [k for k in KNOWN if len(k) == len(s) and sum(x != y for x, y in zip(k, s)) == 1 and k[-3:] == s[-3:]]
    return hit[0] if len(hit) == 1 else s


def norm_name(s):
    s = known_name(s.strip())
    s = re.sub(r"([A-Z])(AV|ST|DR|PL|LN|WY)$", r"\1 \2", s.strip())      # reader joins the suffix: N POMONAAV
    s = re.sub(r"\bCIR([EW])$", r"CIR \1", s)
    for pat, rep in NAME_FIX: s = re.sub(pat, rep, s)
    return re.sub(r"\s+", " ", s).strip()


def pdf_street_segments(pdf, page, to_ref, cloud, margin=12.0):
    """gray (0.75) street strokes straight from the PDF, in ref units, kept within `margin` of the cloud."""
    import pymupdf as fitz
    s, ax, ay, bx, by = map(float, to_ref.split(","))
    R = lambda q: (ax + s * (q[0] - bx), ay + s * (q[1] - by))
    out = {}
    for g in fitz.open(pdf)[page].get_drawings():
        c = g.get("color")
        if not c or g.get("type") != "s" or any(abs(v - 0.75) > 0.02 for v in c): continue
        for it in g["items"]:
            if it[0] == "l": pts = [R(it[1]), R(it[2])]
            elif it[0] == "c": pts = [R(it[1]), R(it[4])]
            else: continue
            a, b = pts
            if dist(a, b) < 0.05: continue
            m = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            if not (in_poly(m, cloud) or edge_d(m, cloud) <= margin): continue
            k = tuple(sorted([(round(a[0], 1), round(a[1], 1)), (round(b[0], 1), round(b[1], 1))]))
            out[k] = (a, b)                               # the PDF strokes every street line twice: dedupe
    return list(out.values())


def in_poly(p, poly):
    c = False; n = len(poly)
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        if (a[1] > p[1]) != (b[1] > p[1]) and p[0] < (b[0] - a[0]) * (p[1] - a[1]) / (b[1] - a[1]) + a[0]: c = not c
    return c


def edge_d(p, poly): return min(proj(p, a, b)[0] for a, b in zip(poly, poly[1:] + poly[:1]))


def build(segs, TXT, maxw=14.0):
    """medial centrelines: every edge sample meets its facing parallel edge locally (edges broken at intersections
    pair piece by piece); the midpoints chain into one centreline per street."""
    grid = collections.defaultdict(list)
    for i, (a, b) in enumerate(segs):
        n = max(1, int(dist(a, b) / 3))
        for k in range(n + 1):
            q = (a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n); grid[(int(q[0] // 8), int(q[1] // 8))].append(i)
    def near(q):
        out = set()
        for dx in (-2, -1, 0, 1, 2):
            for dy in (-2, -1, 0, 1, 2): out.update(grid.get((int(q[0] // 8) + dx, int(q[1] // 8) + dy), ()))
        return out
    mids, paired = [], [0] * len(segs)
    for i, (a, b) in enumerate(segs):
        L = dist(a, b); u = unit(a, b); nrm = (-u[1], u[0]); n = max(1, int(L / 0.8))
        for k in range(n + 1):
            q = (a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n); best = None
            for j in near(q):
                if j == i: continue
                c, d = segs[j]; v = unit(c, d)
                if abs(u[0] * v[0] + u[1] * v[1]) < 0.97: continue
                dd, t, f = proj(q, c, d)
                if not (2.5 <= dd <= maxw) or t in (0.0, 1.0) and dd > 3: continue
                side = (f[0] - q[0]) * nrm[0] + (f[1] - q[1]) * nrm[1]
                if abs(side) < 0.9 * dd: continue                 # the partner faces q across the street
                if best is None or dd < best[0]: best = (dd, f)
            if best:
                paired[i] += 1
                mids.append(((q[0] + best[1][0]) / 2, (q[1] + best[1][1]) / 2, u, best[0]))
    # dedupe midpoints (each street gives them from both edges) and chain them along their direction
    keep = {}
    for m in mids:
        k = (round(m[0] * 2), round(m[1] * 2), round(math.degrees(math.atan2(m[2][1], m[2][0])) % 180 / 10))
        keep.setdefault(k, m)
    M = list(keep.values())
    mg = collections.defaultdict(list)
    for i, m in enumerate(M): mg[(int(m[0] // 2), int(m[1] // 2))].append(i)
    par = list(range(len(M)))
    def fd(i):
        while par[i] != i: par[i] = par[par[i]]; i = par[i]
        return i
    for i, m in enumerate(M):
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for j in mg.get((int(m[0] // 2) + dx, int(m[1] // 2) + dy), ()):
                    if j <= i: continue
                    o = M[j]
                    if dist(m, o) > 1.8 or abs(m[2][0] * o[2][0] + m[2][1] * o[2][1]) < 0.96: continue
                    # along the street, not across it
                    v = unit(m, o) if dist(m, o) > 1e-6 else m[2]
                    if abs(v[0] * m[2][0] + v[1] * m[2][1]) < 0.8 and dist(m, o) > 0.6: continue
                    par[fd(i)] = fd(j)
    comps = collections.defaultdict(list)
    for i in range(len(M)): comps[fd(i)].append(M[i])
    pieces, widths = [], []
    for cm in comps.values():
        if len(cm) < 4: continue
        # trace along the street (nearest neighbour from one end): curves keep their order (E BERKELEY AV)
        pts = [(m[0], m[1]) for m in cm]
        cx = sum(p[0] for p in pts) / len(pts); cy = sum(p[1] for p in pts) / len(pts)
        start = max(pts, key=lambda p: dist(p, (cx, cy)))
        left = set(range(len(pts))); cur = pts.index(start); left.discard(cur); clean = [pts[cur]]
        while left:
            nxt = min(left, key=lambda j: dist(pts[j], clean[-1]))
            if dist(pts[nxt], clean[-1]) > 3.0: break
            left.discard(nxt)
            if dist(pts[nxt], clean[-1]) >= 0.5: clean.append(pts[nxt])
        if plen(clean) < 3: continue
        pieces.append(simplify(clean, 0.35)); widths.append(sorted(m[3] for m in cm)[len(cm) // 2])
    W = {i: w for i, w in enumerate(widths)}
    joined = chain(pieces, 18, 25)
    streets = [{"pts": p, "kind": "street"} for p in joined if plen(p) >= 5]
    for s in streets:
        ws = [W[i] for i, pc in enumerate(pieces) if poly_proj(pc[len(pc) // 2], s["pts"])[0] < 0.6]
        s["width"] = round(sorted(ws)[len(ws) // 2], 2) if ws else 0
    # one street, one centreline: a third edge line (a median, a curb return) pairs twice and gives a second medial
    # beside the first (the corridors touch or overlap). Stretches of a street running parallel with its corridor
    # touching a longer street's corridor go.
    streets.sort(key=lambda s: -plen(s["pts"])); kept = []
    for s in streets:
        P = s["pts"]; runs, cur = [], []
        for a, b in zip(P, P[1:]):
            n = max(1, int(dist(a, b) / 0.5)); u = unit(a, b)
            for k in range(n + (1 if b is P[-1] else 0)):
                m = (a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n); dup = False
                for K in kept:
                    pp = poly_proj(m, K["pts"])
                    if pp and pp[0] <= (K["width"] + s["width"]) / 2 + 0.5 and abs(u[0] * pp[4][0] + u[1] * pp[4][1]) > 0.9: dup = True; break
                if dup:
                    if cur: runs.append(cur); cur = []
                else: cur.append(m)
        if cur: runs.append(cur)
        for r_ in runs:
            if plen(r_) >= 5: kept.append({"pts": simplify(r_, 0.3), "kind": "street", "width": s["width"]})
    streets = kept
    # unpaired edge lines (a drive drawn with one line, a street whose far edge is outside the scope)
    singles = []
    for i, (a, b) in enumerate(segs):
        n = max(1, int(dist(a, b) / 0.8)) + 1
        if paired[i] / n > 0.3: continue
        m = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        if any(poly_proj(m, s["pts"])[0] < min(9.0, s["width"] / 2 + 2.5) for s in streets): continue
        singles.append([a, b])
    singles = [simplify(c, 0.3) for c in chain(singles, 0.5, 40) if plen(c) >= 6]
    # a single edge line that carries on from one EDGE of a two-edged street (the other edge stops, often at the scope)
    # is that street continuing: moved by half the width onto the centreline and chained to it
    left = []
    for c in singles:
        took = False
        for K in streets:
            if K["kind"] != "street" or not K["width"]: continue
            for ke, ki in ((K["pts"][0], K["pts"][1]), (K["pts"][-1], K["pts"][-2])):
                u = unit(ki, ke)                                     # out of the street at this end
                for ce, cf, rev in ((c[0], c[-1], False), (c[-1], c[0], True)):
                    v = unit(ce, cf)
                    if u[0] * v[0] + u[1] * v[1] < 0.95: continue
                    along = (ce[0] - ke[0]) * u[0] + (ce[1] - ke[1]) * u[1]; side = (ce[0] - ke[0]) * -u[1] + (ce[1] - ke[1]) * u[0]
                    if -2 <= along <= 6 and abs(abs(side) - K["width"] / 2) <= 1.0:
                        n_ = (-u[1], u[0]); sh = -side
                        moved = [(p[0] + n_[0] * sh, p[1] + n_[1] * sh) for p in (c[::-1] if rev else c)]
                        if ke is K["pts"][0]: K["pts"] = moved[::-1] + K["pts"]
                        else: K["pts"] = K["pts"] + moved
                        took = True; break
                if took: break
            if took: break
        if not took: left.append(c)
    singles = left
    streets += [{"pts": c, "kind": "single", "width": 0} for c in singles]
    # a street never doubles back: a line that turns more than 100 deg is split there, and pieces cut that way under
    # 15 (45 ft) are map symbols (a break mark, a hatch zigzag), not streets
    out = []
    for st in streets:
        c = st["pts"]; cur = [c[0]]; cutp = False; parts = []
        for i in range(1, len(c)):
            cur.append(c[i])
            if i < len(c) - 1:
                a1, a2 = unit(c[i - 1], c[i]), unit(c[i], c[i + 1])
                if a1[0] * a2[0] + a1[1] * a2[1] < math.cos(math.radians(100)): parts.append(cur); cur = [c[i]]; cutp = True
        parts.append(cur)
        out += [dict(st, pts=q) for q in parts if plen(q) >= (15 if cutp else 0)]
    streets = out
    for k, s in enumerate(streets): s["id"] = f"S{k + 1}"
    # ---- names
    labels = [t for t in TXT if t.get("fill") == [0.18, 0.18, 0.18] and t.get("c_ref") and t["text"].strip()]
    for t in labels:
        a = math.radians(-(t.get("ang") or 0)); tu = (math.cos(a), math.sin(a))
        best = None
        for s in streets:
            pp = poly_proj(tuple(t["c_ref"]), s["pts"])
            if pp is None or pp[0] > 12 or abs(tu[0] * pp[4][0] + tu[1] * pp[4][1]) < 0.9: continue
            sc = pp[0] - (3 if s["kind"] == "street" else 0)
            if best is None or sc < best[0]: best = (sc, s, pp)
        if best:
            s, pp = best[1], best[2]
            s.setdefault("labels", []).append({"text": t["text"].strip(), "name": norm_name(t["text"]), "at": t["c_ref"], "s": round(pp[3], 2)})
    for s in streets:
        nm = [l["name"] for l in s.get("labels", [])]
        if nm: s["name"] = max(nm, key=lambda x: (len(x.split()), len(x), nm.count(x)))
    unnamed = [t["text"] for t in labels if not any(t["text"].strip() == l["text"] for s in streets for l in s.get("labels", []))]
    return {"streets": streets, "unassigned_names": unnamed}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("extract"); ap.add_argument("text"); ap.add_argument("out")
    ap.add_argument("--pdf", required=True); ap.add_argument("--page", type=int, required=True); ap.add_argument("--to-ref", required=True)
    ap.add_argument("--review"); ap.add_argument("--max-width", type=float, default=7.5, help="widest street, page points")
    a = ap.parse_args()
    EX = json.load(open(a.extract))
    segs = pdf_street_segments(a.pdf, a.page, a.to_ref, [tuple(p) for p in EX["cloud"]])
    # a street's two edges are 4-6 page points apart on every sheet; lines 9 and more apart are two lanes side by side
    # (Royer's mobile home park) or parcel lines (Lawrence's south-west corner), never one street
    M = build(segs, json.load(open(a.text))["lines"], a.max_width * float(a.to_ref.split(",")[0]))
    M["cloud"] = EX["cloud"]
    json.dump(M, open(a.out, "w"), indent=1)
    S = M["streets"]
    print(f"{len(S)} streets ({sum(s['kind'] == 'street' for s in S)} paired, {sum(s['kind'] == 'single' for s in S)} single edges), "
          f"named {sum(1 for s in S if s.get('name'))}; unassigned names {M['unassigned_names']}")
    if a.review:
        import pymupdf as fitz
        from PIL import Image, ImageDraw, ImageFont
        pdf, page, tr, png = a.pdf, a.page, a.to_ref, a.review; s_, ax, ay, bx, by = map(float, tr.split(",")); k = 220 / 72
        P = lambda q: ((bx + (q[0] - ax) / s_) * k, (by + (q[1] - ay) / s_) * k)
        pix = fitz.open(pdf)[int(page)].get_pixmap(dpi=220)
        im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        im = Image.blend(im, Image.new("RGB", im.size, (255, 255, 255)), 0.6); d = ImageDraw.Draw(im)
        try: f = ImageFont.truetype("arial.ttf", 14)
        except Exception: f = ImageFont.load_default()
        for st in S:
            col = (200, 110, 0) if st["kind"] == "street" else (0, 120, 220)
            d.line([P(q) for q in st["pts"]], fill=col, width=4)
            m = P(st["pts"][len(st["pts"]) // 2]); d.text((m[0] + 4, m[1] + 4), f"{st['id']} {st.get('name', '')}", fill=(120, 0, 120), font=f)
        cl = [P(q) for q in json.load(open(a.extract))["cloud"]]
        im.crop((int(min(p[0] for p in cl)), int(min(p[1] for p in cl)), int(max(p[0] for p in cl)), int(max(p[1] for p in cl)))).save(png)


if __name__ == "__main__":
    main()
