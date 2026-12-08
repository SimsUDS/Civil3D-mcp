"""Royer A1 test single line traced from the PDF's vector geometry (page 1 of the Ash circuit maps).

Usage: python build_royer_v6.py <out job.json> [<query json of entities to erase first>]

Geometry: node coordinates are PDF points read from page.get_drawings(); they are mapped to the
drawing at S ft per point, so the shape (angles, bends, the Magnolia loop) follows the PDF.
Symbols are fixed-size template blocks COPIED from the template samples.
Labels sit on top of the line; roads are 7 ft off the conductor on the other side.
"""
import json, math, sys, collections

import os as _os
OX, OY = map(float, _os.environ.get("SL_ORIGIN", "24600,14900").split(","))   # drawing-area origin (SL_ORIGIN env: the
                                    # all-sheets build goes at 4600,14900, clear of the template frames and pasted Ash)
PX0, PY0, S = 150.0, 290.0, 3.0     # PDF point origin and feet per PDF point
C1, C2 = "CIRCUIT-1", "CIRCUIT-2"
OH, UG = "SGL-OH3PH", "SGL-UG3PH"
SL, ROADCOLOR = "SingleLine", 157
H, CW, ROAD = 3.2, 2.412, 7.0        # CW: width a character at 3.2 high in Ash's Standard style (labels are copies of it)
DRAW_LAWRENCE = True

cr, copies, edits = [], [], []
INSERTS = []                         # every block placed: (name, x, y, rot, mirror, dyn) -- for the terminal sweep
INS_COPY = []                        # INSERTS index -> its copies index (None: drawn as a create, e.g. TAP)
DEV_OF = {}                          # INSERTS index -> the map device it belongs to (page_part CUR_DEV), for the links
CUR_DEV = None

def T(x, y):                        # PDF point -> local feet
    return ((x - PX0) * S, -(y - PY0) * S)
def P(x, y): return {"x": round(OX + x, 4), "y": round(OY + y, 4)}

def pl(pts, lt=None, layer=C1, color=None, bulges=None):
    d = {"type": "polyline", "layer": layer, "points": [P(*p) for p in pts]}
    if bulges:
        for i, b in bulges.items(): d["points"][i]["bulge"] = b
    if lt: d["linetype"] = lt
    if color is not None: d["colorIndex"] = color
    cr.append(d)

HOP = 5.3333                        # hop chord in feet: a semicircle (bulge 1) 5.33 ft across, hops 1.33 ft apart
                                    # (Kevin's reference polyline B1F at 28105, 17596; was 4.0 from Ash)
def pl_hopped(pts, lt, layer, hops, others):
    """Polyline with a semicircle hop (bulge +/-1, HOP ft across) wherever a PDF hop sits on it.
    hops: [(a, b, apex)] in feet; others: segments of the other conductors, used to centre the hop on the crossing."""
    m = [pts[0]]                       # merge collinear runs so a hop never straddles a leftover vertex
    for k in range(1, len(pts) - 1):
        a, b, c = m[-1], pts[k], pts[k + 1]
        ab, bc = (b[0] - a[0], b[1] - a[1]), (c[0] - b[0], c[1] - b[1])
        la, lb = math.hypot(*ab), math.hypot(*bc)
        if la < 1e-6: continue
        ac = (c[0] - a[0], c[1] - a[1]); lc = math.hypot(*ac)
        if lb > 1e-6 and lc > 1e-6 and abs(ac[0] * ab[1] - ac[1] * ab[0]) / lc < 0.35 and ab[0] * bc[0] + ab[1] * bc[1] > 0:
            continue                   # b lies within 0.35 ft of the straight run a-c
        if lb > 1e-6 and abs(ab[0] * bc[1] - ab[1] * bc[0]) / (la * lb) < 0.05 and ab[0] * bc[0] + ab[1] * bc[1] < 0 \
                and min(la, lb) < 8:
            continue                   # out-and-back spike (a terminal shift left the old corner behind)
        m.append(b)
    pts = m + [pts[-1]]
    out, bul = [pts[0]], {}
    for p, q in zip(pts, pts[1:]):
        L = math.dist(p, q)
        if L < 1e-6: continue
        ux, uy = (q[0] - p[0]) / L, (q[1] - p[1]) / L
        here = []
        for a, b, apex in hops:
            m = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            t = (m[0] - p[0]) * ux + (m[1] - p[1]) * uy
            off = abs((m[0] - p[0]) * uy - (m[1] - p[1]) * ux)
            ca = math.dist(a, b) or 1
            if abs(((b[0] - a[0]) * ux + (b[1] - a[1]) * uy) / ca) < 0.9: continue   # hop belongs to the line parallel to its chord
            if off > 1.5 or not (HOP / 2 < t < L - HOP / 2): continue
            # centre on the crossing conductor if one crosses the chord
            best = None
            for u, v in others:
                dx, dy = v[0] - u[0], v[1] - u[1]; den = ux * dy - uy * dx
                if abs(den) < 1e-9: continue
                tt = ((u[0] - p[0]) * dy - (u[1] - p[1]) * dx) / den
                ss = ((u[0] - p[0]) * uy - (u[1] - p[1]) * ux) / den
                if 0 <= ss <= 1 and abs(tt - t) < math.dist(a, b) / 2 + 1: best = tt; break
            if best is None: continue                                   # nothing to hop over any more
            side = (apex[0] - p[0]) * uy - (apex[1] - p[1]) * ux      # >0: apex right of travel
            here.append((best, 1.0 if side > 0 else -1.0))
        _ok = []
        for t, bg in sorted(here):                   # one hop per crossing, never overlapping (reviewer: hops drawn 2-3 times)
            if _ok and t - _ok[-1][0] < HOP + 1.0: continue
            _ok.append((t, bg))
        for t, bg in _ok:
            out.append((p[0] + ux * (t - HOP / 2), p[1] + uy * (t - HOP / 2))); bul[len(out) - 1] = bg
            out.append((p[0] + ux * (t + HOP / 2), p[1] + uy * (t + HOP / 2)))
        out.append(q)
    if len(out) < 2 or sum(math.dist(out[i], out[i + 1]) for i in range(len(out) - 1)) < 0.5: return
    pl(out, lt, layer=layer, bulges=bul)

def tx(s, cx, cy, rot=0, color=None, layer=SL):
    # a string with an unread letter ("?") is never drawn as if it were read: it goes on NO-PLOT for review
    # (reviewer, page 15: 19 such strings were placed)
    if "?" in s: layer = "NO-PLOT"; color = None
    w = CW * len(s); a = math.radians(rot)
    ux, uy, vx, vy = math.cos(a), math.sin(a), -math.sin(a), math.cos(a)
    d = {"type": "text", "layer": layer, "text": s, "height": H, "rotationDeg": round(rot, 4),
         "position": P(cx - ux * w / 2 - vx * H / 2, cy - uy * w / 2 - vy * H / 2)}
    if color is not None: d["colorIndex"] = color
    cr.append(d)

def readable(ang):
    while ang <= -90: ang += 180
    while ang > 90: ang -= 180
    return ang

def on_line(s, a, b, t=0.5, off=2.7, color=None, flip=False, layer=SL):
    """Label on top of segment a-b. flip=True puts it on the other side of the line. The text always stays readable
    (rotation in (-90, 90]; a vertical run reads bottom-to-top), never upside down (Kevin, 2026-11-25)."""
    ang = readable(math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])))
    r = math.radians(ang); nx, ny = -math.sin(r), math.cos(r)
    if flip and abs(ang) < 80: nx, ny = -nx, -ny   # a vertical run's label always sits LEFT, reading up (Kevin)
    tx(s, a[0] + (b[0] - a[0]) * t + nx * off, a[1] + (b[1] - a[1]) * t + ny * off, ang, color, layer)

# ---- label clearance: text rectangles vs lines already drawn (conductors, vault boxes) and other text
BOX_EDGES = []                       # extra obstacle segments in local feet (vault boxes etc.), filled by the job parts
def text_rect(s, cx, cy, rot, pad=0.6):
    w = CW * len(s) / 2 + pad; h = H / 2 + pad; a = math.radians(rot)
    ux, uy, vx, vy = math.cos(a), math.sin(a), -math.sin(a), math.cos(a)
    return [(cx + sx * w * ux + sy * h * vx, cy + sx * w * uy + sy * h * vy) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
def _seg_x(p, q, r, s):
    def o(a, b, c): return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    return o(p, q, r) * o(p, q, s) < 0 and o(r, s, p) * o(r, s, q) < 0
def _inside(pt, poly):
    sg = [((b[0] - a[0]) * (pt[1] - a[1]) - (b[1] - a[1]) * (pt[0] - a[0])) > 0 for a, b in zip(poly, poly[1:] + poly[:1])]
    return all(sg) or not any(sg)
def _block_outline(name, x, y, rot, dyn):
    """Rough outline of a placed block as obstacle segments + its visual centre (for label clearance)."""
    a = math.radians(rot or 0); ca, sa = math.cos(a), math.sin(a)
    W = lambda lx, ly: (x + lx * ca - ly * sa, y + lx * sa + ly * ca)
    if name == "SGL_BOX":
        d1, d2 = dyn.get("Distance1", 5.8), dyn.get("Distance2", 7.5)
        if d2 > 14: return None, None                       # vault outline: handled by BOX_EDGES
        c = [W(-10, -7.2), W(-10 + d2, -7.2), W(-10 + d2, -7.2 + d1), W(-10, -7.2 + d1)]
    elif name in ("SGL_PH", "SGL_PH_FUSED"):
        L = 16.1 if name == "SGL_PH_FUSED" else 10.5
        c = [W(-0.5, -3.4), W(L + 0.5, -3.4), W(L + 0.5, 3.4), W(-0.5, 3.4)]   # arrow head + a little air
    elif name in ("SGL_PO_WD_JO_IN", "SGL_TRAN_BP"):
        r = 2.6 if name == "SGL_PO_WD_JO_IN" else 4.8
        c = [(x - r, y - r), (x + r, y - r), (x + r, y + r), (x - r, y + r)]
    elif name == "SGL_TRAN_DE":
        c = [W(-4.5, -10.5), W(4.5, -10.5), W(4.5, 12.5), W(-4.5, 12.5)]       # box + the elbow chevrons over its feed
    elif name.startswith("SGL_PMH_PME"):
        c = [W(-3.5, -16.5), W(15.5, -16.5), W(15.5, 4), W(-3.5, 4)] if name != "SGL_PMH_PME_05" else \
            [W(-3, -19.5), W(4, -19.5), W(4, 3), W(-3, 3)]
    elif name == "SGL_TRAN_PM":
        c = [W(-6, -1), W(6, -1), W(6, 14), W(-6, 14)]
    else:
        return None, None
    cen = (sum(p[0] for p in c) / 4, sum(p[1] for p in c) / 4)
    return list(zip(c, c[1:] + c[:1])), cen
def obstacles():
    """Segments (local feet) of everything drawn so far that a label must not sit on: circuit polylines, BOX_EDGES and
    the outlines of the blocks placed so far (transformer elbows, PMEs, boxes, potheads, poles)."""
    o0 = P(0, 0); segs = list(BOX_EDGES)
    for name, x, y, rot, mir, dyn in INSERTS:
        sg, _c = _block_outline(name, x, y, rot, dyn)
        if sg: segs += sg
    for d in cr:
        # cables, and (layout check, 2026-12-01) roads and street lines: a label on a road was 37 of 51 issues
        if d["type"] == "polyline" and (d["layer"].startswith("CIRCUIT") or d.get("colorIndex") == ROADCOLOR or d["layer"] == "MISC"):
            pts = [(p["x"] - o0["x"], p["y"] - o0["y"]) for p in d["points"]]
            segs += list(zip(pts, pts[1:]))
    return segs
def placed_text_rects():
    o0 = P(0, 0); out = []
    for d in cr:
        if d["type"] == "text":
            a = math.radians(d.get("rotationDeg", 0)); w = CW * len(d["text"]); h = d.get("height", H)
            x, y = d["position"]["x"] - o0["x"], d["position"]["y"] - o0["y"]
            cx = x + math.cos(a) * w / 2 - math.sin(a) * h / 2; cy = y + math.sin(a) * w / 2 + math.cos(a) * h / 2
            out.append(text_rect(d["text"], cx, cy, d.get("rotationDeg", 0), pad=0.2))
    return out
def n_hits(rect, segs, rects, host=None):
    n = 0
    for u, v in segs:
        if host and math.dist(u, host[0]) + math.dist(v, host[1]) < 0.05: continue
        if _inside(u, rect) or _inside(v, rect) or any(_seg_x(u, v, a, b) for a, b in zip(rect, rect[1:] + rect[:1])): n += 1
    for r in rects:
        if _quads_overlap(r, rect): n += 1
    return n

def _quads_overlap(r1, r2, eps=0.01):
    """Two convex outlines overlap by more than eps (separating axes). The corner-inside test missed two labels of
    one width set exactly on top of each other (1748173E / 1748175E): every corner sits on the other's edge."""
    for poly in (r1, r2):
        for a, b in zip(poly, poly[1:] + poly[:1]):
            nx, ny = a[1] - b[1], b[0] - a[0]; L = math.hypot(nx, ny)
            if L < 1e-9: continue
            p1 = [(p[0] * nx + p[1] * ny) / L for p in r1]; p2 = [(p[0] * nx + p[1] * ny) / L for p in r2]
            if min(max(p1), max(p2)) - max(min(p1), min(p2)) <= eps: return False
    return True

def offset(pts, d):
    """Offset an open polyline by d (positive = left of travel), mitred."""
    out = []
    for i, p in enumerate(pts):
        ns = []
        for j in (i - 1, i):
            if 0 <= j < len(pts) - 1:
                (x1, y1), (x2, y2) = pts[j], pts[j + 1]
                L = math.hypot(x2 - x1, y2 - y1) or 1
                ns.append((-(y2 - y1) / L, (x2 - x1) / L))
        nx = sum(n[0] for n in ns); ny = sum(n[1] for n in ns)
        L = math.hypot(nx, ny) or 1; nx, ny = nx / L, ny / L
        cosh = max(0.5, nx * ns[0][0] + ny * ns[0][1])
        out.append((p[0] + nx * d / cosh, p[1] + ny * d / cosh))
    return out

def extend(pts, a=0.0, b=0.0):
    """Stretch the first/last segment by a / b feet."""
    pts = list(pts)
    def ext(p, q, L):
        dx, dy = p[0] - q[0], p[1] - q[1]; n = math.hypot(dx, dy) or 1
        return (p[0] + dx / n * L, p[1] + dy / n * L)
    if a: pts[0] = ext(pts[0], pts[1], a)
    if b: pts[-1] = ext(pts[-1], pts[-2], b)
    return pts

def road(cond_pts, side, name=None, seg=0, t=0.5, a=0.0, b=0.0):
    """Road 7 ft off a conductor run; side +1 = left of travel, -1 = right, "auto" = the side the PDF street is on
    (taken from the PDF street lines this road replaces). Name sits on top of the road."""
    if side == "auto":
        side = street_side(cond_pts)
    r = extend(offset(cond_pts, side * ROAD), a, b)
    ROADS.append(r)
    pl(r, layer=SL, color=ROADCOLOR)
    if name:
        on_line(name, r[seg], r[seg + 1], t=t, color=ROADCOLOR)

SF = json.load(open(r"C:/civ3dmcp/jobs/Singleline/RoyerTest/p1_streets_final.json"))
ROADS = []

def nearest_on(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]; L = dx * dx + dy * dy
    t = 0 if L == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L))
    return (a[0] + t * dx, a[1] + t * dy)

