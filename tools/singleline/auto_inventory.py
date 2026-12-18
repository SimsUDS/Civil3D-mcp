"""Device inventory of one circuit-map page, driven by the map's own labels (glyph_reader.py) and vector symbols.

python auto_inventory.py <pdf> <page0> <extract.json> <text.json> <out.json> --to-ref s,ax,ay,bx,by

The label prefix says what a device is; the geometry next to the label says where and how:
  GS / OS #   gear switch: the small box with way circles inside it; ways = circles, left to right; a red stroke
              leaving a way is a tie (its red name is the nearest red text)
  V #         vault / structure box (a box on the line; groups with a switch named in the same label stack)
  M # / X #   structure box on the line
  P #         transformer box (the box under the label)
  PD / PS #   pole switch: the black circle holding "PD"+number; the line point nearest the circle carries the
              switch, closed (an X across the line) or open (a bar / the line breaks); the pole number under it
  #####E      pole number: a pole on the nearest overhead run, unless a pothead or pole switch owns it
  triangle    pothead (extract_page.py triangles)
Everything is written in the page-1 reference frame (the generator's T() maps it to drawing feet).
"""
import json, math, re, sys
import fitz

pdf, pi, extp, txtp, out = sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4], sys.argv[5]
S, AX, AY, BX, BY = map(float, sys.argv[sys.argv.index("--to-ref") + 1].split(",")) if "--to-ref" in sys.argv else (1, 0, 0, 0, 0)
ref = lambda p: (AX + S * (p[0] - BX), AY + S * (p[1] - BY))
page = fitz.open(pdf)[pi]
E = json.load(open(extp)); TX = json.load(open(txtp))["lines"]
poly = E["cloud"]
def inside(pt):
    x, y = pt; c = False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1): c = not c
    return c
def sd(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]; L2 = dx * dx + dy * dy
    t = 0 if L2 == 0 else max(0, min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2))
    return math.dist(p, (a[0] + t * dx, a[1] + t * dy)), (a[0] + t * dx, a[1] + t * dy)
def col(d, k):
    c = d.get(k); return tuple(round(v, 2) for v in c) if c else None

# raw primitives (page coordinates)
D = page.get_drawings()
# symbol scale (see extract_page.py): small-scale sheets draw symbols ~k times the normal size, all in hairlines
_pc = sorted(d["rect"].width for d in D if d.get("color") and tuple(round(v, 2) for v in d["color"]) == (0, 0.58, 1)
             and d["type"] == "s" and abs(d["rect"].width - d["rect"].height) < 0.3 and d["rect"].width > 0.5)
