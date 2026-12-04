import collections, re
CUR_DEV = None
# Generic circuit page, driven by the map itself (2026-11-30): auto_inventory.py says what each device is and where
# (from its label and the vector symbols next to it), glyph_reader.py gives every label's text, extract_page.py the
# geometry. No per-device tables. exec()'d from build_royer_v6.py after Lawrence, so it shares the helpers (ins, pl,
# tx, box, pothead, on_line, readable, nearest_on, T, WAYX, drop_to, on_conductor ...).
# PAGE = {"name", "extract", "text", "inventory", "layer", "ties": {tie name: layer}}
PG = json.load(open(PAGE["extract"])); INV = json.load(open(PAGE["inventory"]))
_SW_ALL = [dict(d) for d in INV.get("switches", [])]   # before "already drawn" filtering (later sheets' way cables)
PGT = [r for r in json.load(open(PAGE["text"]))["lines"]]
# traced sheets (k < 0.8, p15): a weak pole-number read one digit off a crisp detail sheet's number printed near the
# same registered spot takes the crisp read (reviewer: 1228182E -> 1226182E, 4215465E -> 4245465E, 172165E -> 172185E)
if INV.get("k", 1) < 0.8:
    import glob as _glob, os as _os2
    _crisp = []
    for _f in _glob.glob(_os2.path.join(_os2.path.dirname(PAGE["text"]), "p*_text.json")):
        if _os2.path.abspath(_f) == _os2.path.abspath(PAGE["text"]): continue
        _crisp += [(r["text"], r["c_ref"]) for r in json.load(open(_f))["lines"] if re.fullmatch(r"\d{5,8}[EH]", r["text"])]
    _fix = {}
    _own = {r["text"] for r in PGT}
    for _r in PGT:
        t_ = _r["text"]
        if not re.fullmatch(r"\d{5,8}[EH]", t_) or _r.get("score", 1) >= 0.70 or any(t_ == c_ for c_, _p in _crisp): continue
        # the crisp number must sit at the same spot (25 ref), be the only one-digit neighbour there, and not be
        # printed on this sheet already (sequential pole numbers: 1259254E / 1259256E both became 1259259E)
        hits = {c_ for c_, p_ in _crisp if len(c_) == len(t_) and math.dist(p_, _r["c_ref"]) < 25 and sum(a != b for a, b in zip(c_, t_)) == 1}
        if len(hits) == 1:
            h_ = hits.pop()
            if h_ not in _own and h_ not in _fix.values(): _fix[t_] = h_; _r["text"] = h_
    for _p in INV.get("poles", []):
        if _p.get("name") in _fix: _p["name"] = _fix[_p["name"]]
    for _p in INV.get("pole_switches", []):
        if _p.get("pole") in _fix: _p["pole"] = _fix[_p["pole"]]
    for _h in INV.get("potheads", []):
        _h["labels"] = [_fix.get(l, l) for l in _h.get("labels", [])]
    if _fix: print("traced reads fixed from detail sheets:", _fix)
for _r in PGT:                                         # phase labels: the reader gives Ø as O or ? (ABO, C?, BAO)
    if _r["fill"] == [0.0, 0.0, 0.0] and re.fullmatch(r"[ABC]{1,2}[O?0]", _r["text"].strip()): _r["text"] = _r["text"].strip()[:-1] + "Ø"
for _r in PGT:                                         # a pole number never ends in F: the reader's traced E (page 15)
    if _r["fill"] == [0.0, 0.0, 0.0] and re.fullmatch(r"[\d?]{5,8}F", _r["text"]): _r["text"] = _r["text"][:-1] + "E"
LY = PAGE["layer"]
# An index sheet overlaps the detail sheets of its circuit: inside a detail sheet's cloud the detail sheet is drawn and
# the index sheet adds nothing (PAGE["covered_by"]: those clouds, page-1 reference points)
def _in_poly(p, poly):
    x, y = p; c = False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1): c = not c
    return c
_COV = PAGE.get("covered_by", [])
if _COV:
    cov = lambda p: any(_in_poly(p, c_) for c_ in _COV)
    PG["conductors"] = [c for c in PG["conductors"] if sum(cov(p) for p in c["pts"]) < 0.5 * len(c["pts"])]
    for k in ("poles", "dots", "ugdots"): PG[k] = [p for p in PG.get(k, []) if not cov(p)]
    PG["boxes"] = [b for b in PG["boxes"] if not cov(b["c"])]; PG["triangles"] = [t for t in PG["triangles"] if not cov(t["c"])]
    PG["hops"] = [h for h in PG.get("hops", []) if not cov(h["a"])]
    PG["streets"] = [sg for sg in PG["streets"] if not (cov(sg[0]) and cov(sg[1]))]
    for k in ("switches", "boxes", "pole_switches", "poles", "potheads", "transformers", "fis", "meters", "blfs", "bs_switches", "pmes"):
        INV[k] = [d for d in INV.get(k, []) if not cov(d.get("c_ref") or d.get("line_ref") or d.get("label_ref") or (0, 0))]
    INV["ties"] = [d for d in INV["ties"] if not cov(d["arrow_ref"])]
    INV["rings_ref"] = [p for p in INV.get("rings_ref", []) if not cov(p)]
    PGT = [r for r in PGT if not cov(r["c_ref"])]
    _cl_cov = True
_cl = PG["cloud"]
def _in_cloud(p):
    x, y = p; c = False
    for (x1, y1), (x2, y2) in zip(_cl, _cl[1:] + _cl[:1]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1): c = not c
    return c
F = lambda p: T(*p)                                   # page-1 reference point -> drawing feet
PSTAT = collections.Counter()
# ---- only this sheet's own circuit (green on the map). Black runs are other circuits: each is drawn from its own
# sheet (Ash draws every circuit once, on its own layer). Devices are kept when they sit on or by an own run.
# Two passes (build_all.py): "green" draws every sheet's own green runs first; "black" then draws the black runs a
# sheet shows, skipping a run another sheet already drew (it is that circuit's green) and duplicate devices/labels.
# Black is not always another circuit: ASH 4KV's 2.4KV SL lines are black on its own sheet (reviewer, Ash CIRCUIT-1).
_PASS = "connected"
# Colour does not tell a sheet's own circuit (Roma's sheet draws Roma black): every run in the cloud is drawn, as Ash
# does; overlaps between sheets of one circuit are handled by covered_by (earlier sheets' clouds) and the device /
# label de-duplication below. PAGE["own_green_only"] switches the green + joined rule back on.
if PAGE.get("own_green_only") and any("green" in c for c in PG["conductors"]):
    # own circuit = the green runs plus every black run joined to them (end on end, or ending on one: not a mere
    # crossing). Black lines that only cross are other circuits, drawn from their own sheets (Kevin's ASH 4KV:
    # its black 2.4KV SL lines join the green network; Royer's, Lawrence's ... only cross it)
    _C = PG["conductors"]; _Cf = [[F(p) for p in c["pts"]] for c in _C]
    def _touch(i, j, tol=4.0):
        A, B = _Cf[i], _Cf[j]
        for e in (A[0], A[-1]):
            if any(math.dist(e, nearest_on(e, u_, v_)) < tol for u_, v_ in zip(B, B[1:])): return True
        for e in (B[0], B[-1]):
            if any(math.dist(e, nearest_on(e, u_, v_)) < tol for u_, v_ in zip(A, A[1:])): return True
        return False
    _bb = [(min(p[0] for p in c) - 5, min(p[1] for p in c) - 5, max(p[0] for p in c) + 5, max(p[1] for p in c) + 5) for c in _Cf]
    own_ix = {i for i, c in enumerate(_C) if c.get("green")}; todo = list(own_ix)
    while todo:
        i = todo.pop()
        for j in range(len(_C)):
            if j in own_ix: continue
            if _bb[i][0] > _bb[j][2] or _bb[j][0] > _bb[i][2] or _bb[i][1] > _bb[j][3] or _bb[j][1] > _bb[i][3]: continue
            if _touch(i, j): own_ix.add(j); todo.append(j)
    _own = [c for i, c in enumerate(_C) if i in own_ix]
    PSTAT["black runs joined to the green circuit"] = len(own_ix) - sum(1 for c in _C if c.get("green"))
else:
    _own = PG["conductors"]