def street_side(path):
    """+1 / -1: which side of `path` the replaced (dropped) PDF street lines lie on."""
    tot = 0.0
    for a, b in SF["dropped"]:
        m = T((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        best = None
        for p, q in zip(path, path[1:]):
            n = nearest_on(m, p, q); d = math.dist(m, n)
            if best is None or d < best[0]: best = (d, p, q)
        if best and best[0] < 30:
            d, p, q = best
            cross = (q[0] - p[0]) * (m[1] - p[1]) - (q[1] - p[1]) * (m[0] - p[0])
            tot += 1 if cross > 0 else -1
    return 1 if tot >= 0 else -1

SRC = {
    "SGL_SUB_SOURCE": "70DB", "SGL_BOX": "708C", "SGL_SW_3W_RAG": "6E07", "SGL_SW_2W_RAM": "6E50", "SGL_TRAN_FUSED": "6C98", "SGL_CAP": "6D36", "SGL_TRAN": "6C93", "SGL_LBE": "6D2B",
    "SGL_PH": "7078", "SGL_PH_FUSED": "707D", "SGL_PO_WD_JO_IN": "6B4B", "SGL_SW_PO_OPEN": "6BF3",
    "SGL_PO_SW": "6BD7", "SGL_SYM_ARR_DC": "6B46", "SGL_TRAN_PM_SW_FUSED": "6D13", "SGL_OH_FI": "6B8C",
    ("SGL_TRAN_DE", "LB-ELBOWS-ON"): "6D09", ("SGL_TRAN_DE", "LB-ELBOWS-OFF"): "7889",
    "SGL_SW_4W_RAG": "6E16", "SGL_SW_3W_RAM": "6E5D", "SGL_SW_4W_RAM": "6E6C", "SGL_SW_5W_RAM": "6E7D", "SGL_SW_5W_RAG": "6E27", "SGL_JBAR_4W": "7011", "SGL_JBAR_3W": "700C",
    "SGL_SW_3W": "6F93", "SGL_BURD_SW_FUSED": "6F89", "SGL_PMH_PME_05": "6D83", "SGL_TRAN_BP": "6C9D",
    "SGL_CG": "70E5", "SGL_PMH_PME_06": "6D8E", "SGL_PMH_PME_09": "6DA6", ("SGL_PMH_PME_01", "LB-ELBOWS-RIGHT"): "79EF",
    "SGL_PMH_PME_01": "6D58", "SGL_SUB_CUST_PP": "70EA", "SGL_FERRO": "70F6", "SGL_BLF": "6B6F", "SGL_PRI_MTR": "70AB",
    ("SGL_TRAN_PM", "LB-ELBOWS-OFF"): "77AC", "SGL_TRAN_PM": "6CE6", "SGL_TRAN_PM_1PH_DEDF_NFUSED": "6CA2", "SGL_SYS_PAR": "710A", "SGL_SIG_CRI": "7105", "SGL_SW_CL_POLE": "6BEE", "SGL_CAPBANK": "6B50",
}
TPL = {e["handle"]: e for e in json.load(open(r"C:/civ3dmcp/jobs/Singleline/_analysis/template_v2.json"))["entities"]}

POLES_ON_SWITCH = set()
def ins(name, x, y, rot=0.0, layer=SL, attrs=None, dyn=None, mirror=False):
    """mirror=True flips the block about the vertical through its insertion (Ash: x-scale -40), e.g. an FI pennant
    that points left; the copy keeps attribute text readable (MIRRTEXT 0)."""
    vis = (dyn or {}).get("Visibility1")
    h = SRC.get((name, vis)) or SRC.get(name)
    if h is None:                                    # any block the template holds (copied, like the others)
        h = next((k for k, e in TPL.items() if e.get("blockName") == name), None)
        if h is None: raise KeyError(f"{name}: not in the template drawing")
        SRC[name] = h
    s = TPL[h]; assert s["blockName"] == name
    cid = f"b{len(copies)}"; t = P(x, y)
    copies.append({"id": cid, "handles": [h], "dx": round(t["x"] - s["position"]["x"], 4), "dy": round(t["y"] - s["position"]["y"], 4)})
    if mirror: copies[-1]["mirrorX"] = t["x"]
    INSERTS.append((name, x, y, rot, mirror, dyn or {})); INS_COPY.append(len(copies) - 1)
    if globals().get("CUR_DEV"): DEV_OF[len(INSERTS) - 1] = CUR_DEV
    if attrs and attrs.get("POLE_NUMBER"): POLES_ON_SWITCH.add(attrs["POLE_NUMBER"])   # shown by the PS/PD circle
    e = {"ref": f"{cid}:{h}"}
    if rot: e["rotationDeg"] = round(rot % 360, 4)
    if layer != s["layer"]: e["layer"] = layer
    if attrs: e["attributes"] = attrs
    if dyn: e["dynamicProperties"] = dyn
    if len(e) > 1: edits.append(e)

def box(p, rot=0.0, d1=5.8, d2=7.5):
    """Centre an SGL_BOX (grows from local (-10,-7.2); D2 width, D1 height) on p, rotated."""
    cx, cy = -10 + d2 / 2, -7.2 + d1 / 2; a = math.radians(rot)
    ins("SGL_BOX", p[0] - (cx * math.cos(a) - cy * math.sin(a)), p[1] - (cx * math.sin(a) + cy * math.cos(a)),
        rot=rot, dyn={"Distance1": d1, "Distance2": d2})

def pothead(tip, ang_to_tip, fused=False):
    """Pothead with its tip (UG side) at `tip`, pointing in direction ang_to_tip (deg). Returns the OH-side point."""
    L = 16.1 if fused else 10.5
    _sn = round(ang_to_tip / 90.0) * 90.0                 # square to the grid within 15 deg (reviewer: r169-r187 potheads)
    if abs(((ang_to_tip - _sn) + 180) % 360 - 180) < 15: ang_to_tip = _sn
    a = math.radians(ang_to_tip)
    ins_pt = (tip[0] - L * math.cos(a), tip[1] - L * math.sin(a))
    ins("SGL_PH_FUSED" if fused else "SGL_PH", *ins_pt, rot=ang_to_tip)
    return ins_pt

def above(s, p, dy=7.0): tx(s, p[0], p[1] + dy)
def pole(p, num): ins("SGL_PO_WD_JO_IN", *p); above(num, p)

# =========================================================== substation and gear switch V5524638 / GS4801
sub = T(163.9, 309.0)
ins("SGL_SUB_SOURCE", *sub)
tx("FULLERTON", sub[0] + 20.0, sub[1] + 2.6); tx("SUB", sub[0] + 20.0, sub[1] - 2.6)   # beside the sub, clear of the feeders coming in above it
w2x = T(189.75, 0)[0]; wy = T(0, 314.2)[1]
sw = (w2x - 7.48, wy)                            # RAG ways at +3.7 / +7.48 / +11.26 (exact, measured in Ash)
ins("SGL_BOX", sw[0] - 8.6, sw[1] - 4.8, dyn={"Distance1": 33.6, "Distance2": 39.7})
ins("SGL_SW_3W_RAG", *sw, dyn={"Angle": 0, "Angle2": 0, "Angle3": 0})
ins("SGL_TRAN_FUSED", sw[0] + 3.7, sw[1], rot=270)
tx("V5524638", sw[0] + 1.2, sw[1] + 25.5); tx("GS4801", sw[0] + 7.48, sw[1] + 19.0)   # centred over the ways ("1 2 3"), clear above them
w2, w3 = sw[0] + 7.48, sw[0] + 11.26
hop_y = T(0, 326.7)[1]
# sub cable: way 3 down, west over way 2 (polyline hop, as in Ash), to the sub
pl([(w3, wy), (w3, hop_y), (w2 + 2, hop_y), (w2 - 2, hop_y), (sub[0], hop_y), (sub[0], sub[1] - 4.8)], UG, bulges={2: 1.0})
on_line("1000 CLP", (sub[0], hop_y), (w2 - 2, hop_y))
# way 2 down to riser 1748173E, OH to pole 1748175E
pole_n = T(200.7, 333.8)
oh_pt = pothead((w2, hop_y - 9), 90)
pl([(w2, wy), (w2, hop_y - 9)], UG)
tx("1748173E", w2 - 14, oh_pt[1] + 4)
pl([oh_pt, (w2, pole_n[1]), pole_n], OH)

# =========================================================== trunk down S Lemon St
J1 = T(200.6, 369.7)
trunk = [pole_n, J1] + [T(*q) for q in [(201.1, 447.6), (201.8, 492.3), (202.9, 518.9), (204.0, 541.1),
                                        (204.8, 573.8), (205.8, 607.1), (206.1, 636.4), (206.1, 642.8)]]
pl(trunk, OH)
pole(pole_n, "1748175E")
on_line("336 A", pole_n, J1, flip=True)
on_line("653 A", trunk[3], trunk[4], flip=True)
on_line("653 A", trunk[7], trunk[8], flip=True)
road(trunk, -1, "S LEMON ST.", seg=2, a=25, b=95)       # west side (right of southbound travel)

# FI00417 (east, pointing at the trunk) and riser 4008195E
fi_y = T(0, 640.8)[1]
ins("SGL_OH_FI", trunk[-1][0] + 1.5, fi_y + 18, attrs={"STRUCTURE_NUMBER": "", "FI_NUMBER": "FI00417", "CURRENT_RATING": "ADAPTABLE"})
ph_tip = T(206.1, 650.1)
pothead(ph_tip, -90)
tx("4008195E", ph_tip[0] + 14, ph_tip[1] + 3)
box_v36 = T(205.8, 660.2); corner = T(206.0, 674.7); box_v35 = T(251.5, 675.1)
ph2_tip = T(273.8, 674.4)
pl([ph_tip, (ph_tip[0], box_v36[1]), (ph_tip[0], corner[1]), (box_v35[0], corner[1]), (ph2_tip[0], corner[1])], UG)
box((ph_tip[0], box_v36[1])); tx("V5633636", ph_tip[0] + 14, box_v36[1])
box((box_v35[0], corner[1])); above("V5633635", (box_v35[0], corner[1]), dy=-7.0)   # below: E Orangethorpe road runs above
on_line("1000 JCN", (ph_tip[0], box_v36[1] - 3), (ph_tip[0], ph_tip[1]))
on_line("1000 JCN", (ph_tip[0], corner[1]), (box_v35[0], corner[1]))
on_line("1000 JCN", (box_v35[0], corner[1]), (ph2_tip[0], corner[1]))
oh2 = pothead((ph2_tip[0], corner[1]), 180)
above("4126229E", (oh2[0] + 6, corner[1]), dy=-7.0)   # below: the road is on the north side
east_end = T(539.7, 674.4)
orange = [oh2, (east_end[0], corner[1])]
pl(orange, OH)
on_line("336 A", orange[0], orange[1], t=0.15); on_line("336 A", orange[0], orange[1], t=0.75)
ins("SGL_SYM_ARR_DC", east_end[0], corner[1], layer=C1)          # leaves the cloud
road([(ph_tip[0], corner[1]), (east_end[0] + 31, corner[1])], +1, "E ORANGETHORPE AVE.", t=0.45, a=20, b=10)   # north: the PDF street's side (Kevin, 2026-11-25)
EDGE_BANDS = [(ROADS[-1], +1, 45.0)]   # this road replaces the PDF edge lines up to 45 ft on its north side

# =========================================================== east along Valencia
val = [J1] + [T(*q) for q in [(227.45, 369.35), (255.25, 368.35), (277.1, 367.6), (316.55, 365.35),
                              (342.85, 364.35), (381.85, 364.15), (406.6, 364.0), (430.2, 363.7)]]
pl(val, OH)
for q, n in zip([val[1], val[2], val[4], val[5], val[6]], ["4783001E", "923665E", "2286148E", "2286247E", "2286245E"]):
    pole(q, n)
on_line("336 A", val[3], val[4], t=0.4)
# no offset road here: the run sits between Patterson Wy and Valencia Dr, both drawn from the PDF below

# =========================================================== north on Lawrence to PS 0906 and the Lawrence tie
J2 = val[3]
ps_pt = T(278.1, 301.0)
law_ang = math.degrees(math.atan2(ps_pt[1] - J2[1], ps_pt[0] - J2[0]))
ua = (math.cos(math.radians(law_ang)), math.sin(math.radians(law_ang)))
pl([J2, (ps_pt[0] - ua[0] * 8, ps_pt[1] - ua[1] * 8)], OH)
ins("SGL_SW_PO_OPEN", *ps_pt, rot=law_ang)
_u = (math.cos(math.radians(law_ang)), math.sin(math.radians(law_ang))); _n = (-_u[1], _u[0])
_pdf = T(264.1, 303.6); _sd = 1 if (_pdf[0] - ps_pt[0]) * _n[0] + (_pdf[1] - ps_pt[1]) * _n[1] > 0 else -1
ins("SGL_PO_SW", ps_pt[0] + _n[0] * 13.0 * _sd, ps_pt[1] + _n[1] * 13.0 * _sd,          # 13 ft beside the switch (Ash)
    attrs={"DEVICE_NUMBER": "0906", "POLE_NUMBER": "2029249E"}, dyn={"Visibility1": "PS"})
# Lawrence is drawn now, so no tie arrow here: Lawrence's own line continues north from the switch.
if not DRAW_LAWRENCE:
    ins("SGL_SYM_ARR_DC", ps_pt[0] + ua[0] * 8, ps_pt[1] + ua[1] * 8, rot=law_ang, layer=C2)
    tx("LAWRENCE", ps_pt[0] + 22, ps_pt[1] + 24); tx("FULLERTON", ps_pt[0] + 22, ps_pt[1] + 18.5)
road([J2, ps_pt], -1, "S LAWRENCE AVE.", t=0.45, a=-7, b=-14)

# =========================================================== 1956133E riser and the 1/0 JCN loop
tip1 = T(406.6, 371.5)
pothead(tip1, -90)
above("1956133E", val[7])
b166 = T(393.25, 384.7); b165 = T(444.2, 385.0)
runA = [tip1, T(406.6, 377.3), T(393.4, 377.3), b166, T(413.6, 385.3), b165]
runB = [b165, T(451.5, 384.6), T(456.2, 391.7), T(462.5, 402.0), T(465.1, 406.7), T(468.3, 412.9),
        T(453.9, 412.9), T(453.9, 423.2)]
p377 = T(463.95, 423.2)                       # P5445377 A/B bar
A = (p377[0] - 3.9, p377[1]); B = (p377[0] + 3.9, p377[1])
runB.append(A)
b164 = T(477.25, 450.75); b163 = T(432.75, 527.2); b162 = T(491.15, 478.5)
runC = [B, T(475.6, 429.2), T(477.8, 435.6), T(479.6, 440.6), T(481.4, 447.2), b164]
runD = [b164, T(472.5, 456.2), T(463.5, 465.3), T(455.3, 473.4), T(451.6, 479.0), T(446.3, 486.8),
        T(437.8, 492.4), T(431.8, 493.3), (T(431.8, 0)[0], b163[1])]
runE = [(T(431.8, 0)[0], b163[1]), (T(434.9, 0)[0], b163[1]), T(434.8, 520.1), T(437.9, 518.6), T(440.5, 513.8),
        T(443.3, 511.5), T(447.9, 508.8), T(454.6, 507.5), T(464.1, 507.3), T(466.7, 506.7), T(472.3, 502.1),
        T(474.9, 496.3), T(478.4, 491.8), T(483.0, 486.6), b162]
feed161 = T(492.7, 499.2)
runF = [b162, T(495.7, 482.0), T(496.3, 484.0), T(496.3, 494.9), T(492.7, 494.9), feed161]
for r in (runA + runB[1:], runC + runD[1:] + runE[1:] + runF[1:]):
    pl(r, UG)
box(b166); tx("X5640166", b166[0] - 16, b166[1] + 6)
box(b165); above("X5640165", b165)
ins("SGL_TRAN_PM_SW_FUSED", *p377, dyn={"Angle2": math.pi, "Visibility1": "LB-ELBOWS-ALL"})
above("P5445377", (p377[0] + 4, p377[1]), 11)
box(b164, 45); tx("X5640164", b164[0] - 18, b164[1] - 3)
box(b163); tx("X5640163", b163[0] + 17, b163[1] - 2)
box(b162, 45); above("X5640162", b162, 8)
ins("SGL_TRAN_DE", feed161[0], feed161[1] - 6, dyn={"Visibility1": "LB-ELBOWS-ON"})
tx("P5640161", feed161[0] - 17, feed161[1] - 14)
on_line("1/0 JCN", runA[2], runA[3], flip=True)
on_line("1/0 JCN", b166, runA[4], t=0.6)
on_line("1/0 JCN", runA[4], b165, t=0.5)
on_line("1/0 JCN", runB[5], runB[6], t=0.5)
on_line("1/0 JCN", runB[2], runB[3])
on_line("1/0 JCN", runC[2], runC[3], flip=True)
on_line("1/0 JCN", runD[2], runD[3])
on_line("1/0 JCN", runD[7], runD[8], flip=True)
on_line("1/0 JCN", runE[6], runE[8])
on_line("1/0 JCN", runE[11], runE[13])
on_line("1/0 JCN", runF[2], runF[3], flip=True)
# Roads follow the street, not the cable's jogs (the P5445377 detour and the U at X5640163 are skipped)
magnolia = [b166, runA[4], b165] + runB[1:5] + runC[1:5] + [b164] + runD[1:7]
road(magnolia, "auto", "MAGNOLIA VIA.", seg=0, t=0.55, a=14)
road(runE[2:10], "auto", "N LEMON VIA.", seg=5, t=0.5, a=8)
road(runE[9:], "auto", "CHERRY VIA.", seg=2, t=0.5, b=8)

# =========================================================== 441034E fused riser to P5092800
tip2 = T(430.2, 371.9)
pothead(tip2, -90, fused=True)
above("441034E", val[8])
feed92 = T(437.5, 371.9)
pl([tip2, (tip2[0], feed92[1]), (feed92[0], feed92[1])], UG)
ins("SGL_TRAN_DE", feed92[0] + 6, feed92[1], rot=90, dyn={"Visibility1": "LB-ELBOWS-OFF"})
above("P5092800", (feed92[0] + 10, feed92[1]), 8)

# =========================================================== streets and railroad from the PDF (inside the cloud)
# p1_streets_final.json: PDF street lines clipped to the red cloud, minus the ones the 7 ft conductor roads replace,
# plus street-name positions snapped to their street (names read off the map).
# Cross streets that ended on a replaced street get their end snapped onto the nearest 7 ft road.
dangling = {(ci, end) for ci, end in SF["dangling"]}
# A street end hangs when it touches no other drawn street and sits on a dropped (replaced) PDF street; it is carried
# along its own direction onto the road that replaced that street (Kevin 2026-11-25, E Orangethorpe moved north: ends
# on the far edge were left 20-30 ft short, and nearest-point snapping made diagonals).
_DROP_T = [(T(*a), T(*b)) for a, b in SF["dropped"]]
_ST_T = [[T(*q) for q in ch] for ch in SF["streets"]]
# street pieces running along a replacing road inside its edge band are the replaced street's own edge lines: cut them
# out (the polylines split there) and remember the cut ends, which then hang and are carried onto the road
def _ang(a, b): return math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 180
def _dang(a, b):
    d = abs(a - b); return min(d, 180 - d)
def _in_band(a, b):
    for r, sd_, w in EDGE_BANDS:
        for u, v in zip(r, r[1:]):
            L = math.dist(u, v)
            if L < 1 or _dang(_ang(a, b), _ang(u, v)) > 8: continue
            ux, uy = (v[0] - u[0]) / L, (v[1] - u[1]) / L
            m = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            t = (m[0] - u[0]) * ux + (m[1] - u[1]) * uy; off = ((m[0] - u[0]) * -uy + (m[1] - u[1]) * ux) * sd_
            if -1 < t < L + 1 and 0 < off < w: return True
    return False
_cut, CUT_ENDS = [], []
for pts in _ST_T:
    run = [pts[0]]
    for a, b in zip(pts, pts[1:]):
        if math.dist(a, b) > 0.5 and _in_band(a, b):
            if len(run) > 1: _cut.append(run)
            CUT_ENDS += [a, b]; run = [b]
        else: run.append(b)
    if len(run) > 1: _cut.append(run)
_ST_T = _cut
_DROP_T += [(CUT_ENDS[i], CUT_ENDS[i + 1]) for i in range(0, len(CUT_ENDS), 2)]
def _on_any(p, segs, tol):
    return any(math.dist(p, nearest_on(p, a, b)) < tol for a, b in segs)
def _ray_hit(p, d, maxd=45):
    best = None
    for r in ROADS:
        for a, b in zip(r, r[1:]):
            ex, ey = b[0] - a[0], b[1] - a[1]; den = d[0] * ey - d[1] * ex
            if abs(den) < 1e-9: continue
            t = ((a[0] - p[0]) * ey - (a[1] - p[1]) * ex) / den; u = ((a[0] - p[0]) * d[1] - (a[1] - p[1]) * d[0]) / den
            if -0.5 < t < maxd and -0.01 <= u <= 1.01 and (best is None or abs(t) < abs(best[0])): best = (t, (p[0] + d[0] * t, p[1] + d[1] * t))
    return best
_others = lambda ci: [(a, b) for cj, o in enumerate(_ST_T) if cj != ci for a, b in zip(o, o[1:])]
for ci, pts in enumerate(_ST_T):
    pts = list(pts); oth = None
    for i in (0, -1):
        q = pts[i]; nb = next((x for x in (pts[1:] if i == 0 else pts[-2::-1]) if math.dist(x, q) > 1), None)
        if nb is None or not _on_any(q, _DROP_T, 1.0): continue
        if oth is None: oth = _others(ci)
        if any(_on_any(q, list(zip(r, r[1:])), 0.5) for r in ROADS): continue   # already on a road
        # (no "touches another street" test: the out-and-back PDF polylines split into twins that touch each other)
        L = math.dist(q, nb); d = ((q[0] - nb[0]) / L, (q[1] - nb[1]) / L)
        h = _ray_hit(q, d) or _ray_hit(q, (-d[0], -d[1]), 12)
        if h: pts[i] = h[1]
        else:
            best = min(((math.dist(q, nearest_on(q, a, b)), nearest_on(q, a, b)) for r in ROADS for a, b in zip(r, r[1:])), default=None)
            if best and best[0] < 30: pts[i] = best[1]
    pl(pts, layer=SL, color=ROADCOLOR)
# Railroads: the PDF's two close rails become ONE centerline with linetype RR (rr_center2.py)
RR = [[T(*q) for q in ch] for ch in SF["rr_center"]]
RR_LABELS = []
for l in SF["labels"]:
    if l["rr"]:
        a, b = T(*l["a"]), T(*l["b"]); RR_LABELS.append((l["name"], (a[0] + (b[0] - a[0]) * l["t"], a[1] + (b[1] - a[1]) * l["t"])))
    else:
        on_line(l["name"], T(*l["a"]), T(*l["b"]), t=l["t"], color=ROADCOLOR)

def rr_detour(ch, boxes):
    """Railroad stretch that runs through a vault box is bowed round it (Ash keeps the RR clear of every vault).
    Goes over the top (clear of the V-number) or under the bottom (clear of tie names), whichever is nearer."""
    for _v, x0, y0, x1, y1, tied in boxes:
        m, ramp = 6.0, 18.0
        cut = [i for i, p in enumerate(ch) if x0 - m <= p[0] <= x1 + m]
        def y_at(x):
            for p, q in zip(ch, ch[1:]):
                if min(p[0], q[0]) <= x <= max(p[0], q[0]) and abs(q[0] - p[0]) > 1e-6:
                    return p[1] + (q[1] - p[1]) * (x - p[0]) / (q[0] - p[0])
        yc = y_at((x0 + x1) / 2)
        if yc is None or not (y0 - 2 < yc < y1 + 6): continue
        y_up, y_dn = y1 + 11.0, y0 - (17.0 if tied else 6.0)
        yd = y_up if abs(y_up - yc) <= abs(yc - y_dn) else y_dn
        xa, xb = x0 - m - ramp, x1 + m + ramp
        ya, yb = y_at(xa), y_at(xb)
        if ya is None or yb is None: continue
        left = [p for p in ch if p[0] < xa]; right = [p for p in ch if p[0] > xb]
        rev = ch[0][0] > ch[-1][0]
        if rev: ch = ch[::-1]; left, right = [p for p in ch if p[0] < xa], [p for p in ch if p[0] > xb]
        ch = left + [(xa, ya), (x0 - m, yd), (x1 + m, yd), (xb, yb)] + right
        if rev: ch = ch[::-1]
    return ch

def draw_rr(boxes=()):
    rr = [rr_detour(ch, boxes) for ch in RR]
    for ch in rr:
        pl(ch, lt="RR", layer="MISC")
    for name, p in RR_LABELS:
        _, u, v = min(((math.dist(p, nearest_on(p, u, v)), u, v) for ch in rr for u, v in zip(ch, ch[1:]) if math.dist(u, v) > 3),
                      key=lambda z: z[0])
        L2 = (u[0] - v[0]) ** 2 + (u[1] - v[1]) ** 2
        t = max(0.1, min(0.9, ((p[0] - u[0]) * (v[0] - u[0]) + (p[1] - u[1]) * (v[1] - u[1])) / L2))
        on_line(name, u, v, t=t, off=6.5, layer="MISC")

# =========================================================== Lawrence (page 10) and its streets
if DRAW_LAWRENCE:
    exec(open(r"C:/civ3dmcp/jobs/Singleline/RoyerTest/lawrence_part.py").read())
    P1ALL = json.load(open(r"C:/civ3dmcp/jobs/Singleline/_analysis/p1_streets_clipped.json"))["streets"]
    grid1 = {}
    for a, b in P1ALL:
        for t in (0, 0.5, 1):
            q = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
            grid1.setdefault((int(q[0] // 3), int(q[1] // 3)), []).append((a, b))
    def on_p1(a, b):
        m = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for u, v in grid1.get((int(m[0] // 3) + dx, int(m[1] // 3) + dy), []):
                    if math.dist(m, nearest_on(m, u, v)) < 1.0: return True
        return False
    dropped_ends = [p for si, (a, b) in enumerate(LW["streets"]) if si in LDROP for p in (a, b)]
    # test the pieces in ~5 ft lengths (1.7 pt): a piece only partly covered by Royer's sheet keeps its uncovered
    # part (S Lemon south of E Santa Fe lost 30 ft when the whole piece went with its midpoint)
    new = []; L_CUT = []
    for si, (a, b) in enumerate(LW["streets"]):
        if si in LDROP or math.dist(a, b) <= 0.3: continue
        n_ = max(1, int(math.dist(a, b) / 1.7))
        for i_ in range(n_):
            p_ = (a[0] + (b[0] - a[0]) * i_ / n_, a[1] + (b[1] - a[1]) * i_ / n_)
            q_ = (a[0] + (b[0] - a[0]) * (i_ + 1) / n_, a[1] + (b[1] - a[1]) * (i_ + 1) / n_)
            if not on_p1(p_, q_):
                if _in_band(T(*p_), T(*q_)): L_CUT.extend([T(*p_), T(*q_)]); continue   # an edge of a street a Royer road replaced
                new.append((tuple(p_) if i_ else tuple(a), tuple(q_) if i_ + 1 < n_ else tuple(b)))
    def snap_end(q):                       # a street end that met a replaced street -> onto the nearest 7 ft road
        f = T(*q)
        if any(math.dist(f, c_) < 1.0 for c_ in L_CUT):     # met a cut edge line: carry it along itself onto the road
            return f                                          # (done after chaining, where its direction is known)
        cand = [nearest_on(f, u, v) for r in ROADS_L for u, v in zip(r, r[1:])]
        n = min(cand, key=lambda z: math.dist(z, f), default=None)
        if n is None: return f
        if any(math.dist(q, d) < 1.0 for d in dropped_ends): return n if math.dist(n, f) < 30 else f
        return n if math.dist(n, f) < 12 else f   # T-junction onto a replaced street's edge (E Glenwood -> Berkeley)
    # chain end-to-end pieces into polylines
    def kq(p): return (round(p[0] * 2), round(p[1] * 2))
    ends = {}
    for i, (a, b) in enumerate(new):
        ends.setdefault(kq(a), []).append(i); ends.setdefault(kq(b), []).append(i)
    used = [False] * len(new)
    for i in range(len(new)):
        if used[i]: continue
        used[i] = True; ch = [new[i][0], new[i][1]]
        for fwd in (True, False):
            while True:
                tip = ch[-1] if fwd else ch[0]
                nxt = [j for j in ends.get(kq(tip), []) if not used[j]]
                if not nxt: break
                j = nxt[0]; used[j] = True; a, b = new[j]
                o = b if kq(a) == kq(tip) else a
                ch.append(o) if fwd else ch.insert(0, o)
        pts = [T(*q) for q in ch]; pts[0] = snap_end(ch[0]); pts[-1] = snap_end(ch[-1])
        for i_ in (0, -1):
            q_ = pts[i_]
            if not (any(math.dist(q_, c_) < 1.0 for c_ in L_CUT) or _on_any(q_, _DROP_T, 1.0)): continue
            nb_ = next((x for x in (pts[1:] if i_ == 0 else pts[-2::-1]) if math.dist(x, q_) > 1), None)
            if nb_ is None: continue
            L_ = math.dist(q_, nb_); d_ = ((q_[0] - nb_[0]) / L_, (q_[1] - nb_[1]) / L_)
            h_ = _ray_hit(q_, d_) or _ray_hit(q_, (-d_[0], -d_[1]), 12)
            if h_: pts[i_] = h_[1]
        k_ = 1
        while k_ < len(pts) - 1:                     # drop the 5 ft test-piece joints that sit on a straight line
            a_, b_, c_ = pts[k_ - 1], pts[k_], pts[k_ + 1]; L_ = math.dist(a_, c_)
            if L_ > 1e-6 and abs((c_[0] - a_[0]) * (b_[1] - a_[1]) - (c_[1] - a_[1]) * (b_[0] - a_[0])) / L_ < 0.15                     and (b_[0] - a_[0]) * (c_[0] - b_[0]) + (b_[1] - a_[1]) * (c_[1] - b_[1]) > 0: pts.pop(k_)
            else: k_ += 1
        pl(pts, layer=SL, color=ROADCOLOR)

# =========================================================== Richman (page 4): the generic, map-driven page part
if DRAW_LAWRENCE and "--no-richman" not in sys.argv:
    PAGE = {"name": "Richman", "extract": r"C:/civ3dmcp/jobs/Singleline/_analysis/p4_extract.json",
            "text": r"C:/civ3dmcp/jobs/Singleline/_analysis/p4_text.json",
            "inventory": r"C:/civ3dmcp/jobs/Singleline/_analysis/p4_inventory.json",
            "layer": "CIRCUIT-5",                                   # Ash: Richman 4KV is CIRCUIT-5
            "ties": {"HARVARD": "CIRCUIT-11", "WEALTH": "CIRCUIT-12", "ASH": "CIRCUIT-1"}}   # Ash's tie layers
    exec(open(r"C:/civ3dmcp/jobs/Singleline/RoyerTest/page_part.py").read())

draw_rr(VAULT_BOXES if DRAW_LAWRENCE else ())

# =========================================================== final sweep: every cable end lands on equipment
# Terminals in each block's own frame (measured in Ash, block_study.json). A conductor end that touches nothing (no other
# conductor, no terminal) is pulled onto the nearest FREE terminal within 25 ft, closest pair first; the last straight
# run moves with it so the line stays square. 1-phase BURD/PM dots (SGL_TRAN_BP) take the cable on their 4.8 ft edge.
TERM_LOCAL = {
    "SGL_PH": [(0, 0), (10.5, 0)], "SGL_PH_FUSED": [(0, 0), (16.1, 0)], "SGL_BLF": [(-5, 0), (5, 0)],
    "SGL_SW_CL_POLE": [(-13.5, 0), (13.5, 0)], "SGL_SW_PO_OPEN": [(-8, 0), (8, 0)], "SGL_BURD_SW_FUSED": [(-10, 0)],   # its +10 end carries its own ground SGL_TRAN (BS4066 pulled CIRCUIT-7 onto it)
    "SGL_SW_3W": [(0, 4.8), (-4.8, 0), (4.8, 0)],     # BS circle: T, L, R (block_conventions, BS0184)
    "SGL_PMH_PME_05": [(0, 0), (0, -16.31)], "SGL_PMH_PME_01": [(0, 0), (12, 0)],
    "SGL_PMH_PME_06": [(0, 0), (0, -12), (8, -12)], "SGL_PMH_PME_09": [(0, 0), (8, -12)],
    "SGL_TRAN_PM_1PH_DEDF_NFUSED": [(-5.72, 0.02), (6.28, 0.02)],
    "SGL_TRAN_PM_SW_FUSED": [(-4.1, -0.3), (3.7, -0.3)], "SGL_TRAN_PM_SW_FUSED2": [(-3.55, 0.48), (4.25, 0.48)], "SGL_1PH_2SW_NF_LPM": [(0.2, 5.49), (12.1, 5.49)],   # Ash A/B pads
    "SGL_PO_WD_JO_IN": [(0, 0)],
    "SGL_TRAN": [(0, 0)],              # tap transformer on a short stub (J496 leg 3)
    # switch ways (y = 0, exact Ash x) and junction legs (y = -5.29): cables end on these too
    "SGL_SW_3W_RAG": [(3.7, 0), (7.48, 0), (11.26, 0)], "SGL_SW_4W_RAG": [(3.7, 0), (7.48, 0), (11.26, 0), (15.04, 0)],
    "SGL_SW_3W_RAM": [(0, 0), (3.6, 0), (7.2, 0)], "SGL_SW_4W_RAM": [(0, 0), (3.47, 0), (7.13, 0), (10.6, 0)],
    "SGL_SW_5W_RAM": [(0, 0), (3.81, 0), (7.41, 0), (11.01, 0), (14.61, 0)],
    "SGL_JBAR_3W": [(-0.09, -5.29), (3.91, -5.29), (7.91, -5.29)], "SGL_JBAR_4W": [(-0.07, -5.29), (3.33, -5.29), (7.17, -5.29), (10.59, -5.29)],
    "SGL_TRAN_PM": [(0, 12)],          # 3-phase pad: feed 12 ft along its axis (Ash; P5528419 r90)        # an overhead run ends at its pole (the line passes through poles otherwise)
}
def _terms(owners=False):
    pts, dots, own = [], [], []
    _burd = [(x, y) for name, x, y, *_r in INSERTS if name == "SGL_BURD_SW_FUSED"]
    for ii, (name, x, y, rot, mir, dyn) in enumerate(INSERTS):
        if name == "SGL_TRAN_BP": dots.append((x, y, 4.8)); continue
        # a BS switch's own ground transformer is not a cable terminal (v16: BS4066's pulled CIRCUIT-7's run onto it)
        if name == "SGL_TRAN" and any(abs(math.dist((x, y), b_) - 10.1) < 0.3 for b_ in _burd): continue
        if name == "SGL_SUB_SOURCE": dots.append((x, y, 5.0)); continue      # cables end on the sub circle's edge
        loc = TERM_LOCAL.get(name)
        if name == "SGL_TRAN_DE": loc = [(0, 4.0 if "OFF" in str(dyn.get("Visibility1", "")) else 6.0)]
        if not loc: continue
        a = math.radians(rot or 0)
        for lx, ly in loc:
            lx = -lx if mir else lx
            pts.append((x + lx * math.cos(a) - ly * math.sin(a), y + lx * math.sin(a) + ly * math.cos(a))); own.append(ii)
    return (pts, dots, own) if owners else (pts, dots)
def _segdist(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]; L2 = dx * dx + dy * dy
    t = 0 if L2 == 0 else max(0, min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2))
    return math.dist(p, (a[0] + t * dx, a[1] + t * dy))
def _small_boxes():
    """(centre, inner radius) of every structure box (SGL_BOX up to 14 ft wide; wider ones are vault outlines)"""
    out = []
    for name, x, y, rot, mir, dyn in INSERTS:
        if name != "SGL_BOX": continue
        d1, d2 = dyn.get("Distance1", 5.8), dyn.get("Distance2", 7.5)
        if d2 > 14: continue
        a_ = math.radians(rot or 0)
        out.append(((x + (-10 + d2 / 2) * math.cos(a_) - (-7.2 + d1 / 2) * math.sin(a_),
                     y + (-10 + d2 / 2) * math.sin(a_) + (-7.2 + d1 / 2) * math.cos(a_)), min(d1, d2) / 2 + 0.3))
    return out
JOG_SAVED = []
MOVABLE = ("SGL_TRAN_DE", "SGL_PH", "SGL_PH_FUSED", "SGL_TRAN_FUSED", "SGL_TRAN", "SGL_TRAN_PM",   # BS switches stay: their vault and TRAN are laid out round them (BS6094)
           "SGL_TRAN_PM_1PH_DEDF_NFUSED", "SGL_TRAN_PM_SW_FUSED", "SGL_TRAN_PM_SW_FUSED2", "SGL_1PH_2SW_NF_LPM")
def _shift_owner(t, off, terms, towner, touched, d, lim=2.5):
    """Slide the block owning terminal t by off (< lim ft) when nothing else is wired to its other terminals; blocks
    sitting on those terminals (BS6094's SGL_TRAN) ride along. Updates INSERTS, copies and the terminal list."""
    if not (0.05 < abs(off[0]) + abs(off[1]) < lim) or t not in terms: return False
    ii = towner[terms.index(t)]
    if INSERTS[ii][0] not in MOVABLE: return False
    mine = [k for k, o in enumerate(towner) if o == ii]
    if any(touched(terms[k], d) for k in mine if terms[k] != t): return False
    riders = [jj for jj, r in enumerate(INSERTS) if jj != ii and any(math.dist(r[1:3], terms[k]) < 0.3 for k in mine)]
    for jj in [ii] + riders:
        _c = INS_COPY[jj] if jj < len(INS_COPY) else None
        if _c is not None: copies[_c]["dx"] = round(copies[_c]["dx"] + off[0], 4); copies[_c]["dy"] = round(copies[_c]["dy"] + off[1], 4)
        r = INSERTS[jj]; INSERTS[jj] = (r[0], r[1] + off[0], r[2] + off[1], r[3], r[4], r[5])
    for k in mine: terms[k] = (terms[k][0] + off[0], terms[k][1] + off[1])
    JOG_SAVED.append((INSERTS[ii][0], round(off[0] + off[1], 2), len(riders)))
    return True
import collections as _col_lk
LINK_STAT = _col_lk.Counter()
def sweep_ends(maxd=25.0, tol=0.3):
    o0 = P(0, 0)
    C = [d for d in cr if d["type"] == "polyline" and d["layer"].startswith("CIRCUIT")]
    pts_of = lambda d: [(p["x"] - o0["x"], p["y"] - o0["y"]) for p in d["points"]]
    terms, dots, towner = _terms(owners=True)
    def touched(q, skip=None):
        for d in C:
            if d is skip: continue
            ps = pts_of(d)
            if any(_segdist(q, a, b) < tol for a, b in zip(ps, ps[1:])): return True
        return False
    loose, inbox = [], set()
    for d in C:
        ps = pts_of(d)
        for k in (0, len(ps) - 1):
            q = ps[k]
            if touched(q, d) or any(math.dist(q, t) < tol for t in terms) or any(abs(math.dist(q, c[:2]) - c[2]) < tol for c in dots):
                continue
            if any(math.dist(q, bc) <= br for bc, br in _small_boxes()):
                inbox.add((id(d), k))                     # ends in a structure box: never pulled onto equipment (Ash
                                                          # X5177783 stops at the box centre); a run ahead may still join it
            loose.append((d, k, q))
    cand = []
    # a terminal that already carries a fuse, cap, ground or elbow is not free (GS4801 way 1's fuse); an overhead run
    # never lands on a gear switch's way or a junction leg (v18: CIRCUIT-7's loose OH end was pulled onto way 1)
    _occ = [(x, y) for nm_, x, y, *_r in INSERTS if nm_ in ("SGL_TRAN_FUSED", "SGL_CAP", "SGL_TRAN", "SGL_LBE")]
    _gear = lambda ti: INSERTS[towner[ti]][0].startswith("SGL_JBAR_") or "W_RA" in INSERTS[towner[ti]][0]
    # the map's links (page_part, read before anything moved): an end the map draws to a device may land only on that
    # device's terminals (the same way of a switch), from further off; an end the map joins to another run never lands
    # on equipment; an end the map leaves free only closes a small gap. Ends with no link keep the distance rules.
    _named = set(DEV_OF.values())
    _dot_own = {}
    for ii, (nm_, x, y, *_r) in enumerate(INSERTS):
        if nm_ in ("SGL_TRAN_BP", "SGL_SUB_SOURCE"): _dot_own[(round(x, 3), round(y, 3))] = ii
    def _way_no(ti):                                  # order of this terminal among its owner's terminals
        return [k_ for k_, o in enumerate(towner) if o == towner[ti]].index(ti)
    _STRICT = ("way", "switch", "tran", "pole", "sub", "run")
    def _allowed(ti, lk, g):
        if lk is None or lk["kind"] not in _STRICT or (lk["kind"] != "run" and lk.get("dev") not in _named):
            return g < maxd                            # no link, or its device was never drawn: distance rules
        kd, dv = lk["kind"], lk.get("dev"); own = towner[ti]; nm_ = INSERTS[own][0]
        if kd in ("way", "switch"):
            if DEV_OF.get(own) != dv: return False
            if kd == "way" and lk.get("way") is not None and ("W_RA" in nm_) and _way_no(ti) != lk["way"]: return False
            return g < 60.0
        if kd == "tran": return DEV_OF.get(own) == dv and g < 40.0
        if kd == "pole":                               # anything at that pole (its line fuse, switch), not another pole
            return not (nm_ == "SGL_PO_WD_JO_IN" and DEV_OF.get(own) not in (dv, None)) and not _gear(ti) and g < maxd
        return False                                   # tip / tail / box / fuse / run / sub: not a block terminal
    def _dot_ok(c, lk, g):
        if lk is None or lk["kind"] not in _STRICT or (lk["kind"] != "run" and lk.get("dev") not in _named):
            return g < (40 if c[2] == 5.0 else maxd)
        own = _dot_own.get((round(c[0], 3), round(c[1], 3)))
        if lk["kind"] == "sub": return c[2] == 5.0 and g < 60.0
        if lk["kind"] == "tran": return own is not None and DEV_OF.get(own) == lk["dev"] and g < 40.0
        return False
    for d, k, q in loose:
        if (id(d), k) in inbox: continue
        _oh = "OH" in str(d.get("linetype", ""))
        lk = (d.get("_lk") or [None, None])[0 if k == 0 else 1]
        for ti, t in enumerate(terms):
            if any(math.dist(t, o_) < tol for o_ in _occ): continue
            if _oh and _gear(ti): continue
            g = math.dist(q, t)
            if g < 60.0:
                if _allowed(ti, lk, g): cand.append((g, id(d), k, d, t))
                elif g < maxd: LINK_STAT[f"sweep moves refused ({lk['kind'] if lk else '-'})"] += 1
        for cx_, cy_, rr in dots:
            g = math.dist(q, (cx_, cy_))
            if 0 < g < 60 + rr:
                if not _dot_ok((cx_, cy_, rr), lk, g - rr):
                    if g - rr < maxd: LINK_STAT[f"sweep moves refused ({lk['kind'] if lk else '-'})"] += 1
                    continue
                t = (cx_ + (q[0] - cx_) * rr / g, cy_ + (q[1] - cy_) * rr / g)
                cand.append((g - rr, id(d), k, d, t))
    used_t, used_e, moved = set(), set(), []
    for g, _i, k, d, t in sorted(cand, key=lambda z: z[0]):
        key_t = (round(t[0], 2), round(t[1], 2))
        own = pts_of(d); own_segs = list(zip(own, own[1:]))
        own_segs = own_segs[1:] if k == 0 else own_segs[:-1]          # not the segment that is being moved
        if key_t in used_t or (id(d), k) in used_e or touched(t, d)                 or any(_segdist(t, a, b) < tol for a, b in own_segs):
            continue                                      # never onto a terminal this same cable already reaches
        used_t.add(key_t); used_e.add((id(d), k))
        n = 1 if k == 0 else len(d["points"]) - 2
        e, nb = d["points"][k], d["points"][n]
        ex, ey = e["x"] - o0["x"], e["y"] - o0["y"]
        nb_q = (nb["x"] - o0["x"], nb["y"] - o0["y"])
        nb_fixed = len(d["points"]) == 2 and (touched(nb_q, d) or any(math.dist(nb_q, t2) < tol for t2 in terms))
        tw = (round(o0["x"] + t[0], 4), round(o0["y"] + t[1], 4))
        if nb_fixed and (abs(nb["x"] - e["x"]) < 0.3 or abs(nb["y"] - e["y"]) < 0.3) and                 _shift_owner(t, (0, nb["y"] - tw[1]) if abs(nb["y"] - e["y"]) < 0.3 else (nb["x"] - tw[0], 0), terms, towner, touched, d):
            # Kevin 2026-11-25: "reduce these joglines" (P5711986). Under 2.5 ft off, the block at the pulled end
            # slides onto the run's line instead (its other terminals are free), and the run stays straight.
            off = (0, nb["y"] - tw[1]) if abs(nb["y"] - e["y"]) < 0.3 else (nb["x"] - tw[0], 0)
            e["x"], e["y"] = round(tw[0] + off[0], 4), round(tw[1] + off[1], 4)
            JOG_SAVED[-1] = (round(tw[0], 1), round(tw[1], 1)) + JOG_SAVED[-1]
        elif nb_fixed and (abs(nb["x"] - e["x"]) < 0.3 or abs(nb["y"] - e["y"]) < 0.3) and                 any(math.dist(nb_q, t2) < tol for t2 in terms) and                 _shift_owner(min(terms, key=lambda t2: math.dist(nb_q, t2)),
                             (0, tw[1] - nb["y"]) if abs(nb["y"] - e["y"]) < 0.3 else (tw[0] - nb["x"], 0), terms, towner, touched, d):
            # the pulled end's block is wired on both sides (a pothead): slide the far end's block instead (P5711986)
            if abs(nb["y"] - e["y"]) < 0.3: nb["y"] = tw[1]
            else: nb["x"] = tw[0]
            e["x"], e["y"] = tw
            JOG_SAVED[-1] = (round(tw[0], 1), round(tw[1], 1)) + JOG_SAVED[-1]
        elif nb_fixed and (abs(nb["x"] - e["x"]) < 0.3 or abs(nb["y"] - e["y"]) < 0.3):
            # the far end is already on equipment (P5745172's feed): keep it, and add a square jog halfway instead of
            # sliding the whole run off it
            if abs(nb["x"] - e["x"]) < 0.3:
                my = round((nb["y"] + tw[1]) / 2, 4); jog = [{"x": nb["x"], "y": my}, {"x": tw[0], "y": my}]
            else:
                mx = round((nb["x"] + tw[0]) / 2, 4); jog = [{"x": mx, "y": nb["y"]}, {"x": mx, "y": tw[1]}]
            e["x"], e["y"] = tw
            if k == 0: d["points"][1:1] = jog[::-1]
            else: d["points"][1:1] = jog
        else:
            if abs(nb["x"] - e["x"]) < 0.3: nb["x"] = tw[0]      # vertical last run: slide it in x
            elif abs(nb["y"] - e["y"]) < 0.3: nb["y"] = tw[1]    # horizontal: slide it in y
            e["x"], e["y"] = tw
        moved.append((round(ex), round(ey), round(g, 1)))
    # still loose: a run the extractor split (e.g. at a small fuse squiggle, PME4619) -- extend the end along its own
    # direction onto another conductor lying within 13 ft straight ahead
    joined = 0
    for d, k, q in loose:
        if (id(d), k) in used_e: continue
        ps = pts_of(d); nb = ps[1] if k == 0 else ps[-2]
        L = math.dist(q, nb)
        if L < 1e-6: continue
        ux, uy = (q[0] - nb[0]) / L, (q[1] - nb[1]) / L
        best = None
        for d2 in C:
            if d2 is d: continue
            p2 = pts_of(d2)
            for a, b in zip(p2, p2[1:]):
                dx, dy = b[0] - a[0], b[1] - a[1]; L2 = dx * dx + dy * dy
                tt = 0 if L2 == 0 else max(0, min(1, ((q[0] - a[0]) * dx + (q[1] - a[1]) * dy) / L2))
                h = (a[0] + tt * dx, a[1] + tt * dy); g = math.dist(q, h)
                if 0.3 < g < 13 and ((h[0] - q[0]) * ux + (h[1] - q[1]) * uy) / g > 0.94 and (best is None or g < best[0]):
                    best = (g, h)
        if best:
            e = d["points"][k]; e["x"], e["y"] = round(o0["x"] + best[1][0], 4), round(o0["y"] + best[1][1], 4)
            joined += 1; moved.append((round(q[0]), round(q[1]), round(best[0], 1)))
    for d, k, q in loose:
        _l3 = (d.get("_lk") or [None, None])[0 if k == 0 else 1]
        LINK_STAT[f"loose ends linked {_l3['kind'] if _l3 else 'none'}"] += 1
    print("links at the end sweep:", dict(LINK_STAT))
    print(f"end sweep: {len(loose)} loose ends, {len(moved) - joined} pulled onto equipment, {joined} joined to a run ahead; "
          f"jogs avoided by sliding the block: {JOG_SAVED}")
    return moved
# ---- closed pole switches break the line: the X's ends at +-14 ft are its terminals (Ash SGL_SW_CL_POLE)
def split_at_switches():
    o0 = P(0, 0)
    for name, x, y, rot, mir, dyn in INSERTS:
        if name != "SGL_SW_CL_POLE": continue
        u = (math.cos(math.radians(rot or 0)), math.sin(math.radians(rot or 0)))
        done = False
        for d in [d for d in cr if d["type"] == "polyline" and d["layer"].startswith("CIRCUIT")]:
            pts = [(p["x"] - o0["x"], p["y"] - o0["y"]) for p in d["points"]]
            for i, (a, b) in enumerate(zip(pts, pts[1:])):
                if _segdist((x, y), a, b) > 0.5: continue
                a_ = (x - 13.5 * u[0], y - 13.5 * u[1]); b_ = (x + 13.5 * u[0], y + 13.5 * u[1])   # X arm ends (Ash: +-13.5)
                L2 = max(1e-9, math.dist(a, b) ** 2)
                ta = ((a_[0] - a[0]) * (b[0] - a[0]) + (a_[1] - a[1]) * (b[1] - a[1])) / L2
                tb = ((b_[0] - a[0]) * (b[0] - a[0]) + (b_[1] - a[1]) * (b[1] - a[1])) / L2
                if not (0 < min(ta, tb) and max(ta, tb) < 1): continue
                if ta > tb: a_, b_ = b_, a_
                d2 = dict(d); d2["points"] = [dict(P(*b_))] + [dict(p) for p in d["points"][i + 1:]]
                d["points"] = d["points"][:i + 1] + [dict(P(*a_))]
                cr.append(d2); done = True
                break
            if done: break
split_at_switches()

# ---- a pothead whose OH tail / UG tip touches nothing gets a stub straight back / ahead to the first line it meets
# (Ash: the pothead hangs off the overhead line; 1956133E, 1361961E, 1226172E were left floating)
def stub_potheads(reach=30.0, tol=0.3):
    o0 = P(0, 0)
    global TERMS_ALL, DOTS_ALL
    TERMS_ALL, DOTS_ALL = _terms()
    C = [d for d in cr if d["type"] == "polyline" and d["layer"].startswith("CIRCUIT")]
    segs = [(d, (a["x"] - o0["x"], a["y"] - o0["y"]), (b["x"] - o0["x"], b["y"] - o0["y"])) for d in C for a, b in zip(d["points"], d["points"][1:])]
    made = 0
    for name, x, y, rot, mir, dyn in INSERTS:
        if name not in ("SGL_PH", "SGL_PH_FUSED"): continue
        L = 16.1 if name == "SGL_PH_FUSED" else 10.5
        u = (math.cos(math.radians(rot or 0)), math.sin(math.radians(rot or 0)))
        for pt, dr, oh in (((x, y), (-u[0], -u[1]), True), ((x + L * u[0], y + L * u[1]), u, False)):
            touching = [d for d, a, b in segs if _segdist(pt, a, b) < tol]
            real = []
            for d in touching:                  # a 2-point stub whose far end hangs in the air is a leftover, not a hookup
                if len(d["points"]) == 2:
                    q0 = (d["points"][0]["x"] - o0["x"], d["points"][0]["y"] - o0["y"])
                    q1 = (d["points"][1]["x"] - o0["x"], d["points"][1]["y"] - o0["y"])
                    far = q1 if math.dist(q0, pt) < math.dist(q1, pt) else q0
                    L_ = math.dist(q0, q1)
                    on_dot = any(abs(math.dist(far, (c_[0], c_[1])) - c_[2]) < tol for c_ in DOTS_ALL)
                    if L_ < reach and not on_dot and not any(e is not d and _segdist(far, a, b) < tol for e, a, b in segs)                             and not any(math.dist(far, t2) < tol for t2 in TERMS_ALL):   # on equipment = attached (GS4801 way 2)
                        cr.remove(d); segs[:] = [sg for sg in segs if sg[0] is not d]; continue
                real.append(d)
            if real: continue
            best = None
            for d, a, b in segs:
                ex, ey = b[0] - a[0], b[1] - a[1]; den = dr[0] * ey - dr[1] * ex
                if abs(den) < 1e-9: continue
                t = ((a[0] - pt[0]) * ey - (a[1] - pt[1]) * ex) / den
                s_ = ((a[0] - pt[0]) * dr[1] - (a[1] - pt[1]) * dr[0]) / den
                if 0.3 < t < reach and -0.01 <= s_ <= 1.01 and (best is None or t < best[0]): best = (t, d)
            if not best: continue
            t, d = best; hit = (pt[0] + dr[0] * t, pt[1] + dr[1] * t)
            lt = d.get("linetype") or ""
            lt = lt if (lt.startswith("SGL-OH") if oh else lt.startswith("SGL-UG")) else ("SGL-OH3PH" if oh else "SGL-UG3PH")
            pl([hit, pt], lt, layer=d["layer"]); made += 1
            segs.append((cr[-1], hit, pt))
    print(f"pothead stubs: {made}")
# ---- fuses / taps sit ON their cable (tile review: V5091497 and GS2898's fuse were left hanging below a cable that
# had moved after they were placed). Each SGL_TRAN_FUSED / SGL_TRAN not touching a conductor moves onto the nearest
# conductor point within 8 ft. Structure boxes the same: a small SGL_BOX with no cable through it slides onto the
# nearest cable within 20 ft (X5745268, X5194396, M5091494, X5177783), its number moving with it.
def _move_insert(i, dx, dy):
    _c = INS_COPY[i] if i < len(INS_COPY) else None
    if _c is not None: copies[_c]["dx"] = round(copies[_c]["dx"] + dx, 4); copies[_c]["dy"] = round(copies[_c]["dy"] + dy, 4)
    r = INSERTS[i]; INSERTS[i] = (r[0], r[1] + dx, r[2] + dy, r[3], r[4], r[5])
WIDENED = []
def snap_equipment():
    o0 = P(0, 0)
    C = [d for d in cr if d["type"] == "polyline" and d["layer"].startswith("CIRCUIT")]
    segs = [((a["x"] - o0["x"], a["y"] - o0["y"]), (b["x"] - o0["x"], b["y"] - o0["y"])) for d in C for a, b in zip(d["points"], d["points"][1:])]
    def nearest(p):
        best = None
        for a, b in segs:
            dx, dy = b[0] - a[0], b[1] - a[1]; L2 = dx * dx + dy * dy
            t = 0 if L2 == 0 else max(0, min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2))
            q = (a[0] + t * dx, a[1] + t * dy); dd = math.dist(p, q)
            if best is None or dd < best[0]: best = (dd, q)
        return best
    nf = nb = 0
    # a fuse / tap set on a way or junction-bar leg terminal stays there (J573 leg 2's fuse was dragged 4 ft onto leg 3)
    _tp, _td, _to = _terms(owners=True)
    _wayleg = [t_ for t_, o_ in zip(_tp, _to) if INSERTS[o_][0].startswith("SGL_JBAR_") or "W_RA" in INSERTS[o_][0]]
    for i, (name, x, y, rot, mir, dyn) in enumerate(list(INSERTS)):
        if name in ("SGL_TRAN_FUSED", "SGL_TRAN"):
            if any(math.dist((x, y), t_) < 0.3 for t_ in _wayleg): continue
            # straight under a way's terminal (GS4801 way 1's fuse): it hangs on that way, not the next way's cable
            if name == "SGL_TRAN_FUSED" and any(abs(x - t_[0]) < 0.6 and 0 < t_[1] - y < 30 for t_ in _wayleg): continue
            dd, q = nearest((x, y))
            if 0.3 < dd < 8: _move_insert(i, q[0] - x, q[1] - y); nf += 1
        elif name == "SGL_BOX":
            d1, d2 = dyn.get("Distance1", 5.8), dyn.get("Distance2", 7.5)
            if d2 > 14: continue                                       # vault outline
            a_ = math.radians(rot or 0)
            cx = x + (-10 + d2 / 2) * math.cos(a_) - (-7.2 + d1 / 2) * math.sin(a_)
            cy = y + (-10 + d2 / 2) * math.sin(a_) + (-7.2 + d1 / 2) * math.cos(a_)
            dd, q = nearest((cx, cy))
            if not rot:
                # vertical runs crossing the box's height within reach of it; if one is inside and another just outside,
                # the map has both going through: centre the box between them and widen it to hold both
                xs = sorted({round(a[0] + (b[0] - a[0]) * (cy - a[1]) / (b[1] - a[1]), 1) for a, b in segs
                             if abs(a[0] - b[0]) < 0.08 * abs(a[1] - b[1]) and min(a[1], b[1]) < cy < max(a[1], b[1])
                             and abs(a[0] + (b[0] - a[0]) * (cy - a[1]) / (b[1] - a[1]) - cx) < d2 / 2 + 4})
                if len(xs) >= 2 and any(abs(v - cx) <= d2 / 2 for v in xs) and any(abs(v - cx) > d2 / 2 - 0.8 for v in xs)                         and xs[-1] - xs[0] < 12:
                    nd2 = round(max(d2, xs[-1] - xs[0] + 3.0), 2); ncx = (xs[0] + xs[-1]) / 2
                    dyn["Distance2"] = nd2
                    nx_ = ncx - (-10 + nd2 / 2); _move_insert(i, nx_ - x, 0); nb += 1
                    for e in cr:
                        if e["type"] == "text" and re.fullmatch(r"[XVM]\d{7}", e["text"])                                 and math.dist((e["position"]["x"] - o0["x"], e["position"]["y"] - o0["y"]), (cx, cy)) < 40:
                            ex_ = e["position"]["x"] - o0["x"]; side_ = 0
                            if abs(e["position"]["y"] - o0["y"] - cy) < 4: side_ = 1 if ex_ > cx else -1   # beside the box: keep clear of the wider edge
                            e["position"] = {"x": round(e["position"]["x"] + ncx - cx + side_ * (nd2 - d2) / 2, 4), "y": e["position"]["y"]}
                    WIDENED.append((round(ncx, 1), round(cy, 1), nd2))
                    continue
            if dd <= min(d1, d2) / 2 or dd > 20: continue             # a cable already runs through it, or none near
            dx, dy = q[0] - cx, q[1] - cy
            _move_insert(i, dx, dy); nb += 1
            for e in cr:                                               # its X/V/M number follows
                if e["type"] == "text" and re.fullmatch(r"[XVM]\d{7}", e["text"]) \
                        and math.dist((e["position"]["x"] - o0["x"], e["position"]["y"] - o0["y"]), (cx, cy)) < 18:
                    e["position"] = {"x": round(e["position"]["x"] + dx, 4), "y": round(e["position"]["y"] + dy, 4)}
    print(f"equipment snapped onto cables: {nf} fuses/taps, {nb} structure boxes; widened over two runs: {WIDENED}")
import re
snap_equipment()

SWEPT = sweep_ends()
# zero-length conductor debris (gap-filler leftovers collapsed onto one point) would count as "connected"
_deb = [d for d in cr if d["type"] == "polyline" and d["layer"].startswith("CIRCUIT")
        and sum(math.dist((a["x"], a["y"]), (b["x"], b["y"])) for a, b in zip(d["points"], d["points"][1:])) < 0.5]
for d in _deb: cr.remove(d)
print(f"debris removed: {len(_deb)}")

# ---- an overhead run left with a loose end belongs to what it was drawn to reach: a pothead whose OH side is free
# (within 40 ft of where the run passes), or else a corner pole of another overhead run it passes within 6 ft of. The
# run is cut back to that point and joined there, square to the run; the part cut off must carry nothing (GS4801:
# the other sheet's OH from riser 1748173E ended loose inside the vault and ran down beside page 1's riser OH)
def oh_ends_to_potheads(end_reach=110.0, ph_reach=40.0, corner_reach=6.0, tol=0.3):
    o0 = P(0, 0); terms, _dots = _terms(); n = 0
    C = [d for d in cr if d["type"] == "polyline" and d["layer"].startswith("CIRCUIT") and len(d["points"]) >= 2]
    pts_of = lambda d: [(v["x"] - o0["x"], v["y"] - o0["y"]) for v in d["points"]]
    is_oh = lambda d: str(d.get("linetype", "")).startswith("SGL-OH")
    def touches(p, skip):
        return any(_segdist(p, a, b) < tol for e in C if e is not skip for a, b in zip(pts_of(e), pts_of(e)[1:]))             or any(math.dist(p, t) < tol for t in terms)
    tails = [(x, y) for name, x, y, rot, mir, dyn in INSERTS if name in ("SGL_PH", "SGL_PH_FUSED")]
    for d in C:
        if not is_oh(d): continue
        for end in (0, -1):
            P_ = pts_of(d)
            if len(P_) < 2 or touches(P_[end], d): continue
            Q = P_ if end == 0 else P_[::-1]
            tg = [(t, ph_reach) for t in tails if not touches(t, None)]
            for e in C:
                if e is d or not is_oh(e): continue
                E_ = pts_of(e)
                for i in range(1, len(E_) - 1):
                    u = (E_[i][0] - E_[i - 1][0], E_[i][1] - E_[i - 1][1]); w = (E_[i + 1][0] - E_[i][0], E_[i + 1][1] - E_[i][1])
                    lu, lw = math.hypot(*u), math.hypot(*w)
                    if lu > 1 and lw > 1 and (u[0] * w[0] + u[1] * w[1]) / lu / lw < 0.87: tg.append((E_[i], corner_reach))
            best = None
            for t, reach in tg:
                if math.dist(Q[0], t) > end_reach: continue
                k, q = min(((k, nearest_on(t, Q[k], Q[k + 1])) for k in range(len(Q) - 1)), key=lambda z: math.dist(t, z[1]))
                if math.dist(t, q) > reach or math.dist(q, Q[-1]) < 1.0: continue
                cut = Q[:k + 1] + [q]                     # the spur that goes: nothing else may hang off it
                if any(e is not d and any(_segdist(p, a, b) < tol for a, b in zip(cut, cut[1:]))
                       for e in C for p in (pts_of(e)[0], pts_of(e)[-1])): continue
                if any(_segdist(tm, a, b) < tol for tm in terms for a, b in zip(cut, cut[1:])): continue
                if best is None or math.dist(t, q) < best[0]: best = (math.dist(t, q), t, k, q, reach)
            if not best: continue
            _dq, t, k, q, reach = best
            V = d["points"] if end == 0 else d["points"][::-1]
            if any(v.get("bulge") for v in V[:k + 1]): continue          # never cut through a hop
            mk = lambda p: {"x": round(p[0] + o0["x"], 4), "y": round(p[1] + o0["y"], 4)}
            head_ = [mk(t)] if reach == corner_reach else [mk(t)] + ([mk(q)] if math.dist(t, q) > tol else [])
            new = head_ + [dict(v) for v in V[k + 1:]]
            if end == -1:
                if any(v.get("bulge") for v in new): continue
                new = new[::-1]
            d["points"] = new; n += 1
    print(f"loose overhead ends joined to a pothead / corner pole: {n}")
oh_ends_to_potheads()
stub_potheads()     # after the sweep: stub only what is still floating, against the final geometry

# ---- elbows (SGL_LBE) at the map's ">>" chevrons, wherever a cable enters equipment: structure boxes, PME / JBAR
# legs, A/B pads (reviewer: Ash 61 LBE vs our 32; X5600264, X5734720, J496). Placed on the FINAL cable end the chevron
# sits at, as at a 1P dot: insertion = end + R(th)(-0.6, -4.4), rotation th = the cable's direction away from the
# equipment. Pads whose block draws its own elbows (TRAN_DE, TRAN_PM) and ends that already have an LBE are skipped.
def chevron_lbes():
    o0 = P(0, 0); n = 0
    ends = []
    for d in cr:
        if d["type"] != "polyline" or not d["layer"].startswith("CIRCUIT") or len(d["points"]) < 2: continue
        ps = [(q["x"] - o0["x"], q["y"] - o0["y"]) for q in d["points"]]
        for e_, nb_ in ((ps[0], ps[1]), (ps[-1], ps[-2])):
            if math.dist(e_, nb_) > 0.1: ends.append((e_, nb_))
    used = set()
    for q in CHEVRONS_G:
        cand = sorted((math.dist(e_, q), i) for i, (e_, nb_) in enumerate(ends) if math.dist(e_, q) < 12 and i not in used)
        if not cand: continue
        i = cand[0][1]; e_, nb_ = ends[i]; used.add(i)
        if any(nm_ in ("SGL_TRAN_DE", "SGL_TRAN_PM") and math.dist((x, y), e_) < 9 for nm_, x, y, *_r in INSERTS): continue
        if any(nm_ == "SGL_LBE" and math.dist((x, y), e_) < 6 for nm_, x, y, *_r in INSERTS): continue
        th = math.atan2(nb_[1] - e_[1], nb_[0] - e_[0])
        lx, ly = -0.6, -4.4
        ins("SGL_LBE", e_[0] + lx * math.cos(th) - ly * math.sin(th), e_[1] + lx * math.sin(th) + ly * math.cos(th),
            rot=math.degrees(th) % 360); n += 1
    print(f"elbows at map chevrons: {n} of {len(CHEVRONS_G)}")
try: CHEVRONS_G
except NameError: CHEVRONS_G = []
chevron_lbes()
# ---- a cable that only passes a vault (no end inside it) goes round the box, not through it (GS4800's V5524636: a
# pothead run from the line above crossed the drawn vault, which is taller than the map's switch box). The straight
# run that crosses is jogged out past the nearer wall, 2 ft clear, with square corners.
def vault_detours(clear=2.0):
    o0 = P(0, 0); n = 0
    rects = []
    for name, x, y, rot, mir, dyn in INSERTS:
        if name != "SGL_BOX" or (rot or 0) % 360: continue
        d1, d2 = dyn.get("Distance1", 5.8), dyn.get("Distance2", 7.5)
        if d2 > 14: rects.append((x - 10, y - 7.2, x - 10 + d2, y - 7.2 + d1))
    inside = lambda p, r, m=0.3: r[0] + m < p[0] < r[2] - m and r[1] + m < p[1] < r[3] - m
    # gear vaults only (a gear switch or junction bar inside): a structure box the map runs the cable through, like
    # BS4066's V5122231, is passed straight (Ash too)
    rects = [r for r in rects if any((("W_RA" in nm_) or nm_.startswith("SGL_JBAR_")) and inside((x_, y_), r, -0.5)
                                     for nm_, x_, y_, *_q in INSERTS)]
    C = [d for d in cr if d["type"] == "polyline" and d["layer"].startswith("CIRCUIT") and len(d["points"]) >= 2]
    ends = [(q["x"] - o0["x"], q["y"] - o0["y"]) for d in C for q in (d["points"][0], d["points"][-1])]
    for d in C:
        xy = lambda q: (q["x"] - o0["x"], q["y"] - o0["y"])
        changed = False
        for r in rects:
            pts = d["points"]
            if inside(xy(pts[0]), r, -1.0) or inside(xy(pts[-1]), r, -1.0): continue      # its own way / leg cable
            # a straight run (near-straight pieces joined) that crosses the whole box: its inner vertices that no other
            # cable ends on are dropped first, so a run split inside the box is seen whole
            for hor in (True, False):
                k = 0
                while k < len(pts) - 1:
                    m = k
                    while m + 1 < len(pts) and not pts[m].get("bulge"):
                        a, b = xy(pts[m]), xy(pts[m + 1])
                        lng, crs = (abs(b[0] - a[0]), abs(b[1] - a[1])) if hor else (abs(b[1] - a[1]), abs(b[0] - a[0]))
                        if crs > 0.05 * lng + 0.3: break
                        m += 1
                    if m > k:
                        a, b = xy(pts[k]), xy(pts[m])
                        lo, hi = (min(a[0], b[0]), max(a[0], b[0])) if hor else (min(a[1], b[1]), max(a[1], b[1]))
                        mid = (a[1] + b[1]) / 2 if hor else (a[0] + b[0]) / 2
                        spans = lo < (r[0] if hor else r[1]) - 0.3 and hi > (r[2] if hor else r[3]) + 0.3
                        within = (r[1] < mid < r[3]) if hor else (r[0] < mid < r[2])
                        inner_free = all(not any(math.dist(xy(pts[j]), e_) < 0.3 for e_ in ends) for j in range(k + 1, m))
                        if spans and within and inner_free:
                            if hor:
                                ny = r[3] + 12.0       # over the roof, above the vault's name lines (ways leave the floor)
                                xs = (r[0] - clear, r[2] + clear) if b[0] > a[0] else (r[2] + clear, r[0] - clear)
                                add = [(xs[0], a[1]), (xs[0], ny), (xs[1], ny), (xs[1], b[1])]
                            else:
                                nx = r[2] + clear if r[2] - mid <= mid - r[0] else r[0] - clear
                                ys = (r[1] - clear, r[3] + clear) if b[1] > a[1] else (r[3] + clear, r[1] - clear)
                                add = [(a[0], ys[0]), (nx, ys[0]), (nx, ys[1]), (b[0], ys[1])]
                            pts = pts[:k + 1] + [P(*v) for v in add] + pts[m:]
                            changed = True; n += 1; k += len(add) + 1; continue
                    k = m + 1 if m > k else k + 1
            d["points"] = pts
    print(f"cables routed round vaults they only pass: {n}")
vault_detours()

# ---- a cable never doubles back on itself: A -> B -> C where C lies back on A-B (it turns straight back over its
# own track) loses the overshoot B, unless something hangs on B (another cable's end, a block terminal) or a hop arc
# starts there (V5092205's 350 CLP ran 4.9 ft past its corner and back).
def trim_foldbacks(tol=0.3):
    o0 = P(0, 0); terms, _d = _terms(); n = 0
    C = [d for d in cr if d["type"] == "polyline" and d["layer"].startswith("CIRCUIT")]
    ends = [(v["x"] - o0["x"], v["y"] - o0["y"]) for d in C if d["points"] for v in (d["points"][0], d["points"][-1])]
    for d in C:
        changed = True
        while changed:
            changed = False; V = d["points"]
            for i in range(1, len(V) - 1):
                if V[i - 1].get("bulge") or V[i].get("bulge"): continue
                A, B, Cc = ((V[j]["x"] - o0["x"], V[j]["y"] - o0["y"]) for j in (i - 1, i, i + 1))
                u = (B[0] - A[0], B[1] - A[1]); w = (Cc[0] - B[0], Cc[1] - B[1]); lu, lw = math.hypot(*u), math.hypot(*w)
                if lu < 0.05 or lw < 0.05 or (u[0] * w[0] + u[1] * w[1]) / lu / lw > -0.95: continue
                # either C lies back on A-B or A lies on B-C: A -> C keeps the line either way
                if any(math.dist(B, e) < tol for e in ends) or any(math.dist(B, t) < tol for t in terms): continue
                del V[i]; n += 1; changed = True; break
    print(f"fold-backs trimmed: {n}")
trim_foldbacks()
# ---- short UG zig-zags squared: a map hop traced as arc pieces (not read as a hop) leaves short slanted chords and
# hops on a slant (GS2812 ways 2/4, GS4856 way 1, BS3970 R). Kevin: conduits run square; Ash's diagonals are long OH
# runs along streets. A slanted UG piece under 25 ft becomes an L (turning off the run before it, so the run stays
# square); a hop whose chord is slanted is dropped to a plain piece and squared - the global hop pass after the condense
# puts a proper hop back wherever the squared run crosses another.
def square_ug_zigzags(maxlen=25.0):
    o0 = P(0, 0); n_sq = n_hop = 0
    sl = lambda a, b: math.degrees(math.atan2(min(abs(b[0] - a[0]), abs(b[1] - a[1])), max(abs(b[0] - a[0]), abs(b[1] - a[1])) or 1e-9))
    for d in cr:
        if d["type"] != "polyline" or not d["layer"].startswith("CIRCUIT") or "UG" not in str(d.get("linetype", "")): continue
        pts = [dict(q) for q in d["points"]]
        for k, q in enumerate(pts[:-1]):
            if q.get("bulge"):
                a, b = (q["x"], q["y"]), (pts[k + 1]["x"], pts[k + 1]["y"])
                if sl(a, b) > 20: q.pop("bulge"); n_hop += 1
        out = [pts[0]]
        for k in range(len(pts) - 1):
            qa, qb = pts[k], pts[k + 1]; a, b = (qa["x"], qa["y"]), (qb["x"], qb["y"])
            if not qa.get("bulge") and sl(a, b) > 8 and math.dist(a, b) < maxlen and min(abs(b[0] - a[0]), abs(b[1] - a[1])) > 0.3:
                pv = (out[-2]["x"], out[-2]["y"]) if len(out) >= 2 else None
                prev_vert = pv is not None and abs(pv[0] - a[0]) < abs(pv[1] - a[1])
                if pv is None:                         # first piece: turn onto the next piece's direction
                    nx_ = (pts[k + 2]["x"], pts[k + 2]["y"]) if k + 2 < len(pts) else None
                    prev_vert = not (nx_ is not None and abs(nx_[0] - b[0]) < abs(nx_[1] - b[1]))
                corner = (a[0], b[1]) if prev_vert else (b[0], a[1])    # carry on the way the run came in
                out.append({"x": round(corner[0], 4), "y": round(corner[1], 4)}); n_sq += 1
            out.append(qb)
        d["points"] = out
    print(f"short UG zig-zags squared: {n_sq}; slanted hops dropped: {n_hop}")
# square_ug_zigzags()   # v16 trial, rolled back in v17: it made fold-backs and overlaps (reviewer v16)
print("moved (x, y, gap ft):", sorted(SWEPT, key=lambda m: -m[2]))

# ---- labels: a structure / pole / transformer number sitting on a conduit or another label moves to the first clear
# spot around its block (above, below, right, left, then the corners). Kevin 2026-11-25: "continual pole text overlapping
# conduits". The anchor is the nearest pole / box / pothead / transformer within 25 ft.
import re as _re2
ANCHOR_BLOCKS = {"SGL_PO_WD_JO_IN", "SGL_BOX", "SGL_PH", "SGL_PH_FUSED", "SGL_TRAN_DE", "SGL_TRAN_BP", "SGL_TRAN_PM",
                 "SGL_TRAN_PM_1PH_DEDF_NFUSED", "SGL_TRAN_FUSED", "SGL_TRAN"}
def _rect_of(e, o0, pad=0.2):
    a = math.radians(e.get("rotationDeg", 0)); w = CW * len(e["text"]); h = e.get("height", H)
    x, y = e["position"]["x"] - o0["x"], e["position"]["y"] - o0["y"]
    return text_rect(e["text"], x + math.cos(a) * w / 2 - math.sin(a) * h / 2, y + math.sin(a) * w / 2 + math.cos(a) * h / 2,
                     e.get("rotationDeg", 0), pad=pad)
def relocate_labels():
    o0 = P(0, 0); OBS = obstacles(); moved = 0
    anchors = []
    for name, x, y, rot, mir, dyn in INSERTS:
        if name not in ANCHOR_BLOCKS: continue
        segs_, cen = _block_outline(name, x, y, rot, dyn)
        if segs_: OBS += segs_
        if name == "SGL_BOX" and not cen: continue          # vault outline: not an anchor
        anchors.append(cen if cen else (x, y))              # a box's real centre, not its corner insertion
    locked = set(globals().get("PME_P", {}).values()) | set(globals().get("TX_LABEL_AT", {})) | globals().get("LOCKED_TEXT", set())        # a PME's P# is half of a stacked pair: leave the pair as set
    small_boxes = [cen for name, x, y, rot, mir, dyn in INSERTS if name == "SGL_BOX"
                   for _sg, cen in [_block_outline(name, x, y, rot, dyn)] if cen]
    texts = [d for d in cr if d["type"] == "text" and _re2.fullmatch(r"\d{5,8}E|[XMPV]\d{7}", d["text"])
             and abs(readable(d.get("rotationDeg") or 0)) < 2 and d["text"] not in locked]
    for d in texts:
        w = CW * len(d["text"])
        cx, cy = d["position"]["x"] - o0["x"] + w / 2, d["position"]["y"] - o0["y"] + H / 2
        others = [_rect_of(e, o0) for e in cr if e["type"] == "text" and e is not d]
        others = [_rect_of(e, o0, pad=1.2) for e in cr if e["type"] == "text" and e is not d]   # labels need a little air between them
        hits_now = n_hits(text_rect(d["text"], cx, cy, 0, pad=0.4), OBS, others)
        near = [a for a in anchors if math.dist(a, (cx, cy)) < 25]
        if d["text"].startswith("V"):                     # a V# only follows a small structure box, never a vault
            near = [a for a in small_boxes if math.dist(a, (cx, cy)) < 18]
            if not near: continue
        if hits_now == 0 and near: continue
        if not near and _re2.fullmatch(r"\d{5,8}E", d["text"]):
            # an orphaned pole number (1226172E sat ~50 ft from its pothead): adopt the nearest pothead within 60 ft
            # that has no number of its own close by
            lab_c = [(e["position"]["x"] - o0["x"] + CW * len(e["text"]) / 2, e["position"]["y"] - o0["y"] + H / 2)
                     for e in texts if e is not d]
            phs = [(x, y) for name, x, y, rot, mir, dyn in INSERTS if name in ("SGL_PH", "SGL_PH_FUSED")
                   and math.dist((x, y), (cx, cy)) < 60 and not any(math.dist((x, y), q) < 15 for q in lab_c)]
            near = phs[:1] and [min(phs, key=lambda a: math.dist(a, (cx, cy)))]
            if near: hits_now = 10 ** 6
        if not near or hits_now == 0: continue
        ax, ay = min(near, key=lambda a: math.dist(a, (cx, cy)))
        side = w / 2 + 5.5          # clear of the block edge, not just its centre
        cands = [(ax, ay + 7.0), (ax, ay - 7.0), (ax + side, ay), (ax - side, ay),
                 (ax + side, ay + 5.5), (ax - side, ay + 5.5), (ax + side, ay - 5.5), (ax - side, ay - 5.5),
                 (ax, ay + 11.0), (ax, ay - 11.0)]
        score = lambda c: n_hits(text_rect(d["text"], c[0], c[1], 0, pad=0.4), OBS, others)
        best = min(range(len(cands)), key=lambda i: 100 * score(cands[i]) + i)
        if score(cands[best]) >= hits_now: continue
        d["position"] = P(cands[best][0] - w / 2, cands[best][1] - H / 2); d["rotationDeg"] = 0; moved += 1
    print(f"labels moved clear: {moved} of {len(texts)}")
relocate_labels()

# ---- final clear pass for EVERY label (layout check, 2026-12-01): what relocate_labels leaves on a cable, road, block,
# vault wall or another label moves to the nearest free spot of its kind -- a street name slides along its road, a cable
# size along its run or to the other side of it, anything else a few feet in one of eight directions (up to 12 ft).
import collections
def clear_texts():
    o0 = P(0, 0); OBS = obstacles()
    # real block sizes, measured from the previous drawing query (the rough outlines miss switch bodies, FI pennants,
    # PMEs), and every vault's walls (the outline helper leaves vaults out)
    REL = {}
    if len(sys.argv) > 2:
        for e in json.load(open(sys.argv[2]))["entities"]:
            if e["type"] == "INSERT" and e.get("extents") and not (e.get("rotationDeg") or 0) and e["blockName"] not in REL                     and e["blockName"] != "SGL_BOX" and (e.get("scale") or {}).get("x", 40) > 0:
                x_ = e["extents"]; p_ = e["position"]
                REL[e["blockName"]] = (x_["min"]["x"] - p_["x"], x_["min"]["y"] - p_["y"], x_["max"]["x"] - p_["x"], x_["max"]["y"] - p_["y"])
    for name, x, y, rot, mir, dyn in INSERTS:
        if name not in REL: continue
        rx0, ry0, rx1, ry1 = REL[name]
        if mir: rx0, rx1 = -rx1, -rx0
        a_ = math.radians(rot or 0); ca, sa = math.cos(a_), math.sin(a_)
        cs = [(x + lx * ca - ly * sa, y + lx * sa + ly * ca) for lx, ly in ((rx0, ry0), (rx1, ry0), (rx1, ry1), (rx0, ry1))]
        OBS += list(zip(cs, cs[1:] + cs[:1]))
    for name, x, y, rot, mir, dyn in INSERTS:          # every vault box placed, any sheet (Royer's too)
        if name != "SGL_BOX" or dyn.get("Distance2", 0) <= 14 and dyn.get("Distance1", 0) <= 14: continue
        x0_, y0_ = x - 10.0, y - 7.2; x1_, y1_ = x0_ + dyn.get("Distance2", 7.5), y0_ + dyn.get("Distance1", 5.8)
        cs = [(x0_, y0_), (x1_, y0_), (x1_, y1_), (x0_, y1_)]
        OBS += list(zip(cs, cs[1:] + cs[:1]))
    G = collections.defaultdict(list)
    for u, v in OBS:
        for gx in range(int(min(u[0], v[0]) // 30), int(max(u[0], v[0]) // 30) + 1):
            for gy in range(int(min(u[1], v[1]) // 30), int(max(u[1], v[1]) // 30) + 1): G[(gx, gy)].append((u, v))
    def segs_at(c):
        out = set()
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1): out.update(G.get((int(c[0] // 30) + dx, int(c[1] // 30) + dy), []))
        return list(out)
    texts = [d for d in cr if d["type"] == "text"]
    LT = globals().get("LINE_TEXT")
    moved = collections.Counter()
    for d in texts:
        a = math.radians(d.get("rotationDeg", 0) or 0); w = CW * len(d["text"]); h = d.get("height", H)
        x, y = d["position"]["x"] - o0["x"], d["position"]["y"] - o0["y"]
        c0 = (x + math.cos(a) * w / 2 - math.sin(a) * h / 2, y + math.sin(a) * w / 2 + math.cos(a) * h / 2)
        others = [_rect_of(e, o0, pad=0.3) for e in texts if e is not d and
                  abs(e["position"]["x"] - d["position"]["x"]) < 45 and abs(e["position"]["y"] - d["position"]["y"]) < 45]
        def hits(c): return n_hits(text_rect(d["text"], c[0], c[1], d.get("rotationDeg", 0) or 0, pad=0.3), segs_at(c), others)
        h0 = hits(c0)
        if h0 == 0: continue
        u = (math.cos(a), math.sin(a)); v = (-math.sin(a), math.cos(a))
        if d.get("colorIndex") == ROADCOLOR:                               # street name: along its road
            cands = [(k * 3.0, 0.0) for k in range(-40, 41) if k]; kind = "street names"
        elif LT and LT.fullmatch(d["text"]):                               # cable size: along its run, or the other side
            cands = [(k * 1.5, 0.0) for k in range(-24, 25) if k] + [(k * 1.5, -5.4) for k in range(-24, 25)]; kind = "cable sizes"
        else:
            cands = [(r * math.cos(t), r * math.sin(t)) for r in (3.0, 5.0, 7.0, 9.0, 12.0, 15.0, 18.0)
                     for t in [k * math.pi / 4 for k in range(8)]]; kind = "other labels"
        best = None
        for du, dv in cands:
            c = (c0[0] + du * u[0] + dv * v[0], c0[1] + du * u[1] + dv * v[1])
            key = (hits(c), math.hypot(du, dv))
            if best is None or key < best[0]: best = (key, c)
        if best and best[0][0] < h0:
            c = best[1]
            d["position"] = P(c[0] - math.cos(a) * w / 2 + math.sin(a) * h / 2, c[1] - math.sin(a) * w / 2 - math.cos(a) * h / 2)
            moved[kind] += 1
    print("final label clear pass:", dict(moved))
clear_texts()


# =========================================================== title
top = max(p["y"] for c in cr if "points" in c for p in c["points"])
cr.append({"type": "text", "layer": "MISC", "text": "%%UEXISTING SINGLE LINE", "position": {"x": OX + 300, "y": round(top + 40, 2)}, "height": 21.5845})

erase = [e["handle"] for e in json.load(open(sys.argv[2]))["entities"]] if len(sys.argv) > 2 else []
# hops between circuits too (reviewer: Royer / Richman / Berlin had 0 hops; a sheet only hopped its own runs): after
# every sheet is merged, each crossing of two runs that has no hop yet gets one on the more horizontal run, bulging up
# (horizontal) or left (vertical), chord HOP, never within 4 ft of a run end
def _global_hops():
    """Hops on the finished geometry. Every existing hop (the map's, the page pass's) is laid flat first, remembering
    which run carries it; then every crossing of two runs gets a hop on the more horizontal run (or on the run that
    carried a hop there). Crossings closer together than one hop merge into one wide hop over all of them, about 2 ft
    high (bulge 4 / chord), as Ash draws GS2812's feed over the adjacent way cables (9.2 ft chord, bulge 0.43)."""
    runs = [d for d in cr if d["type"] == "polyline" and d.get("layer", "").startswith("CIRCUIT")]
    held = collections.defaultdict(list)                 # run -> centres of the hops it carried
    for ri, d in enumerate(runs):
        P_ = d["points"]
        if not any(v.get("bulge") for v in P_[:-1]): continue
        out, drop = [], set()
        for k, v in enumerate(P_):
            if v.get("bulge") and k + 1 < len(P_):
                a_, b_ = (v["x"], v["y"]), (P_[k + 1]["x"], P_[k + 1]["y"])
                held[ri].append(((a_[0] + b_[0]) / 2, (a_[1] + b_[1]) / 2))
                if 0 < k: drop.add(k)
                if k + 1 < len(P_) - 1: drop.add(k + 1)
        d["points"] = [{"x": v["x"], "y": v["y"]} for k, v in enumerate(P_) if k not in drop]
    segs = []
    for ri, d in enumerate(runs):
        P_ = d["points"]
        for k in range(len(P_) - 1):
            a, b = (P_[k]["x"], P_[k]["y"]), (P_[k + 1]["x"], P_[k + 1]["y"])
            if math.dist(a, b) > 1.0: segs.append((ri, k, a, b))
    grid = collections.defaultdict(list)
    for si, (ri, k, a, b) in enumerate(segs):
        for gx in range(int(min(a[0], b[0]) // 60), int(max(a[0], b[0]) // 60) + 1):
            for gy in range(int(min(a[1], b[1]) // 60), int(max(a[1], b[1]) // 60) + 1): grid[(gx, gy)].append(si)
    adds = collections.defaultdict(list); seen = set(); used_held = set()
    for cell in grid.values():
        for x_ in range(len(cell)):
            for y_ in range(x_ + 1, len(cell)):
                i, j = cell[x_], cell[y_]
                if (i, j) in seen: continue
                seen.add((i, j))
                ri, ki, a, b = segs[i]; rj, kj, c, d2 = segs[j]
                if ri == rj: continue
                den = (b[0] - a[0]) * (d2[1] - c[1]) - (b[1] - a[1]) * (d2[0] - c[0])
                if abs(den) < 1e-9: continue
                u = ((c[0] - a[0]) * (d2[1] - c[1]) - (c[1] - a[1]) * (d2[0] - c[0])) / den
                v = ((c[0] - a[0]) * (b[1] - a[1]) - (c[1] - a[1]) * (b[0] - a[0])) / den
                if not (0 < u < 1 and 0 < v < 1): continue
                x = (a[0] + u * (b[0] - a[0]), a[1] + u * (b[1] - a[1]))
                ends = [(runs[r]["points"][e]["x"], runs[r]["points"][e]["y"]) for r in (ri, rj) for e in (0, -1)]
                if min(math.dist(x, e) for e in ends) < 4: continue
                hi = abs(b[0] - a[0]) / math.dist(a, b) >= abs(d2[0] - c[0]) / math.dist(c, d2)
                hk = [(r, n_) for r in (ri, rj) for n_, h in enumerate(held[r]) if math.dist(h, x) < 2.0]
                if hk: hi = hk[0][0] == ri; used_held.update(hk)       # the run that carried a hop here keeps it
                r_, k_, p, q = (ri, ki, a, b) if hi else (rj, kj, c, d2)
                adds[(r_, k_)].append(math.dist(p, x))
    for ri, hs in held.items():                          # a hop over a run no longer drawn here stays as it was
        for n_, h in enumerate(hs):
            if (ri, n_) in used_held: continue
            best = min(((math.dist(h, nearest_on(h, (s_[2]), (s_[3]))), s_) for s_ in segs if s_[0] == ri), default=None, key=lambda z: z[0])
            if best and best[0] < 0.5: adds[(ri, best[1][1])].append(math.dist(best[1][2], h))
    n = nw = 0
    for (r_, k_), ts in sorted(adds.items(), key=lambda z: (z[0][0], -z[0][1])):
        d = runs[r_]; P_ = d["points"]; a = (P_[k_]["x"], P_[k_]["y"]); b = (P_[k_ + 1]["x"], P_[k_ + 1]["y"])
        L = math.dist(a, b); ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
        horiz = abs(ux) >= abs(uy)
        apex = (0, 1) if horiz else (-1, 0)
        bg = 1.0 if (apex[0] * uy - apex[1] * ux) > 0 else -1.0        # >0: apex right of travel (pl_hopped's rule)
        groups = []
        for t in sorted(ts):
            if groups and t - groups[-1][-1] < HOP + 1.0: groups[-1].append(t)
            else: groups.append([t])
        new = []
        for g in groups:
            t0, t1 = max(0.3, g[0] - HOP / 2), min(L - 0.3, g[-1] + HOP / 2)
            if t0 < 3.0: t0 = 0.0                   # no sliver at a corner: the hop runs into it (Ash GS2812)
            if L - t1 < 3.0: t1 = L
            if t1 - t0 < 3.0: continue
            ch_ = t1 - t0; bulge = bg if len(g) == 1 else bg * min(1.0, 4.0 / ch_)
            new += [{"x": round(a[0] + ux * t0, 4), "y": round(a[1] + uy * t0, 4), "bulge": round(bulge, 4)},
                    {"x": round(a[0] + ux * t1, 4), "y": round(a[1] + uy * t1, 4)}]
            n += 1; nw += len(g) > 1
        if new and abs(new[0]["x"] - a[0]) < 1e-3 and abs(new[0]["y"] - a[1]) < 1e-3:     # hop starts at the corner
            P_[k_]["bulge"] = new[0]["bulge"]; new = new[1:]
        if new and abs(new[-1]["x"] - b[0]) < 1e-3 and abs(new[-1]["y"] - b[1]) < 1e-3: new = new[:-1]
        d["points"] = P_[:k_ + 1] + new + P_[k_ + 1:]
    print(f"hops on the finished drawing: {n} ({nw} wide hops over adjacent crossings)")
# ---- condense the whole picture (Kevin 2026-12-02: circuits stay together, they share vaults, so shrink the whole
# drawing as one). Per axis, every band that holds no block, vault box or hop is squeezed (a band over 12 ft keeps
# 12 ft + 30 % of the rest). Cables and streets only get shorter there; blocks, boxes and hops keep their exact shape;
# labels move with the block they belong to. Monotone per-axis warps keep every join and crossing as it was.
CONDENSE = _os.environ.get("SL_CONDENSE", "1") != "0"
def _condense(keep=12.0, frac=0.30, margin=3.0):
    import bisect, collections as _c
    HALF = {"SGL_SYM_ARR_DC": 32.0, "SGL_TRAN_DE": 11.0, "SGL_PH": 11.0, "SGL_PH_FUSED": 17.0, "SGL_PO_SW": 8.0,
            "SGL_CAPBANK": 34.0, "SGL_OH_FI": 12.0, "SGL_PRI_MTR": 20.0, "SGL_SUB_SOURCE": 6.0, "TAP": 6.0}
    occ = {0: [], 1: []}
    for nm_, x, y, rot, mir, dyn in INSERTS:
        X, Y = x + OX, y + OY
        if nm_ == "SGL_BOX":
            d1, d2 = (dyn or {}).get("Distance1", 5.8), (dyn or {}).get("Distance2", 7.5)
            occ[0].append((X - 10 - margin, X - 10 + d2 + margin)); occ[1].append((Y - 7.2 - margin, Y - 7.2 + d1 + margin)); continue
        if nm_.startswith("SGL_SW_") and "W_RA" in nm_:
            occ[0].append((X - 5 - margin, X + 24 + margin)); occ[1].append((Y - 2 - margin, Y + 16 + margin)); continue
        h = HALF.get(nm_, 8.0)
        occ[0].append((X - h - margin, X + h + margin)); occ[1].append((Y - h - margin, Y + h + margin))
    for d in cr:
        if d["type"] != "polyline": continue
        P_ = d["points"]
        for i, v in enumerate(P_[:-1]):
            if v.get("bulge"):
                a, b = (v["x"], v["y"]), (P_[i + 1]["x"], P_[i + 1]["y"])
                for ax in (0, 1): occ[ax].append((min(a[ax], b[ax]) - margin, max(a[ax], b[ax]) + margin))
    maps = {}
    for ax in (0, 1):
        iv = sorted(occ[ax]); m = [list(iv[0])]
        for a, b in iv[1:]:
            if a <= m[-1][1]: m[-1][1] = max(m[-1][1], b)
            else: m.append([a, b])
        bp = [(m[0][0], m[0][0])]; cur = m[0][0]
        for k in range(len(m)):
            a, b = m[k]; cur += b - a; bp.append((b, cur))
            if k + 1 < len(m):
                g = m[k + 1][0] - b; ng = g if g <= keep else keep + frac * (g - keep)
                cur += ng; bp.append((m[k + 1][0], cur))
        maps[ax] = bp
    xs_ = {ax: [p[0] for p in maps[ax]] for ax in (0, 1)}
    def W1(ax, v):
        bp = maps[ax]; i = bisect.bisect_right(xs_[ax], v) - 1
        if i < 0: return v - bp[0][0] + bp[0][1]
        if i >= len(bp) - 1: return v - bp[-1][0] + bp[-1][1]
        (x0, y0), (x1, y1) = bp[i], bp[i + 1]
        return y0 + (v - x0) * ((y1 - y0) / (x1 - x0) if x1 > x0 else 1.0)
    W = lambda p: (W1(0, p[0]), W1(1, p[1]))
    def split_seg(a, b):
        """where a diagonal crosses a band edge, so it stays straight piece by piece (and on its blocks)"""
        if abs(a[0] - b[0]) < 1e-6 or abs(a[1] - b[1]) < 1e-6: return []
        ts = []
        for ax in (0, 1):
            lo, hi = sorted((a[ax], b[ax]))
            for v in xs_[ax]:
                if lo < v < hi: ts.append((v - a[ax]) / (b[ax] - a[ax]))
        return sorted(ts)
    n_pts = 0
    for d in cr:
        if d["type"] == "polyline":
            P_ = d["points"]; out = []
            for i, v in enumerate(P_):
                out.append(dict(v))
                if i + 1 < len(P_) and not v.get("bulge"):
                    a, b = (v["x"], v["y"]), (P_[i + 1]["x"], P_[i + 1]["y"])
                    for t in split_seg(a, b): out.append({"x": a[0] + t * (b[0] - a[0]), "y": a[1] + t * (b[1] - a[1])})
            for v in out:
                nx, ny = W((v["x"], v["y"])); v["x"], v["y"] = round(nx, 4), round(ny, 4); n_pts += 1
            d["points"] = out
        elif d["type"] == "insert":
            p = (d["position"]["x"], d["position"]["y"]); w_ = W(p); d["position"] = {"x": round(w_[0], 4), "y": round(w_[1], 4)}
    # re-simplify after the squeeze, keeping hop arcs and every vertex another cable's end touches
    _ends_ = set()
    for d in cr:
        if d["type"] == "polyline" and d["points"]:
            for v in (d["points"][0], d["points"][-1]):
                for dx in (-0.1, 0, 0.1):
                    for dy in (-0.1, 0, 0.1): _ends_.add((round(v["x"] + dx, 1), round(v["y"] + dy, 1)))
    # where another cable's end lies on a segment, put a vertex there first, so simplifying cannot move the line
    # out from under it
    _E = [(v["x"], v["y"]) for d in cr if d["type"] == "polyline" and d["points"] for v in (d["points"][0], d["points"][-1])]
    _EG = _c.defaultdict(list)
    for e_ in _E: _EG[(int(e_[0] // 30), int(e_[1] // 30))].append(e_)
    for d in cr:
        if d["type"] != "polyline" or len(d["points"]) < 2: continue
        P_ = d["points"]; out2 = []
        for i, v in enumerate(P_):
            out2.append(v)
            if i + 1 >= len(P_) or v.get("bulge"): continue
            a, b = (v["x"], v["y"]), (P_[i + 1]["x"], P_[i + 1]["y"]); L2 = (b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2
            if L2 < 1: continue
            cells = {(int(x // 30), int(y // 30)) for x, y in (a, b, ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2))}
            hits = []
            for cl in cells:
                for gx in (cl[0] - 1, cl[0], cl[0] + 1):
                    for gy in (cl[1] - 1, cl[1], cl[1] + 1):
                        for e_ in _EG.get((gx, gy), ()):
                            t = ((e_[0] - a[0]) * (b[0] - a[0]) + (e_[1] - a[1]) * (b[1] - a[1])) / L2
                            if 0.02 < t < 0.98:
                                q = (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
                                if math.dist(q, e_) < 0.3: hits.append((t, q))
            for t, q in sorted(set(hits)): out2.append({"x": round(q[0], 4), "y": round(q[1], 4)})
        d["points"] = out2
        for v in out2[1:-1]: _ends_.add((round(v["x"], 1), round(v["y"], 1))) if any(math.dist((v["x"], v["y"]), e_) < 0.3 for e_ in _EG.get((int(v["x"] // 30), int(v["y"] // 30)), ())) else None
    for d in cr:
        if d["type"] != "polyline" or len(d["points"]) < 3: continue
        out = d["points"]
        # re-simplify: the band-edge points on diagonals and the squeezed vertices that now sit almost on a
        # straight line go (0.6 ft), hop arcs (a bulge vertex and the one after it) are kept as they are
        keep_ = set()
        for i, v in enumerate(out):
            if v.get("bulge"): keep_.update((i, i + 1))
            if (round(v["x"], 1), round(v["y"], 1)) in _ends_: keep_.add(i)   # another cable ends here (T-junction)
        def _dps(a, b):
            if b - a < 2: return [a, b]
            pa, pb = (out[a]["x"], out[a]["y"]), (out[b]["x"], out[b]["y"])
            L = math.dist(pa, pb) or 1e-9
            k, dm = max(((i, abs((pb[0] - pa[0]) * (pa[1] - out[i]["y"]) - (pa[0] - out[i]["x"]) * (pb[1] - pa[1])) / L)
                         for i in range(a + 1, b)), key=lambda z: z[1])
            if dm <= 0.6: return [a, b]
            return _dps(a, k)[:-1] + _dps(k, b)
        idx = [0]; anchors_ = sorted(keep_ | {0, len(out) - 1})
        for a, b in zip(anchors_, anchors_[1:]):
            if b > a: idx += _dps(a, b)[1:]
        d["points"] = [out[i] for i in sorted(set(idx))]
    anchors = [(x + OX, y + OY) for nm_, x, y, *_r in INSERTS]
    G = _c.defaultdict(list)
    for a in anchors: G[(int(a[0] // 40), int(a[1] // 40))].append(a)
    for d in cr:
        if d["type"] != "text": continue
        p = (d["position"]["x"], d["position"]["y"])
        near = [a for dx in (-1, 0, 1) for dy in (-1, 0, 1) for a in G.get((int(p[0] // 40) + dx, int(p[1] // 40) + dy), ()) if math.dist(a, p) < 40]
        if near:
            a = min(near, key=lambda q: math.dist(q, p)); wa = W(a)
            d["position"] = {"x": round(wa[0] + p[0] - a[0], 4), "y": round(wa[1] + p[1] - a[1], 4)}
        else:
            wp = W(p); d["position"] = {"x": round(wp[0], 4), "y": round(wp[1], 4)}
    for c in copies:
        h = c["handles"][0]; s0 = TPL[h]["position"]
        t = (s0["x"] + c["dx"], s0["y"] + c["dy"]); wt = W(t)
        c["dx"], c["dy"] = round(wt[0] - s0["x"], 4), round(wt[1] - s0["y"], 4)
        if "mirrorX" in c: c["mirrorX"] = round(wt[0], 4)
    for k, (nm_, x, y, rot, mir, dyn) in enumerate(INSERTS):
        w_ = W((x + OX, y + OY)); INSERTS[k] = (nm_, w_[0] - OX, w_[1] - OY, rot, mir, dyn)
    # the sheets' clouds and map runs through the same squeeze, for layout_check --clouds-dwg (a cable end at a sheet's
    # cloud, or where the map's own run ends, is where the drawing stops, not a loose end)
    try:
        side = {"clouds": [], "conductors": []}
        for cfg_ in globals().get("ALL_PAGES", []):
            ex_ = json.load(open(cfg_["extract"]))
            ab = lambda q: (lambda d_: (d_["x"], d_["y"]))(P(*F(q)))
            side["clouds"].append([[round(v, 2) for v in W(ab(q))] for q in ex_["cloud"]])
            side["conductors"] += [[[round(v, 2) for v in W(ab(q))] for q in c_["pts"]] for c_ in ex_.get("conductors", [])]
        json.dump(side, open(sys.argv[1] + ".clouds.json", "w"))
    except Exception as e_: print("cloud sidecar not written:", e_)
    print(f"condensed: x {maps[0][-1][0] - maps[0][0][0]:.0f} -> {maps[0][-1][1] - maps[0][0][1]:.0f} ft, "
          f"y {maps[1][-1][0] - maps[1][0][0]:.0f} -> {maps[1][-1][1] - maps[1][0][1]:.0f} ft ({n_pts} vertices moved)")
if CONDENSE:
    _kp, _fr, _mg = (float(v) for v in _os.environ.get("SL_CONDENSE_ARGS", "6,0.15,2").split(","))
    _condense(keep=_kp, frac=_fr, margin=_mg)

_global_hops()

# every label in Ash's text style: a copy of the template's Standard 3.2 text (6C79, left-aligned on its baseline,
# like our creates) with its string, rotation, layer and colour edited; the create tool has no style field and the
# drawing default (General) is ~18% wider than Ash's Standard (2.84 vs 2.41 ft a character; Kevin 2026-12-01)
TXT_SRC = "6C79"
if TXT_SRC in TPL and TPL[TXT_SRC].get("style") == "Standard":
    _s = TPL[TXT_SRC]; keep = []
    for d in cr:
        if d["type"] != "text" or abs(d.get("height", H) - 3.2) > 0.01: keep.append(d); continue
        cid = f"t{len(copies)}"
        copies.append({"id": cid, "handles": [TXT_SRC], "dx": round(d["position"]["x"] - _s["position"]["x"], 4),
                       "dy": round(d["position"]["y"] - _s["position"]["y"], 4)})
        e = {"ref": f"{cid}:{TXT_SRC}", "text": d["text"]}
        if d.get("rotationDeg"): e["rotationDeg"] = d["rotationDeg"]
        if d["layer"] != _s["layer"]: e["layer"] = d["layer"]
        if d.get("colorIndex") is not None: e["colorIndex"] = d["colorIndex"]
        edits.append(e)
    cr = keep
for _d in cr: _d.pop("_lk", None)
job = {"version": 1, "creates": cr, "copies": copies, "edits": edits, "erase": erase}
json.dump(job, open(sys.argv[1], "w"), indent=1)
xs = [p["x"] for c in cr if "points" in c for p in c["points"]]; ys = [p["y"] for c in cr if "points" in c for p in c["points"]]
print(len(cr), "creates,", len(copies), "copies,", len(edits), "edits,", len(erase), "erase; extents",
      round(min(xs)), round(min(ys)), round(max(xs)), round(max(ys)))