K = round(_pc[len(_pc) // 2] / 3.7, 3) if _pc else 1.0
if 0.8 <= K <= 1.25: K = 1.0
ANYW = K < 0.8
circles_small, circles_big, red_strokes, red_arrows, bars, rings = [], [], [], [], [], []
for d in D:
    r = d["rect"]; kinds = [it[0] for it in d["items"]]
    c_ = ((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)
    if d["type"] == "s" and kinds and all(k == "c" for k in kinds) and len(kinds) == 4 and col(d, "color") == (0, 0, 0):
        if 0.4 * K < r.width < 1.4 * K: circles_small.append((c_, r.width))
        elif 5 * K < r.width < 22 * K: circles_big.append((c_, r.width / 2))
    # pole-switch circles are drawn as 30-60 sided polygons
    if d["type"] == "s" and col(d, "color") == (0, 0, 0) and kinds.count("l") >= 24 and 6 * K < r.width < 22 * K and abs(r.width - r.height) < 0.6 * max(K, 0.5):
        pts = [(it[1].x, it[1].y) for it in d["items"] if it[0] == "l"]
        rr = [math.dist(p, c_) for p in pts]
        if max(rr) - min(rr) < 0.08 * r.width: circles_big.append((c_, r.width / 2))
    if d["type"] == "s" and col(d, "color") == (1, 0, 0) and (0.7 < (d.get("width") or 0) < 1.3 or ANYW):
        for it in d["items"]:
            if it[0] == "l": red_strokes.append(((it[1].x, it[1].y), (it[2].x, it[2].y)))
    # neutral ring markers along a run (green or black filled dots): the "wN" of OH3PHwN / OH1PHwN
    if d["type"] in ("f", "fs") and col(d, "fill") in ((0, 1, 0), (0, 0, 0)) and kinds.count("c") >= 4 and             0.8 * K < r.width < 2.4 * K and abs(r.width - r.height) < 0.3:
        rings.append(c_)
    # ... or stroked rings in the cable colour, heavier than a switch's way circle (0.72 pt line vs 0.48)
    if d["type"] == "s" and kinds == ["c"] * 4 and col(d, "color") in ((0, 1, 0), (0, 0, 0)) and             ((d.get("width") or 0) >= 0.6 or ANYW) and 1.0 * K < r.width < 2.4 * K and abs(r.width - r.height) < 0.3:
        rings.append(c_)
    if d["type"] == "fs" and col(d, "fill") == (1, 0, 0) and 1.5 * K < max(r.width, r.height) < 5 * K:   # arrows (letters are fill only)
        red_arrows.append(c_)
    if d["type"] == "s" and col(d, "color") == (0, 0, 0) and ((d.get("width") or 0) >= 0.9 or ANYW):
        for it in d["items"]:
            if it[0] == "l" and 1.0 * K < math.dist((it[1].x, it[1].y), (it[2].x, it[2].y)) < 6 * K:
                bars.append(((it[1].x, it[1].y), (it[2].x, it[2].y)))
# device symbols (Kevin 2026-12-01, page 15 vs Ash): a pad transformer is a box with the fuse squiggle (curved strokes)
# inside it; elbows are the ">>" chevrons (two-stroke V's) on its cable; a 1-phase BURD/PM is a filled black dot
squiggles, chevrons, dots1p = [], [], []
for d in D:
    r = d["rect"]; kinds = [it[0] for it in d["items"]]; c_ = ((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)
    # the fuse zig-zag: one stroke of 8+ short straight pieces (a gear switch's circles and blades never look like it)
    if d["type"] == "s" and col(d, "color") == (0, 0, 0) and set(kinds) == {"l"} and len(kinds) >= 8 and             max(r.width, r.height) < 2.5 * K and min(r.width, r.height) < 1.0 * K:
        squiggles.append(c_)
    if d["type"] == "s" and col(d, "color") == (0, 0, 0) and kinds == ["l", "l"]:
        (a1, b1), (a2, b2) = [((it[1].x, it[1].y), (it[2].x, it[2].y)) for it in d["items"]]
        if math.dist(b1, a2) < 0.05 and 0.6 * K < math.dist(a1, b1) < 3.2 * K and 0.6 * K < math.dist(a2, b2) < 3.2 * K                 and math.dist(a1, b2) > 0.4 * K: chevrons.append(b1)
    if d["type"] == "fs" and col(d, "fill") == (0, 0, 0) and kinds.count("l") + kinds.count("c") >= 8 and             3.5 * K < r.width < 6.5 * K and abs(r.width - r.height) < 0.3 * max(K, 0.5):
        dots1p.append(c_)
# closed pole switches: an X = two short single strokes crossing near both their middles (any cable colour). On
# hairline sheets the X is kept out of the conductors, and an open switch's two parallel bars ("| |") came out as two
# short chains, so counting short chains read PD 0034 / PD 0010 closed and PD 0087 open (Ash: the reverse)
_sing = []
for d in D:
    if d["type"] == "s" and col(d, "color") in ((0, 1, 0), (0, 0, 0)) and len(d["items"]) == 1 and d["items"][0][0] == "l":
        a_, b_ = (d["items"][0][1].x, d["items"][0][1].y), (d["items"][0][2].x, d["items"][0][2].y)
        if 1.2 * K < math.dist(a_, b_) < 10 * K: _sing.append((a_, b_))
xcentres = []
for i_, (p_, q_) in enumerate(_sing):
    m_ = ((p_[0] + q_[0]) / 2, (p_[1] + q_[1]) / 2)
    for r_, t_ in _sing[i_ + 1:]:
        if math.dist(m_, ((r_[0] + t_[0]) / 2, (r_[1] + t_[1]) / 2)) > 6 * K: continue
        dd = (q_[0] - p_[0]) * (t_[1] - r_[1]) - (q_[1] - p_[1]) * (t_[0] - r_[0])
        if abs(dd) < 1e-9: continue
        u = ((r_[0] - p_[0]) * (t_[1] - r_[1]) - (r_[1] - p_[1]) * (t_[0] - r_[0])) / dd
        v = ((r_[0] - p_[0]) * (q_[1] - p_[1]) - (r_[1] - p_[1]) * (q_[0] - p_[0])) / dd
        L1_, L2_ = math.dist(p_, q_), math.dist(r_, t_)
        # an X has two arms of about the same length (a tap's slash across a short dash is not an X)
        if 0.25 < u < 0.75 and 0.25 < v < 0.75 and max(L1_, L2_) < 1.6 * min(L1_, L2_):
            xcentres.append((p_[0] + u * (q_[0] - p_[0]), p_[1] + u * (q_[1] - p_[1])))
# open pole switches: two short parallel strokes side by side ("| |") across a run
barpairs = []
for i_, (p_, q_) in enumerate(_sing):
    L1 = math.dist(p_, q_); u1 = ((q_[0] - p_[0]) / L1, (q_[1] - p_[1]) / L1); m1 = ((p_[0] + q_[0]) / 2, (p_[1] + q_[1]) / 2)
    for r_, t_ in _sing[i_ + 1:]:
        L2 = math.dist(r_, t_); m2 = ((r_[0] + t_[0]) / 2, (r_[1] + t_[1]) / 2)
        if not (0.2 * K < math.dist(m1, m2) < 4.5 * K) or abs(L1 - L2) > 0.3 * max(L1, L2): continue
        u2 = ((t_[0] - r_[0]) / L2, (t_[1] - r_[1]) / L2)
        if abs(u1[0] * u2[1] - u1[1] * u2[0]) > 0.1: continue           # not parallel
        dm = ((m2[0] - m1[0]) / math.dist(m1, m2), (m2[1] - m1[1]) / math.dist(m1, m2))
        if abs(dm[0] * u1[0] + dm[1] * u1[1]) > 0.3: continue           # side by side, not end to end
        barpairs.append(((m1[0] + m2[0]) / 2, (m1[1] + m2[1]) / 2))
# half-wave strokes (one stroke of 12+ short pieces, ~3.4k x 1.4k): two end to end make the map's S-curve. Next to a
# green "M" circle the S is the primary meter's fuse (SGL_PRI_MTR draws it); anywhere else it is a fuse on the line,
# SGL_BLF (Kevin 2026-12-01, page 15)
waves, meter_circles, small_waves = [], [], []
for d in D:
    r = d["rect"]; kinds = [it[0] for it in d["items"]]; c_ = ((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)
    if d["type"] == "s" and col(d, "color") in ((0, 1, 0), (0, 0, 0)) and set(kinds) == {"l"} and len(kinds) >= 7:
        lo, hi = sorted((r.width, r.height))            # detail sheets draw a half-wave in 8 pieces, overviews in 12+
        if 2.5 * K < hi < 4.5 * K and 0.8 * K < lo < 2.0 * K: waves.append(c_)
    # the small fuse wave beside a fused pothead's triangle: 6+ pieces, ~1.15k x 0.6k, clearly longer than tall
    if d["type"] == "s" and col(d, "color") in ((0, 1, 0), (0, 0, 0)) and set(kinds) == {"l"} and len(kinds) >= 6:
        lo, hi = sorted((r.width, r.height))
        if 0.8 * K < hi < 1.7 * K and 0.3 * K < lo < 1.0 * K and hi > 1.3 * lo: small_waves.append(c_)
    if d["type"] in ("s", "fs") and col(d, "color") == (0, 1, 0) and kinds.count("l") >= 20 and             5 * K < r.width < 9 * K and abs(r.width - r.height) < 0.5 * max(K, 0.5):
        meter_circles.append((c_, r.width / 2))
s_curves = []
for i_, a_ in enumerate(waves):
    for b_ in waves[i_ + 1:]:
        if math.dist(a_, b_) < 4.5 * K: s_curves.append(((a_[0] + b_[0]) / 2, (a_[1] + b_[1]) / 2))
# concentric duplicates (the map draws each way circle twice)
ways = []
for c_, w in circles_small:
    if not any(math.dist(c_, q) < 0.3 for q, _w in ways): ways.append((c_, w))

lines = [r for r in TX if inside(r["c_ref"])]
for r in TX:                                    # pole numbers end in E: the traced E reads as F (before anything uses them)
    if r["fill"] == [0.0, 0.0, 0.0] and re.fullmatch(r"[\d?]{5,8}F", r["text"]): r["text"] = r["text"][:-1] + "E"
black = [r for r in lines if r["fill"] == [0.0, 0.0, 0.0]]
black_all = [r for r in TX if r["fill"] == [0.0, 0.0, 0.0]]          # names of devices sitting on the cloud's edge
CABLE_TXT = re.compile(r"#?\d+(/\d+)?\s*(A|C|JCN|CLP|JCN C)$")
red = [r for r in TX if r["fill"] == [1.0, 0.0, 0.0] and not CABLE_TXT.match(r["text"])]   # tie names (not red cable sizes)
# boxes in page coordinates (extract boxes are in the reference frame)
to_page = lambda p: (BX + (p[0] - AX) / S, BY + (p[1] - AY) / S)
boxes = [{"c": to_page(b["c"]), "w": b["w"] / S, "h": b["h"] / S, "c_ref": b["c"], "wide": b.get("wide", False)} for b in E["boxes"]]
conds = [[to_page(p) for p in c["pts"]] for c in E["conductors"]]
# the short strokes of a pole switch's X are symbol lines, not the circuit: leave chains under 9 pt out when looking
# for "the line" (PD 6397 took its angle from an X arm and sat skewed off the run)
csegs = [(a, b) for c in conds if sum(math.dist(p, q) for p, q in zip(c, c[1:])) >= 9 * K
         for a, b in zip(c, c[1:]) if math.dist(a, b) > 0.2]
def nearest_line(p, maxd):
    best = None
    for a, b in csegs:
        d, q = sd(p, a, b)
        if d < maxd and (best is None or d < best[0]): best = (d, q, a, b)
    return best

for b in boxes:
    b["pad"] = any(abs(q[0] - b["c"][0]) < b["w"] / 2 and abs(q[1] - b["c"][1]) < b["h"] / 2 for q in squiggles)
    b["elbows"] = sum(1 for q in chevrons if abs(q[0] - b["c"][0]) < b["w"] / 2 + 4 * K and abs(q[1] - b["c"][1]) < b["h"] / 2 + 4 * K)
DOTS = [{"c": c_, "c_ref": ref(c_), "elbows": sum(1 for q in chevrons if math.dist(q, c_) < 8 * K)} for c_ in dots1p if inside(ref(c_))]
used_dots = set()
inv = {"k": K, "page": pi, "switches": [], "boxes": [], "pole_switches": [], "poles": [], "potheads": [], "ties": [],
       "transformers": [], "fis": [], "unmatched_labels": [], "rings_ref": []}
used_boxes = set()
def box_near(p, maxd=14 * K, pred=lambda b: True):
    best = None
    for k, b in enumerate(boxes):
        if k in used_boxes or not pred(b): continue
        d = math.dist(p, b["c"])
        if d < maxd and (best is None or d < best[0]): best = (d, k)
    return best[1] if best else None
def in_box(p, b, m=0.4 * K): return abs(p[0] - b["c"][0]) <= b["w"] / 2 + m and abs(p[1] - b["c"][1]) <= b["h"] / 2 + m

# 1. gear switches, junction bars and PMEs: boxes holding way circles, typed by the name printed with them. The name
# sits in the label stack above the way numbers, often 30-60 pt off (Lawrence), so names and boxes are paired by one
# best assignment (labels above the box preferred). A box with circles but no name is NOT a switch: it is a pad
# (reviewer, Lawrence: 8 pads / PMEs had become SGL_SW_2W_RAM)
sw_labels = []
for r in black_all:
    for w_ in r["text"].split():
        if re.fullmatch(r"(GS|OS|BS)\d{4}|J\d{3}[A-Z]?|PM[EH]\d{4}", w_): sw_labels.append(dict(r, text=w_))
bs_labels = [r for r in sw_labels if r["text"].startswith("BS")]
sw_labels = [r for r in sw_labels if not r["text"].startswith("BS")]   # BS = circle switches, read below
_cand = [k for k, b in enumerate(boxes) if not b["pad"] and len([c_ for c_, _w in ways if in_box(c_, b)]) >= 2]
_name_of = {}
if _cand and sw_labels:
    import numpy as _np
    from scipy.optimize import linear_sum_assignment as _lsa
    M = _np.full((len(_cand), len(sw_labels)), 1e6)
    for i_, k in enumerate(_cand):
        bc = boxes[k]["c"]
        for j_, r in enumerate(sw_labels):
            d = math.dist(r["c"], bc)
            # a label whose own box (a non-switch box, e.g. the PME4804 pad) sits far nearer than this one is not
            # this box's name (PME4804 took GS4800's box on Roma)
            own = min((math.dist(r["c"], b2["c"]) for k2, b2 in enumerate(boxes) if k2 not in _cand), default=1e9)
            if d < 60 * K and not (own < 15 * K and own * 2.0 < d): M[i_, j_] = d + (0 if r["c"][1] < bc[1] + boxes[k]["h"] / 2 else 15 * K)   # beside the box (GS4800) is not below it
    for i_, j_ in zip(*_lsa(M)):
        if M[i_, j_] < 1e6: _name_of[_cand[i_]] = sw_labels[j_]
# a switch with no GS number under a red boxed RCS note ("V5093275 / RCS1244 / POS 5", Roma): named by its RCS, the red
# V# of the note is its vault (block_conventions: SGL_RMT_SW note above the switch)
_red_rcs = [r for r in TX if r.get("fill") == [1.0, 0.0, 0.0] and re.fullmatch(r"RCS\s?\d{4}", r["text"].strip())]
for k in _cand:
    if k in _name_of: continue
    b = boxes[k]
    rc = min((r for r in _red_rcs if 0 < b["c"][1] - r["c"][1] < 30 * K and abs(r["c"][0] - b["c"][0]) < 20 * K),
             key=lambda r: math.dist(r["c"], b["c"]), default=None)
    if rc is None: continue
    vr = next((r["text"] for r in TX if r.get("fill") == [1.0, 0.0, 0.0] and re.fullmatch(r"V\d{7}", r["text"].strip())
               and abs(r["c"][0] - rc["c"][0]) < 8 * K and 0 < rc["c"][1] - r["c"][1] < 6 * K), None)
    _name_of[k] = dict(rc, text=rc["text"].replace(" ", ""), vault_red=vr)
for k in _cand:
    if k not in _name_of and not boxes[k]["wide"]: boxes[k]["pad"] = True; boxes[k]["unnamed_ways"] = True   # a pad or 1P pad, not a switch
# a GS / OS / BS name that was read always makes a switch (reviewer: GS4588 read but no switch): the nearest box below
# it, even if its way circles did not read; ways then = cable ends meeting the box floor
_used_names = {id(v) for v in _name_of.values()}
for r in sw_labels:
    # BS switches are drawn as circles (T/L/R, fused S-curve), never boxes: BS0184 / BS6094 had taken pad boxes
    if id(r) in _used_names or not re.fullmatch(r"(GS|OS)\d{4}", r["text"]): continue
    kk = min((k for k, b in enumerate(boxes) if k not in _name_of and 3 * K < max(b["w"], b["h"]) and math.dist(b["c"], r["c"]) < 60 * K),
             key=lambda k: math.dist(boxes[k]["c"], r["c"]) + (0 if boxes[k]["c"][1] > r["c"][1] else 15 * K), default=None)
    if kk is None: continue
    b = boxes[kk]
    fl = b["c"][1] + b["h"] / 2
    ends = sorted({round(p[0], 1) for c in conds for p in (c[0], c[-1]) if abs(p[1] - fl) < 3 * K and abs(p[0] - b["c"][0]) < b["w"] / 2 + 1 * K})
    if len(ends) < 2: continue
    _name_of[kk] = r; b["pad"] = False
    for x_ in ends: ways.append(((x_, fl - 0.8 * K), 0.6))      # synthetic way points on the floor
# a PME / PMH name with no box: the nearest free box below or beside it, fused pads included (PME4804's box holds a
# fuse curl, so it was a pad and v11 lost the PME that v10 had)
_used_names = {id(v) for v in _name_of.values()}
for r in sw_labels:
    if id(r) in _used_names or not re.fullmatch(r"PM[EH]\d{4}", r["text"]): continue
    kk = min((k for k, b in enumerate(boxes) if k not in _name_of and not b["wide"] and math.dist(b["c"], r["c"]) < 20 * K),
             key=lambda k: math.dist(boxes[k]["c"], r["c"]), default=None)
    if kk is not None: _name_of[kk] = r; boxes[kk]["pad"] = False
for k, b in enumerate(boxes):
    if k not in _name_of: continue
    w_in = sorted([c_ for c_, _w in ways if in_box(c_, b)], key=lambda q: q[0])
    lab = _name_of[k]
    name = lab["text"]
    if name.startswith("PM"):                       # a PME / PMH: its own block, typed by its way count
        used_boxes.add(k)
        # the printed way numbers over the box decide the count: PMH5981 has 4 circles (two blade ends between
        # its ways "1 2"), Ash draws PME_05
        nums = [r_ for r_ in black_all if re.fullmatch(r"[1-6]( [1-6])*", r_["text"].strip())
                and abs(r_["c"][0] - b["c"][0]) < b["w"] / 2 + 2 * K and 0 < (b["c"][1] - b["h"] / 2) - r_["c"][1] < 8 * K]
        nn = max((int(d_) for r_ in nums for d_ in r_["text"].split()), default=0)
        if 2 <= nn < len(w_in):
            xs_ = sorted(w_in, key=lambda q: q[0]); w_in = [xs_[0]] + ([xs_[-1]] if nn == 2 else
                  [xs_[round(i * (len(xs_) - 1) / (nn - 1))] for i in range(1, nn)])
        # four circles in a line, the middle two touching (blade ends): two ways at the ends (Ash PME4599 / 6061 PME_05)
        if len(w_in) == 4:
            ax_ = 0 if b["w"] >= b["h"] else 1; wl = sorted(w_in, key=lambda q: q[ax_])
            if abs(wl[2][ax_] - wl[1][ax_]) < 1.5 * K and max(abs(q[1 - ax_] - b["c"][1 - ax_]) for q in wl) < 1.5 * K: w_in = [wl[0], wl[3]]
        inv.setdefault("pmes", []).append({"name": name, "ways": max(2, len(w_in)), "thin": min(b["w"], b["h"]) < 0.58 * max(b["w"], b["h"]),
                                           "horiz": b["w"] >= b["h"], "c_ref": ref(b["c"]), "w": b["w"] * S, "h": b["h"] * S,
                                           "way_ref": [ref(q) for q in w_in], "label_ref": ref(lab["c"])})
        continue
    used_boxes.add(k)
    ties = {}
    for wi, wc in enumerate(w_in):
        # the red tie leg starts at the way circle, or under an open blade's foot (GS2818 way 3)
        leg = [s for s in red_strokes if min(math.dist(wc, s[0]), math.dist(wc, s[1])) < 1.2 * K
               or any(abs(q[0] - wc[0]) < 1.4 * K and 1.0 * K < q[1] - wc[1] < 8 * K and abs(q[1] - wc[1]) < abs(max(s[0][1], s[1][1]) - wc[1]) + 0.01 for q in (s[0], s[1]))]
        if leg:
            far = max((p for s in leg for p in s), key=lambda p: math.dist(p, wc))
            tn = min(red, key=lambda r: math.dist(r["c"], far), default=None)
            ties[wi] = tn["text"] if tn and math.dist(tn["c"], far) < 30 * K else "TIE"
    vlab = None
    if lab:   # a V# stacked with the switch's label (same label stack) is its vault
        v = [r for r in black_all if re.fullmatch(r"V\d{7}", r["text"]) and abs(r["c"][0] - lab["c"][0]) < 8 * K and 0 < lab["c"][1] - r["c"][1] < 5 * K]
        vlab = v[0]["text"] if v else lab.get("vault_red")
    # RAG gear: the map writes R (A G) beside the way numbers; otherwise RAM
    rag = any(("R" in r["text"].split() or r["text"] in ("RAG",)) and abs(r["c"][0] - b["c"][0]) < b["w"] / 2 + 8 * K
              and abs(r["c"][1] - b["c"][1]) < b["h"] / 2 + 6 * K for r in black_all)
    # open ways = the blade drawn from the way circle slants (GS5700 2 and 4, GS7379 1 and 4); a straight blade is
    # closed, tie or not (Ash matches the map every time; v11 opened the tie ways instead)
    _open = []
    for wi, wc in enumerate(w_in):
        best = None
        for d in D:
            if d["type"] != "s" or col(d, "color") not in ((0, 0, 0), (0, 1, 0), (1, 0, 0)): continue
            for it in d["items"]:
                if it[0] != "l": continue
                for p_, q_ in (((it[1].x, it[1].y), (it[2].x, it[2].y)), ((it[2].x, it[2].y), (it[1].x, it[1].y))):
                    # the blade starts just under the circle (GS5700 way 2: 1.5 pt off, 13 deg)
                    if math.dist(p_, wc) < 2.2 * K and p_[1] > wc[1] - 0.5 * K and q_[1] - p_[1] > 1.5 * K and abs(q_[0] - wc[0]) < 2.5 * K                             and (best is None or q_[1] - p_[1] > best[1] - best[0]):
                        best = (p_[1], q_[1], abs(q_[0] - p_[0]))
        if best and math.degrees(math.atan2(best[2], best[1] - best[0])) > 8: _open.append(wi)
    # a ground mark (short bar 2-10 pt under a way, its stem up to the way) = SGL_CAP at that way (Ash J495 legs 2/3,
    # GS0136 / GS5700 open ways)
    _caps = []
    for wi, wc in enumerate(w_in):
        for p_, q_ in _sing:
            if abs(q_[1] - p_[1]) > 0.15 * math.dist(p_, q_) or not (0.8 * K < math.dist(p_, q_) < 3.5 * K): continue
            m_ = ((p_[0] + q_[0]) / 2, (p_[1] + q_[1]) / 2)
            if abs(m_[0] - wc[0]) < 1.5 * K and 2 * K < m_[1] - wc[1] < 10 * K: _caps.append(wi); break
    _caps = [k_ for k_ in _caps if k_ in _open]          # a ground hangs off an open blade (GS0137 way 1 carries a cable)
    inv["switches"].append({"open": _open, "name": name, "ways": len(w_in), "c_ref": ref(b["c"]), "w": b["w"] * S, "h": b["h"] * S, "caps": _caps,
                            "type": "JBAR" if name.startswith("J") else ("RAG" if rag else "RAM"),
                            "way_ref": [ref(q) for q in w_in], "ties": ties, "vault": vlab,
                            "label_ref": ref(lab["c"]) if lab else None})
# junction bars drawn without a box (J496, J573 on Lawrence): the J name sits over a row of way circles joined by a
# bar. A row of 2+ ways just under the J label beats a nearby box (J495 had taken a structure box beside it)
def _cap_ways(w_in):
    out = []
    for wi, wc in enumerate(w_in):
        for p_, q_ in _sing:
            if abs(q_[1] - p_[1]) > 0.15 * math.dist(p_, q_) or not (0.8 * K < math.dist(p_, q_) < 3.5 * K): continue
            m_ = ((p_[0] + q_[0]) / 2, (p_[1] + q_[1]) / 2)
            if abs(m_[0] - wc[0]) < 1.5 * K and 2 * K < m_[1] - wc[1] < 10 * K: out.append(wi); break
    return out
_boxed = [boxes[k] for k in _name_of if not _name_of[k]["text"].startswith("J")]
for r in sw_labels:
    if not re.fullmatch(r"J\d{3}[A-Z]?", r["text"]): continue      # J303A / J637A (Hunt) carry a letter
    lx, ly = r["c"]
    cand = [c_ for c_, _w in ways if abs(c_[0] - lx) < 20 * K and -4 * K < c_[1] - ly < 12 * K and not any(in_box(c_, b) for b in _boxed)]
    rows = []
    for c_ in sorted(cand, key=lambda q: q[1]):
        if rows and abs(rows[-1][-1][1] - c_[1]) < 0.6 * K: rows[-1].append(c_)
        else: rows.append([c_])
    rows = [sorted(rw) for rw in rows if len(rw) >= 2]
    if not rows: continue
    rw = max(rows, key=lambda rw: (len(rw), -abs(rw[0][1] - ly)))
    old = next((s_ for s_ in inv["switches"] if s_["name"] == r["text"]), None)
    if old and old["ways"] >= len(rw): continue
    if old:                                      # free the box the J name had taken (J495 / J496 took pads P5319466 / P5770324)
        inv["switches"].remove(old)
        for k_, b_ in enumerate(boxes):
            if math.dist(ref(b_["c"]), old["c_ref"]) < 0.01: used_boxes.discard(k_)
    cx = (rw[0][0] + rw[-1][0]) / 2; cy = sum(q[1] for q in rw) / len(rw)
    inv["switches"].append({"name": r["text"], "ways": len(rw), "c_ref": ref((cx, cy)), "w": (rw[-1][0] - rw[0][0] + 2 * K) * S,
                            "h": 2 * K * S, "caps": _cap_ways(rw), "type": "JBAR", "way_ref": [ref(q) for q in rw], "ties": {},
                            "vault": next((t_["text"] for t_ in black_all if re.fullmatch(r"[VX]\d{7}", t_["text"])
                                           and abs(t_["c"][0] - r["c"][0]) < 10 * K and 0 < r["c"][1] - t_["c"][1] < 6 * K), None),
                            "label_ref": ref(r["c"]), "boxless": True})
# BS switches: a circle on the line (Ash: SGL_SW_3W when the map letters its T / L / R legs, SGL_BURD_SW_FUSED when a
# fuse curve is drawn inside it; BS0184 / BS3970 / BS6094 / BS4066). Rotation from the T leg or the cable axis
inv["bs_switches"] = []
_ps_circ = [c_ for c_, rad in circles_big if any(math.dist(r["c"], c_) < rad and re.match(r"(PD|PS|RSR|RCS)", r["text"]) for r in black)]
_bs_used = set()
for r in bs_labels:
    cands = [(math.dist(c_, r["c"]), i, c_, rad) for i, (c_, rad) in enumerate(circles_big)
             if i not in _bs_used and c_ not in _ps_circ and 3 * K < rad < 9 * K and math.dist(c_, r["c"]) < 30 * K]
    if not cands: continue
    _d, i, c_, rad = min(cands); _bs_used.add(i)
    if not inside(ref(c_)): continue
    _v = [t_ for t_ in black_all if re.fullmatch(r"V\d{7}", t_["text"]) and abs(t_["c"][0] - r["c"][0]) < 10 * K and 0 < r["c"][1] - t_["c"][1] < 6 * K]
    _vault = _v[0]["text"] if _v else None
    lets = {}
    for t_ in TX:
        if t_["fill"] == [0.0, 0.0, 0.0] and t_["text"].strip() in ("T", "L", "R") and math.dist(t_["c"], c_) < rad + 5 * K:
            lets.setdefault(t_["text"].strip(), t_["c"])
    fuse = any(d["type"] == "s" and len(d["items"]) >= 6 and d["rect"].width < 1.6 * rad and d["rect"].height < 1.6 * rad
               and math.dist(((d["rect"].x0 + d["rect"].x1) / 2, (d["rect"].y0 + d["rect"].y1) / 2), c_) < 0.5 * rad for d in D)
    ends = [p for cc in conds for p in (cc[0], cc[-1]) if rad - 1.5 * K < math.dist(p, c_) < rad + 3 * K]
    if "T" in lets and len(lets) >= 2:
        v = (lets["T"][0] - c_[0], lets["T"][1] - c_[1])           # page y points down
        rot = {0: 0, 1: 90, 2: 180, 3: 270}[round(((math.degrees(math.atan2(-v[1], v[0])) - 90) % 360) / 90) % 4]
        a_ = math.radians(rot); lx = lambda q: (q[0] - c_[0]) * math.cos(a_) - (c_[1] - q[1]) * math.sin(a_)
        left = min((k_ for k_ in lets if k_ != "T"), key=lambda k_: lx(lets[k_]))
        vis = ("LTR" if left == "L" else "RTL") + "-UP"
        inv["bs_switches"].append({"name": r["text"], "block": "SGL_SW_3W", "c_ref": ref(c_), "rot": rot, "vis": vis,
                                   "label_ref": ref(r["c"]), "r": rad * S, "vault": _vault})
    else:
        if ends:
            ang = math.degrees(math.atan2(-(ends[0][1] - c_[1]), ends[0][0] - c_[0])) % 180
            rot = 270 if 45 < ang < 135 else 0          # Ash BS4066 (vertical) r270
        else: rot = 0
        inv["bs_switches"].append({"name": r["text"], "block": "SGL_BURD_SW_FUSED" if fuse or not lets else "SGL_SW_3W",
                                   "c_ref": ref(c_), "rot": rot, "vis": "Closed" if fuse or not lets else "LTR-UP", "label_ref": ref(r["c"]), "r": rad * S, "fuse": fuse, "vault": _vault})
sw_labels = sw_labels + bs_labels
# gate: every GS / OS / BS / J name read on the sheet must become a switch, or is logged as a failure
_made = {s_["name"] for s_ in inv["switches"]} | {s_["name"] for s_ in inv.get("pmes", [])} | {s_["name"] for s_ in inv["bs_switches"]}
inv["switch_failures"] = sorted({r["text"] for r in sw_labels if r["text"] not in _made and inside(ref(r["c"]))})
if inv["switch_failures"]: print("switch names with no switch:", " ".join(inv["switch_failures"]))
# 2. pole switches: black circles holding PD / PS text
for c_, rad in circles_big:
    t_in = [r for r in black if math.dist(r["c"], c_) < rad]
    words = " ".join(r["text"] for r in sorted(t_in, key=lambda r: r["c"][1]))
    m = re.match(r"(PD|PS|RCS|RSR)\s*(\d{3,4})", words)    # RSR 6430: a recloser on its line (Putter B3)          # RCS 5861: a remote-controlled pole switch (Putter A1)
    if not m: continue
    ln = nearest_line(c_, rad + 12 * K)
    # on every sheet the switch is where its X or "| |" is drawn, not on whichever run passes nearest the circle
    # (QC Ash 1: PD 0034 / PD 0010 went onto the 2.4KV SL above their green run)
    _sym = min(xcentres + barpairs, key=lambda q: math.dist(q, c_), default=None)
    if not ANYW and _sym and math.dist(_sym, c_) < rad + 14 * K:
        _ln = nearest_line(_sym, 3 * K)
        if _ln: ln = _ln
    if ANYW:
        # the switch is where its X or "| |" is drawn, not on whichever run passes nearest the circle (PD 0008's
        # circle sits nearer the X5735794 row than the vertical run its bars cross)
        # a single bar square across a run (PD 0021's open switch beside its red tie)
        bars1 = []
        for p_, q_ in _sing:
            m_ = ((p_[0] + q_[0]) / 2, (p_[1] + q_[1]) / 2)
            if math.dist(m_, c_) > rad + 14 * K: continue
            ln_ = nearest_line(m_, 0.5 * K)
            if not ln_: continue
            a_, b_ = ln_[2], ln_[3]; La, Lb = math.dist(a_, b_), math.dist(p_, q_)
            if La > 0 and abs(((b_[0] - a_[0]) * (q_[0] - p_[0]) + (b_[1] - a_[1]) * (q_[1] - p_[1])) / (La * Lb)) < 0.2: bars1.append(m_)
        sym = min(xcentres + barpairs, key=lambda q: math.dist(q, c_), default=None)
        if sym is None or math.dist(sym, c_) >= rad + 14 * K:
            sym = min(bars1, key=lambda q: math.dist(q, c_), default=None)
        if sym and math.dist(sym, c_) < rad + 14 * K:
            ln2 = nearest_line(sym, 3 * K)
            if ln2: ln = ln2
    pt = ln[1] if ln else c_
    # closed: two short crossing strokes (an X) at the line point; open: a bar across the line or a break there
    near_bars = [s for s in bars if sd(pt, *s)[0] < 2.0 * K]
    xarms = [cc for cc in conds if sum(math.dist(a, b) for a, b in zip(cc, cc[1:])) < 9 * K and
             min(math.dist(p, pt) for p in cc) < 6 * K]
    # closed = an X (two short strokes crossing near their middles) at the switch; on any sheet (reviewer, Lawrence
    # PS 0365 read open). Short chains only count on normal sheets and only when no bars lie across the line
    if any(math.dist(xc, pt) < 8 * K for xc in xcentres): state = "closed"
    elif ANYW: state = "open"
    elif any(math.dist(bp, pt) < 8 * K for bp in barpairs): state = "open"   # "| |" across the run, any colour (Ash 00790 PD 0034/0010/0008, green)
    else: state = "closed" if len(xarms) >= 2 and not near_bars else "open"
    pole = min((r for r in black if re.fullmatch(r"\d{5,8}E", r["text"])), key=lambda r: math.dist(r["c"], c_), default=None)
    inv["pole_switches"].append({"name": f"{m.group(1)} {m.group(2)}", "circle_ref": ref(c_), "r": rad * S,
                                 "line_ref": ref(pt), "state": state,
                                 "line_dir": math.degrees(math.atan2(ln[3][1] - ln[2][1], ln[3][0] - ln[2][0])) if ln else 0,
                                 "pole": pole["text"] if pole and math.dist(pole["c"], c_) < rad + 12 * K else None,
                                 "x_arms": len(xarms)})
# 3. structure boxes and vaults (V / M / X), transformers (P)
_LOOK = str.maketrans("BOSIZ", "80512")
for r in black:
    t = r["text"]
    if re.fullmatch(r"[VMXP][\dBOSIZ?]{7}", t): t = r["text"] = t[0] + t[1:].translate(_LOOK)
    if re.fullmatch(r"[\d?]{5,8}F", t): t = r["text"] = t[:-1] + "E"      # pole numbers end in E (traced E reads as F)
    # a V# stacked over a BS name is that circle switch's vault (V5091496 / BS0184): not a structure box of its own
    if re.fullmatch(r"V[\d?]{7}", t) and any(abs(b_["c"][0] - r["c"][0]) < 10 * K and 0 < b_["c"][1] - r["c"][1] < 6 * K for b_ in bs_labels):
        continue
    if re.fullmatch(r"[VMX][\d?]{7}", t) and not any(s["vault"] == t for s in inv["switches"]):
        k = box_near(r["c"], 14 * K, lambda b: max(b["w"], b["h"]) < 12 * K and not b["pad"])
        if k is None: inv["unmatched_labels"].append(t); continue
        used_boxes.add(k)
        inv["boxes"].append({"name": t, "c_ref": boxes[k]["c_ref"], "w": boxes[k]["w"] * S, "h": boxes[k]["h"] * S,
                             "label_ref": r["c_ref"]})
    elif re.fullmatch(r"V[\d?]{7}", t):   # the vault of a switch: its own box on the line, if drawn
        k = box_near(r["c"], 14 * K, lambda b: max(b["w"], b["h"]) < 12 * K)
        if k is not None:
            used_boxes.add(k)
            inv["boxes"].append({"name": t, "c_ref": boxes[k]["c_ref"], "w": boxes[k]["w"] * S, "h": boxes[k]["h"] * S,
                                 "label_ref": r["c_ref"], "vault_of": next(s["name"] for s in inv["switches"] if s["vault"] == t)})
    elif re.fullmatch(r"P[\d?]{7}", t):
        # the pad box or 1-phase dot nearest the label (never a plain structure box: X5742957 sits beside P5742958)
        k = box_near(r["c"], 16 * K, lambda b: b["pad"])
        dk = min((i for i in range(len(DOTS)) if i not in used_dots), key=lambda i: math.dist(DOTS[i]["c"], r["c"]), default=None)
        if dk is not None and math.dist(DOTS[dk]["c"], r["c"]) < 16 * K and                 (k is None or math.dist(DOTS[dk]["c"], r["c"]) < math.dist(boxes[k]["c"], r["c"])):
            used_dots.add(dk)
            inv["transformers"].append({"name": t, "kind": "1p", "c_ref": DOTS[dk]["c_ref"], "label_ref": r["c_ref"],
                                        "elbows": DOTS[dk]["elbows"]}); continue
        # a bigger pad box (about 9 x 6, against TRAN_DE's 8 x 5.5) is a 3-phase TRAN_PM (Ash P5438751, P5528419, P5438835)
        _pm = False
        if k is not None:
            lo_, hi_ = sorted((boxes[k]["w"] * S, boxes[k]["h"] * S)); _pm = 5.85 <= lo_ <= 7.0 and 8.6 <= hi_ <= 9.6   # shared frame
        inv["transformers"].append({"name": t, "kind": "pad" if k is not None else "label only", "pm": _pm,
                                    "c_ref": boxes[k]["c_ref"] if k is not None else r["c_ref"],
                                    "label_ref": r["c_ref"], "box": k is not None, "elbows": boxes[k]["elbows"] if k is not None else 0})
        if k is not None: used_boxes.add(k)
# a P# with no pad box near it: retry with any free box (no fuse squiggle read, or drawn as separate lines: Roma
# P5303505-10, Lawrence P5770324 / P5319466). A P# is never silently dropped; still none = "label only", flagged
for t_ in inv["transformers"]:
    if t_["kind"] != "label only": continue
    lp = next((r for r in black if r["text"] == t_["name"]), None)
    if lp is None: continue
    k = box_near(lp["c"], 22 * K, lambda b: not b["wide"] and max(b["w"], b["h"]) < 14 * K)
    if k is None: continue
    used_boxes.add(k); boxes[k]["pad"] = True
    lo_, hi_ = sorted((boxes[k]["w"] * S, boxes[k]["h"] * S))
    t_.update(kind="pad", c_ref=boxes[k]["c_ref"], box=True, elbows=boxes[k]["elbows"], relaxed=True,
              pm=5.85 <= lo_ <= 7.0 and 8.6 <= hi_ <= 9.6)
# 3a. a pad with an "A" and a "B" printed at its feeds is a 1-phase A/B pad (Lawrence P5091471, Roma P5311501)
_ab = [r for r in TX if r["fill"] == [0.0, 0.0, 0.0] and r["text"].strip() in ("A", "B")]
for t_ in inv["transformers"]:
    if t_.get("kind") != "pad": continue
    near = {r["text"].strip() for r in _ab if math.dist(r["c_ref"], t_["c_ref"]) < 9 * max(K, 0.5) * S}
    if near == {"A", "B"}:
        t_["kind"] = "1pab"
        # which A/B pad (Ash): a fuse curl inside = SGL_TRAN_PM_SW_FUSED (P5445377, P5710635), a "\/\/" zig-zag
        # = SGL_1PH_2SW_NF_LPM (P5090432, P5303505-10), otherwise SGL_TRAN_PM_1PH_DEDF_NFUSED. Rotation = A -> B
        bx_ = next((b for b in boxes if math.dist(b["c_ref"], t_["c_ref"]) < 0.01), None)
        if bx_ is not None:
            inb = lambda q: abs(q[0] - bx_["c"][0]) < bx_["w"] / 2 and abs(q[1] - bx_["c"][1]) < bx_["h"] / 2
            zz = any(d["type"] == "s" and col(d, "color") == (0, 0, 0) and 4 <= len(d["items"]) <= 6 and all(it[0] == "l" for it in d["items"])
                     and inb(((d["rect"].x0 + d["rect"].x1) / 2, (d["rect"].y0 + d["rect"].y1) / 2))
                     and max(d["rect"].width, d["rect"].height) < 0.9 * max(bx_["w"], bx_["h"]) and min(d["rect"].width, d["rect"].height) > 0.15 * K
                     and len({(round(q_.x, 1), round(q_.y, 1)) for it in d["items"] for q_ in (it[1], it[2])}) >= 5 for d in D)
            # both draw a "\/\/"; the plain DEDF also hangs a dot under its middle way (P5090430 vs P5090432)
            # (off the A-B line, whichever way the pad lies: a vertical pad's B dot sits below its centre, P5303508)
            la_ = min((r for r in _ab if r["text"].strip() == "A"), key=lambda r: math.dist(r["c_ref"], t_["c_ref"]))
            lb_ = min((r for r in _ab if r["text"].strip() == "B"), key=lambda r: math.dist(r["c_ref"], t_["c_ref"]))
            hor_ = abs(lb_["c_ref"][0] - la_["c_ref"][0]) >= abs(lb_["c_ref"][1] - la_["c_ref"][1])
            _pp = sorted((q[1] if hor_ else q[0]) for q, _w in circles_small if inb(q))   # measured from the dots' own line
            drop = bool(_pp) and any(abs(v - _pp[len(_pp) // 2]) > 0.8 * K for v in _pp)
            t_["ab"] = "swf" if any(inb(q) for q in squiggles) else ("lpm" if zz and not drop else "dedf")
        la = min((r for r in _ab if r["text"].strip() == "A"), key=lambda r: math.dist(r["c_ref"], t_["c_ref"]))
        lb = min((r for r in _ab if r["text"].strip() == "B"), key=lambda r: math.dist(r["c_ref"], t_["c_ref"]))
        v_ = (lb["c_ref"][0] - la["c_ref"][0], lb["c_ref"][1] - la["c_ref"][1])
        t_["ab_rot"] = round(math.degrees(math.atan2(-v_[1], v_[0])) / 90) % 4 * 90     # ref y points down
# 3b. symbols whose label did not read: still drawn, unnamed (the map draws them)
for k, b in enumerate(boxes):
    if k in used_boxes or b["wide"]: continue     # a wide body with no switch name is not a pad or structure box
    if b["pad"]:
        used_boxes.add(k); inv["transformers"].append({"name": "", "kind": "pad", "c_ref": b["c_ref"], "label_ref": None, "box": True, "elbows": b["elbows"]})
    elif max(b["w"], b["h"]) < 12 * K and nearest_line(b["c"], 1.5 * K):
        used_boxes.add(k); inv["boxes"].append({"name": "", "c_ref": b["c_ref"], "w": b["w"] * S, "h": b["h"] * S, "label_ref": None})
for i, dt in enumerate(DOTS):
    if i not in used_dots: inv["transformers"].append({"name": "", "kind": "1p", "c_ref": dt["c_ref"], "label_ref": None, "elbows": dt["elbows"]})
# 3c. fault indicators: the red FI number (its red pill and leader point at the line)
for r in TX:
    if r["fill"] in ([1.0, 0.0, 0.0], [0.0, 0.0, 0.0]) and re.fullmatch(r"R?FI[\d?]{5}|LM\d{4}[A-Z]?", r["text"]) and inside(r["c_ref"]):
        ln = nearest_line(r["c"], 25 * K)
        inv["fis"].append({"name": r["text"], "label_ref": r["c_ref"], "line_ref": ref(ln[1]) if ln else None})
# 3d. primary meters (green "M" circle) and line fuses (S-curves away from a meter)
inv["meters"], inv["blfs"] = [], []
for c_, rad in meter_circles:
    if not inside(ref(c_)) or not any(r["text"] == "M" and math.dist(r["c"], c_) < rad for r in TX): continue
    num = min((r for r in black if re.fullmatch(r"[\d?]{5,8}[EF]", r["text"])), key=lambda r: math.dist(r["c"], c_), default=None)
    num = num if num and math.dist(num["c"], c_) < 12 * K else None
    notes = [r["text"] for r in sorted(black, key=lambda r: r["c"][1]) if r["text"] in ("RCOC", "FUSED", "RO", "FUSE")
             and math.dist(r["c"], c_) < 18 * K and r["c"][1] > c_[1]]
    inv["meters"].append({"c_ref": ref(c_), "r": rad * S, "name": (num["text"][:-1] + "E") if num else "", "notes": notes,
                          "fuse_ref": next((ref(q) for q in s_curves if math.dist(q, c_) < rad + 6 * K), None)})
_tri_c = [((sum(p[0] for p in t["pts"]) / 3), (sum(p[1] for p in t["pts"]) / 3)) for t in E["triangles"]]
_tri_pg = [to_page(c) for c in _tri_c]
for q in s_curves:
    if any(math.dist(q, c_) < rad + 6 * K for c_, rad in meter_circles) or not inside(ref(q)): continue
    if any(math.dist(q, t_) < 7 * K for t_ in _tri_pg): continue              # a fused pothead's fuse, not a BLF
    ln = nearest_line(q, 3 * K)
    dir_ = math.degrees(math.atan2(ln[3][1] - ln[2][1], ln[3][0] - ln[2][0])) if ln else 0.0
    if not ln:                                     # no line through it: it hangs between a pothead and the line below
        t_ = min(_tri_pg, key=lambda t_: math.dist(q, t_), default=None)   # (Putter B1 BF00047 under 1171784E)
        if t_ and math.dist(q, t_) < 20 * K:
            a_, b_ = ref(q), ref(t_); dir_ = math.degrees(math.atan2(b_[1] - a_[1], b_[0] - a_[0]))
    inv["blfs"].append({"c_ref": ref(q), "line_dir": dir_})
# 3e. substations: the big purple circle, named by the words printed beside it (FULLERTON / SUB, GILBERT / SUB)
inv["subs"] = []
for d in D:
    f_ = d.get("fill"); r = d["rect"]
    if f_ and f_[0] > 0.6 and f_[1] < 0.1 and f_[2] > 0.9 and r.width > 9 * K and abs(r.width - r.height) < 1:
        c_ = ((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)
        if not inside(ref(c_)) or any(math.dist(c_, x["_c"]) < 3 for x in inv["subs"]): continue
        words = [t for t in sorted(TX, key=lambda t: t["c"][1]) if t["fill"] == [0.0, 0.0, 0.0] and re.fullmatch(r"[A-Z]{3,}", t["text"])
                 and math.dist(t["c"], c_) < r.width * 1.6 + 12 * K]
        inv["subs"].append({"_c": c_, "c_ref": ref(c_), "r": r.width / 2 * S, "words": [t["text"] for t in words][:3]})
for x in inv["subs"]: x.pop("_c")
# 3f. taps: a single short slash across a run at 20-70 deg (switch bars are square across, X arms come in crossing
# pairs) = Ash's TAP at the branch's junction end (973428E, 1226158E, 1245970E)
inv["taps"] = []
_xarm = set()
for i_, (p_, q_) in enumerate(_sing):
    m1 = ((p_[0] + q_[0]) / 2, (p_[1] + q_[1]) / 2)
    if any(math.dist(m1, xc) < 2 * K for xc in xcentres): _xarm.add(i_)
# the slash may share its path with a short piece of the run it crosses (p15 1245970E / 1259267E): each piece of a
# two-piece stroke is a candidate too (the piece along the run fails the angle test). On p15 the slashes are 2.2-2.4 pt
# at k 0.42, so the window reaches 6.5k
_tapc = [(i_, pq) for i_, pq in enumerate(_sing)]
for d in D:
    if d["type"] == "s" and col(d, "color") in ((0, 1, 0), (0, 0, 0)) and len(d["items"]) == 2 and all(it[0] == "l" for it in d["items"]):
        sg_ = [((it[1].x, it[1].y), (it[2].x, it[2].y)) for it in d["items"]]
        _tapc.append((-1, sg_[0], sg_[1])); _tapc.append((-1, sg_[1], sg_[0]))
_tapc = [(t_[0], t_[1], t_[2] if len(t_) > 2 else None) for t_ in _tapc]
for i_, (p_, q_), partner in _tapc:
    if i_ in _xarm: continue
    L_ = math.dist(p_, q_)
    if not (1.5 * K < L_ < 6.5 * K): continue
    m_ = ((p_[0] + q_[0]) / 2, (p_[1] + q_[1]) / 2)
    if not inside(ref(m_)): continue
    # any conductor piece, dashes included (the slash usually crosses a dashed branch in a gap between dashes)
    ln = min(((sd(m_, a, b)[0], sd(m_, a, b)[1], a, b) for c in conds for a, b in zip(c, c[1:]) if math.dist(a, b) > 0.3),
             key=lambda z: z[0], default=None)
    if not ln or ln[0] > 1.5 * K: continue
    a_, b_ = ln[2], ln[3]; La = math.dist(a_, b_)
    if La < 0.5: continue
    cs_ = abs(((b_[0] - a_[0]) * (q_[0] - p_[0]) + (b_[1] - a_[1]) * (q_[1] - p_[1])) / (La * L_))
    if partner is not None:                     # the other piece must run along the cable (a chevron's arms both slant)
        Lp_ = math.dist(*partner)
        if Lp_ < 0.2 or abs(((b_[0] - a_[0]) * (partner[1][0] - partner[0][0]) + (b_[1] - a_[1]) * (partner[1][1] - partner[0][1])) / (La * Lp_)) < 0.97: continue
    if 0.34 < cs_ < 0.94 and not any(math.dist(m_, t_["_m"]) < 3 * K for t_ in inv["taps"]):
        inv["taps"].append({"_m": m_, "c_ref": ref(m_), "line_ref": ref(ln[1])})
for t_ in inv["taps"]: t_.pop("_m")
# 4. potheads
for ti, tr in enumerate(E["triangles"]):
    P3 = tr["pts"]; cen = (sum(p[0] for p in P3) / 3, sum(p[1] for p in P3) / 3)
    cp = to_page(cen)
    # a fuse wave beside the triangle = fused pothead (SGL_PH_FUSED; Ash 4925990E / 4925449E)
    fused = sum(1 for w in small_waves if math.dist(cp, w) < 6 * K) >= 2 or any(math.dist(cp, w) < 7 * K for w in s_curves)
    # or a fuse number (FD#####) printed by it (reviewer: FD07534 at 1659859E, Roma 1260185E were plain PH)
    fd = min((r for r in TX if re.fullmatch(r"FD\d{5}", r["text"].strip())), key=lambda r: math.dist(r["c"], cp), default=None)
    if fd is not None and math.dist(fd["c"], cp) < 20 * K: fused = True
    inv["potheads"].append({"c_ref": cen, "pts_ref": P3, "fused": fused, "fd": fd["text"].strip() if fused and fd is not None and math.dist(fd["c"], cp) < 20 * K else None})
# 5. poles: a pole number on an overhead run, unless a pothead or pole switch claims it
ps_poles = {p["pole"] for p in inv["pole_switches"] if p["pole"]}
for r in black:
    if not re.fullmatch(r"\d{5,8}E", r["text"]): continue
    if r["text"] in ps_poles:
        p = next(p for p in inv["pole_switches"] if p["pole"] == r["text"])
        inv["poles"].append({"name": r["text"], "c_ref": p["line_ref"], "label_ref": r["c_ref"], "on": p["name"]}); continue
    ph = min((h for h in inv["potheads"]), key=lambda h: math.dist(ref(r["c"]), h["c_ref"]), default=None)
    # a number goes to the pothead when the pothead is nearer than any pole the map draws (reviewer: 562666E)
    near_pole = min((math.dist(r["c_ref"], q) for q in E.get("poles", [])), default=1e9)
    if ph and (math.dist(r["c_ref"], ph["c_ref"]) < 12 * K * S or
               (math.dist(r["c_ref"], ph["c_ref"]) < 30 * K * S and math.dist(r["c_ref"], ph["c_ref"]) < near_pole)):
        ph.setdefault("labels", []).append(r["text"]); continue
    ln = nearest_line(r["c"], 10 * K)
    if ln: inv["poles"].append({"name": r["text"], "c_ref": ref(ln[1]), "label_ref": r["c_ref"]})
    else: inv["unmatched_labels"].append(r["text"])
# 6. ties drawn as red arrows at the end of a red run (pole-switch ties, cable ties)
for a in red_arrows:
    if not inside(ref(a)): continue
    tn = min(red, key=lambda r: math.dist(r["c"], a), default=None)
    inv["ties"].append({"arrow_ref": ref(a), "name": tn["text"] if tn and math.dist(tn["c"], a) < 30 * K else None})
inv["rings_ref"] = [ref(c_) for c_ in rings if inside(ref(c_))]
json.dump(inv, open(out, "w"), indent=1)
print(f"switches {len(inv['switches'])}, boxes {len(inv['boxes'])}, pole switches {len(inv['pole_switches'])}, "
      f"poles {len(inv['poles'])}, potheads {len(inv['potheads'])}, transformers {len(inv['transformers'])}, fis {len(inv['fis'])}, "
      f"meters {len(inv['meters'])}, line fuses {len(inv['blfs'])}, taps {len(inv['taps'])}, "
      f"tie arrows {len(inv['ties'])}, ring markers {len(inv['rings_ref'])}; unmatched labels: {inv['unmatched_labels']}")
for s in inv["switches"]: print("  switch", s["name"], s["ways"], "ways, ties", s["ties"], "vault", s["vault"])
for p in inv["pole_switches"]: print("  pole switch", p["name"], p["state"], "pole", p["pole"], "x arms", p["x_arms"])