if True:
    PSTAT[f"runs in the {_PASS} pass"] = len(_own)
    PG["conductors"] = _own
    _own_segs = [(F(a), F(b)) for c in _own for a, b in zip(c["pts"], c["pts"][1:])]
    _reach = 25.0 if INV.get("k", 1.0) >= 0.8 else 45.0
    _og = collections.defaultdict(list)
    for a, b in _own_segs:
        for t_ in (0, 0.25, 0.5, 0.75, 1):
            _og[(int((a[0] + t_ * (b[0] - a[0])) // 50), int((a[1] + t_ * (b[1] - a[1])) // 50))].append((a, b))
    def _by_own(p_ref):
        p = F(p_ref); gx, gy = int(p[0] // 50), int(p[1] // 50)
        return any(math.dist(p, nearest_on(p, a, b)) < _reach for dx in (-1, 0, 1) for dy in (-1, 0, 1) for a, b in _og.get((gx + dx, gy + dy), ()))
    for k in ("switches", "boxes", "pole_switches", "potheads", "transformers", "fis", "meters", "blfs"):
        n0 = len(INV.get(k, []))
        INV[k] = [d for d in INV.get(k, []) if _by_own(d.get("line_ref") or d.get("c_ref") or d.get("label_ref"))]
        PSTAT[f"{k} on other circuits"] = n0 - len(INV[k])
    PG["poles"] = [p for p in PG.get("poles", []) if _by_own(p)]
    # the same device printed on two sheets is drawn once: skip any whose number another sheet already placed, and
    # poles within 8 ft of a pole already drawn (sheets overlap at their edges; index sheets repeat detail sheets)
    _done = {d["text"] for d in cr if d["type"] == "text"}
    for k in ("switches", "boxes", "pole_switches", "transformers", "fis", "meters"):
        n0 = len(INV.get(k, [])); INV[k] = [d for d in INV.get(k, []) if not (d.get("name") and d["name"] in _done)]
        PSTAT[f"{k} already drawn by another sheet"] = n0 - len(INV[k])
    INV["potheads"] = [h for h in INV["potheads"] if not any(l in _done for l in h.get("labels", []))]
    _poles_drawn = [(x, y) for nm_, x, y, *_r in INSERTS if nm_ == "SGL_PO_WD_JO_IN"]
    PG["poles"] = [p for p in PG["poles"] if not any(math.dist(F(p), q) < 8 for q in _poles_drawn)]
    PG["triangles"] = [t for t in PG["triangles"] if _by_own(t["c"])]
    INV["ties"] = [t for t in INV["ties"] if _by_own(t["arrow_ref"])]
def _psd(p, a, b): return math.dist(p, nearest_on(p, a, b))

# ---- conductors (page geometry); the short strokes of a pole switch's X are symbol lines, not cable
CHg = [[F(p) for p in c["pts"]] for c in PG["conductors"]]
# Dashed runs come out one chain per dash on some sheets (Richman's 6.8 pt dashes): join collinear pieces whose ends
# are within 13 ft and point at each other. META keeps, per joined run, whether it had gaps (dashed) and its ticks.
META = [{"gaps": 0, "gap_pts": [], "ticks": c.get("ticks", 0), "ug": c["ug"], "src": [ci], "green": bool(c.get("green")),
         "cover": c.get("cover", 1.0)} for ci, c in enumerate(PG["conductors"])]
def _dir(ch, end):
    a, b = (ch[1], ch[0]) if end == 0 else (ch[-2], ch[-1])
    L = math.dist(a, b) or 1; return ((b[0] - a[0]) / L, (b[1] - a[1]) / L)
# a chain that starts or ends with a short stub running back on itself (Richman main west of the sub: 1.6 ft) has its
# end pointing the wrong way and would never join: drop such stubs first
for ch in CHg:
    for _ in range(2):
        if len(ch) >= 3 and math.dist(ch[0], ch[1]) < 3 and                 (ch[1][0] - ch[0][0]) * (ch[2][0] - ch[1][0]) + (ch[1][1] - ch[0][1]) * (ch[2][1] - ch[1][1]) < 0: del ch[0]
        if len(ch) >= 3 and math.dist(ch[-1], ch[-2]) < 3 and                 (ch[-1][0] - ch[-2][0]) * (ch[-2][0] - ch[-3][0]) + (ch[-1][1] - ch[-2][1]) * (ch[-2][1] - ch[-3][1]) < 0: del ch[-1]
# Longer gaps are bridged only where the map explains the break (Kevin 2026-12-01, X5735795: 37 ft): a cable-size label
# set in the line ("1/0 JCN"), UG dots along it, or a structure box sitting in it. Never just because two runs line up.
_GAP_TXT = re.compile(r".*(JCN|CLP|CN|SL)$|#?\d+/\d+.*|#?\d+\s?[AC]$")
GAP_HINTS = [F(r["c_ref"]) for r in PGT if r["fill"] == [0.0, 0.0, 0.0] and _GAP_TXT.fullmatch(r["text"]) and _in_cloud(r["c_ref"])]
GAP_HINTS += [F(p) for p in PG.get("dots", [])] + [F(b["c_ref"]) for b in INV["boxes"]]
GAP_HINTS += [F(p) for p in INV.get("rings_ref", [])]
GAP_HINTS += [F(p) for p in PG.get("ugdots", [])]                           # zero-length dot strokes (extract_page)                       # ring markers along a dashed run
# the dots of a dotted UG run (". . ." between a pothead arrow and its vault) come out as chains under 3 ft
GAP_HINTS += [((ch[0][0] + ch[-1][0]) / 2, (ch[0][1] + ch[-1][1]) / 2) for ch in CHg
              if len(ch) >= 2 and sum(math.dist(a, b) for a, b in zip(ch, ch[1:])) < 3.0]
def _gap_explained(p, q):
    return any(_psd(h, p, q) < 5.0 for h in GAP_HINTS
               if min(p[0], q[0]) - 5 < h[0] < max(p[0], q[0]) + 5 and min(p[1], q[1]) - 5 < h[1] < max(p[1], q[1]) + 5)
def _trim_backtracks(ch):
    """drop end pieces that double back over the run (PD 0034: a 10 ft stub ran back toward the pothead, and the end
    sweep then pulled it onto the pothead, leaving the switch arm loose)"""
    for _ in range(3):
        if len(ch) >= 3:
            a, b, c = ch[-3], ch[-2], ch[-1]
            if math.dist(b, c) < min(15.0, math.dist(a, b)) and                     (b[0] - a[0]) * (c[0] - b[0]) + (b[1] - a[1]) * (c[1] - b[1]) < -0.9 * math.dist(a, b) * math.dist(b, c): del ch[-1]
        if len(ch) >= 3:
            a, b, c = ch[2], ch[1], ch[0]
            if math.dist(b, c) < min(15.0, math.dist(a, b)) and                     (b[0] - a[0]) * (c[0] - b[0]) + (b[1] - a[1]) * (c[1] - b[1]) < -0.9 * math.dist(a, b) * math.dist(b, c): del ch[0]
alive = [True] * len(CHg)
while True:
    best = None
    for i in range(len(CHg)):
        if not alive[i] or len(CHg[i]) < 2: continue
        for ei in (0, -1):
            pi_ = CHg[i][ei]; di = _dir(CHg[i], ei)
            for j in range(len(CHg)):
                if j == i or not alive[j] or len(CHg[j]) < 2: continue
                for ej in (0, -1):
                    pj = CHg[j][ej]; g = math.dist(pi_, pj)
                    if g > 45 or g < 0.05: continue
                    dj = _dir(CHg[j], ej)
                    gx, gy = (pj[0] - pi_[0]) / g, (pj[1] - pi_[1]) / g
                    aligned = di[0] * gx + di[1] * gy > 0.95 and -(dj[0] * gx + dj[1] * gy) > 0.95
                    if g > 13 and not (aligned and di[0] * gx + di[1] * gy > 0.99 and _gap_explained(pi_, pj)): continue
                    touching = g < 2.5 and di[0] * -dj[0] + di[1] * -dj[1] > 0.9      # ends almost meeting, same direction
                    if (aligned or touching) and (best is None or g < best[0]):
                        best = (g, i, ei, j, ej)
    if not best: break
    g, i, ei, j, ej = best
    if g > 13: PSTAT["long gaps bridged (label / dots / box in the gap)"] += 1
    a = CHg[i] if ei == -1 else CHg[i][::-1]; b = CHg[j] if ej == 0 else CHg[j][::-1]
    CHg[i] = a + b; alive[j] = False
    META[i] = {"gaps": META[i]["gaps"] + META[j]["gaps"] + 1, "ticks": META[i]["ticks"] + META[j]["ticks"],
               "gap_pts": META[i]["gap_pts"] + META[j]["gap_pts"] + [((a[-1][0] + b[0][0]) / 2, (a[-1][1] + b[0][1]) / 2)],
               "ug": META[i]["ug"] or META[j]["ug"], "src": META[i]["src"] + META[j]["src"],
               "green": META[i].get("green") and META[j].get("green"), "cover": min(META[i].get("cover", 1), META[j].get("cover", 1))}
for ch in CHg: _trim_backtracks(ch)
dropg = {i for i in range(len(CHg)) if not alive[i]}
PSTAT["dash pieces joined"] = len(dropg)
def _snap_end0(ci, end, t):
    """move a cable end onto t; its last straight run slides sideways so the cable stays square (as _snap_end)"""
    seq = CHg[ci] if end == 0 else CHg[ci][::-1]
    if len(seq) < 2: return
    vert = abs(seq[0][0] - seq[1][0]) <= abs(seq[0][1] - seq[1][1])
    j = 0
    while j + 1 < len(seq) and (abs(seq[j + 1][0] - seq[j][0]) < 0.35 * abs(seq[j + 1][1] - seq[j][1]) + 0.3 if vert
                                else abs(seq[j + 1][1] - seq[j][1]) < 0.35 * abs(seq[j + 1][0] - seq[j][0]) + 0.3): j += 1
    far = seq[-1]
    if j + 1 >= len(seq) and any(math.dist(far, q_) < 0.05 for q_ in SNAPPED) and math.dist(far, ((t[0], far[1]) if vert else (far[0], t[1]))) > 0.3:
        # the whole cable is one straight run and its other end is already on a terminal (J496 leg 2 -> P5770324): that
        # end stays, and the run takes a square dogleg next to the end being moved
        a_, b_ = seq[0], far
        if vert:
            my = a_[1] + 0.3 * (b_[1] - a_[1]); seq = [t, (t[0], my), (b_[0], my), b_]
        else:
            mx = a_[0] + 0.3 * (b_[0] - a_[0]); seq = [t, (mx, t[1]), (mx, b_[1]), b_]
        PSTAT["snapped ends kept (dogleg)"] += 1
    else:
        seq = [((t[0], p[1]) if vert else (p[0], t[1])) for p in seq[:j + 1]] + seq[j + 1:]
        seq[0] = t
    CHg[ci] = seq if end == 0 else seq[::-1]
    SNAPPED.append(t)
SNAPPED = []
# a switch an EARLIER sheet drew (GS0137 by Lawrence, GS4588 by Putter): this sheet's cables at its ways end on the
# drawn terminals, way by way (GS0137 ways 3/4 are Complex's cables; GS4588 ways 1/2/4 Berlin's), wherever the
# earlier sheet put the block (a shared vault moves it) and however the two sheets' placements differ (~1 ref)
SW_TERMS = globals().setdefault("SW_TERMS", {})
for _sw in _SW_ALL:
    if _sw["name"] not in SW_TERMS: continue
    _terms, _used = SW_TERMS[_sw["name"]]
    _wp = [F(w) for w in _sw["way_ref"]]; _cs = F(_sw["c_ref"])
    _hw, _hh = _sw["w"] / 2 * 3 + 9.0, _sw["h"] / 2 * 3 + 30.0
    _hits = [(ci, end) for ci, ch in enumerate(CHg) if ci not in dropg and len(ch) >= 2 for end in (0, -1)
             if abs(ch[end][0] - _cs[0]) <= _hw and abs(ch[end][1] - _cs[1]) <= _hh]
    _prs = sorted((math.dist(_wp[k], CHg[ci][end]), k, ci, end) for ci, end in _hits for k in range(min(len(_wp), len(_terms))) if k not in _used)
    _uk, _ue = set(), set()
    for _d, k, ci, end in _prs:
        if k in _uk or (ci, end) in _ue or _d > 25: continue
        _uk.add(k); _ue.add((ci, end)); _used.add(k); _snap_end0(ci, end, _terms[k])
        PSTAT["cable ends put on an earlier sheet's switch"] += 1
for ps in INV["pole_switches"]:
    CUR_DEV = ps.get("pole")
    lp = F(ps["line_ref"])
    for ci, ch in enumerate(CHg):
        L = sum(math.dist(a, b) for a, b in zip(ch, ch[1:]))
        if L < 30 and min(math.dist(p, lp) for p in ch) < 18: dropg.add(ci)
        elif L < 45 and len(ch) == 2 and _psd(lp, ch[0], ch[1]) < 3.0:
            # a straight piece crossing the switch point square to its line is the switch's own bar (PD 0021)
            u_ = (math.cos(math.radians(-ps["line_dir"])), math.sin(math.radians(-ps["line_dir"])))
            if abs(((ch[1][0] - ch[0][0]) * u_[0] + (ch[1][1] - ch[0][1]) * u_[1]) / max(L, 1e-9)) < 0.3: dropg.add(ci)
for ci, ch in enumerate(CHg):
    if sum(math.dist(a, b) for a, b in zip(ch, ch[1:])) < 2.0: dropg.add(ci)
# ---- clean runs (Kevin 2026-12-01: "really they must be clean"; Ash CIRCUIT-1 averages 3.3 vertices a run, 88 ft a
# segment). The traced map wobbles, so each run keeps only its real turns: Douglas-Peucker at 2.5 ft, then any piece
# under 3 ft is folded into its neighbour. Done before anything snaps to the runs, so blocks land on the clean line.
def _dp(pts, eps):
    if len(pts) < 3: return list(pts)
    a, b = pts[0], pts[-1]
    k, dm = max(((i, _psd(p, a, b)) for i, p in enumerate(pts[1:-1], 1)), key=lambda z: z[1])
    if dm <= eps: return [a, b]
    return _dp(pts[:k + 1], eps)[:-1] + _dp(pts[k:], eps)
def _clean(ch, eps=2.5, short=3.0):
    pts = [ch[0]] + [p for p, q in zip(ch[1:], ch) if math.dist(p, q) > 0.05]
    pts = _dp(pts, eps)
    changed = True
    while changed and len(pts) > 2:
        changed = False
        for i in range(1, len(pts) - 1):
            if math.dist(pts[i - 1], pts[i]) < short or math.dist(pts[i], pts[i + 1]) < short:
                del pts[i]; changed = True; break
    return pts
# ---- before cleaning: shapes the trace picked up that are not cable route (Kevin: GS2812 / P5303508 tangles)
#  - a big hop: the map jumps a run over several cables at once with one arc (GS2812's sub feed over ways 1-3). A
#    stretch of short pieces turning one way through 140 deg or more, bulging well off its chord, is that arc: the
#    run goes straight along the chord, and the crossing pass below hops each cable it crosses;
#  - a closed loop: the trace went round a symbol outline and came back (P5303508's tap triangle on run 7). A run
#    that returns within 0.6 map units of a point it passed, after a short way round, loses the loop.
_S0 = math.dist(F((0.0, 0.0)), F((1.0, 0.0)))
def _turn(a, b, c):
    t = math.atan2(c[1] - b[1], c[0] - b[0]) - math.atan2(b[1] - a[1], b[0] - a[0])
    return (t + math.pi) % (2 * math.pi) - math.pi
def _flatten_arcs(ch):
    out, i, n = list(ch), 0, 0
    while i < len(out) - 2:
        j, tot, sg = i + 1, 0.0, 0
        while j < len(out) - 1:
            if math.dist(out[j - 1], out[j]) > 2.5 * _S0: break
            t = _turn(out[j - 1], out[j], out[j + 1])
            s_ = 1 if t > 0 else -1
            if abs(t) < 1e-3 or abs(t) > math.radians(75) or (sg and s_ != sg): break
            sg = s_; tot += abs(t); j += 1
        chord = math.dist(out[i], out[j])
        if tot >= math.radians(140) and 6.0 * _S0 <= chord <= 20 * _S0 and j - i >= 4:   # a multi-cable arc, not one small hop
            dev = max(_psd(p, out[i], out[j]) for p in out[i + 1:j])
            if dev >= 0.25 * chord:
                del out[i + 1:j]; n += 1; continue
        i += 1
    return out, n
def _cut_loops(ch, others=()):
    out, n, i = list(ch), 0, 0
    while i < len(out):
        cut = None; acc = 0.0
        for j in range(i + 1, len(out)):
            acc += math.dist(out[j - 1], out[j])
            if acc > 15 * _S0: break
            if j - i >= 3 and math.dist(out[i], out[j]) < 0.6 * _S0:
                ring = out[i:j + 1]                     # a symbol outline encloses area; an out-and-back branch does not
                area = abs(sum(ring[m][0] * ring[m + 1][1] - ring[m + 1][0] * ring[m][1] for m in range(len(ring) - 1))) / 2
                hang = any(_psd(e_, ring[m], ring[m + 1]) < 1.0 * _S0 for e_ in others for m in range(len(ring) - 1))
                if area >= 1.5 * _S0 * _S0 and not hang: cut = j        # nothing may hang on a loop that goes
        if cut: del out[i + 1:cut + 1]; n += 1; continue
        i += 1
    return out, n
def _dejitter(ch):
    out = list(ch); k = 1
    while k < len(out) - 1:                          # a, b, a: the trace stepped back over itself
        if math.dist(out[k - 1], out[k + 1]) < 0.15 * _S0 and math.dist(out[k - 1], out[k]) < 1.0 * _S0:
            del out[k:k + 2]; k = max(1, k - 1); continue      # (a longer out-and-back is a traced branch: kept)
        k += 1
    return out
def _curved_end(ch, end, n=4):
    Q = ch if end == 0 else ch[::-1]
    if len(Q) < n + 2: return False
    ts = [_turn(Q[k + 2], Q[k + 1], Q[k]) for k in range(n)]
    return all(math.dist(Q[k], Q[k + 1]) < 2.5 * _S0 for k in range(n)) and abs(sum(ts)) >= math.radians(30)         and all(t * sum(ts) >= 0 for t in ts)
for ci in range(len(CHg)):
    if ci not in dropg and len(CHg[ci]) > 2: CHg[ci] = _dejitter(CHg[ci])
# an arc the extractor split at its top between two runs: the run whose curved end stops at a point of another run
# is joined to that run's curved side there (GS2812: the sub feed's west half and way 2's east half met at the top,
# and way 1's cable was fused on). Kept only if the join makes a whole hop arc, which is then straightened.
for ci in range(len(CHg)):
    if ci in dropg or len(CHg[ci]) < 4: continue
    for end in (0, -1):
        A = CHg[ci]
        if not _curved_end(A, end): continue
        E = A[end]; done = False
        for cj in range(len(CHg)):
            if cj == ci or cj in dropg or len(CHg[cj]) < 3: continue
            B = CHg[cj]
            v = next((k for k in range(len(B)) if math.dist(B[k], E) < 0.5 * _S0), None)
            if v is None: continue
            for side in (B[:v + 1][::-1], B[v:]):            # each side of B, starting at the meeting point
                if len(side) < 4 or not _curved_end(side, 0): continue
                A_in = A if end == -1 else A[::-1]           # A ending at E
                merged, na = _flatten_arcs(A_in + side[1:])
                if not na: continue
                rest = B[v:] if side[-1] == B[0] else B[:v + 1][::-1]
                rest = rest[::-1] if rest and rest[0] == B[-1] else rest
                if len(rest) >= 2 and math.dist(rest[0], rest[1]) < 3.0 * _S0: rest = rest[1:]
                CHg[ci] = merged
                if len(rest) >= 2: CHg[cj] = rest
                else: dropg.add(cj)
                PSTAT["split hop arcs joined and straightened"] += 1; done = True; break
            if done: break
        if done: break
for ci in range(len(CHg)):
    if ci in dropg or len(CHg[ci]) < 4: continue
    _oth = [cg[e_] for cj, cg in enumerate(CHg) if cj != ci and cj not in dropg and len(cg) > 1 for e_ in (0, -1)]
    CHg[ci], _na = _flatten_arcs(CHg[ci]); CHg[ci], _nl = _cut_loops(CHg[ci], _oth)
    PSTAT["big hop arcs straightened"] += _na; PSTAT["traced symbol loops cut out"] += _nl
_v0 = sum(len(ch) for ci, ch in enumerate(CHg) if ci not in dropg)
for ci in range(len(CHg)):
    if ci not in dropg and len(CHg[ci]) > 2: CHg[ci] = _clean(CHg[ci])
# a branch that ended on a run before cleaning still ends on it: an end within 6 ft of another run's line (not near
# that run's own ends) moves onto it (T-junctions)
for ci in range(len(CHg)):
    if ci in dropg or len(CHg[ci]) < 2: continue
    for end in (0, -1):
        p = CHg[ci][end]
        best = None
        for cj, cg in enumerate(CHg):
            if cj == ci or cj in dropg or len(cg) < 2: continue
            if min(math.dist(p, cg[0]), math.dist(p, cg[-1])) < 3: best = None; break
            for a_, b_ in zip(cg, cg[1:]):
                q = nearest_on(p, a_, b_); d = math.dist(p, q)
                if 0.05 < d < 6 and (best is None or d < best[0]): best = (d, q)
        if best: CHg[ci][end] = best[1]; PSTAT["T-junction ends put back on their run"] += 1
PSTAT["run vertices before / after cleaning"] = f"{_v0} / {sum(len(ch) for ci, ch in enumerate(CHg) if ci not in dropg)}"

# ---- runs another sheet already drew alongside (Kevin 2026-12-04, S Lemon St trunk 3 ft from page 1's). Ash draws two
# circuits that share a route exactly 7 ft apart (16,000 ft of its parallel runs sit at 7.0 ft). So where this sheet's
# run lies within 6.5 ft of an earlier sheet's run, same direction within 15 deg, for 30 ft or more:
#   - another circuit: the stretch moves out to 7 ft from it, on the side it already lies (square jogs at each end);
#   - the same circuit (an index sheet repeating a detail sheet): it is the same cable, not drawn again, and what
#     remains of the run joins the earlier one.
SHARE_GAP = 7.0
DEDUP_LOG = globals().setdefault("DEDUP_LOG", [])
def _dedup_runs(near=6.5, min_len=30.0, step=2.0):
    o0 = P(0, 0)
    old = [(d["layer"], (a["x"] - o0["x"], a["y"] - o0["y"]), (b["x"] - o0["x"], b["y"] - o0["y"])) for d in cr
           if d["type"] == "polyline" and d["layer"].startswith("CIRCUIT") for a, b in zip(d["points"], d["points"][1:])
           if math.dist((a["x"], a["y"]), (b["x"], b["y"])) > 0.5]
    if not old: return
    G_ = collections.defaultdict(list)
    for sg in old:
        for t_ in (0, 0.25, 0.5, 0.75, 1):
            G_[(int((sg[1][0] + t_ * (sg[2][0] - sg[1][0])) // 40), int((sg[1][1] + t_ * (sg[2][1] - sg[1][1])) // 40))].append(sg)
    def cover(p, th):
        best = None
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for ly_, a, b in G_.get((int(p[0] // 40) + dx, int(p[1] // 40) + dy), ()):
                    q = nearest_on(p, a, b); d = math.dist(p, q)
                    if d > near: continue
                    if abs(math.sin(math.atan2(b[1] - a[1], b[0] - a[0]) - th)) > 0.26: continue
                    if best is None or d < best[0]: best = (d, q, ly_, math.atan2(b[1] - a[1], b[0] - a[0]))
        return best
    for ci in range(len(CHg)):
        ch = CHg[ci]
        if ci in dropg or len(ch) < 2: continue
        S = []                                          # (point, cover record or None)
        for k in range(len(ch) - 1):
            a, b = ch[k], ch[k + 1]; L = math.dist(a, b)
            if L < 1e-6: continue
            th = math.atan2(b[1] - a[1], b[0] - a[0]); n = max(1, int(L // step))
            for i in range(n + (1 if k == len(ch) - 2 else 0)):
                p = (a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n)
                S.append((p, cover(p, th), th))
        runs_, i = [], 0
        while i < len(S):
            if S[i][1] is None: i += 1; continue
            j = i
            while j + 1 < len(S) and S[j + 1][1] is not None and (S[j + 1][1][2] == LY) == (S[i][1][2] == LY): j += 1
            if sum(math.dist(S[t][0], S[t + 1][0]) for t in range(i, j)) >= min_len: runs_.append((i, j, S[i][1][2] == LY))
            i = j + 1
        if not runs_: continue
        cut = sum(math.dist(S[t][0], S[t + 1][0]) for i, j, _s in runs_ for t in range(i, j))
        DEDUP_LOG.append((PAGE["page"], LY, round(cut), [(r_[2], S[r_[0]][1][2]) for r_ in runs_]))
        # 1) other circuits: offset the stretch to SHARE_GAP, the side taken from the stretch's mean side
        pts = [s_[0] for s_ in S]
        # one side for the whole run (a run never crosses over the other circuit between two shared stretches); the
        # side is measured against this run's own direction, so it holds where the other run turns a corner
        def _side(t):
            q = S[t][1][1]; th_ = S[t][2]
            return (S[t][0][0] - q[0]) * -math.sin(th_) + (S[t][0][1] - q[1]) * math.cos(th_)
        _sum = sum(_side(t) for i, j, same in runs_ if not same for t in range(i, j + 1))
        sg_run = 1.0 if _sum >= 0 else -1.0
        for i, j, same in runs_:
            if same: continue
            for t in range(i, j + 1):
                th_ = S[t][2]; q = S[t][1][1]
                # the 7 ft line: the old run's point pushed out along THIS run's left normal (sg_run side)
                pts[t] = (q[0] - sg_run * SHARE_GAP * math.sin(th_), q[1] + sg_run * SHARE_GAP * math.cos(th_))
            PSTAT["run length set 7 ft off another circuit (ft)"] += round(sum(math.dist(S[t][0], S[t + 1][0]) for t in range(i, j)))
        # square step at each inner end of a moved stretch: along the old line to the stretch's first / last sample,
        # then straight across to the 7 ft line
        jog_before = {i for i, j, same in runs_ if not same and i > 0}
        jog_after = {j for i, j, same in runs_ if not same and j < len(S) - 1}
        sq = []
        for t, p_ in enumerate(pts):
            if t in jog_before: sq.append(S[t][0])
            sq.append(p_)
            if t in jog_after: sq.append(S[t][0])
        pts = sq
        idx_map = []                                    # sample index -> index in pts (for the same-circuit cut below)
        k_ = 0
        for t in range(len(S)):
            if t in jog_before: k_ += 1
            idx_map.append(k_); k_ += 1
            if t in jog_after: k_ += 1
        # 2) the same circuit: drop the stretch, join what remains
        same_runs = [(i, j) for i, j, same in runs_ if same]
        if not same_runs:
            CHg[ci] = _clean(pts) if len(pts) > 2 else pts; continue
        pieces, start = [], 0
        for i, j in same_runs:
            if i > start: pieces.append((start, i, S[i][1][1]))
            start = j
        if start < len(S) - 1: pieces.append((start, len(S) - 1, None))
        new = []
        for a_i, b_i, join_end in pieces:
            pp = pts[idx_map[a_i]:idx_map[b_i] + 1]
            if a_i > 0 and S[a_i][1] is not None and S[a_i][1][2] == LY: pp[0] = S[a_i][1][1]
            if join_end is not None: pp[-1] = join_end
            pp = _clean(pp) if len(pp) > 2 else pp
            if sum(math.dist(u, v) for u, v in zip(pp, pp[1:])) >= 3.0: new.append(pp)
        PSTAT["run length already drawn by its own circuit (ft)"] += round(sum(math.dist(S[t][0], S[t + 1][0]) for i, j in same_runs for t in range(i, j)))
        if not new: dropg.add(ci); continue
        CHg[ci] = new[0]
        for extra in new[1:]: CHg.append(extra); META.append(dict(META[ci]))
_dedup_runs()
for _l in DEDUP_LOG[-20:]:
    if _l[0] == PAGE["page"]: print("SHARE", _l, flush=True)

# ---- what each run's ends touch ON THE MAP, recorded now while the runs still sit where the map drew them (before any
# switch, box or pothead is moved): a switch way, a pothead tip / tail, a structure box, a pad transformer, a pole,
# the substation, another run, or nothing. Kept in META[ci]["lk"] = [start, end] through every later split, carried
# onto the drawn polylines, and used by the end sweep instead of the nearest free terminal (Kevin 2026-12-04: "start
# the links"; BS4066 / CIRCUIT-7 and GS4801's fuse lead were distance guesses after things had moved).
_S1 = math.dist(F((0.0, 0.0)), F((1.0, 0.0)))                  # drawing ft per map unit
def _ph_name(j, h): return (h.get("labels") or [None])[0] or f"p{PAGE['page']}:PH{j}"
def _in_r(p, c, w, h, m): return abs(p[0] - c[0]) <= (w / 2 + m) * _S1 and abs(p[1] - c[1]) <= (h / 2 + m) * _S1
def _link_end(ci, p):
    best = None
    def take(d, rec):
        nonlocal best
        if best is None or d < best[0]: best = (d, rec)
    for s in INV["switches"]:
        if _in_r(p, F(s["c_ref"]), s["w"], s["h"], 4.5):
            W_ = [F(w) for w in s.get("way_ref", [])]
            k = min(range(len(W_)), key=lambda k: abs(W_[k][0] - p[0])) if W_ else None
            sp_ = min((abs(W_[i + 1][0] - W_[i][0]) for i in range(len(W_) - 1)), default=0)
            if k is not None and sp_ > 0 and abs(W_[k][0] - p[0]) <= 0.3 * sp_:     # clearly in that way's column
                take(0.0, {"kind": "way", "dev": s["name"], "way": k})
            else: take(0.0, {"kind": "switch", "dev": s["name"]})            # between ways: the pairing decides
    for j, h in enumerate(INV["potheads"]):
        P3 = [F(q) for q in h["pts_ref"]]
        sd = [math.dist(P3[(i + 1) % 3], P3[(i + 2) % 3]) for i in range(3)]
        k = max(range(3), key=lambda i: abs(sd[i] - (sum(sd) - sd[i]) / 2))
        bm = ((P3[(k + 1) % 3][0] + P3[(k + 2) % 3][0]) / 2, (P3[(k + 1) % 3][1] + P3[(k + 2) % 3][1]) / 2)
        take(math.dist(p, P3[k]) / _S1, {"kind": "tip", "dev": _ph_name(j, h)})
        take(math.dist(p, bm) / _S1 - 1.0, {"kind": "tail", "dev": _ph_name(j, h)})
    for b in INV["boxes"]:
        if _in_r(p, F(b["c_ref"]), b["w"], b["h"], 0.8): take(0.0, {"kind": "box", "dev": b["name"]})
    for t in INV.get("transformers", []):
        take(math.dist(p, F(t["c_ref"])) / _S1 - 3.0, {"kind": "tran", "dev": t["name"]})
    for po in INV.get("poles", []):
        take(math.dist(p, F(po["c_ref"])) / _S1, {"kind": "pole", "dev": po["name"]})
    for sb in INV.get("subs", []):
        take(math.dist(p, F(sb["c_ref"])) / _S1 - sb["r"], {"kind": "sub", "dev": "SUB"})
    if best and best[0] <= 1.5: return best[1]
    for cj, cg in enumerate(CHg):
        if cj == ci or cj in dropg or len(cg) < 2: continue
        if any(_psd(p, a_, b_) < 2.5 for a_, b_ in zip(cg, cg[1:])): return {"kind": "run"}
    return {"kind": "free"}
for ci in range(len(CHg)):
    if ci in dropg or len(CHg[ci]) < 2: META[ci]["lk"] = [None, None]; continue
    META[ci]["lk"] = [_link_end(ci, CHg[ci][0]), _link_end(ci, CHg[ci][-1])]
    for _l in META[ci]["lk"]: PSTAT[f"ends linked: {_l['kind']}"] += 1
def _lk_split(ci, mid_a, mid_b):
    """META for the two halves of run ci split in the middle: (first half's links, second half's links)"""
    l0, l1 = META[ci].get("lk") or [None, None]
    return [l0, mid_a], [mid_b, l1]

# ---- potheads (same rule as Lawrence: the triangle's odd vertex is the tip, on the cable under it)
_cs = [(a, b) for ci, ch in enumerate(CHg) if ci not in dropg for a, b in zip(ch, ch[1:]) if math.dist(a, b) > 0.5]
PH_G = []; PH_NM = []
for _jh, h in enumerate(INV["potheads"]):
    CUR_DEV = _ph_name(_jh, h)
    P3 = [F(p) for p in h["pts_ref"]]; cen = (sum(p[0] for p in P3) / 3, sum(p[1] for p in P3) / 3)
    # the triangle says which way it points: the apex is opposite the odd side. Only a cable along that axis can carry
    # it (GS4801's 1748173E sat where the sub cable passes way 2's riser and was laid along the sub cable, sideways)
    _sd = [math.dist(P3[(i + 1) % 3], P3[(i + 2) % 3]) for i in range(3)]          # side opposite vertex i
    _odd = max(range(3), key=lambda i: abs(_sd[i] - (sum(_sd) - _sd[i]) / 2))
    _cand = _cs
    if abs(_sd[_odd] - (sum(_sd) - _sd[_odd]) / 2) > 0.1 * max(_sd):
        _bm = ((P3[(_odd + 1) % 3][0] + P3[(_odd + 2) % 3][0]) / 2, (P3[(_odd + 1) % 3][1] + P3[(_odd + 2) % 3][1]) / 2)
        _ax = math.atan2(P3[_odd][1] - _bm[1], P3[_odd][0] - _bm[0])
        _par = [sg for sg in _cs if abs(math.cos(math.atan2(sg[1][1] - sg[0][1], sg[1][0] - sg[0][0]) - _ax)) > 0.98
                and math.dist(P3[_odd], nearest_on(P3[_odd], *sg)) < 4.0]      # the apex touches its cable
        if _par: _cand = _par; cen = P3[_odd]
        elif _cs: PSTAT["potheads with no cable along their axis"] += 1
    a, b = min(_cand, key=lambda sg: math.dist(cen, nearest_on(cen, *sg)))
    L = math.dist(a, b); ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
    pr = [p[0] * ux + p[1] * uy for p in P3]
    k = max(range(3), key=lambda i: abs(pr[i] - (sum(pr) - pr[i]) / 2))
    sgn = 1 if pr[k] > (sum(pr) - pr[k]) / 2 else -1
    tp = (a[0] + ((P3[k][0] - a[0]) * ux + (P3[k][1] - a[1]) * uy) * ux, a[1] + ((P3[k][0] - a[0]) * ux + (P3[k][1] - a[1]) * uy) * uy)
    ang = math.degrees(math.atan2(uy * sgn, ux * sgn))
    tail = pothead(tp, ang, fused=h.get("fused", False))
    if h.get("fused"): PSTAT["fused potheads"] += 1
    PH_G.append((tail, tp, ang, ([h["fd"]] if h.get("fd") else []) + h.get("labels", []))); PH_NM.append(CUR_DEV)
CUR_DEV = None
# a run that passes straight through a pothead (PD 0034: switch - pothead - UG on one chain) is split there: the
# part before ends on the tip, the part after starts at the tail, as Ash draws it; nothing runs through the body
def _chain_param(ch, p):
    best, acc = None, 0.0
    for k in range(len(ch) - 1):
        q = nearest_on(p, ch[k], ch[k + 1]); d = math.dist(p, q); t = acc + math.dist(ch[k], q)
        if best is None or d < best[0]: best = (d, t, k, q)
        acc += math.dist(ch[k], ch[k + 1])
    return best, acc
for tail, tp, _a, _l in PH_G:
    for ci in range(len(CHg)):
        ch = CHg[ci]
        if ci in dropg or len(ch) < 2: continue
        (dt, st, kt, qt), Ltot = _chain_param(ch, tp)
        (dl, sl, kl, ql), _L = _chain_param(ch, tail)
        if dt > 2.0 or dl > 2.0 or min(st, sl) < 1.0 or max(st, sl) > Ltot - 1.0: continue
        if st < sl: first, second = ch[:kt + 1] + [tp], [tail] + ch[kl + 1:]; _ma, _mb = "tip", "tail"
        else: first, second = ch[:kl + 1] + [tail], [tp] + ch[kt + 1:]; _ma, _mb = "tail", "tip"
        _phn = PH_NM[next(j for j, g in enumerate(PH_G) if g[1] == tp)]
        _la, _lb = _lk_split(ci, {"kind": _ma, "dev": _phn}, {"kind": _mb, "dev": _phn})
        CHg[ci] = first; CHg.append(second); META.append(dict(META[ci])); META[ci]["lk"] = _la; META[-1]["lk"] = _lb
        PSTAT["runs split at a pothead"] += 1
        break
# a run that reaches a pothead's tip and carries on (not through the tail) ends at the tip; what lay beyond is dropped
# when it only retraces other runs (GS4801 way 2: the trace ran on into half of the sub cable's hop arc), otherwise
# it becomes a run of its own
for tail, tp, _a, _l in PH_G:
    for ci in range(len(CHg)):
        ch = CHg[ci]
        if ci in dropg or len(ch) < 3: continue
        kk = next((k for k in range(1, len(ch) - 1) if math.dist(ch[k], tp) < 0.5), None)
        if kk is None: continue
        A_, B_ = ch[:kk + 1], ch[kk:]                     # the two sides, both ending / starting at the tip
        if any(math.dist(tail, nearest_on(tail, u_, v_)) < 2.0 for s_ in (A_, B_) for u_, v_ in zip(s_, s_[1:])): continue
        oth = [(u_, v_) for cj, cg in enumerate(CHg) if cj != ci and cj not in dropg for u_, v_ in zip(cg, cg[1:])]
        rt = lambda s_: all(any(math.dist(p, nearest_on(p, u_, v_)) < 3.0 for u_, v_ in oth) for p in s_ if math.dist(p, tp) > 0.5)
        _tipl = {"kind": "tip", "dev": PH_NM[next(j for j, g in enumerate(PH_G) if g[1] == tp)]}
        _la, _lb = _lk_split(ci, _tipl, _tipl)
        if rt(B_): CHg[ci] = A_; META[ci]["lk"] = _la; PSTAT["run tails past a pothead tip dropped"] += 1
        elif rt(A_): CHg[ci] = B_; META[ci]["lk"] = _lb; PSTAT["run tails past a pothead tip dropped"] += 1
        else:
            CHg[ci] = A_; CHg.append(B_); META.append(dict(META[ci])); META[ci]["lk"] = _la; META[-1]["lk"] = _lb
            PSTAT["runs split at a pothead tip"] += 1
for ch in CHg:                                       # cable ends that stop short of / run past a pothead
    for end in (0, -1):
        if not PH_G: break
        q = min((e for t_, tp_, _a, _l in PH_G for e in (t_, tp_)), key=lambda e: math.dist(e, ch[end]))
        # ... unless the run itself already reaches that point further along (it would double back to it)
        if any(math.dist(q, nearest_on(q, u_, v_)) < 2.0 for u_, v_ in zip(ch[1:-1], ch[2:-1])) if len(ch) > 3 else False: continue
        if 0.05 < math.dist(q, ch[end]) < 20 and math.dist(q, ch[-1 if end == 0 else 0]) > 1: ch[end] = q
PSTAT["potheads"] = len(PH_G)

# ---- gear switches: block from the inventory (ways, RAM/RAG), cables onto their way terminals, ties, vault box
exec(open(r"C:/civ3dmcp/jobs/Singleline/RoyerTest/vault_builder.py").read())
VAULT_OWN = set()                                     # structure boxes drawn as part of a vault instead
_CH_save, CH = CH, CHg                               # drop_to works on the global CH
WAYX.setdefault("SGL_SW_2W_RAM", [3.54, 7.14])        # measured in Ash (GS4613)
SW_G = {}
# ---- PMEs (named PME / PMH box with ways) and junction bars (J###): their own blocks (block_conventions: PME_05 two
# ways at (0,0)/(0,-16.31) r?, PME_09 three, PME_06 four; JBAR_3W / 4W legs at y -5.29). Labels: name over the P#.
for pm in INV.get("pmes", []):
    CUR_DEV = pm.get("name")
    c = F(pm["c_ref"]); n_ = pm["ways"]
    blk = {2: "SGL_PMH_PME_05", 3: "SGL_PMH_PME_09", 4: "SGL_PMH_PME_06"}.get(n_, "SGL_PMH_PME_09")
    if n_ == 2 and not pm.get("thin", True):         # a deeper 2-way box = PME_01, ways at its ends (Ash PME4737 / 5749)
        blk = "SGL_PMH_PME_01"
        if pm.get("horiz", True): ins(blk, c[0] - 6.0, c[1])
        else: ins(blk, c[0], c[1] - 6.0, rot=90)
    elif blk == "SGL_PMH_PME_05":                    # terminals (0,0) / (0,-16.31): upright box r0, lying box r270 at its right way (Ash)
        if pm.get("horiz", True): ins(blk, c[0] + 8.155, c[1], rot=270, dyn={"Angle": 1.5707963267948966})
        else: ins(blk, c[0], c[1] + 8.155, dyn={"Angle": 1.5707963267948966})
    else:
        ins(blk, c[0] - 4.0, c[1] + 6.0)
    p_lab = min((t for t in INV["transformers"] if t.get("name") and t.get("label_ref")),
                key=lambda t: math.dist(F(t["label_ref"]), c), default=None)
    _left_text(pm["name"], c[0] - 18.0, c[1] + 8.9)
    if p_lab and math.dist(F(p_lab["label_ref"]), c) < 40:
        _left_text(p_lab["name"], c[0] - 18.0, c[1] + 13.6); p_lab["kind"] = "on a PME"
    PSTAT["PMEs"] += 1
_jb = [sw for sw in INV["switches"] if sw.get("type") == "JBAR"]
INV["switches"] = [sw for sw in INV["switches"] if sw.get("type") != "JBAR"]
WAY_COLS = globals().setdefault("WAY_COLS", [])    # (map way point, drawn terminal, depth ft): see the fuse pass
BLOCK_MOVES = globals().setdefault("BLOCK_MOVES", [])   # (map point, drawn point): symbols on a moved block follow it
try: _SYMS0 = json.load(open(PAGE["symbols"]))["symbols"] if PAGE.get("symbols") else []
except Exception: _SYMS0 = []
FUSE_DONE = globals().setdefault("FUSE_DONE", [])    # map fuse symbols already drawn on a way (drawing points)
def _way_fuses(way_refs, kind="fuse"):
    """{way index: fuse symbol} for a fuse drawn hanging straight under a way (same x, 2-15 ref below: GS2819 way 2,
    GS2979 way 5, J573 leg 2). Ash puts SGL_TRAN_FUSED r270 on that way's terminal"""
    out = {}
    for sy in _SYMS0:
        if sy["kind"] != kind or not sy.get("vertical"): continue
        for k, w in enumerate(way_refs):
            if abs(sy["c"][0] - w[0]) < 0.8 and 2 < sy["c"][1] - w[1] < 15 and k not in out: out[k] = sy; break
    return out
def _draw_jbar(jb, ip_):
    n_ = max(3, min(4, jb["ways"])); blk = f"SGL_JBAR_{n_}W"; span = 7.98 if n_ == 3 else 10.66
    ins(blk, *ip_)
    legs_ = [(-0.09, -5.29), (3.91, -5.29), (7.91, -5.29)] if n_ == 3 else [(-0.07, -5.29), (3.33, -5.29), (7.17, -5.29), (10.59, -5.29)]
    # every leg's cable comes along: the map cable ending at that leg's way circle ends on the block's leg terminal,
    # wherever the bar is drawn (v12: J495 / J496 moved into their vaults and left their cables behind)
    taken = set()
    for k, wr in enumerate(jb.get("way_ref", [])[:len(legs_)]):
        old = F(wr); new = (ip_[0] + legs_[k][0], ip_[1] + legs_[k][1])
        BLOCK_MOVES.append((old, new))
        best = None
        for ci, ch in enumerate(CHg):
            if ci in dropg or len(ch) < 2: continue
            for end in (0, -1):
                d_ = math.dist(ch[end], old)
                if abs(ch[end][0] - old[0]) < 2.0 and 0 < old[1] - ch[end][1] < 20: d_ = min(d_, 0.5 * (old[1] - ch[end][1]))
                # (a leg cable often starts under the map's chevrons, well below the way circle: J496 leg 2)
                if d_ < 9 and (ci, end) not in taken and (best is None or d_ < best[0]): best = (d_, ci, end)
        if best: taken.add(best[1:]); _snap_end0(best[1], best[2], new); PSTAT["junction-bar legs joined"] += 1
    for k in jb.get("caps", []):                       # grounded legs (Ash J495 legs 2 and 3): SGL_CAP r90 at the leg end
        if k < len(legs_): ins("SGL_CAP", ip_[0] + legs_[k][0], ip_[1] + legs_[k][1], rot=90, dyn={"Angle1": 0}); PSTAT["caps"] += 1
    for k, sy in _way_fuses(jb.get("way_ref", [])).items():
        if k < len(legs_):
            ins("SGL_TRAN_FUSED", ip_[0] + legs_[k][0], ip_[1] + legs_[k][1], rot=270); FUSE_DONE.append(F(sy["attach"]))
            PSTAT["fuses on ways / legs"] += 1
    for k, sy in _way_fuses(jb.get("way_ref", []), "tap").items():   # a ground tap under a leg (Ash J496 leg 3): LBE on
        if k < len(legs_):                                               # the leg, SGL_TRAN on a 3.26 ft stub under it
            lg_ = (ip_[0] + legs_[k][0], ip_[1] + legs_[k][1])
            if any((ci, e) in taken for ci in range(len(CHg)) for e in (0, -1) if math.dist(CHg[ci][e], lg_) < 0.3): continue
            ins("SGL_LBE", *lg_, rot=270); ins("SGL_TRAN", lg_[0], lg_[1] - 3.26, rot=270)
            pl([lg_, (lg_[0], lg_[1] - 3.26)], UG, layer=LY); PSTAT["ground taps on legs"] += 1
    tx(jb["name"], ip_[0] + span / 2, ip_[1] + 6.9)    # centred over its legs (block_conventions)
    PSTAT["junction bars"] += 1
    return span
# a junction bar with no vault number of its own, beside a gear / BS switch, is in that switch's vault (Ash V5091495
# GS2818 + J495, V5091496 BS0184 + J496): drawn with the switch, top-aligned beside it, inside one box
JB_IN = collections.defaultdict(list)
for jb in _jb:
    CUR_DEV = jb.get("name")
    hosts = INV["switches"] + INV.get("bs_switches", [])
    same = [h for h in hosts if jb.get("vault") and h.get("vault") == jb["vault"]]   # J496 printed under V5091496 / BS0184
    if same: JB_IN[same[0]["name"]].append(jb); jb["_member"] = same[0]["name"]; continue
    if jb.get("vault"): continue
    h = min(((math.dist(h["c_ref"], jb["c_ref"]), h["name"]) for h in hosts), default=None)
    if h and h[0] < 25: JB_IN[h[1]].append(jb); jb["_member"] = h[1]
for jb in _jb:
    CUR_DEV = jb.get("name")
    if jb.get("_member"): continue
    c = F(jb["c_ref"]); n_ = max(3, min(4, jb["ways"])); span = 7.98 if n_ == 3 else 10.66
    ip_ = (c[0] - span / 2, c[1] + 2.6); _draw_jbar(jb, ip_)
    if jb.get("vault"):                                # its own vault (V5092573 / J573): a box round the bar, V# over it
        box((ip_[0] + span / 2, ip_[1] - 3.0), d1=12.0, d2=span + 7.0)
        tx(jb["vault"], ip_[0] + span / 2, ip_[1] + 11.4)
CABLE_TXT = re.compile(r"#?\d+(/\d+)?\s*(A|C|JCN|CLP|JCN C)$")
TIE_SUBS = ["FULLERTON", "GILBERT", "BASTA", "LA PALMA"]            # the substation a tie's second line names
def _snap_word(w, names):
    """a partial red read ("LLERTON", "MA", "COMPL") -> the one known name it starts or ends (3+ letters); spaces
    ignored ("LAPALMA" = LA PALMA)"""
    w = (w or "").strip().upper().replace(" ", "")
    flat = {n.replace(" ", ""): n for n in names}
    if w in flat: return flat[w]
    hits = [n for f, n in flat.items() if len(w) >= 2 and (f.startswith(w) or (len(w) >= 3 and f.endswith(w)))]
    return hits[0] if len(hits) == 1 else None
def _red_lines(ref_pt, r=55):
    """the map's red words near ref_pt merged into lines: the reader splits a name into pieces ("SHAD" "OW",
    "LA" "PAL" "MA"); pieces on one baseline with small gaps are one line"""
    reds = sorted((q for q in PGT if q["fill"] == [1.0, 0.0, 0.0] and not CABLE_TXT.match(q["text"]) and not re.match(r"#?\d", q["text"])
                   and q["text"].strip("? ") and math.dist(q["c_ref"], ref_pt) < r), key=lambda q: (round(q["c_ref"][1] / 2.5), q["c_ref"][0]))
    lines = []
    for q in reds:
        L = lines[-1] if lines else None
        if L and abs(q["c_ref"][1] - L["c_ref"][1]) < 2.0 and q["c_ref"][0] - L["x1"] < 8:
            L["text"] += q["text"]; L["x1"] = q["c_ref"][0]
        else: lines.append({"text": q["text"], "c_ref": list(q["c_ref"]), "x1": q["c_ref"][0]})
    return sorted(lines, key=lambda L: math.dist(L["c_ref"], ref_pt))
def _tie_words(ref_pt, raw):
    """the tie's lines, as Ash writes them: the circuit (snapped to the sheet's tie names), then the red line just
    under it naming the substation (FULLERTON, GILBERT, LA PALMA ...), also snapped"""
    lines = _red_lines(ref_pt)
    first, fr = _snap_word(raw, list(PAGE["ties"])), None
    for L in lines:
        sn = _snap_word(L["text"], list(PAGE["ties"]))
        if first and fr is None and sn == first: fr = L
        if first is None and sn: first, fr = sn, L
    if first is None: return None, []
    second = None
    if fr is not None:
        under = [L for L in lines if L is not fr and 0 < L["c_ref"][1] - fr["c_ref"][1] < 9 and abs(L["c_ref"][0] - fr["c_ref"][0]) < 25]
        for L in sorted(under, key=lambda L: L["c_ref"][1] - fr["c_ref"][1]):
            second = _snap_word(L["text"], TIE_SUBS)
            if second: break
    if second is None: PSTAT["tie names with no second line"] += 1
    return first, [first] + ([second] if second else [])
def _tie_drawn_here(layer, ref_pt):
    """the tie circuit is drawn in this drawing and its own sheet covers this spot: its cables meet ours there, so no
    tie arrow (GS4588: Putter's ties 1/2/4 to BERLIN are Berlin's cables on Berlin's sheet; GS4613 ASH / RICHMAN)"""
    # an unnamed tie (layer unknown = own layer): any other circuit's sheet covering the spot draws what it ties to
    # (GS0137 ways 3/4: Complex's cables on Complex's sheet)
    want = (lambda L: L != LY) if layer == LY else (lambda L: L == layer)
    return any(want(c_["layer"]) and c_["page"] != PAGE["page"] and _in_poly(ref_pt, c_["cloud"]) for c_ in globals().get("ALL_PAGES", []))
def _cable_end_near(q, r=45.0):
    """the nearest drawn cable end to q: (end point, unit direction pointing out of the cable)"""
    best = None
    for ci, ch in enumerate(CHg):
        if ci in dropg or len(ch) < 2: continue
        for e_, nb_ in ((ch[0], ch[1]), (ch[-1], ch[-2])):
            dd = math.dist(e_, q)
            if dd < r and (best is None or dd < best[0]) and math.dist(e_, nb_) > 0.1:
                L_ = math.dist(e_, nb_); best = (dd, e_, ((e_[0] - nb_[0]) / L_, (e_[1] - nb_[1]) / L_))
    return best
# ---- BS switches: circles on the line (reader: SGL_SW_3W with its T/L/R state, SGL_BURD_SW_FUSED with the fuse
# curve), centred on the map's circle; the end sweep lands the cables on their terminals. A V# stacked with the name
# is the vault: an SGL_BOX around the switch (Ash BS3970, BS4066). Name (and V#) over the block, once per drawing.
DRAWN_BS = globals().setdefault("DRAWN_BS", set())
for bs in INV.get("bs_switches", []):
    CUR_DEV = bs.get("name")
    if bs["name"] in DRAWN_BS: continue
    DRAWN_BS.add(bs["name"]); c = F(bs["c_ref"])
    dyn = {"Visibility1": bs["vis"], "Angle": 0, "Angle2": 0} if bs["block"] == "SGL_SW_3W" else {"Visibility": "Closed"}
    hx, hy = (12.0, 8.0) if bs["block"] == "SGL_BURD_SW_FUSED" and bs["rot"] in (0, 180) else (8.0, 12.0) if bs["block"] == "SGL_BURD_SW_FUSED" else (8.0, 8.0)
    # a BS whose footprint (with its vault and labels) lands on a vault an earlier sheet drew moves clear of it, along
    # its own leg (BS4066 on page 13 read on top of GS4801's V5524638 from page 1; Ash stacks it above, no overlap)
    vert_ = bs["rot"] in (90, 270)
    for _vb in VAULT_BOXES:
        _vn, bx0, by0, bx1, by1 = _vb[:5]
        fx0, fy0, fx1, fy1 = c[0] - hx, c[1] - hy, c[0] + hx, c[1] + hy + 9.0
        if fx1 < bx0 or fx0 > bx1 or fy1 < by0 or fy0 > by1: continue
        if vert_:
            up_, dn_ = by1 + 3.0 - fy0, fy1 - (by0 - 3.0)
            c = (c[0], c[1] + up_) if (up_ <= dn_ or c[1] >= (by0 + by1) / 2) else (c[0], c[1] - dn_)
        else:
            rt_, lf_ = bx1 + 3.0 - fx0, fx1 - (bx0 - 3.0)
            c = (c[0] + rt_, c[1]) if (rt_ <= lf_ or c[0] >= (bx0 + bx1) / 2) else (c[0] - lf_, c[1])
        PSTAT["BS switches moved off another vault"] += 1
    c0_ = F(bs["c_ref"])
    if math.dist(c, c0_) > 0.1: BLOCK_MOVES.append((c0_, c))   # only its own feed cables follow (T/L/R snap below);
    # a cable that merely ends near the old spot stays (v16: BS4066 took CIRCUIT-7's pothead run off its partner)
    ins(bs["block"], c[0], c[1], rot=bs["rot"], dyn=dyn)
    # the map's circle is bigger than the block (BS0184: r 13 ft vs terminals 4.8 ft out): a cable ending on the circle's
    # edge at T / L / R lands on that terminal, not on whatever free terminal the end sweep finds nearest (J496 leg 2)
    # (a BURD's +10 side carries its own SGL_TRAN ground, not a cable)
    _tl = [(0, 4.8), (-4.8, 0), (4.8, 0)] if bs["block"] == "SGL_SW_3W" else [(-10, 0)]
    _a = math.radians(bs["rot"]); _R = bs.get("r", 4.0) * 3.0
    _taken = set()
    for lx_, ly_ in _tl:
        u_ = (lx_ * math.cos(_a) - ly_ * math.sin(_a), lx_ * math.sin(_a) + ly_ * math.cos(_a)); L_ = math.hypot(*u_)
        u_ = (u_[0] / L_, u_[1] / L_)
        edge_ = (c0_[0] + u_[0] * _R, c0_[1] + u_[1] * _R); t_ = (c[0] + u_[0] * L_, c[1] + u_[1] * L_)
        best_ = None
        for ci_ in range(len(CHg)):
            if ci_ in dropg or len(CHg[ci_]) < 2: continue
            for end_ in (0, -1):
                d_ = min(math.dist(CHg[ci_][end_], edge_), math.dist(CHg[ci_][end_], (edge_[0] + c[0] - c0_[0], edge_[1] + c[1] - c0_[1])))
                if d_ < max(4.0, _R * 0.45) and (ci_, end_) not in _taken and (best_ is None or d_ < best_[0]): best_ = (d_, ci_, end_)
        if best_: _taken.add(best_[1:]); _snap_end0(best_[1], best_[2], t_); PSTAT["BS cables put on their T/L/R terminal"] += 1
    xr = c[0] + hx
    _bar_x0 = None
    for jb in JB_IN.get(bs["name"], []):               # J496 sits top-aligned 13.3 ft right of BS0184 (block_conventions)
        if _bar_x0 is None: _bar_x0 = xr + 5.3 - 1.0
        sp_ = _draw_jbar(jb, (xr + 5.3, c[1] + 2.6)); xr = xr + 5.3 + sp_ + 3.0
    if _bar_x0 is not None:                            # a cable leaving R that turns past the bar turns before it instead
        for ci_ in range(len(CHg)):                    # (Ash BS0184: the R riser runs between the circle and J496)
            if ci_ in dropg or len(CHg[ci_]) < 3: continue
            for end_ in (0, -1):
                sq_ = CHg[ci_] if end_ == 0 else CHg[ci_][::-1]
                if sq_[0][0] <= c[0] or abs(sq_[0][1] - sq_[1][1]) > 0.3 or sq_[1][0] <= _bar_x0 or abs(sq_[0][1] - c[1]) > 6: continue
                if abs(sq_[1][0] - sq_[2][0]) > 0.3: continue
                nx_ = (sq_[0][0] + _bar_x0) / 2
                sq_ = [sq_[0], (nx_, sq_[1][1]), (nx_, sq_[2][1])] + sq_[3:]
                CHg[ci_] = sq_ if end_ == 0 else sq_[::-1]; PSTAT["BS risers turned before the bar"] += 1
    if bs.get("vault"):
        ins("SGL_BOX", c[0] - hx + 10, c[1] - hy + 7.2, dyn={"Distance1": round(2 * hy, 2), "Distance2": round(xr - c[0] + hx, 2)})
        tx(bs["vault"], c[0], c[1] + hy + 6.5)
        VAULT_BOXES.append((bs["vault"], c[0] - hx, c[1] - hy, xr, c[1] + hy, False))
    if bs["block"] == "SGL_BURD_SW_FUSED":            # its transformer on the right-hand terminal (+10.1), turned with it
        a_ = math.radians(bs["rot"]); tp_ = (c[0] + 10.1 * math.cos(a_), c[1] + 10.1 * math.sin(a_))
        ins("SGL_TRAN", *tp_, rot=bs["rot"]); PSTAT["BS transformers"] += 1
        kva = None                                     # "3/25 KVA" reads as "3/25" + "KVA": join the pieces (Ash 3/25KVA)
        for r in PGT:
            if r["text"].strip().upper().endswith("KVA") and math.dist(r["c_ref"], bs["c_ref"]) < 25:
                num = re.match(r"\d+/\d+", r["text"].strip())
                if not num:
                    nb = [q for q in PGT if re.fullmatch(r"\d+/\d+", q["text"].strip()) and abs(q["c_ref"][1] - r["c_ref"][1]) < 2
                          and 0 < r["c_ref"][0] - q["c_ref"][0] < 14]
                    num = re.match(r"\d+/\d+", nb[0]["text"].strip()) if nb else None
                if num: kva = num.group(0) + "KVA"; break
        if kva: tx(kva, tp_[0] - 0.5, tp_[1] + 6.0)
    tx(bs["name"], c[0], c[1] + hy + 2.5); PSTAT["BS switches"] += 1
# switches that print the same V# share one vault (GS0136 + GS0137 in V5770309): the later one is drawn beside the
# first, top-aligned, and only the first draws the box, sized to hold both
SW_PLAN, SW_SHARE = {}, {}
_byv = collections.defaultdict(list)
for sw in INV["switches"]:
    if sw.get("vault"): _byv[sw["vault"]].append(sw)
for v_, grp in _byv.items():
    if len(grp) < 2: continue
    grp.sort(key=lambda q: F(q["c_ref"])[0])
    x_next = None
    for q in grp:
        nm_ = f"SGL_SW_{q['ways']}W_{q['type']}"
        if nm_ not in WAYX: continue
        wx_ = WAYX[nm_]; cq = F(q["c_ref"]); ex_ = BLOCK_EXT.get(nm_, (-3.6, 0.0, 14.4, 14.0))
        if x_next is None: ip = (cq[0] - (wx_[0] + wx_[-1]) / 2, cq[1] - 7.0); y_top = ip[1] + ex_[3]; host = q["name"]
        else: ip = (x_next - ex_[0], y_top - ex_[3]); SW_SHARE[q["name"]] = host
        SW_PLAN[q["name"]] = ip; x_next = ip[0] + ex_[2] + 8.0
    SW_PLAN["_rect_" + host] = (min(SW_PLAN[q["name"]][0] for q in grp if q["name"] in SW_PLAN) - 4.0, y_top - 14.0, x_next - 6.0, y_top)
for sw in INV["switches"]:
    CUR_DEV = sw.get("name")
    name = f"SGL_SW_{sw['ways']}W_{sw['type']}"
    if name not in WAYX: PSTAT["switch type missing: " + name] += 1; continue
    wx = WAYX[name]; c = F(sw["c_ref"])
    ins_pt = SW_PLAN.get(sw["name"], (c[0] - (wx[0] + wx[-1]) / 2, c[1] - 7.0))
    ties = {int(k): v for k, v in sw["ties"].items()}
    # tie ways are drawn open (Ash GS4613 way 1: 20 deg RAM / 30 deg RAG)
    # open ways = the reader's slanted blades (map); an old inventory without them falls back to the tie ways
    _opn = set(sw["open"]) if "open" in sw else set(ties)
    dyn = {a: ((math.radians(20) if sw["type"] == "RAM" else math.radians(30)) if k in _opn else 0)
           for k, a in enumerate(["Angle", "Angle2", "Angle3", "Angle4", "Angle5", "Angle6"][:sw["ways"]])}
    ins(name, *ins_pt, dyn=dyn)
    terms = [(ins_pt[0] + wx[k], ins_pt[1]) for k in range(sw["ways"])]
    SW_G[sw["name"]] = (ins_pt, terms, name)
    tie_draw = {}
    for k, tie in ties.items():
        words = [r["text"] for r in sorted((r for r in PGT if r["fill"] == [1.0, 0.0, 0.0]), key=lambda r: math.dist(r["c_ref"], sw["c_ref"]))[:4]
                 if not re.match(r"#?\d", r["text"]) and math.dist(r["c_ref"], sw["c_ref"]) < 40]
        if tie not in PAGE["ties"]:                      # own circuit name or garbled: the nearest red word naming another circuit
            tie = next((w for w in words if w in PAGE["ties"]), tie)
        _tn2, _w2 = _tie_words(sw["c_ref"], tie)         # partial reads snapped ("MATLOCK / LLERTON" -> FULLERTON)
        if _tn2: tie, words = _tn2, _w2
        if _tie_drawn_here(PAGE["ties"].get(tie, LY), sw["way_ref"][k] if k < len(sw["way_ref"]) else sw["c_ref"]):
            PSTAT["switch ties dropped (tie circuit drawn there)"] += 1; continue
        tie_draw[k] = (PAGE["ties"].get(tie, LY), [w for w in words if w == tie] + [w for w in words if w != tie and w not in PAGE["ties"]][:1])
    ties = {k: v for k, v in ties.items() if k in tie_draw}   # dropped ties: their way takes the other sheet's cable
    # cable ends that reach the body go to the nearest free way (by x), straight down out of the body
    hw, hh = sw["w"] / 2 + 3.0, sw["h"] / 2 + 3.0
    hits = []
    for ci, ch in enumerate(CHg):
        if ci in dropg: continue
        for end in (0, -1):
            q = ch[end]; cs = F(sw["c_ref"])
            if abs(q[0] - cs[0]) <= hw * 3 and abs(q[1] - cs[1]) <= hh * 3: hits.append((q[0], ci, end))
    BLOCK_MOVES.extend((F(w), terms[k]) for k, w in enumerate(sw["way_ref"]) if k < len(terms))
    # a symbol hanging straight under a way (fuse at GS2898 way 1's corner) follows that way when the switch moves:
    # the way's column (same x within 0.8 ref, through the box and 12 ref below) is keyed for the fuse pass only
    WAY_COLS.extend((F(w), terms[k], (sw["h"] + 12) * 3.0) for k, w in enumerate(sw["way_ref"]) if k < len(terms))
    # each cable goes to the way it starts at on the map (closest pairs first), not just the next free way by x
    # (GS0137: the GS0136 link landed on way 3 and the sub feed on grounded way 2)
    free = [k for k in range(sw["ways"]) if k not in ties]
    n_drops0 = len(DROPS)
    wpr = [F(w) for w in sw["way_ref"]]
    # the map's links first (read before anything moved): an end drawn to way k of this switch takes way k; an end
    # drawn to another device (another switch, a pad, a pole, a pothead, a box) is not this switch's cable at all
    def _lk_of(ci, end):
        l_ = (META[ci].get("lk") or [None, None])[0 if end == 0 else 1] if ci < len(META) else None
        return l_
    def _pair_ok(k, ci, end):
        l_ = _lk_of(ci, end)
        if not l_ or l_["kind"] in ("free", "run"): return True
        if l_["kind"] in ("way", "switch") and l_.get("dev") == sw["name"]:
            return l_["kind"] == "switch" or l_.get("way") in (None, k) or l_["way"] in ties
        PSTAT["switch hits skipped (map links them elsewhere)"] += 1; return False
    def _pinned(k, ci, end):
        l_ = _lk_of(ci, end)
        return bool(l_ and l_["kind"] == "way" and l_.get("dev") == sw["name"] and l_.get("way") == k)
    prs = sorted((math.dist(wpr[k], CHg[ci][end]) if k < len(wpr) else 1e9, k, ci, end) for xq, ci, end in hits for k in free
                 if _pair_ok(k, ci, end))
    prs = [x for x in prs if _pinned(x[1], x[2], x[3])] + [x for x in prs if not _pinned(x[1], x[2], x[3])]
    used_k, used_e = set(), set()
    # a way whose only "cable" is the short lead down to its own fuse (GS4801 way 1 on the map): the lead is the fuse,
    # not a cable - it is dropped and the fuse goes on the way's terminal below
    _wf = _way_fuses(sw["way_ref"])
    for k, sy in _wf.items():
        fq_ = F(sy["attach"]); fc_ = F(sy["c"])
        for _d, k2, ci, end in prs:
            if k2 != k or _d > 25 or ci in dropg: continue
            far = CHg[ci][-1 if end == 0 else 0]
            if min(math.dist(far, fq_), math.dist(far, fc_)) < 6.0 and math.dist(CHg[ci][0], CHg[ci][-1]) < 45:
                dropg.add(ci); PSTAT["fuse leads dropped (fuse on the way)"] += 1
    prs = [x for x in prs if x[2] not in dropg]
    for _d, k, ci, end in prs:
        if k in used_k or (ci, end) in used_e or _d > (60 if _pinned(k, ci, end) else 25): continue
        if _pinned(k, ci, end): PSTAT["way cables placed by their map link"] += 1
        used_k.add(k); used_e.add((ci, end)); drop_to(ci, end, terms[k])
    SW_TERMS[sw["name"]] = (list(terms), set(used_k) | {k for k in ties})
    for k, sy in _way_fuses(sw["way_ref"]).items():   # a fuse under a way with no cable: TRAN_FUSED r270 on it
        if k < len(terms) and k not in used_k and k not in ties:
            ins("SGL_TRAN_FUSED", *terms[k], rot=270); FUSE_DONE.append(F(sy["attach"])); used_k.add(k); PSTAT["fuses on ways / legs"] += 1
    for k in sw.get("caps", []):                       # a grounded way with no cable: SGL_CAP r90 at its terminal
        if k < len(terms) and k not in used_k: ins("SGL_CAP", *terms[k], rot=90, dyn={"Angle1": 0}); PSTAT["caps"] += 1
    # the vault, laid out by the shared builder (Ash's vaults); its own box on the line above is taken inside it
    own = next((bx for bx in INV["boxes"] if bx.get("vault_of") == sw["name"]), None)
    inc = None
    if own:
        oc = F(own["c_ref"])
        if math.dist(oc, c) < 60: inc = (oc[0] - 3.75, oc[1] - 2.9, oc[0] + 3.75, oc[1] + 2.9); VAULT_OWN.add(own["name"])
    # a way cable that runs to the vault's own box on the line is internal (Kevin: a conduit never leaves a vault and
    # comes back in; Ash's GS4613 way 2 does, and is wrong): the floor drops below it instead of the cable dropping out
    keep, floor_y = set(), None
    if inc:
        for ci_, end_, t_ in DROPS[n_drops0:]:
            pts_ = CH[ci_]
            if any(inc[0] - 4 <= p[0] <= inc[2] + 4 and inc[1] - 4 <= p[1] <= inc[3] + 4 for p in pts_):
                keep.add(ci_); low = min(p[1] for p in pts_ if inc[0] - 30 <= p[0] <= inc[2] + 30)
                floor_y = low - 3.0 if floor_y is None else min(floor_y, low - 3.0)
    _ex = BLOCK_EXT.get(name, (-3.6, 0.0, 14.4, 14.0))
    for jb in JB_IN.get(sw["name"], []):              # J495 top-aligned beside GS2818 (insertion = switch top - 4.45)
        jx = ins_pt[0] + _ex[2] + 6.0 if inc is None else max(ins_pt[0] + _ex[2], inc[2]) + 6.0
        sp_ = _draw_jbar(jb, (jx, ins_pt[1] + _ex[3] - 4.45))
        jr = (jx - 1.0, ins_pt[1] + _ex[3] - 12.0, jx + sp_ + 1.0, ins_pt[1] + _ex[3] + 4.0)
        inc = jr if inc is None else (min(inc[0], jr[0]), min(inc[1], jr[1]), max(inc[2], jr[2]), max(inc[3], jr[3]))
    if ("_rect_" + sw["name"]) in SW_PLAN:           # the host of a shared vault: the box holds its partners too
        r_ = SW_PLAN["_rect_" + sw["name"]]
        inc = r_ if inc is None else (min(inc[0], r_[0]), min(inc[1], r_[1]), max(inc[2], r_[2]), max(inc[3], r_[3]))
    rect = compose_vault(name, ins_pt, terms, tie_draw, gs_name=sw["name"], v_name=None if sw["name"] in SW_SHARE else sw["vault"],
                         include_rect=inc, floor_y=floor_y, draw_box=sw["name"] not in SW_SHARE)
    VAULT_BOXES.append((sw["vault"], *rect, bool(ties)))
    rect_l = rect
    if sw["name"] in SW_SHARE:                       # a partner's legs go under the shared box's floor (GS2898 way 3 in
        for _vb in VAULT_BOXES:                       # V5092205 turned inside the host's box and left by its wall)
            if _vb[0] == sw["vault"]:
                rect_l = (min(rect_l[0], _vb[1]), min(rect_l[1], _vb[2]), max(rect_l[2], _vb[3]), max(rect_l[3], _vb[4]))
    if sw["name"] in SW_SHARE:                       # a link between two ways of the shared box stays inside it (OS2899
        _in = lambda q: rect_l[0] - 1 <= q[0] <= rect_l[2] + 1 and rect_l[1] - 1 <= q[1] <= rect_l[3] + 1   # way 2 to
        keep = set(keep) | {ci_ for ci_, _e, _t in DROPS[n_drops0:] if _in(CH[ci_][0]) and _in(CH[ci_][-1])}   # GS2898 w1)
    PSTAT["way legs lowered under the floor"] += lower_way_legs(rect_l, DROPS[n_drops0:], bool(ties), keep)
    PSTAT["internal vault cables"] += len(keep)
    PSTAT["switches"] += 1
CH = _CH_save

# a pothead hanging straight under a way (GS4801 way 2's riser 1748173E) follows the way's column sideways when the
# switch is set to its drawn way spacing, as the fuses do; its cable came across with the way
for _i, (tail, tp, ang, labs) in enumerate(PH_G):
    col_ = [wc for wc in WAY_COLS if abs(wc[1][0] - tp[0]) < 4.0 and abs(wc[0][0] - tp[0]) < 4.0
            and 0 < wc[1][1] - tp[1] < wc[2] and abs(math.sin(math.radians(ang))) > 0.9]
    if not col_: continue
    w0_, t0_, _dpth = min(col_, key=lambda wc: abs(wc[0][0] - tp[0]))
    if abs(tp[0] + t0_[0] - w0_[0] - t0_[0]) > 1.0: continue           # only a pothead on the way's own line
    dx_ = t0_[0] - tp[0]                                                # ... and exactly on it
    if abs(dx_) < 0.05: continue
    for _k, r_ in enumerate(INSERTS):
        if r_[0] in ("SGL_PH", "SGL_PH_FUSED") and math.dist(r_[1:3], tail) < 0.01:
            INSERTS[_k] = (r_[0], r_[1] + dx_, r_[2], *r_[3:])
            if INS_COPY[_k] is not None: copies[INS_COPY[_k]]["dx"] = round(copies[INS_COPY[_k]]["dx"] + dx_, 4)
            break
    PH_G[_i] = ((tail[0] + dx_, tail[1]), (tp[0] + dx_, tp[1]), ang, labs); PSTAT["potheads moved with their way"] += 1
    for _ch in CHg:                                   # the overhead leaving its tail comes along
        for _e in (0, -1):
            if len(_ch) > 1 and math.dist(_ch[_e], tail) < 1.5: _ch[_e] = (tail[0] + dx_, tail[1])

# ---- structure boxes (V / M / X) on the line, number on the side the map shows
for bx in INV["boxes"]:
    CUR_DEV = bx.get("name")
    if bx["name"] in VAULT_OWN: continue
    c = F(bx["c_ref"]); box(c)
    PSTAT["boxes"] += 1
    if not bx.get("label_ref"): PSTAT["boxes with no readable number"] += 1; continue
    lp = F(bx["label_ref"])
    if abs(lp[0] - c[0]) > 1.5 * abs(lp[1] - c[1]) + 8:
        sg = 1 if lp[0] > c[0] else -1; tx(bx["name"], c[0] + sg * (6.0 + CW * len(bx["name"]) / 2), c[1])
    else: tx(bx["name"], c[0], c[1] + (7.0 if lp[1] >= c[1] else -7.0))

PS_PLACED = {}                                        # pole switch -> (line point, line angle, arm length)
# ---- pole switches: switch on the line, its PD/PS circle 15 ft below (Ash), the pole at the switch
try: DRAWN_PS
except NameError: DRAWN_PS = set()
INV["pole_switches"] = [ps for ps in INV["pole_switches"] if ps["name"] not in DRAWN_PS]   # PS 0906: Royer + Lawrence
DRAWN_PS.update(ps["name"] for ps in INV["pole_switches"])
for ps in INV["pole_switches"]:
    CUR_DEV = ps.get("pole")
    # sit ON the drawn circuit, turned with the segment it lands on (never with a stroke of the map's X symbol)
    lp0 = F(ps["line_ref"])
    seg = min(((a, b) for ci, ch in enumerate(CHg) if ci not in dropg for a, b in zip(ch, ch[1:]) if math.dist(a, b) > 1),
              key=lambda sg: math.dist(lp0, nearest_on(lp0, *sg)))
    lp = nearest_on(lp0, *seg)
    a_ = readable(math.degrees(math.atan2(seg[1][1] - seg[0][1], seg[1][0] - seg[0][0])))
    ins("SGL_SW_CL_POLE" if ps["state"] == "closed" else "SGL_SW_PO_OPEN", *lp, rot=a_ % 360)
    PS_PLACED[ps["name"]] = (lp, math.radians(a_), 13.5 if ps["state"] == "closed" else 8.0)
    kind, num = ps["name"].split()
    _cm = F(ps["circle_ref"]); _u = (math.cos(math.radians(a_)), math.sin(math.radians(a_))); _nv = (-_u[1], _u[0])
    _sd = 1 if (_cm[0] - lp[0]) * _nv[0] + (_cm[1] - lp[1]) * _nv[1] >= 0 else -1
    _cp = (lp[0] + _sd * 15.0 * _nv[0], lp[1] + _sd * 15.0 * _nv[1]) if abs(_u[1]) > 0.7 else (lp[0], lp[1] - 15.0)
    ins("SGL_PO_SW", _cp[0], _cp[1], attrs={"DEVICE_NUMBER": num, "POLE_NUMBER": ps["pole"] or ""},
        dyn={"Visibility1": kind if kind in ("PD", "PS") else "PS"})
    PSTAT["pole switches"] += 1

# ---- poles: one SGL_PO_WD_JO_IN at every pole symbol the map draws (the blue circled cross), snapped onto its cable,
# except where a pole switch stands (Ash draws the switch alone there). Each pole takes the nearest pole number the
# reader found within 35 ft that a pothead or a PD/PS circle has not claimed; a pole with no readable number is still
# drawn (page 15: 96 symbols, only 9 numbers matched before -- poles were drawn only when their number read).
_PDF_POLES = [F(p) for p in PG.get("poles", [])]
_claimed = {p["pole"] for p in INV["pole_switches"] if p.get("pole")} | {l for h in INV["potheads"] for l in h.get("labels", [])} | {m["name"] for m in INV.get("meters", []) if m["name"]}
_ps_pts = [F(p["line_ref"]) for p in INV["pole_switches"]]
_nums = [(r["text"], F(r["c_ref"])) for r in PGT if r["fill"] == [0.0, 0.0, 0.0] and re.fullmatch(r"\d{5,8}E", r["text"])
         and _in_cloud(r["c_ref"]) and r["text"] not in _claimed]
_cs_live = [(a_, b_) for ci, ch in enumerate(CHg) if ci not in dropg for a_, b_ in zip(ch, ch[1:]) if math.dist(a_, b_) > 0.5]
POLES_G = []; POLES_MAP = []                   # drawn pole, and where the map draws it (numbers pair on the map)
for q0 in _PDF_POLES:
    CUR_DEV = None
    if any(math.dist(q0, p_) < 15 for p_ in _ps_pts): continue
    if any(x0 - 1 < q0[0] < x1 + 1 and y0 - 1 < q0[1] < y1 + 1 for _vn, x0, y0, x1, y1, *_r in VAULT_BOXES): continue
    best = min(((math.dist(q0, nearest_on(q0, a_, b_)), nearest_on(q0, a_, b_)) for a_, b_ in _cs_live), default=None)
    q = best[1] if best and best[0] < 12 else q0
    if any(math.dist(q, p_) < 2 for p_ in POLES_G): continue
    POLES_G.append(q); POLES_MAP.append(q0)
# How far a number may sit from its pole scales with the sheet: on a small-scale overview (symbols k ~0.42 of normal)
# the map's labels stand 35-95 ft off their pole in drawing feet (page 15), against under 35 ft on the detail sheets.
# One best overall assignment (least total distance), not nearest-first: with the wider reach a greedy pass lets one
# number take its neighbour's pole.
POLE_R = min(100.0, 35.0 / min(1.0, INV.get("k", 1.0)) * 1.2) if INV.get("k", 1.0) < 0.8 else 35.0
pairs = sorted((math.dist(q, c_), i, t_) for i, q in enumerate(POLES_MAP) for t_, c_ in _nums if math.dist(q, c_) < POLE_R)
_used_p, _used_t, POLE_NUM = set(), set(), {}
try:
    import numpy as _np
    from scipy.optimize import linear_sum_assignment as _lsa
    _tl = [t_ for t_, _c in _nums]
    _M = _np.full((len(POLES_G), len(_tl)), 1e6)
    for d_, i, t_ in pairs: _M[i, _tl.index(t_)] = d_
    for i, j in zip(*_lsa(_M)) if len(POLES_G) and len(_tl) else ():
        if _M[i, j] < POLE_R: _used_p.add(i); _used_t.add(_tl[j]); POLE_NUM[i] = _tl[j]
except ImportError:
    for d_, i, t_ in pairs:
        if i in _used_p or t_ in _used_t: continue
        _used_p.add(i); _used_t.add(t_); POLE_NUM[i] = t_
for i, q in enumerate(POLES_G):
    CUR_DEV = POLE_NUM.get(i)
    ins("SGL_PO_WD_JO_IN", *q); PSTAT["poles"] += 1
    if i in POLE_NUM:
        # on a vertical run a number centred above the pole lies on the cable: set it beside the pole instead, on the
        # side the map prints it (like the pothead numbers)
        segs_ = [(a_, b_) for a_, b_ in _cs_live if _psd(q, a_, b_) < 1.0]
        vert = any(abs(b_[1] - a_[1]) > 2 * abs(b_[0] - a_[0]) for a_, b_ in segs_)
        if vert:
            lab = next(c_ for t_, c_ in _nums if t_ == POLE_NUM[i]); sg = 1 if lab[0] >= q[0] else -1
            tx(POLE_NUM[i], q[0] + sg * (4.0 + CW * len(POLE_NUM[i]) / 2), q[1]); PSTAT["pole numbers set beside (vertical run)"] += 1
        else: tx(POLE_NUM[i], q[0], q[1] + 7.0)
        PSTAT["pole numbers placed"] += 1
PSTAT["pole numbers read but not placed"] = len({t_ for t_, _c in _nums} - _used_t)
RISERS = set(); PH_LABELED = set()
# pothead numbers beside the tail (Ash), the vertical ones beside, horizontal ones above
for tail, tp, ang, labs in PH_G:
    # a numbered pothead is drawn as the SGL_PH alone: no SGL_PO_WD_JO_IN with it (Kevin, 4346518E, 2026-12-01)
    # one number per pole, not one per pothead; a fuse number (FD#) sits next to the block, the pole number above it
    # (Ash FD07534 / 1659859E)
    labs = [l for l in sorted(set(labs), key=lambda l: (not l.startswith("FD"), l)) if l not in PH_LABELED]
    PH_LABELED.update(labs)
    for j, lab in enumerate(labs):
        if abs(math.sin(math.radians(ang))) > 0.7: tx(lab, tail[0] + 13.0, tail[1] + 1.5 - 4.6 * j)
        else: tx(lab, tail[0], tail[1] + 7.0 + 4.6 * j)

# ---- pole-switch ties, as Ash draws them (PD 0025 / WEALTH BASTA): the tie arrow sits at the switch's arm end on the
# tie's side and points away along the line (SGL_SYM_ARR_DC rotation = the direction it points); no extra tie cable;
# the tie's name lines (the map's red text, not its red cable size) stack at the arrow's tip, ending at it
CABLE_TXT = re.compile(r"#?\d+(/\d+)?\s*(A|C|JCN|CLP|JCN C)$")
for ti in INV["ties"]:
    CUR_DEV = None
    at_switch = any(math.dist(ti["arrow_ref"], s_["c_ref"]) < 25 for s_ in INV["switches"] if s_["ties"])
    if at_switch: continue
    _tn, _words = _tie_words(ti["arrow_ref"], ti["name"])
    if _tn is None: PSTAT["tie arrows with no readable name"] += 1; continue
    if _tie_drawn_here(PAGE["ties"].get(_tn, LY), ti["arrow_ref"]): PSTAT["ties dropped (tie circuit drawn there)"] += 1; continue
    near_ps = min(INV["pole_switches"], key=lambda p: math.dist(p["line_ref"], ti["arrow_ref"]), default=None)
    if near_ps and math.dist(near_ps["line_ref"], ti["arrow_ref"]) <= 60 and near_ps["name"] in PS_PLACED:
        lp, th, arm = PS_PLACED[near_ps["name"]]
        u = (math.cos(th), math.sin(th)); q = F(ti["arrow_ref"])
        sg = 1 if (q[0] - lp[0]) * u[0] + (q[1] - lp[1]) * u[1] > 0 else -1          # which way the tie leaves
        d = (sg * u[0], sg * u[1])
        a0 = (lp[0] + arm * d[0], lp[1] + arm * d[1])
    else:
        # any other tie on the map (ROUGH / GILBERT at 4693051E, ROMA / FULLERTON ...): the arrow at the end of the
        # run nearest it, pointing on out of the run (reviewer: these were dropped)
        ce = _cable_end_near(F(ti["arrow_ref"]))
        if ce is None: PSTAT["tie arrows with no cable end"] += 1; continue
        _dd, a0, d = ce
    tip = (a0[0] + 31.2 * d[0], a0[1] + 31.2 * d[1])
    ti = dict(ti, name=_tn)
    tl = PAGE["ties"].get(ti["name"], LY)
    try: DRAWN_ARROWS
    except NameError: DRAWN_ARROWS = []
    if any(math.dist(a0, q) < 10 for q in DRAWN_ARROWS): continue        # one tie arrow per spot (GS1307 had three)
    DRAWN_ARROWS.append(a0)
    ins("SGL_SYM_ARR_DC", *a0, rot=math.degrees(math.atan2(d[1], d[0])) % 360, layer=tl)
    words = _words
    for j, w in enumerate(words):
        wl = CW * len(w)
        c_ = (tip[0] + d[0] * (wl / 2 + 1.0), tip[1] + d[1] * (wl / 2 + 1.0) + 1.6 - 4.6 * j - 1.6)
        tx(w, *c_, layer=tl)
    PSTAT["tie arrows"] += 1

# ---- transformers and devices from the map's symbols (auto_inventory: pad box with the fuse zig-zag, ">>" elbows,
# filled 1-phase dot, FI number). Blocks and offsets as Ash draws them (block_conventions.md):
#   pad  SGL_TRAN_DE, rotation a multiple of 90 with the feed (0, 6) ON / (0, 4) OFF facing its cable; ELBOWS-ON when
#        the map draws the chevrons. P# horizontal: r0 beside at (+-12.5, +9), r180 above +9.3, r90/r270 above +7.3
#   1p   SGL_TRAN_BP; the cable stops on the dot's 4.8 ft edge; SGL_LBE where it enters (insertion R(th)(4.2, -4.4),
#        rotation th = the cable's direction away from the dot; measured on 37 Ash dots). P# 7.5 above
#   FI   SGL_OH_FI pennant tip at the map's FI number, a SingleLine leader to the line (Ash FI07808)
def _near_end(q, r):
    best = None
    for ci, ch in enumerate(CHg):
        if ci in dropg or len(ch) < 2: continue
        for end in (0, -1):
            d = math.dist(ch[end], q)
            if d < r and (best is None or d < best[0]): best = (d, ci, end)
    return best
def _snap_end(ci, end, t):
    """move a cable end onto t; its last straight run slides sideways so the cable stays square (one rule with
    _snap_end0: an end already put on a terminal stays, the run takes a dogleg)"""
    if len(CHg[ci]) >= 2: _snap_end0(ci, end, t)
for tr in INV.get("transformers", []):
    CUR_DEV = tr.get("name")
    c = F(tr["c_ref"]); nm = tr["name"]
    ne = _near_end(c, 40)
    if tr["kind"] == "pad":
        on = tr.get("elbows", 0) > 0
        if ne:
            sq = CHg[ne[1]] if ne[2] == 0 else CHg[ne[1]][::-1]
            k_ = 1
            while k_ + 1 < len(sq) and math.dist(sq[0], sq[k_]) < 0.5: k_ += 1
            d_ = (sq[k_][0] - sq[0][0], sq[k_][1] - sq[0][1])          # the cable's last run, pointing away from the box
        else: d_ = (0, 1)
        rot = round((math.degrees(math.atan2(d_[1], d_[0])) - 90) / 90) * 90 % 360
        _pm = tr.get("pm", False)                    # 3-phase TRAN_PM: feed 12 ft along its axis, elbows off (Ash)
        a_ = math.radians(rot + 90); off = 12.0 if _pm else (6.0 if on else 4.0)
        feed = (c[0] + off * math.cos(a_), c[1] + off * math.sin(a_))
        if ne:                                        # keep the cable square: slide the box onto the run's line
            sq = CHg[ne[1]] if ne[2] == 0 else CHg[ne[1]][::-1]
            if rot in (0, 180): sh = (sq[0][0] - feed[0], 0.0)
            else: sh = (0.0, sq[0][1] - feed[1])
            if math.hypot(*sh) < 8: c = (c[0] + sh[0], c[1] + sh[1]); feed = (feed[0] + sh[0], feed[1] + sh[1])
            _snap_end(ne[1], ne[2], feed)
        if _pm: ins("SGL_TRAN_PM", *c, rot=rot, dyn={"Visibility1": "LB-ELBOWS-OFF"}); PSTAT["3-phase pads (TRAN_PM)"] += 1
        else: ins("SGL_TRAN_DE", *c, rot=rot, dyn={"Visibility1": "LB-ELBOWS-ON" if on else "LB-ELBOWS-OFF"})
        if nm:
            if rot == 0: tx(nm, c[0] + 12.5, c[1] + 9.0)
            elif rot == 180: tx(nm, c[0], c[1] + 9.3)
            else: tx(nm, c[0], c[1] + 7.3)
        PSTAT["pad transformers"] += 1
    elif tr["kind"] == "1pab":
        # 1-phase A/B pad (Kevin, Lawrence): SGL_TRAN_PM_1PH_DEDF_NFUSED, terminals A (-5.72, 0.02) / B (+6.28, 0.02);
        # the two nearest cable ends go onto them, closest first
        # which pad (reader, from the symbol inside the box) and its turn (A -> B); terminals measured in Ash
        _abk = tr.get("ab", "dedf"); _r = tr.get("ab_rot", 0); _a = math.radians(_r)
        _blk, _tl, _dyn = {"swf": ("SGL_TRAN_PM_SW_FUSED", [(-4.1, -0.3), (3.7, -0.3)], {"Angle2": math.pi, "Visibility1": "LB-ELBOWS-ALL"}),
                           "lpm": ("SGL_1PH_2SW_NF_LPM", [(0.2, 5.49), (12.1, 5.49)], {"Angle": 0, "Angle2": 0}),
                           }.get(_abk, ("SGL_TRAN_PM_1PH_DEDF_NFUSED", [(-5.72, 0.02), (6.28, 0.02)], {"Angle2": 0, "Visibility1": "LB-Elbows-ON"}))
        # A -> B pointing left or down: Ash turns the block the other way round and uses its B-left form instead (FUSED2
        # for the fused pad: P5438669 r0, P5311501 r91; LPM mirrored: P5303505-09 r90, P5303510 r0)
        _mir = False
        if _r in (180, 270) and _abk == "swf":
            _blk, _tl, _dyn = "SGL_TRAN_PM_SW_FUSED2", [(-3.55, 0.48), (4.25, 0.48)], {"Visibility1": "LB-ELBOWS-RIGHT"}
            _r -= 180; _a = math.radians(_r)
        elif _r in (180, 270) and _abk == "lpm":
            _mir = True; _r -= 180; _a = math.radians(_r)
        if _mir: _tl = [(-lx, ly) for lx, ly in _tl]
        if _abk == "lpm":
            lcx, lcy = (-6.15 if _mir else 6.15), 5.49
            c = (c[0] - lcx * math.cos(_a) + lcy * math.sin(_a), c[1] - lcx * math.sin(_a) - lcy * math.cos(_a))
        ins(_blk, *c, rot=_r, dyn=_dyn, mirror=_mir)
        terms_ab = [(c[0] + lx * math.cos(_a) - ly * math.sin(_a), c[1] + lx * math.sin(_a) + ly * math.cos(_a)) for lx, ly in _tl]
        PSTAT["A/B pad " + _abk] += 1
        prs = sorted((math.dist(CHg[ci][end], t), ci, end, t) for t in terms_ab for ci in range(len(CHg)) if ci not in dropg and len(CHg[ci]) > 1
                     for end in (0, -1) if math.dist(CHg[ci][end], t) < 30)
        ut, ue = set(), set()
        for _d, ci, end, t in prs:
            if t in ut or (ci, end) in ue: continue
            ut.add(t); ue.add((ci, end)); _snap_end(ci, end, t)
        if nm: tx(nm, c[0], c[1] + 9.0)
        PSTAT["1-phase A/B pads"] += 1
    elif tr["kind"] == "1p":
        ins("SGL_TRAN_BP", *c)
        if ne:
            sq = CHg[ne[1]] if ne[2] == 0 else CHg[ne[1]][::-1]
            k_ = 1
            while k_ + 1 < len(sq) and math.dist(sq[0], sq[k_]) < 0.5: k_ += 1
            th = math.atan2(sq[k_][1] - sq[0][1], sq[k_][0] - sq[0][0])     # the cable's last run, away from the dot
            snap = round(math.degrees(th) / 90) * 90
            if abs(math.degrees(th) - snap) < 20: th = math.radians(snap)
            edge = (c[0] + 4.8 * math.cos(th), c[1] + 4.8 * math.sin(th)); _snap_end(ne[1], ne[2], edge)
            if True:                                     # every 1P dot entry has its elbow (Ash: 61 LBE for 37 dots)
                lx, ly = 4.2, -4.4
                ins("SGL_LBE", c[0] + lx * math.cos(th) - ly * math.sin(th), c[1] + lx * math.sin(th) + ly * math.cos(th),
                    rot=math.degrees(th) % 360); PSTAT["elbows"] += 1
        if nm: tx(nm, c[0], c[1] + 7.5)
        PSTAT["1-phase dots"] += 1
    else: PSTAT["transformer labels with no symbol"] += 1
    if not nm and tr["kind"] in ("pad", "1p"): PSTAT["transformers with no readable number"] += 1
for fi in INV.get("fis", []):
    CUR_DEV = None
    if not fi.get("line_ref"): continue
    tip = F(fi["label_ref"]); c0 = F(fi["line_ref"])
    q = min((nearest_on(c0, u, v) for ci, ch in enumerate(CHg) if ci not in dropg for u, v in zip(ch, ch[1:])), key=lambda z: math.dist(z, c0))
    _rt = min((r for r in PGT if re.fullmatch(r"\d{2,4}A", r["text"]) and math.dist(F(r["c_ref"]), tip) < 25),
              key=lambda r: math.dist(F(r["c_ref"]), tip), default=None)         # the map's amperage beside the FI (600A)
    ins("SGL_OH_FI", *tip, mirror=q[0] > tip[0], attrs={"STRUCTURE_NUMBER": "", "FI_NUMBER": fi["name"], "CURRENT_RATING": _rt["text"] if _rt else ""})
    pl([tip, q], layer=SL); PSTAT["fault indicators"] += 1

# ---- capacitor banks (Kevin 2026-12-01; Ash 0036448 / 0120851): the map's red kVAR box with its equipment number
# above and structure number below, and a red letter on the leader to the line: F = Fixed, A = Automatic,
# S = Switched. SGL_CAPBANK r0, insertion = the block's right-hand "A" tick end (the bank lies 33 ft to its left,
# mirrored when the line is on the bank's left), set where the map draws the box; a SingleLine leader runs from the
# insertion to the line point nearest the letter. Attributes Equipment # / Kvar / Structure #.
_red = [r for r in PGT if r["fill"] == [1.0, 0.0, 0.0] and _in_cloud(r["c_ref"])]
_KIND = {"F": "Fixed", "A": "Automatic", "S": "Switched"}
for kv in [r for r in _red if re.fullmatch(r"\d{2,4}", r["text"])]:
    CUR_DEV = None
    let = min((r for r in _red if r["text"] in _KIND), key=lambda r: math.dist(r["c_ref"], kv["c_ref"]), default=None)
    if not let or math.dist(let["c_ref"], kv["c_ref"]) > 30: continue
    eq = next((r["text"] for r in _red if re.fullmatch(r"[\d?]{7}", r["text"]) and abs(r["c_ref"][0] - kv["c_ref"][0]) < 8
               and 0 < kv["c_ref"][1] - r["c_ref"][1] < 15), "")
    st = next((r["text"] for r in _red if re.fullmatch(r"[\d?]{5,8}E", r["text"]) and abs(r["c_ref"][0] - kv["c_ref"][0]) < 8
               and 0 < r["c_ref"][1] - kv["c_ref"][1] < 15), "")
    b = F(kv["c_ref"]); lp = F(let["c_ref"])
    conn = min((nearest_on(lp, u, v) for ci, ch in enumerate(CHg) if ci not in dropg for u, v in zip(ch, ch[1:])),
               key=lambda z: math.dist(z, lp))
    right = conn[0] < b[0]                            # line on the bank's left: mirror, bank to the right of the tick
    # Ash keeps the bank close: its tick 14-23 ft beside the line point, the map's up/down side kept (0036448 (-22.6,
    # -8.8), 0120851 (-14.3, +16)); the map's own box sits 60+ ft out on the overview sheet
    dy = max(-16.0, min(16.0, b[1] - conn[1]))
    ip = (conn[0] + (20.0 if right else -20.0), conn[1] + dy)
    ins("SGL_CAPBANK", *ip, mirror=right, attrs={"Equipment #": eq, "Kvar": kv["text"], "Structure #": st},
        dyn={"Autometed/Switched/Fixed": _KIND[let["text"]]})
    pl([ip, conn], layer=SL); PSTAT["capacitor banks"] += 1

# ---- substations (reviewer: FULLERTON SUB was not drawn): SGL_SUB_SOURCE at the map's purple circle, once across all
# sheets; the name lines left-aligned 5.7 ft right of it, FULLERTON over SUB (Ash: 9.9 / 5.0 ft above the insertion)
try: DRAWN_SUBS
except NameError: DRAWN_SUBS = []
for sb in INV.get("subs", []):
    CUR_DEV = "SUB"
    c = F(sb["c_ref"])
    if any(math.dist(c, q) < 60 for q in DRAWN_SUBS): continue
    DRAWN_SUBS.append(c); ins("SGL_SUB_SOURCE", *c)
    for ci, ch in enumerate(CHg):                    # feeders leave the sub: an end within 60 ft goes onto its edge
        if ci in dropg or len(ch) < 2: continue
        for end in (0, -1):
            if 5.5 < math.dist(ch[end], c) < 60:
                u_ = ((ch[end][0] - c[0]) / math.dist(ch[end], c), (ch[end][1] - c[1]) / math.dist(ch[end], c))
                ch[end] = (c[0] + 5.0 * u_[0], c[1] + 5.0 * u_[1]); PSTAT["feeder ends taken to the substation"] += 1
    nm = [w for w in sb.get("words", []) if w != "SUB"][:1]
    for j, w in enumerate(nm + ["SUB"]): _left_text(w, c[0] + 5.72, c[1] + 9.89 - 4.88 * j)
    PSTAT["substations"] += 1
# ---- primary meters and line fuses (Kevin 2026-12-01: green "M" circle = SGL_PRI_MTR, S-curve = SGL_BLF)
# SGL_PRI_MTR (Ash 4320785E, the same meter): r0; its circle is the block's right end (local centre ~(7.4, 0)), its fuse
# squiggle runs left of it; the horizontal run ends at local (-7.95, 1.16), the run coming up from below at the
# block's left edge (-19.45, -2.62); STRUCTURE_NUM = the pole number; RCOC / FUSED left-aligned at (-10.8, -16.9 / -22.1)
def _ends_near(q, r):
    out = []
    for ci, ch in enumerate(CHg):
        if ci in dropg or len(ch) < 2: continue
        for end in (0, -1):
            if math.dist(ch[end], q) < r: out.append((math.dist(ch[end], q), ci, end))
    return sorted(out)
for mt in INV.get("meters", []):
    CUR_DEV = mt.get("name")
    c = F(mt["c_ref"]); ip = (c[0] - 7.4, c[1])
    t_h, t_v = (ip[0] - 7.95, ip[1] + 1.16), (ip[0] - 19.45, ip[1] - 2.62)
    used = set()
    for d_, ci, end in _ends_near((ip[0] - 15, ip[1]), 70):
        if (ci, end) in used or ci in {u[0] for u in used}: continue
        sq = CHg[ci] if end == 0 else CHg[ci][::-1]
        k_ = 1
        while k_ + 1 < len(sq) and math.dist(sq[0], sq[k_]) < 0.5: k_ += 1
        horiz = abs(sq[k_][0] - sq[0][0]) >= abs(sq[k_][1] - sq[0][1])
        t = t_h if horiz else t_v
        if t in [u[2] for u in used]: continue
        if math.dist(sq[0], t) > (70 if horiz else 25): continue    # the lower terminal takes only a run rising to it
        _snap_end(ci, end, t); used.add((ci, end, t))
        if len(used) == 2: break
    ins("SGL_PRI_MTR", *ip, attrs={"STRUCTURE_NUM": mt["name"]})
    for t_, dy in zip(mt.get("notes", []), (-16.9, -22.1)): _left_text(t_, ip[0] - 10.8, ip[1] + dy)
    PSTAT["primary meters"] += 1
# SGL_BLF: on the line, turned with it, the run broken at its +-5.4 ft terminals (Ash, 25 fuses)
for bf in INV.get("blfs", []):
    CUR_DEV = None
    q0 = F(bf["c_ref"])
    seg = min(((a_, b_) for ci, ch in enumerate(CHg) if ci not in dropg for a_, b_ in zip(ch, ch[1:]) if math.dist(a_, b_) > 1),
              key=lambda sg: math.dist(q0, nearest_on(q0, *sg)), default=None)
    if not seg or math.dist(q0, nearest_on(q0, *seg)) > 20: q = q0; th = 0.0
    else: q = nearest_on(q0, *seg); th = math.atan2(seg[1][1] - seg[0][1], seg[1][0] - seg[0][0])
    a_deg = readable(math.degrees(th)); u = (math.cos(math.radians(a_deg)), math.sin(math.radians(a_deg)))
    terms = [(q[0] - 5.4 * u[0], q[1] - 5.4 * u[1]), (q[0] + 5.4 * u[0], q[1] + 5.4 * u[1])]
    for ci in range(len(CHg)):                        # a run straight through the fuse is broken at its terminals
        ch = CHg[ci]
        if ci in dropg or len(ch) < 2: continue
        (dq, sq_, kq, qq), Ltot = _chain_param(ch, q)
        if dq > 1.0 or sq_ < 6 or sq_ > Ltot - 6: continue
        t_a, t_b = (terms[0], terms[1]) if math.dist(ch[kq], terms[0]) < math.dist(ch[kq], terms[1]) else (terms[1], terms[0])
        _la, _lb = _lk_split(ci, {"kind": "fuse", "dev": bf.get("name")}, {"kind": "fuse", "dev": bf.get("name")})
        CHg[ci] = ch[:kq + 1] + [t_a]; CHg.append([t_b] + ch[kq + 1:]); META.append(dict(META[ci]))
        META[ci]["lk"] = _la; META[-1]["lk"] = _lb
        PSTAT["runs broken at a line fuse"] += 1
        break
    for t in terms:
        near = [z for z in _ends_near(t, 25) if math.dist(CHg[z[1]][z[2]], q) > 0.1]
        if near: _snap_end(near[0][1], near[0][2], t)
    # its label stack as Ash prints it, left-aligned 7.5 ft left of the fuse: pole number, BF#, amperage
    _near = sorted((r for r in PGT if r["fill"] == [0.0, 0.0, 0.0] and math.dist(F(r["c_ref"]), q) < 30), key=lambda r: math.dist(F(r["c_ref"]), q))
    _bf = next((r["text"] for r in _near if re.fullmatch(r"BF\d{5}", r["text"])), "")
    _amp = next((r["text"] for r in _near if re.fullmatch(r"\d{2,3}A", r["text"])), "")
    _pole = next((r["text"] for r in _near if re.fullmatch(r"\d{5,8}E", r["text"])), "")
    ins("SGL_BLF", *q, rot=a_deg % 360, attrs={"STRUCTURE_NUM": "", "LINE_DEVICE": "", "FUSE_SIZE": ""})
    for _t, _dy in ((_pole, -7.0), (_bf, -11.6), (_amp, -16.6)):
        if _t: _left_text(_t, q[0] - 7.5, q[1] + _dy)
    PSTAT["line fuses (BLF)"] += 1

# ---- fuses and ground taps hanging off the runs and ways (extract_symbols.py; the retired Lawrence pass, generic now):
# a fuse zig-zag = SGL_TRAN_FUSED at its attachment, turned the way it hangs (r270 = down; Ash V5091497, PME4619);
# a bare ground tap = SGL_TRAN on a 3.25 ft UG stub (Ash J496 leg 3). Skipped where one is already within 30 ft.
try: _SYMS = json.load(open(PAGE["symbols"]))["symbols"] if PAGE.get("symbols") else []
except Exception: _SYMS = []
_segs_all = [(u_, v_) for ci_, ch_ in enumerate(CHg) if ci_ not in dropg for u_, v_ in zip(ch_, ch_[1:])]
for sy in _SYMS:
    CUR_DEV = None
    if sy["kind"] not in ("fuse", "tap") or not sy.get("attach") or not _segs_all: continue
    if sy["kind"] == "fuse" and any(math.dist(F(sy["attach"]), q) < 1 for q in FUSE_DONE): continue
    if _COV and any(_in_poly(sy["attach"], c_) for c_ in _COV): continue
    a0 = F(sy["attach"])
    mv = min(BLOCK_MOVES, key=lambda m: math.dist(m[0], a0), default=None)
    if mv and math.dist(mv[0], a0) < 8: a0 = (a0[0] + mv[1][0] - mv[0][0], a0[1] + mv[1][1] - mv[0][1])   # fuse on a moved leg
    else:
        col_ = [wc for wc in WAY_COLS if abs(wc[0][0] - a0[0]) < 2.4 and 0 < wc[0][1] - a0[1] < wc[2]]
        if col_:
            w0_, t0_, _dpth = min(col_, key=lambda wc: abs(wc[0][0] - a0[0]))
            a0 = (a0[0] + t0_[0] - w0_[0], a0[1] + t0_[1] - w0_[1])
    a = min((nearest_on(a0, u_, v_) for u_, v_ in _segs_all), key=lambda q: math.dist(q, a0))
    if math.dist(a, a0) > 8: continue                   # not on this sheet's drawn runs
    if any(r[0] in ("SGL_TRAN_FUSED", "SGL_TRAN") and math.dist(r[1:3], a) < 30 for r in INSERTS): continue
    dx, dy = sy["dir"][0], -sy["dir"][1]
    rot = round(math.degrees(math.atan2(dy, dx)) / 90) * 90 % 360
    if sy["kind"] == "fuse":
        ins("SGL_TRAN_FUSED", *a, rot=rot); PSTAT["fused taps (TRAN_FUSED)"] += 1
    else:
        u_ = (math.cos(math.radians(rot)), math.sin(math.radians(rot)))
        b = (a[0] + 3.25 * u_[0], a[1] + 3.25 * u_[1])
        ins("SGL_TRAN", *b, rot=rot); pl([a, b], UG, layer=LY); PSTAT["ground taps (TRAN)"] += 1

CHEVRONS_G = globals().setdefault("CHEVRONS_G", [])    # ">>" elbows: LBEs placed after the end sweep (build tail)
for sy in _SYMS:
    CUR_DEV = None
    if sy["kind"] != "chevron" or (_COV and any(_in_poly(sy["c"], c_) for c_ in _COV)) or not _in_cloud(sy["c"]): continue
    q_ = F(sy["c"])
    mv = min(BLOCK_MOVES, key=lambda m: math.dist(m[0], q_), default=None)
    if mv and math.dist(mv[0], q_) < 8: q_ = (q_[0] + mv[1][0] - mv[0][0], q_[1] + mv[1][1] - mv[0][1])
    if not any(math.dist(q_, o_) < 3 for o_ in CHEVRONS_G): CHEVRONS_G.append(q_)
# ---- taps (a slash across a branch on the map): Ash's TAP at the branch's junction end, turned along the branch.
# TAP came in with the pasted Ash drawing (not in the template), so it is inserted by name at Ash's scale (40)
for tp in INV.get("taps", []):
    CUR_DEV = None
    q0 = F(tp["c_ref"]); best = None
    for ci, ch in enumerate(CHg):
        if ci in dropg or len(ch) < 2: continue
        if min(_psd(q0, a_, b_) for a_, b_ in zip(ch, ch[1:])) > 6: continue
        for end, nb in ((0, 1), (-1, -2)):
            d_ = math.dist(ch[end], q0)
            if d_ < 25 and (best is None or d_ < best[0]): best = (d_, ch[end], ch[nb])
    if not best: continue
    _d, e_, nb_ = best
    if any(nm_ == "TAP" and math.dist((x, y), e_) < 8 for nm_, x, y, *_r in INSERTS): continue
    rot = math.degrees(math.atan2(nb_[1] - e_[1], nb_[0] - e_[0])) % 360
    cr.append({"type": "insert", "blockName": "TAP", "layer": SL, "position": P(*e_), "rotationDeg": round(rot, 4), "scale": 40})
    INSERTS.append(("TAP", e_[0], e_[1], rot, False, {})); INS_COPY.append(None); PSTAT["taps"] += 1

# ---- cables: linetype from the stroke pattern; solid runs with neutral ring markers are OH3PHwN (Ash Richman)
# Hops at EVERY crossing of two runs (Ash: 157 hops, only 4 plain crossings). The more horizontal run takes the hop;
# a horizontal hop bulges up, a vertical one left (Ash 111/121 and 32/46); chord 5.33 ft (Kevin's reference B1F)
_HOPS_G = [(F(h["a"]), F(h["b"]), F(h["apex"])) for h in PG.get("hops", [])]
def _x_seg(p, q, r, t):
    d = (q[0] - p[0]) * (t[1] - r[1]) - (q[1] - p[1]) * (t[0] - r[0])
    if abs(d) < 1e-9: return None
    u = ((r[0] - p[0]) * (t[1] - r[1]) - (r[1] - p[1]) * (t[0] - r[0])) / d
    v = ((r[0] - p[0]) * (q[1] - p[1]) - (r[1] - p[1]) * (q[0] - p[0])) / d
    return (u, v) if 0 < u < 1 and 0 < v < 1 else None
_live = [ci for ci in range(len(CHg)) if ci not in dropg and len(CHg[ci]) >= 2]
for ii, ci in enumerate(_live):
    for cj in _live[ii + 1:]:
        for p, q in zip(CHg[ci], CHg[ci][1:]):
            for r, t in zip(CHg[cj], CHg[cj][1:]):
                uv = _x_seg(p, q, r, t)
                if not uv: continue
                L1, L2 = math.dist(p, q), math.dist(r, t)
                x = (p[0] + uv[0] * (q[0] - p[0]), p[1] + uv[0] * (q[1] - p[1]))
                # not at a run's end (T-junctions and terminals are joins, not crossings)
                if min(math.dist(x, e_) for e_ in (CHg[ci][0], CHg[ci][-1], CHg[cj][0], CHg[cj][-1])) < 4: continue
                h1, h2 = abs(q[0] - p[0]) / L1, abs(t[0] - r[0]) / L2
                a_, b_ = (p, q) if h1 >= h2 else (r, t); La = math.dist(a_, b_)
                u = ((b_[0] - a_[0]) / La, (b_[1] - a_[1]) / La)
                horiz = abs(u[0]) >= abs(u[1])
                apex = (x[0], x[1] + 3) if horiz else (x[0] - 3, x[1])
                if any(math.dist(x, ((h[0][0] + h[1][0]) / 2, (h[0][1] + h[1][1]) / 2)) < 4 for h in _HOPS_G): continue
                _HOPS_G.append(((x[0] - 2.67 * u[0], x[1] - 2.67 * u[1]), (x[0] + 2.67 * u[0], x[1] + 2.67 * u[1]), apex))
                PSTAT["crossings hopped"] += 1
RING = [F(p) for p in INV.get("rings_ref", [])] + [F(p) for p in PG.get("dots", [])]   # ring markers: inventory + extractor dots
for ci, ch in enumerate(CHg):
    if ci in dropg: continue
    m_ = META[ci]
    nd = sum(1 for d in RING if min(_psd(d, a, b) for a, b in zip(ch, ch[1:])) < 4)
    _wayT = [t for _ip, terms_, _n in SW_G.values() for t in terms_]
    if any(min(math.dist(ch[0], t), math.dist(ch[-1], t)) < 1.0 for t in _wayT):
        lt = UG                                          # every cable off a gear-switch way is UG (Kevin's rule)
    elif nd >= 2:
        # ring markers = an overhead run with neutral, never UG (reviewer, page 15: the rings break a hairline stroke,
        # so its coverage read as UG). Solid with rings OH3PHwN, dashed with rings OH1PHwN; gaps at a ring don't count
        real_gaps = sum(1 for g in m_.get("gap_pts", []) if not any(math.dist(g, r_) < 4 for r_ in RING))
        Lr = sum(math.dist(a, b) for a, b in zip(ch, ch[1:]))
        # green (the sheet's 3-phase trunk) or solid stroke with rings = OH3PHwN; black dashed with rings = the
        # single-phase taps / 2.4KV SL = OH1PHwN (reviewer: ASH 4KV had 0 OH1PHwN, Ash 35)
        solid = m_.get("green") or (m_.get("cover", 1) >= 0.95 and real_gaps < max(2, Lr / 120))
        lt = "SGL-OH3PHwN" if solid else "SGL-OH1PHwN"
    else:
        dashed = m_["gaps"] >= 2 or m_["ug"]
        if not dashed: lt = OH
        elif m_["ticks"] >= 2: lt = UG
        else: lt = "SGL-OH1"
    # hops where the map draws one (extract hops): a semicircle on this run centred on the run it jumps
    others = [(a_, b_) for cj, cg in enumerate(CHg) if cj != ci and cj not in dropg for a_, b_ in zip(cg, cg[1:])]
    n_before = len(cr)
    has_hop = any(min(_psd(((a_[0] + b_[0]) / 2, (a_[1] + b_[1]) / 2), u_, v_) for u_, v_ in zip(ch, ch[1:])) < 1.5
                  for a_, b_, _x in _HOPS_G)
    # every cable off a switch way or a BS circle switch is UG (Kevin: way cables are UG; BS6094 / BS3970 stubs read OH)
    if lt != UG and any(nm_ in ("SGL_SW_3W", "SGL_BURD_SW_FUSED") and min(math.dist(e_, (x, y)) for e_ in (ch[0], ch[-1])) < 12
                        for nm_, x, y, *_r in INSERTS):
        lt = UG; PSTAT["BS cables made UG"] += 1
    # 1-phase UG to the 1P dots and A/B pads is UG2PH (Kevin's rule; Ash's UG1PH there is the Ash error)
    if lt == UG:
        _1p = [(x, y) for nm_, x, y, *_r in INSERTS if nm_ == "SGL_TRAN_BP"]
        # only the plain A/B pad (DEDF): a fused A/B pad is fed by its printed 3-phase cable (Royer P5445377, 1/0 JCN)
        _ab = [(x + lx * math.cos(math.radians(ro or 0)), y + lx * math.sin(math.radians(ro or 0)))
               for nm_, x, y, ro, *_r in INSERTS if nm_ == "SGL_TRAN_PM_1PH_DEDF_NFUSED" for lx in (-5.72, 6.28)]
        if any(abs(math.dist(e, q) - 4.8) < 0.8 for e in (ch[0], ch[-1]) for q in _1p) or any(math.dist(e, q) < 1 for e in (ch[0], ch[-1]) for q in _ab):
            lt = "SGL-UG2PH"
    # a run that leaves the sheet's cloud gets Ash's continuation arrow, "TO <next device> & LOAD", when the map
    # prints a device number just past its end (outside the cloud); never invented
    for e_, nb_ in ((ch[0], ch[1]), (ch[-1], ch[-2])):
        if min(math.dist(e_, nearest_on(e_, F(a_), F(b_))) for a_, b_ in zip(_cl, _cl[1:] + _cl[:1])) > 15: continue
        L_ = math.dist(e_, nb_) or 1; d_ = ((e_[0] - nb_[0]) / L_, (e_[1] - nb_[1]) / L_)
        nxt = None
        for r in PGT:
            if r["fill"] != [0.0, 0.0, 0.0] or _in_cloud(r["c_ref"]) or not re.fullmatch(r"[A-Z]{0,2}\d{5,8}[EH]?", r["text"]): continue
            q_ = F(r["c_ref"]); v_ = (q_[0] - e_[0], q_[1] - e_[1]); along = v_[0] * d_[0] + v_[1] * d_[1]
            side = abs(v_[0] * d_[1] - v_[1] * d_[0])
            if 0 < along < 120 and side < 30 and (nxt is None or along < nxt[0]): nxt = (along, r["text"])
        if not nxt: continue
        try: DRAWN_ARROWS
        except NameError: DRAWN_ARROWS = []
        if any(math.dist(e_, q) < 10 for q in DRAWN_ARROWS): continue
        DRAWN_ARROWS.append(e_)
        ins("SGL_SYM_ARR_DC", *e_, rot=math.degrees(math.atan2(d_[1], d_[0])) % 360, layer=LY)
        tip = (e_[0] + 31.2 * d_[0], e_[1] + 31.2 * d_[1]); w_ = f"TO {nxt[1]} & LOAD"
        tx(w_, tip[0] + d_[0] * (CW * len(w_) / 2 + 1.0), tip[1] + d_[1] * (CW * len(w_) / 2 + 1.0) + (3.0 if abs(d_[0]) > 0.7 else 0), layer=LY)
        PSTAT["continuation arrows"] += 1
    if has_hop: pl_hopped(ch, lt, LY, _HOPS_G, others)        # (its vertex tidying shifts runs: only where a hop is)
    else: pl(ch, lt, layer=LY)
    if len(cr) > n_before and any("bulge" in p_ for p_ in cr[-1]["points"]): PSTAT["hops drawn"] += sum("bulge" in p_ for p_ in cr[-1]["points"])
    _lk_ = m_.get("lk") or [None, None]; _e0, _e1 = P(*ch[0]), P(*ch[-1])       # the map links ride on the drawn run
    for _d in cr[n_before:]:
        if _d["type"] != "polyline" or not _d["points"]: continue
        _m = lambda v: _lk_[0] if math.dist((v["x"], v["y"]), (_e0["x"], _e0["y"])) < 1.0 else (
            _lk_[1] if math.dist((v["x"], v["y"]), (_e1["x"], _e1["y"])) < 1.0 else None)
        _d["_lk"] = [_m(_d["points"][0]), _m(_d["points"][-1])]
    PSTAT["cables"] += 1

# ---- streets from the map (clipped to the cloud, doubled strokes removed), names from the reader
_seen = set(); _sts = []
for a, b in PG["streets"]:
    k_ = tuple(sorted(((round(a[0], 2), round(a[1], 2)), (round(b[0], 2), round(b[1], 2)))))
    if k_ not in _seen and math.dist(a, b) > 0.3: _seen.add(k_); _sts.append((F(a), F(b)))
# skip what an earlier sheet already drew: pieces inside Royer's cloud, or lying on a street already drawn
_drawn = [((d["points"][i]["x"] - P(0, 0)["x"], d["points"][i]["y"] - P(0, 0)["y"]),
           (d["points"][i + 1]["x"] - P(0, 0)["x"], d["points"][i + 1]["y"] - P(0, 0)["y"]))
          for d in cr if d["type"] == "polyline" and d.get("colorIndex") == ROADCOLOR for i in range(len(d["points"]) - 1)]
_dg = {}
for u, v in _drawn:
    for gx in range(int(min(u[0], v[0]) // 20) - 1, int(max(u[0], v[0]) // 20) + 2):
        for gy in range(int(min(u[1], v[1]) // 20) - 1, int(max(u[1], v[1]) // 20) + 2): _dg.setdefault((gx, gy), []).append((u, v))
def _on_drawn(p):
    return any(math.dist(p, nearest_on(p, u, v)) < 3.0 for u, v in _dg.get((int(p[0] // 20), int(p[1] // 20)), []))
n_skip = 0
_sts_new = []
for a, b in _sts:
    m = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    if in_p1(to10_ref(m)) or (_on_drawn(a) and _on_drawn(b) and _on_drawn(m)): n_skip += 1; continue
    _sts_new.append((a, b))
PSTAT["street pieces already drawn by another sheet"] = n_skip
exec(open(r"C:/civ3dmcp/jobs/Singleline/RoyerTest/streets_generic.py").read())
_lines = street_pass(_sts_new, [ch for ci, ch in enumerate(CHg) if ci not in dropg and len(ch) > 1])
for ln in _lines: pl(ln, layer=SL, color=ROADCOLOR)
PSTAT["street pieces in / lines out"] = f"{len(_sts_new)} / {len(_lines)}"
import difflib as _dl
try: _STREETS
except NameError:
    try: _STREETS = json.load(open(r"C:/civ3dmcp/jobs/Singleline/singleline_tools/street_names.json"))
    except Exception: _STREETS = []
def _snap_street(t):
    t = " ".join(t.split()); k = t.replace(" ", "")
    best = max(((_dl.SequenceMatcher(None, k, n.replace(" ", "")).ratio(), n) for n in _STREETS), default=(0, t))
    if best[0] >= 0.86 and best[1] != t: PSTAT["street names corrected"] += 1; return best[1]
    return t
for r in PGT:
    if r["fill"] != [0.18, 0.18, 0.18] or not _in_cloud(r["c_ref"]) or in_p1(to10_ref(F(r["c_ref"]))): continue
    tx(ash_street(_snap_street(r["text"])), *F(r["c_ref"]), readable(r["ang"]), color=ROADCOLOR); PSTAT["street names"] += 1
# street names snap to the names read the same way on 2+ sheets (singleline_tools/street_names.json): a one-off
# misread (F VALFNCIA, LAWRENOE, WTRUSLOWAV) takes the confirmed spelling (reviewer, page 15)
# ---- cable sizes on their run (the reader's text; the Lawrence on_conductor placer)
_save = (CH, drop, EXTRA)
CH, drop, EXTRA = CHg, dropg, []
for r in PGT:
    if r["fill"] != [0.0, 0.0, 0.0] or not _in_cloud(r["c_ref"]): continue
    if LINE_TEXT.fullmatch(r["text"]) and "KVA" not in r["text"]:
        on_conductor(r["text"], F(r["c_ref"])); PSTAT["cable sizes"] += 1
CH, drop, EXTRA = _save

print(PAGE["name"], "from the inventory:", dict(PSTAT))
