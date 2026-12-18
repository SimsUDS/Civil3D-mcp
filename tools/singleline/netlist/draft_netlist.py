"""Stage 4: draw a netlist as a civil3d_entity job. NO condensing: geometry is the map's, scaled (3 ft per ref unit).

    python draft_netlist.py <netlist.json> <out job.json> --origin X,Y [--erase <query.json>]

Connectivity is never decided here. Every block is placed first; each cable piece is then drawn from the exact
terminal point of the device at one end to the exact terminal point at the other (squared with one elbow when the map
end was off the terminal). So a cable can only be loose where the netlist says it is (an "open" end, drawn as is and
listed). Blocks are copies of the template samples (insert-by-name draws invisible blocks in this template).
"""
import json, math, sys, argparse, re, collections, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from blocks import COMPANIONS
from geom import ARR_LEN, ARR_CROSS_MAX, attach_point, ATTACH, slide_end, TERM, block_terminals, map_bends, fillet, footprint, clean_run, crosses_interior, text_poly, poly_box, poly_hits_box, box_overlap, text_box, TEXT_GAP, text_turn_fix

S = 3.0                      # ft per ref unit (the same overall size as Ash)
H, CW = 3.2, 2.412           # text height, width per character (Ash's Standard)
SL = "SingleLine"
TPL_FILE = r"C:/civ3dmcp/jobs/Singleline/_analysis/template_v2.json"
SRC = {
    "SGL_SUB_SOURCE": "70DB", "SGL_BOX": "708C", "SGL_SW_3W_RAG": "6E07", "SGL_SW_2W_RAM": "6E50", "SGL_TRAN_FUSED": "6C98",
    "SGL_PH": "7078", "SGL_PH_FUSED": "707D", "SGL_PO_WD_JO_IN": "6B4B", "SGL_SW_PO_OPEN": "6BF3", "SGL_SYM_ARR_DC": "6B46",
    "SGL_OH_FI": "6B8C", ("SGL_TRAN_DE", "LB-ELBOWS-ON"): "6D09", ("SGL_TRAN_DE", "LB-ELBOWS-OFF"): "7889",
    ("SGL_TRAN_PM", "LB-ELBOWS-ON"): "6CE6", ("SGL_TRAN_PM", "LB-ELBOWS-OFF"): "77AC",   # Kevin 2026-12-08: P5528419 showed ON
    "SGL_SW_4W_RAG": "6E16", "SGL_SW_3W_RAM": "6E5D", "SGL_SW_4W_RAM": "6E6C", "SGL_SW_5W_RAM": "6E7D", "SGL_SW_5W_RAG": "6E27",
    "SGL_JBAR_4W": "7011", "SGL_JBAR_3W": "700C", "SGL_SW_3W": "6F93", "SGL_BURD_SW_FUSED": "6F89", "SGL_PMH_PME_05": "6D83",
    "SGL_TRAN_BP": "6C9D", "SGL_PMH_PME_06": "6D8E", "SGL_PMH_PME_09": "6DA6", "SGL_PMH_PME_01": "6D58",
    "SGL_SUB_CUST_PP": "70EA", "SGL_BLF": "6B6F", "SGL_TRAN_PM": "6CE6", "SGL_TRAN_PM_1PH_DEDF_NFUSED": "6CA2",
    "SGL_PO_NA_SW": "6C39", ("SGL_RSR_RAR", "RSR_OPEN CONFIG. IN SERVICE"): "7340", "SGL_SW_CL_POLE": "6BEE", ("SGL_PO_SW", "PS"): "6BD7", ("SGL_PO_SW", "PD"): "71B7", "SGL_LBE": "6D2B", "SGL_CAPBANK": "6B50", "SGL_TRAN": "6C93", "SGL_CAP": "6D36",
    ("SGL_TRAN_PM_SW_FUSED", "LB-ELBOWS-ALL"): "6D13", ("SGL_TRAN_PM_SW_FUSED", "LB-ELBOWS-LEFT"): "78C3", ("SGL_TRAN_PM_SW_FUSED", "LB-ELBOWS-RIGHT"): "78CF",
}
TXT_SRC = "6C79"             # template Standard 3.2 text; labels are copies of it (create has no style field)
INLINE_HALF = {"SGL_SW_CL_POLE": 13.5, "SGL_SW_PO_OPEN": 8.0, "SGL_BLF": 5.0}


def rot(v, deg):
    a = math.radians(deg); return (v[0] * math.cos(a) - v[1] * math.sin(a), v[0] * math.sin(a) + v[1] * math.cos(a))


def ang(a, b): return math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))


def snap90(deg, tol=20):
    s = round(deg / 90) * 90
    return s % 360 if abs(((deg - s) + 180) % 360 - 180) <= tol else deg % 360


def readable(a):
    """text along a line: never upside down, and on a vertical run it reads UP, on the left (drafting rules; QC Ash 1:
    13 labels at about 270 read downward). Past 100 deg a letter already stands on its head (Royer: 1/0 JCN on the
    conduit leaning right out of P5445377), so a leaning run reads down its slope instead."""
    while a <= -80: a += 180
    while a > 100: a -= 180
    return a


def simplify(pts, tol):
    if len(pts) < 3: return pts
    a, b = pts[0], pts[-1]; L = math.dist(a, b) or 1e-9
    dmax, k = 0, 0
    for i in range(1, len(pts) - 1):
        p = pts[i]; d = abs((b[0] - a[0]) * (a[1] - p[1]) - (a[0] - p[0]) * (b[1] - a[1])) / L
        if d > dmax: dmax, k = d, i
    if dmax <= tol: return [a, b]
    return simplify(pts[:k + 1], tol)[:-1] + simplify(pts[k:], tol)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("net"); ap.add_argument("out")
    ap.add_argument("--origin", required=True); ap.add_argument("--erase")
    ap.add_argument("--link", action="store_true", help="a staged sheet moving into the main frame: also retire neighbour tie arrows")
    ap.add_argument("--tie-layers", default="{}", help="JSON {tie circuit name: CIRCUIT-n layer} from the sheet config")
    ap.add_argument("--roads", action="append", default=[], help="roads report(s): labels keep off the road lines")
    ap.add_argument("--neighbor", action="append", default=[],
                    help="netlist.json,job.json of a sheet already drawn that shares ground with this one (its report is job.report.json)")
    a = ap.parse_args()
    OX, OY = map(float, a.origin.split(","))
    N = json.load(open(a.net)); D, E = N["devices"], N["edges"]
    layer = N["circuit"]
    TPL = {e["handle"]: e for e in json.load(open(TPL_FILE))["entities"]}
    TIEL = json.loads(a.tie_layers)
    W = lambda p: (OX + p[0] * S, OY - p[1] * S)        # ref (y down) -> drawing feet
    creates, copies, edits, texts = [], [], [], []
    stat = collections.Counter(); issues = []; warnings = []

    # ------------------------------------------------ sheets already drawn on shared ground (Kevin 2026-12-09, Ash/Lawrence)
    # A device both sheets show (same kind and label: Fullerton Sub) is drawn once, by the sheet drawn first; this sheet's
    # cables end on that block. The neighbour's drawn cables are lines this sheet's cables hop over, and its blocks and
    # labels are obstacles for this sheet's labels.
    NB_PL, NB_TX, NB_CAB, OWNED = [], [], [], {}
    RETIRED, RET_H, NB_LAYER = [], [], set()
    for spec in a.neighbor:
        nf, jf = spec.split(",")
        NN = json.load(open(nf)); NJ = json.load(open(jf)); NR = json.load(open(jf[:-5] + ".report.json"))
        NB_PL += NR["placements"]; NB_TX += NR.get("texts", [])
        for c_ in NJ["creates"]:
            if c_.get("type") == "polyline" and c_.get("layer", "").startswith("CIRCUIT"):
                NB_CAB.append([(p_["x"], p_["y"], p_.get("bulge", 0) or 0) for p_ in c_["points"]])
        for nd in NN["devices"].values():
            if not nd.get("label"): continue
            for d_ in D.values():
                # a tie arrow is one device only on the same host: the tie name is the far circuit, which several ties
                # share (Richman's WEALTH tie at PD 0025 is not Ash's WEALTH tie at PD 0021)
                hl_ = lambda x, DD: (DD.get((x.get("on") or "").split(".")[0]) or {}).get("label")
                if d_["kind"] == nd["kind"] and d_.get("label") == nd["label"] and (nd["kind"] != "tie" or hl_(d_, D) == hl_(nd, NN["devices"])):
                    pl_ = next((x for x in NR["placements"] if x["dev"] == nd["id"]), None)
                    if pl_: OWNED[d_["id"]] = pl_
        # a vault the neighbour drew round a switch it owns is its box too (Richman: V5476302 round GS4613)
        for d_ in D.values():
            if d_["kind"] == "box" and d_["id"] not in OWNED and any(x_.get("vault") == d_.get("label") and x_["id"] in OWNED for x_ in D.values()):
                vb_ = next((x for x in NR["placements"] if x["block"] == "SGL_BOX" and x.get("vault") == d_.get("label")), None)
                if vb_: OWNED[d_["id"]] = vb_
        # two drawn circuits that meet at one device: no tie arrow between them, the line continues (Kevin's rule). Ours
        # is not drawn, and the neighbour's arrow back to this circuit, drawn before this one existed, is erased.
        for nd in NN["devices"].values():
            host = NN["devices"].get((nd.get("on") or "").split(".")[0], {})
            if nd["kind"] != "tie" or not any(d_["id"] in OWNED and d_["kind"] == host.get("kind") and d_.get("label") == host.get("label") for d_ in D.values()): continue
            apl = [x for x in NR["placements"] if x["dev"] == nd["id"] and x["layer"] == layer]
            if not apl: continue
            RETIRED.append({"job": jf, "dev": nd["id"], "tie": nd.get("label")})
            hs = json.load(open(jf[:-5] + ".result.json"))["handles"]
            for x in apl: RET_H.extend(hs.get(NJ["copies"][x["cid"]]["id"], {}).values())
            for t_ in (t_ for t_ in NR["texts"] if t_["dev"] == nd["id"]):
                for cp in NJ["copies"]:
                    if cp["handles"] == [TXT_SRC] and abs(TPL[TXT_SRC]["position"]["x"] + cp["dx"] - t_["pos"][0]) < 0.01 and abs(TPL[TXT_SRC]["position"]["y"] + cp["dy"] - t_["pos"][1]) < 0.01:
                        RET_H.extend(hs.get(cp["id"], {}).values())
            NB_PL[:] = [x for x in NB_PL if x not in apl]; NB_TX[:] = [t_ for t_ in NB_TX if t_ not in [q_ for q_ in NR["texts"] if q_["dev"] == nd["id"]]]
        NB_LAYER.add(NN["circuit"])

    DEVB = collections.defaultdict(list); CUR = [None]
    PLACE = []
    def ins(name, p, r=0.0, dyn=None, attrs=None, mirror=False, lay=SL):
        vis = (dyn or {}).get("Visibility1")
        h = SRC.get((name, vis)) or SRC.get(name)
        if h is None:
            h = next((k for k, e in TPL.items() if e.get("blockName") == name), None)
            if h is None: raise KeyError(name)
        s = TPL[h]; cid = f"b{len(copies)}"
        copies.append({"id": cid, "handles": [h], "dx": round(p[0] - s["position"]["x"], 4), "dy": round(p[1] - s["position"]["y"], 4)})
        if mirror: copies[-1]["mirrorX"] = round(p[0], 4)
        e = {"ref": f"{cid}:{h}"}
        if r: e["rotationDeg"] = round(r % 360, 4)
        if s["layer"] != lay: e["layer"] = lay
        if dyn: e["dynamicProperties"] = dyn
        if attrs: e["attributes"] = attrs
        if len(e) > 1: edits.append(e)
        stat[name] += 1
        if CUR[0]: DEVB[CUR[0]].append(name)
        PLACE.append({"cid": len(copies) - 1, "dev": CUR[0], "block": name, "pos": [round(p[0], 3), round(p[1], 3)], "rot": round((r or 0) % 360, 3),
                      "mirror": mirror, "dyn": dyn or {}, "attrs": attrs or {}, "layer": lay, "template": h})

    def move_dev(dv, dx, dy):
        """slide a device as drawn: its blocks, labels, terminals and cable ends (Kevin 2026-12-08 alignment rules), and the
        elbows the map hangs on it (P5742958's LBE stayed 1 ft off when the dot slid onto its conduit, 2026-12-17)."""
        hosted = {x["id"] for x in D.values() if x["kind"] == "elbow" and (x.get("on") or "").split(".")[0] == dv}
        for pl in PLACE:
            if pl["dev"] == dv or pl["dev"] in hosted:
                pl["pos"] = [round(pl["pos"][0] + dx, 3), round(pl["pos"][1] + dy, 3)]
                if pl.get("cid") is not None:
                    cp = copies[pl["cid"]]; cp["dx"] = round(cp["dx"] + dx, 4); cp["dy"] = round(cp["dy"] + dy, 4)
                    if "mirrorX" in cp: cp["mirrorX"] = round(cp["mirrorX"] + dx, 4)
                if pl.get("create") is not None:
                    cr = creates[pl["create"]]["position"]; cr["x"] = round(cr["x"] + dx, 4); cr["y"] = round(cr["y"] + dy, 4)
        for t in texts:
            if t["dev"] == dv: t["pos"] = (t["pos"][0] + dx, t["pos"][1] + dy)
        for st in STEMS:                                   # a hung transformer's stem conduit moves with it
            if st["dev"] == dv:
                for q_ in creates[st["create"]]["points"]: q_["x"] = round(q_["x"] + dx, 4); q_["y"] = round(q_["y"] + dy, 4)
        for key in [k_ for k_ in WAYPT if k_.split(".")[0] == dv]: WAYPT[key] = (WAYPT[key][0] + dx, WAYPT[key][1] + dy)
        for eid, k, tn in at.get(dv, []):
            if (eid, k) in TP: p_, en_ = TP[(eid, k)]; TP[(eid, k)] = ((p_[0] + dx, p_[1] + dy), en_)

    def corner_fuse(d):
        """the fuse's map attach sits on an inner corner of the cable leaving its way, away from the terminal."""
        for e_ in E:
            for n_, pts_ in ((e_["a"], e_["pts"]), (e_["b"], e_["pts"][::-1])):
                if n_ != d.get("on"): continue
                if math.dist(d["pos"], pts_[0]) > 1.0:
                    for j_, q_ in enumerate(pts_[1:-1], 1):
                        if math.dist(d["pos"], q_) <= 0.6: return (e_["id"], n_ == e_["a"], corners(pts_[:j_ + 2]).__len__() - 1)
        return None

    def corners(pts_):
        """inner vertices where the run turns (10 deg or more), in order from the first point."""
        out = []
        for a_, b_, c_ in zip(pts_, pts_[1:], pts_[2:]):
            u_ = (b_[0] - a_[0], b_[1] - a_[1]); v_ = (c_[0] - b_[0], c_[1] - b_[1])
            if math.hypot(*u_) < 1e-6 or math.hypot(*v_) < 1e-6: continue
            if abs(math.degrees(math.atan2(u_[0] * v_[1] - u_[1] * v_[0], u_[0] * v_[0] + u_[1] * v_[1]))) >= 10: out.append(b_)
        return out

    def move_dev_block(pl, dx, dy):
        """slide one placed block (not the whole device), with the device's texts that sit within 20 ft of it."""
        p0 = tuple(pl["pos"]); pl["pos"] = [round(pl["pos"][0] + dx, 3), round(pl["pos"][1] + dy, 3)]
        if pl.get("cid") is not None:
            cp = copies[pl["cid"]]; cp["dx"] = round(cp["dx"] + dx, 4); cp["dy"] = round(cp["dy"] + dy, 4)
        for t in texts:
            if t["dev"] == pl["dev"] and math.dist(t["pos"], p0) < 20: t["pos"] = (t["pos"][0] + dx, t["pos"][1] + dy)

    def POLE_NO_POS(d):
        """the circle's pole number above it when the map prints it above (QC Ash 2: PD 0087 / PD 0021), else the
        block's default 11.5 ft below; Position1 is the number's centre offset from the circle's centre"""
        pa, ci_ = d.get("pole_at"), d.get("circle")
        if pa and ci_ and pa[1] < ci_[1] - 2.0: return {"Position1 X": -17.1071, "Position1 Y": 11.521}
        return {}

    def text(s, c, r=0.0, lay=SL, color=None):
        if "?" in s: lay = "NO-PLOT"                       # an unread letter is never drawn as if read
        w = CW * len(s); u, v = rot((1, 0), r), rot((0, 1), r)
        texts.append({"text": s, "rot": r, "layer": lay, "color": color, "dev": CUR[0],
                      "pos": (c[0] - u[0] * w / 2 - v[0] * H / 2, c[1] - u[1] * w / 2 - v[1] * H / 2)})

    # ------------------------------------------------ edge geometry in drawing feet, keyed by node
    geo = {e["id"]: [W(q) for q in e["pts"]] for e in E}
    # a conduit bends in an arc (Kevin 2026-12-07): where the map rounds a UG run's corner, the run is drafted with
    # the sharp corner the straight legs make, and that corner is drawn as an arc of the map's radius at the end
    BENDS = collections.defaultdict(list)
    for e in E:
        if "UG" not in e["linetype"]: continue
        g_ = geo[e["id"]]
        for i0, i1, V, r_, tt in reversed(map_bends(g_)):
            g_ = g_[:i0] + [V] + g_[i1 + 1:]; BENDS[e["id"]].append((V, r_))
        geo[e["id"]] = g_
    # a structure box lying on a neighbour's cable (two circuits crossing the same ground) slides along the conduit it
    # splices until it is 2 ft clear; a leg leaving square to that slide moves with it (Royer X5640166 under Ash's line)
    def box_on_pothead():
        """a structure box under 2.5 ft off the line of the pothead feeding it slides onto that line, with the leg that
        runs on below it (QC Royer 1: V5633636's cable leaned 1.1 ft)"""
        for d in [d for d in D.values() if d["kind"] == "box" and d["id"] not in OWNED and not d.get("pairs")]:
            con = [(e["id"], k, e["b"] if k == 0 else e["a"]) for e in E for k, n in ((0, e["a"]), (-1, e["b"])) if n.split(".")[0] == d["id"]]
            ph = next((D[o.split(".")[0]] for _, _, o in con if o.endswith(".apex")), None)
            if len(con) != 2 or not ph: continue
            b_, t_ = W(ph["base"]), W(ph["apex"]); c0 = W(d["pos"]); vert = abs(t_[1] - b_[1]) > abs(t_[0] - b_[0])
            off = (b_[0] - c0[0]) if vert else (b_[1] - c0[1])
            if not 0.05 < abs(off) <= 2.5: continue
            ok = True
            for eid, k, o in con:                              # both cables run on along the pothead's line
                g_ = geo[eid] if k == 0 else geo[eid][::-1]; far_ = next((q for q in g_ if math.dist(q, g_[0]) > 6), g_[-1])
                v_ = (abs(far_[0] - g_[0][0]), abs(far_[1] - g_[0][1]))
                if (v_[0] if vert else v_[1]) > 0.1 * (v_[1] if vert else v_[0]): ok = False
            if not ok: continue
            for eid, k, o in con:
                g_ = geo[eid] if k == 0 else geo[eid][::-1]; i0 = 0 if vert else 1; n_ = 1
                while n_ < len(g_) and abs(g_[n_][i0] - g_[n_ - 1][i0]) <= abs(g_[n_][1 - i0] - g_[n_ - 1][1 - i0]): n_ += 1     # the whole leg, to its corner
                g_ = [tuple(v + off if (i < n_ and j == i0) else v for j, v in enumerate(q)) for i, q in enumerate(g_)]
                geo[eid] = g_ if k == 0 else g_[::-1]
            d["pos"] = [d["pos"][0] + (off / S if vert else 0), d["pos"][1] - (0 if vert else off / S)]
    box_on_pothead()

    def box_on_tip():
        """a structure box on a conduit that leaves a pothead's tip square to the pothead (the map: one straight line from
        the tip through the box, Ash P5742958) sits on the DRAWN tip's line. The pothead block is longer than the map's
        triangle (16.1 ft fused / 10.5 ft), so the drawn tip lands off the map's line; up to 15 ft the box and the run
        beyond it move onto it (the equipment at the far end follows by the end-equipment slide). Kevin 2026-12-17."""
        for d in [d for d in D.values() if d["kind"] == "box" and d["id"] not in OWNED and not d.get("pairs")]:
            con = [(e["id"], k, e["b"] if k == 0 else e["a"]) for e in E for k, n in ((0, e["a"]), (-1, e["b"])) if n.split(".")[0] == d["id"]]
            ph = next((D[o.split(".")[0]] for _, _, o in con if o.endswith(".apex")), None)
            if len(con) != 2 or not ph or not ph.get("base") or not ph.get("apex"): continue
            b_, t_ = W(ph["base"]), W(ph["apex"]); r_ = math.radians(snap90(ang(b_, t_)))
            if abs(math.sin(r_)) > 0.01 and abs(math.cos(r_)) > 0.01: continue       # a tilted pothead: not this case
            L_ = 16.1 if ph.get("fused") else 10.5; tip = (b_[0] + L_ * math.cos(r_), b_[1] + L_ * math.sin(r_))
            vert = abs(math.sin(r_)) > 0.5; i0 = 1 if vert else 0                     # the coordinate that moves
            c0 = W(d["pos"]); off = tip[i0] - c0[i0]
            if not 0.05 < abs(off) <= 15: continue
            ok = True
            for eid, k, o in con:                              # both cables run square to the pothead, through the box
                g_ = geo[eid] if k == 0 else geo[eid][::-1]; far_ = next((q for q in g_ if math.dist(q, g_[0]) > 6), g_[-1])
                v_ = (abs(far_[0] - g_[0][0]), abs(far_[1] - g_[0][1]))
                if v_[i0] > 0.15 * v_[1 - i0]: ok = False
            if not ok: continue
            for eid, k, o in con:
                g_ = geo[eid] if k == 0 else geo[eid][::-1]; n_ = 1
                while n_ < len(g_) and abs(g_[n_][i0] - g_[n_ - 1][i0]) <= abs(g_[n_][1 - i0] - g_[n_ - 1][1 - i0]): n_ += 1
                whole = n_ >= len(g_)
                g_ = [tuple(v + off if (i < n_ and j == i0) else v for j, v in enumerate(q)) for i, q in enumerate(g_)]
                geo[eid] = g_ if k == 0 else g_[::-1]
                fd = D.get(o.split(".")[0])                    # end equipment at the far end of a leg that moved whole moves with it
                if whole and fd and fd["kind"] in ("transformer", "cust_sub") and sum(1 for e2 in E for n2 in (e2["a"], e2["b"]) if n2.split(".")[0] == fd["id"]) == 1:
                    fd["pos"] = [fd["pos"][0] + (0 if vert else off / S), fd["pos"][1] - (off / S if vert else 0)]
            d["pos"] = [d["pos"][0] + (0 if vert else off / S), d["pos"][1] - (off / S if vert else 0)]
    box_on_tip()
    for d in [d for d in D.values() if d["kind"] == "box" and NB_CAB and d["id"] not in OWNED and not d.get("pairs")]:
        c0 = W(d["pos"]); con = [(e["id"], k) for e in E for k, n in ((0, e["a"]), (-1, e["b"])) if n.split(".")[0] == d["id"]]
        nseg = [((p_[0], p_[1]), (q_[0], q_[1])) for nc in NB_CAB for p_, q_ in zip(nc, nc[1:])]
        on_nb = lambda dx, dy, g_=2.0: any(poly_hits_box([p_, q_], (c0[0] + dx - 4 - g_, c0[1] + dy - 3 - g_, c0[0] + dx + 4 + g_, c0[1] + dy + 3 + g_)) for p_, q_ in nseg)
        if not on_nb(0, 0, 0.0): continue
        cand_ = sorted(((s_, 0.0) if ax_ == 0 else (0.0, s_)) for ax_ in (0, 1) for m in range(1, 21) for s_ in (m, -m))
        ok_ = []
        for dx, dy in cand_:
            if on_nb(dx, dy): continue
            legs = []                                      # each cable: along the slide (only its end moves) or square to it
            for eid, k in con:
                g_ = geo[eid] if k == 0 else geo[eid][::-1]; n_ = 1
                far_ = next((q for q in g_ if math.dist(q, g_[0]) > 4), g_[-1]); v_ = (far_[0] - g_[0][0], far_[1] - g_[0][1])
                al = abs(v_[0] * dx + v_[1] * dy) > 0.9 * math.hypot(*v_) * math.hypot(dx, dy)
                sq = abs(v_[0] * dx + v_[1] * dy) < 0.1 * math.hypot(*v_) * math.hypot(dx, dy)
                if al: legs.append((eid, k, 1))
                elif sq:
                    u_ = (dx and 1, dy and 1); off_ = lambda q: abs((q[0] - g_[0][0]) * (1 if u_[0] else 0) + (q[1] - g_[0][1]) * (1 if u_[1] else 0))
                    while n_ < len(g_) and off_(g_[n_]) < 1.0: n_ += 1
                    legs.append((eid, k, n_))
                else: legs = None; break
            if legs: ok_.append((math.hypot(dx, dy), dx, dy, legs))
        if not ok_: warnings.append(f"{d['id']}: its box lies on a neighbour's cable and cannot slide clear"); continue
        _, dx, dy, legs = min(ok_, key=lambda x: x[0])
        for eid, k, n_ in legs:
            g_ = geo[eid] if k == 0 else geo[eid][::-1]; g_ = [(q[0] + dx, q[1] + dy) if i < n_ else q for i, q in enumerate(g_)]
            geo[eid] = g_ if k == 0 else g_[::-1]
        d["pos"] = [d["pos"][0] + dx / S, d["pos"][1] - dy / S]
    at = collections.defaultdict(list)                   # device id -> [(edge id, which end, terminal name)]
    for e in E:
        for k, n in ((0, e["a"]), (-1, e["b"])):
            if "." in n: dv, tn = n.split(".", 1); at[dv].append((e["id"], k, tn))
    def away(eid, k):                                    # direction from the end into the cable (first real step)
        g = geo[eid]; o = g[k]; seq = g if k == 0 else g[::-1]
        for q in seq[1:]:
            if math.dist(o, q) > 2.0: return ang(o, q)
        return ang(o, seq[-1])
    TP = {}                                              # (edge id, end) -> (terminal point, entry: 'v' / 'h' / None)

    def setp(eid, k, p, entry=None): TP[(eid, k)] = (p, entry)
    # junctions: every cable end at one junction meets at one exact point (a tee: the point on the through run)
    jpts = collections.defaultdict(list)
    for e in E:
        for k, n in ((0, e["a"]), (-1, e["b"])):
            if "." not in n and n.startswith("J"): jpts[n].append((e["id"], k))
    for n, mem in jpts.items():
        cnt = collections.Counter(); pts_ = [geo[eid][k] for eid, k in mem]
        jp = (sum(p[0] for p in pts_) / len(pts_), sum(p[1] for p in pts_) / len(pts_))
        for eid, k in mem: setp(eid, k, jp)
    # bonded devices (a pole switch on its pole, a tie arrow under a way): the in-line one owns the cable ends
    for x, y in N.get("bonds", []):
        for p_, q_ in ((x, y), (y, x)):
            if D.get(p_, {}).get("kind") in ("pole_switch", "blf") and not at.get(p_):
                at[p_] = list(at.get(q_, []))
    order = {"pri_meter": 1, "pole_switch": 2, "blf": 2, "tie": 3, "fuse": 4, "tap_tran": 4, "capbank": 4, "cap_ground": 4, "elbow": 4, "fi": 5, "tap": 5}
    WAYPT = {}                                           # "<switch>.way<n>" -> drawn terminal point
    RSR_L = []                                           # (edge, end, terminal) of cables into a recloser: drawn as an L
    NB_POLE_PTS = []                                     # poles the neighbour drew that our cables meet
    VAULT = collections.defaultdict(list)                # vault number -> corner points of its equipment (one box each)
    VMEM = collections.defaultdict(list)
    TIEGRP = set(); SNAP = []; STUB = {}; TAPS = []; STEMS = []; CORNERF = {}; COVER = {}
    BLF_POLE = {}; BLF_POLE_OF = {}                        # a BLF on a pothead's pole: that pole number heads its stack
    for b_ in (x for x in D.values() if x["kind"] == "blf"):
        ph_ = min((x for x in D.values() if x["kind"] == "pothead" and x.get("label")), key=lambda x: math.dist(x["pos"], b_["pos"]), default=None)
        if ph_ and math.dist(ph_["pos"], b_["pos"]) * S <= 40 and not b_.get("structure"):   # a pole number the map prints
            BLF_POLE[ph_["id"]] = b_["id"]; BLF_POLE_OF[b_["id"]] = ph_["label"]              # over the BF heads it (Putter B1)
    VNUMS = {d_["vault"] for d_ in D.values() if d_.get("vault")}
    ELB_ON = {d_["on"].split(".")[0] for d_ in D.values() if d_["kind"] == "elbow" and d_.get("on")}

    # ------------------------------------------------ blocks
    for d in sorted(D.values(), key=lambda d: order.get(d["kind"], 0)):
        kd, c = d["kind"], W(d["pos"]); conns = at.get(d["id"], []); CUR[0] = d["id"]
        lab = d.get("label")
        if kd == "pri_meter":
            # SGL_PRI_MTR: insertion at the M circle's centre, lead tip at (-19.4, -2.5) (template 70AB, measured in CAD);
            # the lead tip is on the pole that feeds it (the block draws pole -> fuse -> meter), the circle on the map's
            # side; the 2.4KV SL cables leave from the circle's edge (radius 8.0)
            pc = W(D[d["pole"]]["pos"]); mir = c[0] < pc[0]
            ip = (pc[0] - 19.4, pc[1] + 2.5) if mir else (pc[0] + 19.4, pc[1] + 2.5)
            ins("SGL_PRI_MTR", ip, mirror=mir, attrs={"STRUCTURE_NUM": lab or ""})
            for eid, k, tn in conns:
                if next(e for e in E if e["id"] == eid).get("meter_lead"): continue
                th_ = math.radians(snap90(away(eid, k), 45)); setp(eid, k, (ip[0] + 8.0 * math.cos(th_), ip[1] + 8.0 * math.sin(th_)))
            for i_, n_ in enumerate(d.get("notes") or []): text(n_, (ip[0], ip[1] - 12.5 - 5.2 * i_))
            continue
        if d["id"] in OWNED and kd in ("box", "pothead", "pole") and not (kd == "box" and lab in VNUMS):
            # the neighbour drew it (linking, Kevin 2026-12-18): nothing of ours is drawn, our cables end on its block
            o_ = OWNED[d["id"]]; P0 = tuple(o_["pos"])
            if kd == "box":
                fp_ = footprint(o_); cc_ = ((fp_[0] + fp_[2]) / 2, (fp_[1] + fp_[3]) / 2)
                for eid, k, tn in conns: setp(eid, k, cc_)
            elif kd == "pothead":
                r_ = o_.get("rot") or 0; L_ = 16.1 if o_["block"] == "SGL_PH_FUSED" else 10.5
                tip_ = (P0[0] + L_ * math.cos(math.radians(r_)), P0[1] + L_ * math.sin(math.radians(r_)))
                for eid, k, tn in conns: setp(eid, k, tip_ if tn == "apex" else P0)
            else:
                for eid, k, tn in conns: setp(eid, k, P0)
                NB_POLE_PTS.append(P0)                         # a pole the neighbour drew: our line passes it 7 ft off
            continue
        if kd == "pole":
            ins("SGL_PO_WD_JO_IN", c)
            for eid, k, tn in conns: setp(eid, k, c)
            # the note printed with it goes UNDER the number, as the map prints it (QC Ash 2: RO / ISOLATOR were on top)
            if lab: text(lab, (c[0], c[1] + (11.6 if d.get("label2") else 7.0)))
            if d.get("label2"): text(d["label2"], (c[0], c[1] + 7.0))
        elif kd == "sub":
            if d["id"] in OWNED: c = tuple(OWNED[d["id"]]["pos"]); fps = footprint(OWNED[d["id"]])   # the neighbour's block
            else: ins("SGL_SUB_SOURCE", c); fps = footprint(PLACE[-1])
            rs = min(fps[2] - fps[0], fps[3] - fps[1]) / 2                 # cables end on the circle's edge (G15)
            for eid, k, tn in conns:
                gq = geo[eid] if k == 0 else geo[eid][::-1]      # out towards the first map point beyond the circle
                q_ = next((q for q in gq if math.dist(q, c) > rs + 1.0), gq[-1])
                th = math.radians(snap90(ang(c, q_))); setp(eid, k, (c[0] + rs * math.cos(th), c[1] + rs * math.sin(th)))
                COVER[(eid, k)] = (c, rs + 1.0)                 # map points inside the circle go
            if d["id"] not in OWNED:                         # beside the circle, as the maps print it, clear of the
                text(lab, (c[0] - 8.0 - CW * len(lab) / 2, c[1]))   # feeders that leave it up and down (Ash's 1000 CLP)
        elif kd == "box" and lab in VNUMS and any(x_.get("vault") == lab and x_["id"] in OWNED for x_ in D.values()):
            for eid, k, tn in conns: setp(eid, k, c)          # the neighbour drew this vault round its switch: no second box
        elif kd == "box" and lab in VNUMS:                   # QC4 3: V5091492 drawn as two boxes
            w, h = max(7.5, d["w"] * S), max(5.8, d["h"] * S)
            VAULT[lab] += [(c[0] - w / 2, c[1] - h / 2), (c[0] + w / 2, c[1] + h / 2)]; VMEM[lab].append(d["id"])
            for eid, k, tn in conns: setp(eid, k, c)
        elif kd == "box":
            npair = len(d.get("pairs") or [])
            # a small structure box is 8 x 6 ft (BC SGL_BOX: D1 6, D2 8), not the map's size times 3 (QC Ash 1: 13-15 ft
            # squares); a box several pairs pass through keeps its width from them below
            w, h = (8.0, 6.0) if not npair else (max(7.5, d["w"] * S), max(5.8, d["h"] * S))
            bc = c
            if not npair:
                # cables that turn inside the map's box turn inside ours: it widens to hold their legs, 2.5 ft clear
                # (QC Royer 1: X5640163's right leg came down 2.5 ft outside the 8 ft box; Ash drew that box 14.6 wide)
                inb_ = lambda q: abs(q[0] - c[0]) <= d["w"] * S / 2 and abs(q[1] - c[1]) <= d["h"] * S / 2
                xs_ = [u_[0] for eid, k, tn in conns for g_ in (simplify(geo[eid], 2.5),) for u_, r_ in list(zip(g_, g_[1:])) + list(zip(g_[1:], g_))
                       if inb_(u_) and not inb_(r_) and abs(u_[0] - c[0]) > 4 and abs(u_[0] - r_[0]) < 1.5 and abs(u_[1] - r_[1]) > 8]
                if xs_:
                    lo_, hi_ = min([c[0] - 2.5] + xs_), max([c[0] + 2.5] + xs_); w = max(8.0, hi_ - lo_ + 5.0); bc = ((lo_ + hi_) / 2, c[1])
            # cables ending in a small box from one side keep the map's spacing across that side (Harvard X5091711: two
            # cables from GS2812 come in 8 ft apart; on one point the overlap pass slid one off its whole leg)
            side_k = collections.defaultdict(list)
            for eid, k, tn in conns:
                if not (tn.startswith("t") and npair): side_k[snap90(away(eid, k)) % 360].append((eid, k))
            sideoff = {}
            for hd, lst in (side_k.items() if not npair else []):
                if len(lst) < 2: continue
                th_ = math.radians(hd); nv = (-math.sin(th_), math.cos(th_))
                def far2(eid, k):
                    g_ = geo[eid]; seq = g_ if k == 0 else g_[::-1]
                    return next((q for q in seq[1:] if math.dist(q, seq[0]) > 6), seq[-1])
                offs = {x: (far2(*x)[0] - c[0]) * nv[0] + (far2(*x)[1] - c[1]) * nv[1] for x in lst}
                if max(offs.values()) - min(offs.values()) < 4.0: continue   # converging on the map: one point (Ash)
                mo = sum(offs.values()) / len(offs)
                lim2 = max(1.5, (d["w"] if abs(nv[0]) > abs(nv[1]) else d["h"]) * S / 2 - 2.5)     # within the map's box
                for x, o_ in offs.items(): sideoff[x] = (nv[0] * max(-lim2, min(lim2, o_ - mo)), nv[1] * max(-lim2, min(lim2, o_ - mo)))
                need = 2 * (max(abs(max(-lim2, min(lim2, o_ - mo))) for o_ in offs.values()) + 2.5)   # the box holds the lanes 2.5 ft clear
                if abs(nv[1]) > abs(nv[0]): h = max(h, need)
                else: w = max(w, need)
            ins("SGL_BOX", (bc[0] - (-10 + w / 2), bc[1] - (-7.2 + h / 2)), dyn={"Distance1": round(h, 3), "Distance2": round(w, 3)})
            tconn = [x for x in conns if x[2].startswith("t")]
            if tconn and npair:
                # each pair crosses the box on its own lane: ONE axis for the box (a cable's own direction flips the
                # offset for the cable coming the other way and swaps the pairs, QC4 4), lanes ordered by where the
                # pairs' cables run on the map so the loops never cross
                th0 = math.radians(snap90(away(*tconn[0][:2])) % 180); nrm = (-math.sin(th0), math.cos(th0))
                def far(eid, k):
                    g_ = geo[eid]; seq = g_ if k == 0 else g_[::-1]
                    return next((q for q in seq[1:] if math.dist(q, seq[0]) > 6), seq[-1])
                side = collections.defaultdict(list)
                for eid, k, tn in tconn:
                    q = far(eid, k); side[tn].append((q[0] - c[0]) * nrm[0] + (q[1] - c[1]) * nrm[1])
                lanes = sorted(side, key=lambda t_: sum(side[t_]) / len(side[t_]))
                off = {t_: (i_ - (len(lanes) - 1) / 2) * 2.5 for i_, t_ in enumerate(lanes)}
                # the map's own spacing when it is wider (Richman V5734617 / M5734616: 350 JCN and 1/0 JCN 8 ft apart on
                # the map were pinned 2.5 ft apart at both boxes, so the whole run between them closed up to 1-3 ft)
                mo_ = {t_: sum(side[t_]) / len(side[t_]) for t_ in lanes}; mc_ = sum(mo_.values()) / len(mo_)
                if len(lanes) > 1 and all(mo_[b_] - mo_[a_] >= 2.5 for a_, b_ in zip(lanes, lanes[1:])):
                    lim_ = max(1.25, (w if abs(nrm[0]) > abs(nrm[1]) else h) / 2 - 2.0)   # 2 ft inside the walls the lanes spread toward
                    off = {t_: max(-lim_, min(lim_, mo_[t_] - mc_)) for t_ in lanes}
            for eid, k, tn in conns:
                if tn.startswith("t") and npair:
                    setp(eid, k, (c[0] + nrm[0] * off[tn], c[1] + nrm[1] * off[tn]))
                elif (eid, k) in sideoff: o_ = sideoff[(eid, k)]; setp(eid, k, (c[0] + o_[0], c[1] + o_[1]))
                else: setp(eid, k, c)
            # a conduit leaving through the top takes the label's usual spot: the number goes to the side the map prints it on
            hd_ = [snap90(away(eid, k), 45) for eid, k, tn in conns]; la_ = W(d["label_at"]) if d.get("label_at") else None
            if lab and la_ and 90 in hd_ and abs(la_[0] - c[0]) > abs(la_[1] - c[1]) and (0 if la_[0] > c[0] else 180) not in hd_:
                text(lab, (c[0] + (1 if la_[0] > c[0] else -1) * (w / 2 + 1.5 + CW * len(lab) / 2), c[1]))
                if re.fullmatch(r"[A-Z]+", d.get("label2") or ""): text(d["label2"], (c[0] + (1 if la_[0] > c[0] else -1) * (w / 2 + 1.5 + CW * len(d["label2"]) / 2), c[1] - 4.3))
            elif lab and re.fullmatch(r"[A-Z]+", d.get("label2") or ""):   # its note under its number: X5743989 / JBARS (Ash X5600261)
                text(lab, (c[0], c[1] + h / 2 + 7.8)); text(d["label2"], (c[0], c[1] + h / 2 + 3.5))
            elif lab: text(lab, (c[0], c[1] + h / 2 + 3.5))
        elif kd == "gear_switch" and d["id"] in OWNED and OWNED[d["id"]]["block"] in TERM:
            # the neighbour drew this switch (and its vault): our way cables end on its block's ways, same numbering
            # (Richman 2026-12-18: GS4613 in V5476302, drawn by the Ash sheet; its way 2 is the Richman tie there)
            o_ = OWNED[d["id"]]; tw = [(o_["pos"][0] + tx, o_["pos"][1] + ty) for tx, ty in (rot(t, o_.get("rot") or 0) for t in TERM[o_["block"]])]
            for i_, q_ in enumerate(tw): WAYPT[f"{d['id']}.way{i_ + 1}"] = q_
            for eid, k, tn in conns:
                i = int(tn[3:]) - 1
                if i < len(tw): setp(eid, k, tw[i], "v")
                else: issues.append(f"{d['id']} {tn}: the neighbour's {o_['block']} has {len(tw)} ways")
        elif kd == "gear_switch":
            n = d["ways"]; typ = d.get("type") or "RAM"
            name = f"SGL_JBAR_{n}W" if typ == "JBAR" else f"SGL_SW_{n}W_{typ}"
            if name not in TERM: name = f"SGL_SW_{min(max(n, 3), 5)}W_RAM"; issues.append(f"{d['id']}: no {n}-way {typ} block, used {name}")
            T = TERM[name]; mid = (T[0][0] + T[-1][0]) / 2
            ybot = OY - (d["pos"][1] + d["h"] / 2) * S       # ways leave the switch's bottom edge on the map
            ip = (c[0] - mid, ybot - (T[0][1]))
            op = {}
            if typ != "JBAR":
                for w in d.get("open") or []:
                    op["Angle" if w == 1 else f"Angle{w}"] = math.radians(30) if typ == "RAG" else math.radians(20)   # exact (apply rejects 0.3491)
            ins(name, ip, dyn=op or None)
            tw = [(ip[0] + tx, ip[1] + ty) for tx, ty in T]
            for i_, q_ in enumerate(tw): WAYPT[f"{d['id']}.way{i_ + 1}"] = q_
            for eid, k, tn in conns:
                i = int(tn[3:]) - 1
                if i < len(tw): setp(eid, k, tw[i], "v")
                else: issues.append(f"{d['id']} {tn}: block has {len(tw)} ways")
            top = footprint(PLACE[-1])[3]
            if re.fullmatch(r"[A-Z]+", d.get("label2") or ""):   # its note between its number and the switch (GS4856 / JBARS)
                text(lab, (c[0], top + 5.3 + H / 2)); text(d["label2"], (c[0], top + 1.0 + H / 2))
            else: text(lab, (c[0], top + 1.0 + H / 2))          # above the switch (QC4 7), inside its vault
            if d.get("vault"): VMEM[d["vault"]].append(d["id"])
        elif kd == "pme":
            # PME type from its ways (block_conventions): 2 ways thin = PME_05 (lying: r270), 2 ways deep = PME_01,
            # 4-5 = PME_06, otherwise PME_09
            name = d["block"]; r_ = 270 if name == "SGL_PMH_PME_05" and d.get("horiz") else 0   # block from the netlist
            T = [rot(t, r_) for t in TERM[name]]
            # QC5 1: each printed position is matched to a block terminal by where it sits in the symbol (normalised to
            # the symbol's and the block's own extents), and the block is placed so the first matched terminal lands on
            # its map point. A printed position with no block terminal there is an error, never a loose map offset.
            terms = {tn_: W(tp_) for tn_, tp_ in (d.get("terms") or {}).items()}
            def norm(P_):
                xs = [q[0] for q in P_]; ys = [q[1] for q in P_]; w_ = max(xs) - min(xs); h_ = max(ys) - min(ys)
                return [((q[0] - min(xs)) / w_ if w_ > 0.5 else 0.5, (q[1] - min(ys)) / h_ if h_ > 0.5 else 0.5) for q in P_]
            match = {}
            if terms:
                names_ = list(terms); mn = dict(zip(names_, norm([terms[n_] for n_ in names_]))); bn = norm(T)
                for n_ in names_:
                    j = min(range(len(T)), key=lambda j: math.dist(mn[n_], bn[j]))
                    if math.dist(mn[n_], bn[j]) <= 0.35: match[n_] = j
                if len(terms) == 2 and len(T) == 2 and len(match) < 2:   # a 2-way PME drawn slanted: its two ends in order
                    u_ = (T[1][0] - T[0][0], T[1][1] - T[0][1])            # along the block's axis (Putter B2 PME7774 at 35 deg)
                    pr_ = sorted(names_, key=lambda n_: terms[n_][0] * u_[0] + terms[n_][1] * u_[1])
                    match = {pr_[0]: 0, pr_[1]: 1}
            anchor = next(((n_, j) for n_, j in sorted(match.items(), key=lambda x: x[1])), None)
            if anchor: ip = (terms[anchor[0]][0] - T[anchor[1]][0], terms[anchor[0]][1] - T[anchor[1]][1])
            else: ip = (c[0] - (T[0][0] + T[-1][0]) / 2, c[1] - (T[0][1] + T[-1][1]) / 2)
            dyn_ = None
            gp = {x["on"].split(".")[1] for x in D.values() if x["kind"] == "cap_ground" and (x.get("on") or "").startswith(d["id"] + ".")}
            if name == "SGL_PMH_PME_09" and {"p2", "p4"} <= gp:     # grounded positions 2 and 4 (Ash PME0223)
                dyn_ = {"Angle": math.radians(90), "Angle2": math.radians(135)}
            ins(name, ip, r_, dyn=dyn_); tw = [(ip[0] + tx, ip[1] + ty) for tx, ty in T]
            for n_, j in match.items(): WAYPT[f"{d['id']}.{n_}"] = tw[j]
            for n_ in terms:
                if n_ not in match and any(tn == n_ for _, _, tn in conns): issues.append(f"{d['id']}.{n_}: no {name} terminal where the map prints it")
            used = set()
            for eid, k, tn in sorted(conns, key=lambda x: int(x[2][3:]) if x[2].startswith("way") else 0):
                if f"{d['id']}.{tn}" in WAYPT: t = WAYPT[f"{d['id']}.{tn}"]
                else:
                    p0 = geo[eid][k]; free = [t for t in tw if t not in used] or tw
                    t = min(free, key=lambda t: math.dist(t, p0))
                used.add(t); setp(eid, k, t)
            if len(conns) > len(tw): issues.append(f"{d['id']}: {len(conns)} cables, {name} has {len(tw)} terminals (block choice unverified)")
            if d.get("pnum"): text(d["pnum"], (c[0], c[1] + 12))      # P# above the PME# (map, Ash; QC4 7)
            text(lab, (c[0], c[1] + 8))
        elif kd == "bs_switch":
            name = d.get("block") or "SGL_SW_3W"
            ins(name, c, dyn={"Visibility1": "LTR-UP"} if name == "SGL_SW_3W" else None)
            tw = [(c[0] + tx, c[1] + ty) for tx, ty in TERM.get(name, [(0, 0)])]
            OUTW = {"SGL_SW_3W": [(0, 1), (-1, 0), (1, 0)]}.get(name)          # T up, L left, R right
            for eid, k, tn in conns:
                p0 = geo[eid][k]; t = min(tw, key=lambda t: math.dist(t, p0)); setp(eid, k, t)
                if OUTW:                                       # the cable comes in from outside (QC5 5): out past the
                    o_ = OUTW[tw.index(t)]; fp_ = footprint(next(x for x in PLACE if x["dev"] == d["id"] and x["block"] == name))
                    reach = max((fp_[2] - t[0]) if o_[0] > 0 else (t[0] - fp_[0]) if o_[0] < 0 else (fp_[3] - t[1]) if o_[1] > 0 else (t[1] - fp_[1]), 0) + 1.0
                    STUB[(eid, k)] = (o_[0] * max(3.5, reach), o_[1] * max(3.5, reach))     # block's outline, 1 ft clear
            text(lab, (c[0] + 12, c[1] - 9))
            if d.get("vault"): VMEM[d["vault"]].append(d["id"])
            for cb, off, cr_ in COMPANIONS.get(name, []): ins(cb, (c[0] + off[0], c[1] + off[1]), cr_)
            if d.get("kva"): text(d["kva"], (c[0] + 16, c[1] - 14))
        elif kd == "transformer":
            tk = d.get("tkind")
            if tk == "1p":
                ins("SGL_TRAN_BP", c)
                for eid, k, tn in conns:
                    th = snap90(away(eid, k)); setp(eid, k, (c[0] + 4.8 * math.cos(math.radians(th)), c[1] + 4.8 * math.sin(math.radians(th))))
                    # an elbow only where the map draws one on this pad (Kevin 2026-12-07: the PDF shows none on
                    # the 1-phase dots; they were drawn by habit). The map's elbow devices draw themselves.
                if lab: text(lab, (c[0], c[1] + 7.5))
            elif tk == "1pab":
                # the pad lies along its cable: upright when its cables come in from above and below (Roma: A under, B over)
                # its axis runs through where its cables meet it on the map: left and right of the centre = level (Putter
                # P5439154: down from A, up from B), above and below = upright (Roma)
                vert_ = sum(1 for eid, k, tn in conns if abs(geo[eid][k][1] - c[1]) > abs(geo[eid][k][0] - c[0])) > len(conns) / 2 if conns else False
                r_ab = 90.0 if vert_ else 0.0
                if d.get("block") == "SGL_TRAN_PM_SW_FUSED":
                    name = d["block"]; ins(name, c, r_ab, dyn={"Angle2": math.pi, "Visibility1": "LB-ELBOWS-ALL"})
                else: name = "SGL_TRAN_PM_1PH_DEDF_NFUSED"; ins(name, c, r_ab, dyn={"Angle2": 0, "Visibility1": "LB-Elbows-ON"})
                tw = [(c[0] + rot(t_, r_ab)[0], c[1] + rot(t_, r_ab)[1]) for t_ in TERM[name]]; used = set()
                for eid, k, tn in conns:
                    p0 = geo[eid][k]; t = min([t for t in tw if t not in used] or tw, key=lambda t: math.dist(t, p0)); used.add(t); setp(eid, k, t, "h")
                if lab: text(lab, (c[0], c[1] + 9))
            else:
                if not conns:
                    if lab: text(lab, (c[0], c[1])); stat["transformer label, no cable"] += 1
                    continue
                if d.get("block") == "SGL_TRAN_PM":
                    eid, k, tn = conns[0]; th = snap90(away(eid, k)); r = (th - 90) % 360
                    ip = (c[0] - rot((0, 12.0), r)[0], c[1] - rot((0, 12.0), r)[1])
                    ins("SGL_TRAN_PM", ip, r, dyn={"Visibility1": "LB-ELBOWS-OFF"})
                    for eid, k, tn in conns: setp(eid, k, c)
                    if lab: text(lab, (ip[0], ip[1] + 9.3))
                    continue
                on = (d.get("elbows") or 0) > 0 or d["id"] in ELB_ON; off = 6.0 if on else 4.0
                eid, k, tn = conns[0]; th = round(snap90(away(eid, k)), 1); r = (th - 90) % 360   # +y faces the cable. Square within 20 deg;
                # past that the pad keeps the map's tilt (P5438567 on a curved street, Kevin's triage 2026-12-17: was squared to 270)
                feed = c
                ip = (feed[0] - rot((0, off), r)[0], feed[1] - rot((0, off), r)[1])
                ins("SGL_TRAN_DE", ip, r, dyn={"Visibility1": "LB-ELBOWS-ON" if on else "LB-ELBOWS-OFF"})
                for eid, k, tn in conns: setp(eid, k, feed)
                if len(conns) > 1: issues.append(f"{d['id']}: {len(conns)} cables on one pad feed")
                if lab: text(lab, (ip[0], ip[1] + 9.3) if r % 180 else (ip[0] + 12.5, ip[1] + 9.0))
                if d.get("label2"): text(d["label2"], (ip[0], ip[1] + 5.3) if r % 180 else (ip[0] + 12.5, ip[1] + 5.0))
        elif kd == "pothead":
            tip_name, oh_name = "apex", "base"                 # the netlist: apex = UG side (tip), base = OH side
            p_oh, p_tip = W(d[oh_name]), W(d[tip_name])
            # a through line on the overhead side (two cables at the base): the pothead hangs off that line, its base ON
            # it, and the line runs straight past (Ash 1005340E sat 10 ft off the Highland drop, which detoured to it)
            ohc = [(eid, k) for eid, k, tn in conns if tn == oh_name]
            if len(ohc) >= 2:
                # where the map's cables actually start: the point on the through line at the pole
                st_ = [(geo[eid][0] if k == 0 else geo[eid][-1]) for eid, k in ohc[:2]]
                if math.dist(st_[0], st_[1]) <= 3.0 and 0.3 < math.dist(st_[0], p_oh) <= 15.0:
                    foot = ((st_[0][0] + st_[1][0]) / 2, (st_[0][1] + st_[1][1]) / 2); off = (foot[0] - p_oh[0], foot[1] - p_oh[1])
                    p_oh = foot; p_tip = (p_tip[0] + off[0], p_tip[1] + off[1])
            # square within 20 deg, else the map's own tilt, as pads (Kevin 2026-12-17: Ash 901643E at 221.5 on a diagonal)
            r = round(snap90(ang(p_oh, p_tip)), 1); L = 16.1 if d.get("fused") else 10.5
            ins(d["block"], p_oh, r)
            tip = (p_oh[0] + L * math.cos(math.radians(r)), p_oh[1] + L * math.sin(math.radians(r)))
            for eid, k, tn in conns:
                # the overhead side leaves along the pothead's axis where the map does (Royer 1748173E: down, then across)
                me_ = geo[eid][k]; v_ax = round(r) % 180 == 90; off_ = abs(me_[0] - p_oh[0]) if v_ax else abs(me_[1] - p_oh[1])
                gk = geo[eid] if k == 0 else geo[eid][::-1]; fr_ = next((q for q in gk if math.dist(q, me_) > 6), gk[-1])
                turns = (abs(fr_[0] - me_[0]) > abs(fr_[1] - me_[1])) if v_ax else (abs(fr_[1] - me_[1]) > abs(fr_[0] - me_[0]))
                axis = tn == oh_name and len(ohc) < 2 and off_ <= 1.5 and math.dist(me_, p_oh) > 3.0 and turns
                # an overhead cable whose map line heads off toward the tip side leaves the base square to the axis first,
                # never back along the pothead past its tip (Putter B3 4925993E: its OH line to 1574818E ran over the UG cable)
                ua_ = (math.cos(math.radians(r)), math.sin(math.radians(r)))
                back_ = tn == oh_name and not axis and ((fr_[0] - p_oh[0]) * ua_[0] + (fr_[1] - p_oh[1]) * ua_[1]) > 0
                ent_ = ("v!" if v_ax else "h!") if axis else (("h" if v_ax else "v") if back_ else None)
                setp(eid, k, tip if tn == tip_name else p_oh, ent_)
                if tn == tip_name: STUB[(eid, k)] = (5.0 * math.cos(math.radians(r)), 5.0 * math.sin(math.radians(r)))
            if d["id"] in BLF_POLE: pass                       # its number heads the BLF's stack (block_conventions)
            elif d.get("fd"):                                  # pole number above the fuse id (map, Ash; QC5 9)
                if lab: text(lab, (p_oh[0], p_oh[1] + 11.2))
                text(d["fd"], (p_oh[0], p_oh[1] + 7))
            elif lab: text(lab, (p_oh[0], p_oh[1] + 7))
        elif kd == "cont":                                    # the run leaves the sheet: arrow along it, on its own layer
            eid, k = d["on_edge"], d["end"]; gk_ = geo[eid] if k == 0 else geo[eid][::-1]; fa_ = next((q for q in gk_ if math.dist(q, gk_[0]) > 60), gk_[-1])
            th = ang(fa_, gk_[0]) % 360                        # turned with its line, as Ash does
            q_ = TP.get((eid, k)); c = q_[0] if q_ else geo[eid][k]; setp(eid, k, c)
            ins("SGL_SYM_ARR_DC", c, th, lay=layer); m_ = (c[0] + 15.6 * math.cos(math.radians(th)), c[1] + 15.6 * math.sin(math.radians(th)))
            if d.get("label2"): text(lab, (m_[0], m_[1] + 10.2)); text(d["label2"], (m_[0], m_[1] + 6.0))
            else: text(lab, (m_[0], m_[1] + 6.0))
        elif kd == "tie":
            on = d.get("on")
            if (on or "").split(".")[0] in OWNED and TIEL.get((lab or "").strip()) in NB_LAYER: continue   # its circuit is drawn: no arrow
            tl = TIEL.get((lab or "").strip(), layer)
            lines_ = d.get("name_block") or ([lab] if lab else [])
            grp = ((on or "").split(".")[0], tuple(lines_))
            def tie_text(p0, dy=-4.2):                         # one name block per arrow group (Ash OS2899; QC4 7)
                if grp in TIEGRP: return
                TIEGRP.add(grp)
                for i_, ln in enumerate(lines_): text(ln, (p0[0], p0[1] + i_ * dy), lay=tl)
            if on and ".way" in on and on in WAYPT:            # under a tie way: the arrow points down out of the way
                wp = WAYPT[on]; c = (wp[0], wp[1] - 9.0)
                creates.append({"type": "polyline", "layer": layer, "linetype": "SGL-UG3PH",
                                "points": [{"x": round(wp[0], 4), "y": round(wp[1], 4)}, {"x": round(c[0], 4), "y": round(c[1], 4)}]})
                ins("SGL_SYM_ARR_DC", c, 270, lay=tl)
                tie_text((c[0], c[1] - 9))
                continue
            if on and f"{on}.tie" in WAYPT:                    # off a recloser's tie side, pointing away (Ash RSR 6430 r180)
                c = WAYPT[f"{on}.tie"]; ins("SGL_SYM_ARR_DC", c, 180, lay=tl); tie_text((c[0] - 40, c[1] - 2)); continue
            if on and on in D and D[on]["kind"] in ("pole_switch", "pothead"):   # beyond a pole switch / pothead
                o = W(D[on]["pos"]); th = snap90(ang(o, c))
                # a pole switch's tie arrow starts at the end of its arm (QC4 5: PS 0906 ROYER started 8 ft short)
                reach = INLINE_HALF[next(x["block"] for x in PLACE if x["dev"] == on)] if D[on]["kind"] == "pole_switch" else 16
                c = (o[0] + reach * math.cos(math.radians(th)), o[1] + reach * math.sin(math.radians(th)))
                swp_ = next((x for x in PLACE if x["dev"] == on and x["block"] in ("SGL_SW_CL_POLE", "SGL_SW_PO_OPEN")), None)
                if swp_:                                      # from the drawn switch, along its own axis (Putter A1 RCS 5861 on a slanted line)
                    u_ = rot((1.0, 0.0), swp_["rot"]); sg_ = 1 if (c[0] - swp_["pos"][0]) * u_[0] + (c[1] - swp_["pos"][1]) * u_[1] >= 0 else -1
                    c = (swp_["pos"][0] + sg_ * reach * u_[0], swp_["pos"][1] + sg_ * reach * u_[1]); th = (swp_["rot"] + (0 if sg_ > 0 else 180)) % 360
                if D[on]["kind"] == "pole_switch": WAYPT[f"{on}.arm"] = c
                ins("SGL_SYM_ARR_DC", c, th, lay=tl)
                tie_text((c[0] + 8, c[1] - 8))
                continue
            for eid, k, tn in conns:
                th = (away(eid, k) + 180) % 360; ins("SGL_SYM_ARR_DC", c, snap90(th), lay=tl); setp(eid, k, c)
                th_r = math.radians(snap90(th))
                tie_text((c[0] + 9 * math.cos(th_r), c[1] + 9 * math.sin(th_r) - 4))
            if not conns and on:                               # at a cable end
                eid_k = next(((e["id"], 0) if e["a"] == on else (e["id"], -1) for e in E if on in (e["a"], e["b"])), None)
                if eid_k and eid_k in TP: c = TP[eid_k][0]
                th = (away(*eid_k) + 180) % 360 if eid_k else 270
                ins("SGL_SYM_ARR_DC", c, snap90(th), lay=tl)
                tie_text((c[0] + 6, c[1] - 8))
            elif not conns: issues.append(f"{d['id']} ({lab}): tie arrow on nothing")
        elif kd == "pole_switch" and str(lab or "").startswith("RSR"):
            # a recloser, as Ash drew RSR 6430: SGL_RSR_RAR r0, open in service; the line lands on its right terminal
            # (14.4, -3.8), the tie leaves its left one (Position1, -12.27, -3.78), its pole number above, notes below
            num = lab.replace("RSR", "").strip(); ip = (c[0] - 19.8, c[1] + 3.8)   # the line comes down just past its right edge
            # the block (48 ft tall) slides down its line until no other cable crosses it, 2.5 ft clear (Ash keeps the
            # row line 30 ft over RSR 6430's terminal; here the map's box sits 11 ft under it)
            s7 = TPL["7340"]; ex7 = s7["extents"]; px7 = s7["position"]
            rx0, rx1, ry0, ry1 = ex7["min"]["x"] - px7["x"] - 2.5, ex7["max"]["x"] - px7["x"] + 2.5, ex7["min"]["y"] - px7["y"] - 2.5, ex7["max"]["y"] - px7["y"] + 2.5
            own_ = {eid for eid, k, tn in conns}
            segs7 = [(p_, q_) for eid_, g_ in geo.items() if eid_ not in own_ for p_, q_ in zip(g_, g_[1:])]
            for _ in range(80):
                box7 = (ip[0] + rx0, ip[1] + ry0, ip[0] + rx1, ip[1] + ry1)
                if not any(poly_hits_box([p_, q_], box7) for p_, q_ in segs7): break
                ip = (ip[0], ip[1] - 1.0)
            ph_, gr_ = ((d.get("rsr_amps") or "").split("/") + ["", ""])[:2]
            at_ = {"RSR_VAL": num, "CALLOUT_RSR_VAL": num, "RAR_VAL": num, "CALLOUT_RAR_VAL": num}
            if ph_: at_["PHASE_VAL"] = ph_
            if gr_: at_["GRND_VAL"] = gr_
            ins("SGL_RSR_RAR", ip, 0, dyn={"Visibility1": "RSR_OPEN CONFIG. IN SERVICE", "Position1 X": -12.2737, "Position1 Y": -3.7778}, attrs=at_)
            WAYPT[f"{d['id']}.tie"] = (ip[0] - 12.2737, ip[1] - 3.7778)
            for eid, k, tn in conns:
                setp(eid, k, (ip[0] + 14.4, ip[1] - 3.8), "h"); RSR_L.append((eid, k, (ip[0] + 14.4, ip[1] - 3.8)))   # in level to its terminal (Ash)
            if d.get("pole"): text(d["pole"], (ip[0] + 0.8, ip[1] + 24.9))
            for i_, n_ in enumerate(d.get("notes") or []): text(n_, (ip[0] - 11.9 + CW * len(n_) / 2, ip[1] - 30.0 - 5.7 * i_))
        elif kd in ("pole_switch", "blf"):
            name = "SGL_BLF" if kd == "blf" else "SGL_SW_CL_POLE" if d.get("state") == "closed" else "SGL_SW_PO_OPEN"
            half = INLINE_HALF[name]
            if d["id"] in OWNED:                             # the neighbour drew it: our cables end on its arm, our side
                o_ = OWNED[d["id"]]; u = rot((1.0, 0.0), o_["rot"]); mid_ = tuple(o_["pos"])
                for eid, k, tn in conns:
                    a_ = math.radians(away(eid, k)); sgn = 1 if u[0] * math.cos(a_) + u[1] * math.sin(a_) >= 0 else -1
                    setp(eid, k, (mid_[0] + sgn * half * u[0], mid_[1] + sgn * half * u[1]))
                continue
            if not conns:
                issues.append(f"{d['id']}: not on a cable"); continue
            th = snap90(away(*conns[0][:2]), 10)
            ins(name, c, th)
            for eid, k, tn in conns:
                a_ = math.radians(away(eid, k)); u = (math.cos(math.radians(th)), math.sin(math.radians(th)))
                sgn = 1 if u[0] * math.cos(a_) + u[1] * math.sin(a_) >= 0 else -1
                setp(eid, k, (c[0] + sgn * half * u[0], c[1] + sgn * half * u[1]))
            if kd == "pole_switch":
                # the circle says PS or PD as the map prints it (Ash 00790: PD 0010 ...; Ash drew SGL_PO_SW PD)
                vis = "PD" if (lab or "").startswith("PD") else "PS"
                num = (lab or "").replace("PS", "").replace("PD", "").strip()
                mc = W(d["circle"]); nv = (-math.sin(math.radians(th)), math.cos(math.radians(th)))
                sd = 1 if (mc[0] - c[0]) * nv[0] + (mc[1] - c[1]) * nv[1] >= 0 else -1
                if (lab or "").startswith("RCS"):              # an RCS circle with its N / LD boxes, 25.7 ft off the line,
                    num = lab.replace("RCS", "").strip()        # the pole number between it and the switch (Ash RCS 5861)
                    ins("SGL_PO_NA_SW", (c[0] + nv[0] * sd * 25.7, c[1] + nv[1] * sd * 25.7), 0,
                        attrs={"RCS_Number": num, "OPERATING_mode": d.get("rcs_mode") or "N", "Load_Drop_Value": "LD"})
                    if d.get("pole"): text(d["pole"], (c[0] + nv[0] * sd * 8.5, c[1] + nv[1] * sd * 8.5))
                    continue
                ins("SGL_PO_SW", (c[0] + nv[0] * sd * 13.0, c[1] + nv[1] * sd * 13.0), dyn={"Visibility1": vis, **POLE_NO_POS(d)}, attrs={"DEVICE_NUMBER": num, "POLE_NUMBER": d.get("pole") or ""})
                if d.get("label2"):                            # the note under the circle (LOAD BREAK, Ash PS 6367)
                    pc_ = (c[0] + nv[0] * sd * 13.0, c[1] + nv[1] * sd * 13.0); text(d["label2"], (pc_[0], pc_[1] - 15.5))
            elif kd == "blf":                                  # one stack (block_conventions V5092568 / BF07957)
                stack = [BLF_POLE_OF.get(d["id"]) or d.get("structure")] + [lab, d.get("amps")]
                for dy_, s_ in zip((5.7, 10.6, 15.1), stack):
                    if s_: text(s_, (c[0] - 6.8 + CW * len(s_) / 2, c[1] - dy_ - H / 2))
            elif lab: text(lab, (c[0] + 14, c[1] - 14))
        elif kd == "fi":
            # SGL_OH_FI: insertion at the pennant tip, a SingleLine line from it to the cable point; the pennant is
            # mirrored to point away from the cable (drafting-rules, FI07808)
            tip = W(d["pos"]); onp = W(d["on_point"]) if d.get("on_point") else None
            mir = bool(onp and onp[0] > tip[0])
            pol = min((x for x in D.values() if x["kind"] in ("pole", "pole_switch", "pothead") and x.get("label") and d.get("on_point")),   # a pothead's pole too (Ash FI07798 4329428E)
                      key=lambda x: math.dist(x["pos"], d["on_point"]), default=None)
            stn = pol["label"] if pol and pol["kind"] in ("pole", "pothead") and math.dist(pol["pos"], d["on_point"]) <= 10 else ""
            # a pole number already on a PD / PS circle is not repeated on the FI (QC Ash 2: FI07799 / PD 0083 923970E;
            # Ash leaves FI07799 and FI07781 empty)
            if stn and stn in {x.get("pole") for x in D.values() if x["kind"] == "pole_switch"}: stn = ""
            # nor one the map prints once and the pothead right beside it carries (Royer FI00417 / 4008195E; Ash leaves it
            # empty there, and fills FI07798's, whose pothead is 57 ft away)
            if stn and pol["kind"] == "pothead" and math.dist(W(pol["pos"]), tip) <= 40: stn = ""
            stn = d.get("structure") or stn or ""          # the pole number printed over the FI wins (Berlin RFI01347: 1204066E)
            ins("SGL_OH_FI", tip, mirror=mir, attrs={"FI_NUMBER": lab or "", "CURRENT_RATING": d.get("amps") or "", "STRUCTURE_NUMBER": stn})
            PLACE[-1]["leader"] = bool(d.get("leader") and onp and math.dist(tip, onp) > 0.5)
            if PLACE[-1]["leader"]:                            # a pennant without a leader belongs to its PS circle (QC4 8)
                creates.append({"type": "polyline", "layer": SL, "points": [{"x": round(tip[0], 4), "y": round(tip[1], 4)}, {"x": round(onp[0], 4), "y": round(onp[1], 4)}]})
            if not d.get("on_edge"): issues.append(f"{d['id']}: FI on no cable")
            pass                                               # number and rating are the block's own attributes
        elif kd == "cap_ground":
            on = d.get("on"); p = WAYPT.get(on) if on else None
            if p is None: p = W(d["pos"]); issues.append(f"{d['id']}: ground on no terminal")
            dv_ = d.get("dir") or [0, -1]                      # on the terminal, hanging the way the map draws it (QC4 5)
            ins("SGL_CAP", p, snap90(math.degrees(math.atan2(-dv_[1], dv_[0])), 45))
        elif kd in ("sig_cri", "ferro"):
            ins(d["block"], c)
        elif kd == "tap":
            e_ = next((e for e in E if e["id"] == d.get("on_edge")), None)
            th = ang(W(e_["pts"][0]), W(e_["pts"][-1])) if e_ else 0   # the block's slash is built in: turn it with the run
            creates.append({"type": "insert", "blockName": "TAP", "layer": SL, "position": {"x": round(c[0], 4), "y": round(c[1], 4)},
                            "rotationDeg": round(th % 360, 4), "scale": 40}); DEVB[d["id"]].append("TAP")
            PLACE.append({"cid": None, "create": len(creates) - 1, "dev": d["id"], "block": "TAP", "pos": [round(c[0], 3), round(c[1], 3)], "rot": round(th % 360, 3),
                          "mirror": False, "dyn": {}, "attrs": {}, "layer": SL, "template": None}); TAPS.append(len(PLACE) - 1)
            if lab: text(lab, (c[0] + 9.0, c[1] - 5.0))             # the number printed with the slash (Ash 1245970E)
        elif kd == "elbow":
            on = d.get("on") or ""; host = D.get(on.split(".")[0], {})
            if host.get("kind") == "transformer" and host.get("block") in ("SGL_TRAN_DE", "SGL_TRAN_PM", "SGL_TRAN_PM_SW_FUSED"): continue   # its LB-ELBOWS-ON shows it (QC3 J)
            if host.get("kind") == "transformer":            # a pad with no elbow state (SGL_TRAN_BP, Ash P5742958): the LBE on its feed
                eid_k = next(((eid, k) for eid, k, tn in at.get(host["id"], []) if tn == "feed"), None)
                if eid_k and eid_k in TP:
                    # at the dot's edge, turned AWAY from the dot: the chevrons then lie on the cable pointing at it (Kevin
                    # 2026-12-17, P5742958; Ash r180 there). Turned toward it they sat inside the dot and got shoved 6 ft off.
                    q_ = TP[eid_k][0]; ins("SGL_LBE", q_, ang(W(host["pos"]), q_)); continue
            if host.get("kind") == "box":                    # chevrons into a box: at its wall on that cable, turned away
                bpl_ = next((x for x in PLACE if x["dev"] == host["id"] and x["block"] == "SGL_BOX"), None)   # (Ash X5600261)
                ek_ = [(eid, k) for eid, k, tn in at.get(host["id"], [])]
                if bpl_ and ek_:
                    eid, k = min(ek_, key=lambda x_: min(math.dist(c, q) for q in geo[x_[0]]))
                    fp_ = footprint(bpl_); bc_ = ((fp_[0] + fp_[2]) / 2, (fp_[1] + fp_[3]) / 2)
                    th_ = snap90(away(eid, k)); u_ = (math.cos(math.radians(th_)), math.sin(math.radians(th_)))
                    hw_ = (fp_[2] - fp_[0]) / 2 if abs(u_[0]) > 0.5 else (fp_[3] - fp_[1]) / 2
                    ins("SGL_LBE", (bc_[0] + u_[0] * hw_, bc_[1] + u_[1] * hw_), th_); continue
            p = WAYPT.get(on)
            ins("SGL_LBE", p or c, 270 if p else 0)              # on a way / leg: pointing down out of it (Ash J496 r270)
        elif kd == "cust_sub":
            ins("SGL_SUB_CUST_PP", c)
            fp_ = footprint(PLACE[-1]); rr_ = min(fp_[2] - fp_[0], fp_[3] - fp_[1]) / 2
            for eid, k, tn in conns:                           # on the circle's edge, never inside it (Kevin 2026-12-08)
                th_ = math.radians(snap90(away(eid, k), 45)); setp(eid, k, (c[0] + rr_ * math.cos(th_), c[1] + rr_ * math.sin(th_)))
            if lab: text(lab, (c[0], c[1] + 9))
        elif kd in ("fuse", "tap_tran"):
            on = d.get("on"); p = WAYPT.get(on) if on else None
            if p is None and on:                               # on a cable end / junction: that end's drawn point
                p = next((TP[(e["id"], k)][0] for e in E for k, n in ((0, e["a"]), (-1, e["b"])) if n == on and (e["id"], k) in TP), None)
            if p is None: p = c
            dv_ = d.get("dir"); rr = (math.degrees(math.atan2(-dv_[1], dv_[0])) % 360) if dv_ else 270
            rr = snap90(rr, 30)
            host_k = D.get((on or "").split(".")[0], {}).get("kind")
            if on and ".way" in on and host_k == "gear_switch": rr = 270      # a fuse on a switch way hangs down (Ash GS2819, QC4 5)
            on_way = bool(on and ".way" in on and host_k == "gear_switch")
            # a fuse the map hangs at a corner of its way's cable hangs from that corner of the drawn cable, and the
            # cable runs unbroken from the terminal (Kevin 2026-12-08: GS2898 way 1, squiggle at the foot of the drop)
            cf_ = corner_fuse(d) if kd == "fuse" and on_way else None
            if cf_: on_way = False; rr = snap90((math.degrees(math.atan2(-dv_[1], dv_[0])) % 360) if dv_ else 270, 30)
            for eid, k, tn in conns: setp(eid, k, p if on_way else c)   # a cable forced onto it ends at its attach point (Roma PT)
            if kd == "fuse":
                ins("SGL_TRAN_FUSED", p if on_way else c, rr)
                if on_way:
                    s_tpl = TPL[PLACE[-1]["template"]]; Lx = s_tpl["extents"]["max"]["x"] - s_tpl["position"]["x"]
                    tail = (p[0] + Lx * math.cos(math.radians(rr)), p[1] + Lx * math.sin(math.radians(rr)))
                    for e_ in E:
                        for k_, n_ in ((0, e_["a"]), (-1, e_["b"])):
                            if n_ == on: setp(e_["id"], k_, tail, "v")      # in line: way, fuse, then the cable
                if not on_way: SNAP.append(len(PLACE) - 1)     # onto the drawn cable once the cables exist
                if cf_: CORNERF[len(PLACE) - 1] = cf_
                if lab: text(lab, (c[0], c[1] - 9.0))          # the label the map prints (V5091497); no box: the map has none
            elif on_way:
                # a transformer hung on a way hangs from a short conduit, as long as the map's stem: the stem starts
                # below the way's elbow (or at the terminal when there is none) and ends at the V (Kevin 2026-12-08: the
                # PDF shows a tiny conduit from J496 way 3 to the SGL_TRAN; it used to sit on the terminal, on the elbow)
                top = p[1]
                if any(x["kind"] == "elbow" and x.get("on") == on for x in D.values()):
                    h_lbe = SRC.get("SGL_LBE") or next(k for k, e_ in TPL.items() if e_.get("blockName") == "SGL_LBE")
                    top = footprint({"block": "SGL_LBE", "pos": list(p), "rot": 270, "template": h_lbe, "dyn": {}})[1]
                stem = max(6.0, math.hypot(*(dv_ or (0, 2))) * S)
                ip = (p[0], top - stem); at_ = attach_point({"block": "SGL_TRAN", "pos": list(ip), "rot": 270})
                ins("SGL_TRAN", ip, 270)
                creates.append({"type": "polyline", "layer": layer, "linetype": "SGL-UG3PH",     # way cables are UG
                                "points": [{"x": round(p[0], 4), "y": round(p[1], 4)}, {"x": round(at_[0], 4), "y": round(at_[1], 4)}]})
                STEMS.append({"dev": d["id"], "on": on, "create": len(creates) - 1})
            else: ins("SGL_TRAN", p, rr)
        elif kd == "capbank":
            # bank on the cable end when its lead ends a cable (drafting-rules), else 20 ft beside the line with a leader
            mode = {"dynamicProperties": None}
            attrs = {"Equipment #": d.get("label") or "", "Kvar": d.get("kvar") or "", "Structure #": d.get("structure") or ""}
            dyn = {"Autometed/Switched/Fixed": d.get("mode", "Fixed")}
            if conns:
                eid, k, tn = conns[0]; p = geo[eid][k]; right = W(d["pos"])[0] > p[0]
                ins("SGL_CAPBANK", p, mirror=right, attrs=attrs, dyn=dyn); setp(eid, k, p)
            elif d.get("land"):
                lp = W(d["land"])
                if d["on"] in jpts: lp = TP[jpts[d["on"]][0]][0]
                b = W(d["pos"]); right = lp[0] < b[0]
                ip = (lp[0] + (20.0 if right else -20.0), lp[1] + max(-16.0, min(16.0, b[1] - lp[1])))
                ins("SGL_CAPBANK", ip, mirror=right, attrs=attrs, dyn=dyn)
                creates.append({"type": "polyline", "layer": SL, "points": [{"x": round(ip[0], 4), "y": round(ip[1], 4)}, {"x": round(lp[0], 4), "y": round(lp[1], 4)}]})

    # ------------------------------------------------ blocks never overlap: a pothead slides back along its axis
    for pl in [x for x in PLACE if x["block"] in ("SGL_PH", "SGL_PH_FUSED")]:
        u_ = (math.cos(math.radians(pl["rot"])), math.sin(math.radians(pl["rot"])))
        for o in PLACE:
            if o["dev"] == pl["dev"] or o["block"] not in ("SGL_BOX",) + tuple(TERM) + ("SGL_PO_WD_JO_IN", "SGL_TRAN_DE", "SGL_TRAN_BP"): continue
            if o.get("vault"): continue
            fa, fb = footprint(pl), footprint(o)
            if not box_overlap((fa[0] + 0.3, fa[1] + 0.3, fa[2] - 0.3, fa[3] - 0.3), (fb[0] + 0.3, fb[1] + 0.3, fb[2] - 0.3, fb[3] - 0.3)): continue
            cb = ((fb[0] + fb[2]) / 2 - pl["pos"][0], (fb[1] + fb[3]) / 2 - pl["pos"][1]); sg = 1 if cb[0] * u_[0] + cb[1] * u_[1] > 0 else -1
            if abs(u_[0]) > abs(u_[1]): need = (fa[2] - fb[0]) if sg > 0 else (fb[2] - fa[0])
            else: need = (fa[3] - fb[1]) if sg > 0 else (fb[3] - fa[1])
            mv = -sg * (need + 0.5); move_dev(pl["dev"], u_[0] * mv, u_[1] * mv)

    # ------------------------------------------------ a pothead hung under a switch way stands in that way's column, so
    # the drop is one straight line (Ash GS4801 / 1748173E: the block's ways are closer together than the map's)
    for e in E:
        for wn, pn in ((e["a"], e["b"]), (e["b"], e["a"])):
            ph = D.get(pn.split(".")[0], {})
            if ph.get("kind") != "pothead" or not pn.endswith(".apex") or wn not in WAYPT: continue
            pl = next(x for x in PLACE if x["dev"] == ph["id"] and x["block"].startswith("SGL_PH")); dx = WAYPT[wn][0] - pl["pos"][0]
            if pl["rot"] % 360 != 90 or not 0.01 < abs(dx) <= 5.0 or WAYPT[wn][1] < pl["pos"][1]: continue
            move_dev(ph["id"], dx, 0.0)

    # ------------------------------------------------ cables: terminal to terminal, squared, simplified
    CUR[0] = None                                        # cable labels belong to no device
    loose = []; DRAWN = {}; INTERNAL = collections.defaultdict(list); CIDX = {}
    vault_of = {x["id"]: x.get("vault") or (x.get("label") if x["kind"] == "box" and x.get("label") in VNUMS else None) for x in D.values()}
    for e in E:
        if e.get("meter_lead"): continue                   # drawn by the SGL_PRI_MTR block's own lead
        g = simplify(geo[e["id"]], 2.5)
        va, vb = vault_of.get(e["a"].split(".")[0]), vault_of.get(e["b"].split(".")[0])
        pa, pb = TP.get((e["id"], 0)), TP.get((e["id"], -1))
        if va and va == vb and pa and pb:                  # never out of the vault and back in (Kevin's rule; QC4 3)
            (p1, _), (p2, _) = pa, pb
            s1, s2 = STUB.get((e["id"], 0)), STUB.get((e["id"], -1))      # side terminals: out first (QC5 5)
            q1 = (p1[0] + s1[0], p1[1] + s1[1]) if s1 else p1
            q2 = (p2[0] + s2[0], p2[1] + s2[1]) if s2 else p2
            # under both end blocks (QC5: 3.5 ft below the terminals still crossed BS0184's circle)
            ends_fp = [footprint(x) for x in PLACE if x["dev"] in (e["a"].split(".")[0], e["b"].split(".")[0]) and x["block"] in TERM]
            low = min([p1[1] - 3.5, p2[1] - 3.5] + [f_[1] - 1.5 for f_ in ends_fp])
            g = [q1, (q1[0], low), (q2[0], low), q2] if abs(q1[0] - q2[0]) > 0.3 else [q1, q2]
            g = ([p1] if s1 else []) + g + ([p2] if s2 else [])
            g = clean_run(g)
            INTERNAL[va].append(e["id"]); CIDX[e["id"]] = len(creates)
            creates.append({"type": "polyline", "layer": layer, "linetype": e["linetype"], "points": [{"x": round(x, 4), "y": round(y, 4)} for x, y in g]})
            DRAWN[e["id"]] = [[round(x, 4), round(y, 4)] for x, y in g]
            continue
        g_map = list(g)                                        # the map's own line: ends moved below never count as its slope
        for k in (0, -1):
            tp = TP.get((e["id"], k))
            if not tp:
                n = e["a"] if k == 0 else e["b"]
                if "." in n: issues.append(f"{e['id']}: device end {n} got no terminal point")
                else: loose.append(f"{e['id']} {n}")
                continue
            p, entry = tp
            seq = g if k == 0 else g[::-1]
            st_ = STUB.get((e["id"], k))
            if st_:                                            # route to a point 3 ft out from the terminal, then in
                pe = (p[0] + st_[0], p[1] + st_[1])                  # the stub vector carries its length
                reach_ = math.hypot(*st_) + 4.0                      # map points the stub covers go (2281297E)
                while len(seq) > 2 and (math.dist(seq[1], p) < reach_ or math.dist(seq[1], pe) < 4.0): seq.pop(1)
                nb = seq[1]
                el = (nb[0], pe[1]) if abs(st_[0]) < 1e-9 else (pe[0], nb[1])     # out of the terminal, then square away
                seq = [p, pe] + ([el] if math.dist(el, nb) > 0.3 and math.dist(el, pe) > 0.3 else []) + seq[1:]
                g = seq if k == 0 else seq[::-1]
                continue
            # drop vertices that the block now covers (within 2 ft of the terminal, or behind an in-line arm end)
            while len(seq) > 2 and math.dist(seq[1], p) < 2.0: seq.pop(1)
            cv_ = COVER.get((e["id"], k))
            while cv_ and len(seq) > 2 and math.dist(seq[1], cv_[0]) < cv_[1]: seq.pop(1)
            nb = seq[1]
            Lq = math.dist(nb, p); slight = "OH" in e["linetype"] and Lq > 30 and min(abs(nb[0] - p[0]), abs(nb[1] - p[1])) < Lq * math.sin(math.radians(15))
            # a long piece at a slight slope stays one sloped segment, never a square jog at the terminal (BC V5092568;
            # QC Ash 1: PD 0034's feeder flattened then climbed 11 ft into the switch)
            if entry in ("v!", "h!"): slight, entry = False, entry[0]   # the map turns a corner right above this pothead
            elif "UG" in e["linetype"]:
                # the map's own diagonal stays diagonal: only its end moves onto the terminal (Royer X5640164 / X5640162,
                # squared into 60 ft legs); and a long piece a few feet off level takes no step (X5640166 -> X5640165)
                o0, o1 = (g_map[0], g_map[1]) if k == 0 else (g_map[-1], g_map[-2])
                m_ = (o1[0] - o0[0], o1[1] - o0[1]); Lm = math.hypot(*m_); off_ = min(abs(nb[0] - p[0]), abs(nb[1] - p[1]))
                turn_ = abs((math.degrees(math.atan2(m_[1], m_[0]) - math.atan2(nb[1] - p[1], nb[0] - p[0])) + 180) % 360 - 180)
                lean = min(abs(m_[0]), abs(m_[1])) / max(Lm, 1e-9)
                # (only where the run carries on past that point: into a square corner the offset simply joins the corner)
                on_ = len(seq) > 2 and abs((math.degrees(math.atan2(seq[2][1] - nb[1], seq[2][0] - nb[0]) - math.atan2(nb[1] - p[1], nb[0] - p[0])) + 180) % 360 - 180) < 30
                box_ = D.get((e["a"] if k == 0 else e["b"]).split(".")[0], {}).get("kind") == "box"
                # (10 degrees on a long diagonal: Putter A1 C16 slants 11 degrees for 120 ft into BOX?3 and was squared
                # into a 23 ft jog; C6's shorter 12 degree piece beside it stays squared, clear of C9's corner)
                if box_ and Lm > 3 and (lean >= 0.26 or (lean >= 0.17 and Lq >= 100)) and turn_ <= 25 and Lq > 5: slight = True   # squared only at a real terminal
                else:
                    # a 1-phase dot takes its conduit at any angle: the map's diagonal into it stays (Putter B2 P5744004)
                    dot_ = D.get((e["a"] if k == 0 else e["b"]).split(".")[0], {}).get("block") == "SGL_TRAN_BP"
                    slight = entry is None and Lq > 30 and Lm > 15 and ((off_ < 6 and on_ and lean > math.sin(math.radians(1.0)) and lean < 0.26) or (turn_ <= 8 and lean >= 0.26))
                    if dot_ and not slight and Lq > 30:            # (the map's heading over 15 ft, its first piece is short)
                        gm_ = g_map if k == 0 else g_map[::-1]; o2 = next((q for q in gm_ if math.dist(q, gm_[0]) >= 15), None)
                        if o2:
                            m2 = (o2[0] - gm_[0][0], o2[1] - gm_[0][1]); L2 = math.hypot(*m2)
                            t2 = abs((math.degrees(math.atan2(m2[1], m2[0]) - math.atan2(nb[1] - p[1], nb[0] - p[0])) + 180) % 360 - 180)
                            slight = min(abs(m2[0]), abs(m2[1])) / L2 >= 0.26 and t2 <= 12
            if not slight and entry is None and "UG" not in e["linetype"] and Lq > 30:
                # an overhead line the map runs on a diagonal stays diagonal into its pole too (Putter B2: the 1/0 A lines
                # crossing at 973381E were squared into L steps 20 to 46 ft off the map)
                o0, o1 = (g_map[0], g_map[1]) if k == 0 else (g_map[-1], g_map[-2])
                m_ = (o1[0] - o0[0], o1[1] - o0[1]); Lm = math.hypot(*m_)
                turn_ = abs((math.degrees(math.atan2(m_[1], m_[0]) - math.atan2(nb[1] - p[1], nb[0] - p[0])) + 180) % 360 - 180)
                if Lm > 15 and min(abs(m_[0]), abs(m_[1])) / Lm >= 0.26 and turn_ <= 8: slight = True
            if abs(nb[0] - p[0]) > 0.3 and abs(nb[1] - p[1]) > 0.3 and math.dist(seq[0], p) > 0.3 and not slight:
                el = (p[0], nb[1]) if entry == "v" or (entry is None and abs(nb[0] - p[0]) < abs(nb[1] - p[1])) else (nb[0], p[1])
                if math.dist(el, nb) > 0.3: seq.insert(1, el)
            seq[0] = p
            g = seq if k == 0 else seq[::-1]
        if all((e["id"], k) in TP for k in (0, -1)) or len(g) > 2: g = clean_run(g)   # QC4 2: no spikes, hooks or slivers (also runs ending on a junction: QC Ash 2 PD 0083)
        for k in (0, -1):                                # a pothead's 5 ft stub survives the cleaning (a tilted pothead
            st_ = STUB.get((e["id"], k)); tp = TP.get((e["id"], k))   # 2.4 ft beside its run: 901643E, 2026-12-17)
            if not st_ or not tp or len(g) < 2: continue
            seq = g if k == 0 else g[::-1]; p0 = seq[0]; Ls = math.hypot(*st_)
            u = (seq[1][0] - p0[0], seq[1][1] - p0[1]); Lu = math.hypot(*u)
            if Lu > 1e-6 and (u[0] * st_[0] + u[1] * st_[1]) / (Lu * Ls) >= 0.995 and Lu >= Ls - 0.5: continue
            pe = (p0[0] + st_[0], p0[1] + st_[1])
            seq = [p0, pe] + [q for q in seq[1:] if math.dist(q, pe) > 0.3 or q is seq[-1]]
            g = seq if k == 0 else seq[::-1]
        CIDX[e["id"]] = len(creates)
        creates.append({"type": "polyline", "layer": layer, "linetype": e["linetype"],
                        "points": [{"x": round(x, 4), "y": round(y, 4)} for x, y in g]})
        DRAWN[e["id"]] = [[round(x, 4), round(y, 4)] for x, y in g]
        Ld = sum(math.dist(u, v) for u, v in zip(g, g[1:]))
        if Ld > e["len_ft"] * 1.3 + 15:                 # a terminal far from where the map put the cable end
            warnings.append(f"{e['id']} {e['a']} -> {e['b']}: drawn {Ld:.0f} ft, map {e['len_ft']:.0f} ft")
        for l in e.get("labels", []):                    # cable size / phase text on top of the line, near its map spot
            q = W(l["at"]); best = None
            for u, v in zip(g, g[1:]):
                L = math.dist(u, v)
                if L < 8: continue
                t = max(0.15, min(0.85, ((q[0] - u[0]) * (v[0] - u[0]) + (q[1] - u[1]) * (v[1] - u[1])) / L / L))
                f = (u[0] + t * (v[0] - u[0]), u[1] + t * (v[1] - u[1])); dd = math.dist(q, f)
                if best is None or dd < best[0]: best = (dd, f, ang(u, v))
            if best:
                r = readable(best[2]); nrm = rot((0, 2.7 + H / 2), r)
                text(l["text"], (best[1][0] + nrm[0], best[1][1] + nrm[1]), r)

    # ------------------------------------------------ a span an in-line arm swallows (QC Ash 2: PD 0083's 13.5 ft arm over
    # a 13.6 ft map span left a 0.3 ft piece): the junction at its far end moves onto the arm end, the piece goes
    for e in E:
        ci = CIDX.get(e["id"])
        if ci is None: continue
        P_ = creates[ci]["points"]
        if len(P_) != 2 or math.dist((P_[0]["x"], P_[0]["y"]), (P_[1]["x"], P_[1]["y"])) >= 1.5: continue
        for jk, ik, tk in (("b", -1, 0), ("a", 0, -1)):
            jn = e[jk]
            if "." in jn or not jn.startswith("J"): continue
            src = (P_[ik]["x"], P_[ik]["y"]); dst = (P_[tk]["x"], P_[tk]["y"])
            for c_ in creates:
                if c_ is creates[ci] or c_.get("type") != "polyline" or len(c_["points"]) < 2: continue   # one emptied before
                for q in (c_["points"][0], c_["points"][-1]):
                    if math.dist((q["x"], q["y"]), src) < 0.05: q["x"], q["y"] = round(dst[0], 4), round(dst[1], 4)
            creates[ci]["points"] = []; break
    for e in E:                                            # drop the emptied pieces
        ci = CIDX.get(e["id"])
        if ci is not None and not creates[ci].get("points") and creates[ci].get("type") == "polyline": creates[ci]["type"] = "dropped"

    # ------------------------------------------------ a line that jogs inside a structure box: the box moves onto the
    # line and the jog moves out under it (Ash 00790 BOX?8: the cable left the box sideways and ran up its edge, G3)
    def box_jogs():
        for pl in [x for x in PLACE if x["block"] == "SGL_BOX" and not x.get("vault") and D.get(x["dev"] or "", {}).get("kind") == "box"]:
            fp = footprint(pl); c0 = ((fp[0] + fp[2]) / 2, (fp[1] + fp[3]) / 2)
            ends = []
            for ci, c_ in enumerate(creates):
                if c_.get("type") != "polyline" or not c_.get("layer", "").startswith("CIRCUIT"): continue
                P_ = c_["points"]
                for ix_ in (0, -1):
                    if math.dist((P_[ix_]["x"], P_[ix_]["y"]), c0) < 0.6: ends.append((ci, ix_))
            if len(ends) != 2: continue
            legs = []
            for ci, ix_ in ends:
                P_ = creates[ci]["points"]; seq = P_ if ix_ == 0 else P_[::-1]
                legs.append((ci, ix_, [(q["x"], q["y"]) for q in seq]))
            for (ci_j, ixj, J_), (ci_s, ixs, S_) in (tuple(legs), tuple(legs[::-1])):
                if len(J_) < 3 or len(S_) < 2: continue
                a_, b_, n_ = J_[0], J_[1], J_[2]                   # J: centre -> short sideways piece -> turn
                side = math.dist(a_, b_)
                vert_s = abs(S_[1][0] - S_[0][0]) < abs(S_[1][1] - S_[0][1])
                jog_h = abs(b_[1] - a_[1]) < 0.2 and abs(n_[0] - b_[0]) < 0.2      # sideways then vertical
                jog_v = abs(b_[0] - a_[0]) < 0.2 and abs(n_[1] - b_[1]) < 0.2
                along = (0.5 < side < 10 and math.dist(S_[1], S_[0]) > side + 0.5 and
                         abs((b_[0] - a_[0]) * (S_[1][0] - S_[0][0]) + (b_[1] - a_[1]) * (S_[1][1] - S_[0][1])) > 0.99 * side * math.dist(S_[1], S_[0]))
                if along and ((b_[0] - a_[0]) * (S_[1][0] - S_[0][0]) + (b_[1] - a_[1]) * (S_[1][1] - S_[0][1])) > 0:
                    # the jog runs along the other leg (Ash X5380414 / pothead PH7): the box moves onto the turn, the other
                    # leg just starts there
                    nc = b_; newJ = [nc] + J_[2:]; newS = [nc] + S_[1:]
                    for ci, ix_, seq in ((ci_j, ixj, newJ), (ci_s, ixs, newS)):
                        pts_ = seq if ix_ == 0 else seq[::-1]
                        creates[ci]["points"] = [{"x": round(q[0], 4), "y": round(q[1], 4)} for q in pts_]
                    move_dev(pl["dev"], b_[0] - a_[0], b_[1] - a_[1]); break
                if not (0.5 < side < 10 and ((vert_s and jog_h) or (not vert_s and jog_v))): continue
                dx, dy = b_[0] - a_[0], b_[1] - a_[1]; nc = b_
                # the other leg: out of the box straight, then the jog, then into the new centre
                hb = (fp[3] - fp[1]) / 2 + 3.0 if vert_s else (fp[2] - fp[0]) / 2 + 3.0
                sgn = 1 if (S_[1][1] - S_[0][1] if vert_s else S_[1][0] - S_[0][0]) > 0 else -1
                o1 = (c0[0], c0[1] + sgn * hb) if vert_s else (c0[0] + sgn * hb, c0[1])
                o2 = (o1[0] + dx, o1[1]) if vert_s else (o1[0], o1[1] + dy)
                newS = [nc, o2, o1] + S_[1:]
                newJ = [nc] + J_[2:]
                for ci, ix_, seq in ((ci_j, ixj, newJ), (ci_s, ixs, newS)):
                    pts_ = seq if ix_ == 0 else seq[::-1]
                    creates[ci]["points"] = [{"x": round(q[0], 4), "y": round(q[1], 4)} for q in pts_]
                move_dev(pl["dev"], dx, dy); break
    box_jogs()

    # a short step just past a structure box on a run through it goes inside the box, which grows to hold both levels 2.5 ft clear
    # (G31; Richman V5565002 / V5524637: the map's line slopes gently through the box to a pothead 4 ft higher, and the
    # squared run stepped 3 ft outside the 8 x 6 box)
    END_EQ = {"SGL_TRAN_BP", "SGL_TRAN_DE", "SGL_TRAN_PM", "SGL_TRAN_PM_1PH_DEDF_NFUSED", "SGL_TRAN_PM_SW_FUSED", "SGL_TRAN", "SGL_SUB_CUST_PP"}
    def box_steps():
        for pl in [x for x in PLACE if x["block"] == "SGL_BOX" and not x.get("vault") and D.get(x["dev"] or "", {}).get("kind") == "box"]:
            fp = footprint(pl); c0 = ((fp[0] + fp[2]) / 2, (fp[1] + fp[3]) / 2)
            for c_ in [c_ for c_ in creates if c_.get("type") == "polyline" and c_.get("layer", "").startswith("CIRCUIT")]:
                P_ = [(q["x"], q["y"]) for q in c_["points"]]
                if any(q.get("bulge") for q in c_["points"]): continue
                ic = next((j for j, q in enumerate(P_) if math.dist(q, c0) < 0.6), None)
                if ic is None: continue
                for dirn in (1, -1):
                    k = ic + dirn
                    if not (0 <= k < len(P_) and 0 <= k + dirn < len(P_)): continue
                    if k + dirn in (0, len(P_) - 1): continue      # the step's far point is a cable end (a terminal): never moves (Raybestos pothead tip)
                    a_, s_ = P_[k], P_[k + dirn]                        # a_: end of the level piece; a_ -> s_: the step
                    for ax in (0, 1):                                  # ax: the run's axis (0 = level, 1 = upright)
                        o = 1 - ax
                        if abs(a_[o] - c0[o]) > 0.3 or abs(s_[ax] - a_[ax]) > 0.2: continue
                        # only where the run carries on square past the step: a step onto a sloped piece stays outside
                        # (Putter B1 V5202157: the run slopes 5 ft over 67 ft on to S5202156)
                        n_ = P_[k + 2 * dirn] if 0 <= k + 2 * dirn < len(P_) else None
                        if n_ is not None and abs(n_[o] - s_[o]) > 0.2: continue
                        # a conduit on to end equipment stays as drawn: the pad / dot moves with its straight conduit
                        # instead (Kevin 2026-12-17, P5742958 beyond X5742957)
                        far_ = P_[-1] if dirn > 0 else P_[0]
                        if any(x_["block"] in END_EQ and math.dist(x_["pos"], far_) < 30 for x_ in PLACE): continue
                        st = abs(s_[o] - a_[o]); edge = (fp[2] - fp[0]) / 2 if ax == 0 else (fp[3] - fp[1]) / 2
                        past = abs(a_[ax] - c0[ax]) - edge
                        if not (0.5 <= st <= 8.0 and 0 < past <= 12.0): continue
                        lo_, hi_ = sorted((a_[o], s_[o]))
                        olo, ohi = (fp[1], fp[3]) if o == 1 else (fp[0], fp[2])     # the box across the run
                        nlo, nhi = min(olo, lo_ - 2.5), max(ohi, hi_ + 2.5)     # 2.5 ft clear of the walls (G3)
                        P2 = [list(q) for q in P_]
                        P2[k][ax] = c0[ax]; P2[k + dirn][ax] = c0[ax]
                        P2 = [tuple(q) for q in P2]; P3 = [P2[0]] + [q for p_, q in zip(P2, P2[1:]) if math.dist(p_, q) > 0.05]
                        c_["points"] = [{"x": round(x, 4), "y": round(y, 4)} for x, y in P3]
                        key = "Distance1" if o == 1 else "Distance2"; pl["dyn"][key] = round(nhi - nlo, 3)
                        e_ = next((e for e in edits if e["ref"].startswith(f"b{pl['cid']}:")), None)
                        if e_ is not None: e_.setdefault("dynamicProperties", {})[key] = pl["dyn"][key]
                        move_dev_block(pl, *((0.0, nlo - olo) if o == 1 else (nlo - olo, 0.0)))
                        warnings.append(f"{pl['dev']}: the step past it moved inside; box {key} {pl['dyn'][key]} ft")
                        break
    box_steps()

    # a cable that turns just past a small box, on a leg from its centre, turns inside it: the box grows on that side to
    # hold the corner 2.5 ft clear (G31; Complex BOX?2: the green cable turns 8 ft off centre inside the map's 19 ft box)
    GROWN = []
    def box_turns():
        for pl in [x for x in PLACE if x["block"] == "SGL_BOX" and not x.get("vault") and D.get(x["dev"] or "", {}).get("kind") == "box"
                   and not D.get(x["dev"], {}).get("pairs")]:
            fp = list(footprint(pl)); c0 = ((fp[0] + fp[2]) / 2, (fp[1] + fp[3]) / 2); grew = False
            dd_ = D[pl["dev"]]; mc_ = W(dd_["pos"]); mh_ = (dd_.get("w", 0) * S / 2, dd_.get("h", 0) * S / 2)   # the map's box
            big_ = min(mh_) * 2 >= 16                          # a box the map draws vault-size (Complex BOX?2 19 ft; Ash V5476300 14 ft stays 8 x 6)
            for c_ in [c_ for c_ in creates if c_.get("type") == "polyline" and c_.get("layer", "").startswith("CIRCUIT")]:
                P_ = [(q["x"], q["y"]) for q in c_["points"]]
                for j in range(len(P_)):
                    if math.dist(P_[j], c0) > 0.6: continue
                    for k in (j - 1, j + 1):
                        if not (0 < k < len(P_) - 1): continue
                        q = P_[k]                              # a corner (not a cable end) one piece from the centre
                        ax = 0 if abs(q[1] - c0[1]) < 0.2 else 1 if abs(q[0] - c0[0]) < 0.2 else None
                        if ax is None: continue
                        lo_, hi_ = (fp[0], fp[2]) if ax == 0 else (fp[1], fp[3])
                        if lo_ <= q[ax] <= hi_ or min(abs(q[ax] - lo_), abs(q[ax] - hi_)) > 12: continue
                        # only what G31 asks for: a corner level with the map box's centre, inside its half-width
                        if ax == 0 and (not big_ or abs(q[1] - mc_[1]) > 1.0 or abs(q[0] - mc_[0]) > mh_[0]): continue
                        # a turn straight under / over the centre, inside the map's box: the box grows upright to hold it
                        # (Roma X5557942: the cable west leaves 3.6 ft under the centre of an 11 ft map box)
                        if ax == 1 and (big_ or abs(q[1] - mc_[1]) > mh_[1] or abs(q[0] - mc_[0]) > 1.0): continue   # small boxes only (Complex BOX?2 sits over BS4066)
                        if q[ax] > hi_: hi_ = q[ax] + 2.5
                        else: lo_ = q[ax] - 2.5
                        if ax == 0: fp[0], fp[2] = lo_, hi_
                        else: fp[1], fp[3] = lo_, hi_
                        grew = True
            if grew:
                old_ll = footprint(pl)[:2]; GROWN.append((pl, dict(pl["dyn"]), tuple(old_ll)))
                pl["dyn"]["Distance2"] = round(fp[2] - fp[0], 3); pl["dyn"]["Distance1"] = round(fp[3] - fp[1], 3)
                e_ = next((e for e in edits if e["ref"].startswith(f"b{pl['cid']}:")), None)
                if e_ is not None: e_.setdefault("dynamicProperties", {}).update({"Distance1": pl["dyn"]["Distance1"], "Distance2": pl["dyn"]["Distance2"]})
                move_dev_block(pl, fp[0] - old_ll[0], fp[1] - old_ll[1])
                warnings.append(f"{pl['dev']}: grew to {pl['dyn']['Distance2']} x {pl['dyn']['Distance1']} ft to hold a turn inside it")
    box_turns()

    # a way cable out of a switch in a vault the neighbour drew turns 3 ft below that vault's floor, as it does under our
    # own vaults (Richman GS4613 way 2 in the Ash sheet's V5476302 turned 0.6 ft under the floor and ran along it; Ash
    # drops it well clear and runs it across and up to the Walnut junction)
    def owned_vault_drops():
        for d in [d for d in D.values() if d["kind"] == "gear_switch" and d["id"] in OWNED and d.get("vault")]:
            vb = next((OWNED[x["id"]] for x in D.values() if x["kind"] == "box" and x.get("label") == d["vault"] and x["id"] in OWNED), None)
            if not vb: continue
            floor = footprint(vb)[1]
            ways = [q for k_, q in WAYPT.items() if k_.split(".")[0] == d["id"]]
            for c_ in [c_ for c_ in creates if c_.get("type") == "polyline" and c_.get("layer", "").startswith("CIRCUIT")]:
                pts = c_["points"]
                for rev in (False, True):
                    seq = pts[::-1] if rev else pts
                    if len(seq) < 4 or not any(math.dist((seq[0]["x"], seq[0]["y"]), w_) < 0.3 for w_ in ways): continue
                    p0, p1, p2, p3 = seq[0], seq[1], seq[2], seq[3]
                    if abs(p1["x"] - p0["x"]) > 0.1 or p1["y"] >= p0["y"] or abs(p2["y"] - p1["y"]) > 0.1: continue   # down, then across
                    if abs(p3["x"] - p2["x"]) > 0.1 or p3["y"] <= p2["y"]: continue                                    # then up again
                    if any(seq[k].get("bulge") for k in (0, 1, 2)): continue
                    if p1["y"] <= floor - 3.0: continue
                    ny = round(floor - 3.0, 4); p1["y"] = ny; p2["y"] = ny
                    warnings.append(f"{d['id']}: way cable dropped to 3 ft below the neighbour's vault floor")
    owned_vault_drops()

    # ------------------------------------------------ end equipment on its conduit (Kevin 2026-12-08)
    # a transformer / customer sub on one cable is not reached through a jog of 15 ft or less: the equipment moves by
    # the jog so the conduit runs straight in (P5319466, B5194230, P5122498)
    ncab_ = collections.Counter(x.split(".")[0] for e_ in E for x in (e_["a"], e_["b"]))
    mains_ = lambda: [(x, footprint(x)) for x in PLACE if x["block"] in set(TERM) | {"SGL_PO_WD_JO_IN", "SGL_PH", "SGL_PH_FUSED", "SGL_TRAN_DE", "SGL_TRAN_PM", "SGL_TRAN_BP", "SGL_SUB_CUST_PP"}]
    for e_ in [x for x in E for _ in range(3)]:             # more than one jog on the way in (P5640161): each goes
        ci = CIDX.get(e_["id"])
        if ci is None or e_["id"] in {x for v_ in INTERNAL.values() for x in v_}: continue
        for k_, n_ in ((0, e_["a"]), (-1, e_["b"])):
            dv = n_.split(".")[0]; dd = D.get(dv)
            if not dd or dd["kind"] not in ("transformer", "cust_sub") or ncab_[dv] != 1 or dd.get("vault"): continue
            pts = [(q["x"], q["y"]) for q in creates[ci]["points"]]
            g_ = pts if k_ == -1 else pts[::-1]                # from the far end to the equipment
            far_k = 0 if k_ == -1 else -1
            best = None
            for i in range(len(g_) - 1):
                a_, b_ = g_[i], g_[i + 1]; L_ = math.dist(a_, b_)
                if L_ > 15 or L_ < 0.05: continue
                if i == 0: continue                                # the far end's own exit stays
                prev_ = g_[i - 1] if i > 0 else None; nxt = g_[i + 2] if i + 2 < len(g_) else None
                perp = lambda p_, q_: abs((q_[0] - p_[0]) * (b_[0] - a_[0]) + (q_[1] - p_[1]) * (b_[1] - a_[1])) < 0.1 * math.dist(p_, q_) * L_
                if (prev_ and perp(prev_, a_)) or (nxt and perp(b_, nxt)):
                    if best is None or L_ < best[0]: best = (L_, i)
            if not best: continue
            i = best[1]; v_ = (g_[i][0] - g_[i + 1][0], g_[i][1] - g_[i + 1][1])
            circ = [x for x in PLACE if x["dev"] == dv and x["block"] == "SGL_SUB_CUST_PP"]   # a 1-phase dot moves like a pad
            if circ and len(g_) >= 3:
                # a circle stays put (Kevin 2026-12-08, P5435982): the last leg comes in level with its centre and ends on
                # the facing edge; a short jog before that leg is taken out by sliding the leg before the jog across
                fc = footprint(circ[0]); cc = ((fc[0] + fc[2]) / 2, (fc[1] + fc[3]) / 2); rr_ = min(fc[2] - fc[0], fc[3] - fc[1]) / 2
                a2, a1 = g_[-2], g_[-1]; Lp = math.dist(a2, a1) or 1; up_ = ((a1[0] - a2[0]) / Lp, (a1[1] - a2[1]) / Lp)
                off = (cc[0] - a1[0]) * -up_[1] + (cc[1] - a1[1]) * up_[0]; nv_ = (-up_[1] * off, up_[0] * off)
                g2 = list(g_)
                if len(g2) >= 3 and len(g2) - 2 > 0: g2[-2] = (a2[0] + nv_[0], a2[1] + nv_[1])
                g2[-1] = (cc[0] - up_[0] * rr_, cc[1] - up_[1] * rr_)
                for _ in range(3):                             # Z-jogs before the last leg
                    g2 = clean_run(g2); done_ = True
                    for j in range(1, len(g2) - 2):
                        L_ = math.dist(g2[j], g2[j + 1])
                        if L_ > 15 or j - 1 < 1: continue
                        vj = (g2[j + 1][0] - g2[j][0], g2[j + 1][1] - g2[j][1])
                        g2[j - 1] = (g2[j - 1][0] + vj[0], g2[j - 1][1] + vj[1]); g2[j] = (g2[j][0] + vj[0], g2[j][1] + vj[1]); done_ = False; break
                    if done_: break
                for eid2, k2, tn2 in at.get(dv, []): TP[(eid2, k2)] = (g2[-1], None)
                g2 = g2 if k_ == -1 else g2[::-1]
                creates[ci]["points"] = [{"x": round(x, 4), "y": round(y, 4)} for x, y in g2]
                continue
            me = [x for x in PLACE if x["dev"] == dv]
            clash = any(box_overlap((f0[0] + v_[0] + 0.3, f0[1] + v_[1] + 0.3, f0[2] + v_[0] - 0.3, f0[3] + v_[1] - 0.3), (f1[0] + 0.3, f1[1] + 0.3, f1[2] - 0.3, f1[3] - 0.3))
                        for x in me for f0 in [footprint(x)] for o, f1 in mains_() if o["dev"] != dv)
            if clash: warnings.append(f"{dd.get('label') or dv}: moving it onto its conduit would hit another block"); continue
            g2 = g_[:i + 1] + [(q[0] + v_[0], q[1] + v_[1]) for q in g_[i + 2:]]
            move_dev(dv, *v_)
            g2 = clean_run(g2); g2 = g2 if k_ == -1 else g2[::-1]
            creates[ci]["points"] = [{"x": round(x, 4), "y": round(y, 4)} for x, y in g2]

    # ------------------------------------------------ a branch never runs on top of another cable (QC5)
    # where a run's end piece lies along another cable into their shared point, the run arrives along its own line
    def segs_pts(i): return [(creates[i]["points"][j]["x"], creates[i]["points"][j]["y"]) for j in range(len(creates[i]["points"]))]
    cab_all = [i for i, c_ in enumerate(creates) if c_.get("type") == "polyline" and c_.get("layer", "").startswith("CIRCUIT")]
    for _ in range(3):
        moved_any = False
        for i in cab_all:
            g_ = segs_pts(i)
            if len(g_) < 3: continue
            for at_end in (False, True):
                pe, pn = (g_[-1], g_[-2]) if at_end else (g_[0], g_[1])
                L_ = math.dist(pe, pn)
                # a long leg into a plain junction keeps its corner (Roma C48: 62 ft into J9 was slid and lost it); into a
                # device's terminal it still slides (Complex: 40 ft into BOX?2)
                en_ = next((e_[("b" if at_end else "a")] for e_ in E if CIDX.get(e_["id"]) == i), "")
                if L_ < 0.5 or (L_ > 25 and "." not in str(en_)): continue
                u_ = ((pn[0] - pe[0]) / L_, (pn[1] - pe[1]) / L_); lies = False
                for j in cab_all:
                    if j == i: continue
                    h_ = segs_pts(j)
                    for a_, b_ in zip(h_, h_[1:]):
                        M = math.dist(a_, b_)
                        if M < 0.5: continue
                        w_ = ((b_[0] - a_[0]) / M, (b_[1] - a_[1]) / M)
                        if abs(u_[0] * w_[0] + u_[1] * w_[1]) < 0.999 or abs((pe[0] - a_[0]) * w_[1] - (pe[1] - a_[1]) * w_[0]) > 0.3: continue
                        s0 = sorted([(a_[0] - pe[0]) * u_[0] + (a_[1] - pe[1]) * u_[1], (b_[0] - pe[0]) * u_[0] + (b_[1] - pe[1]) * u_[1]])
                        if min(L_, s0[1]) - max(0.0, s0[0]) > 1.0: lies = True; break
                    if lies: break
                if lies:
                    g2 = slide_end(g_, at_end)
                    creates[i]["points"] = [{"x": round(x, 4), "y": round(y, 4)} for x, y in clean_run(g2)]
                    moved_any = True; break
        if not moved_any: break

    # ------------------------------------------------ a run on a neighbour's route keeps 7 ft off its cable (rules §5)
    # Two circuits on one route are drawn 7.0 ft apart (Ash measured). The neighbour is already drawn, so ours moves:
    # the stretch along the neighbour's cable (3 ft past each end) steps out square; where the stretch reaches one of
    # our corners that corner moves instead. A cable end on a terminal never moves. A neighbour's cable that falls
    # between two of our lines: the pair moves together, in order and keeping its spacing, to the side away from where
    # the neighbour's cable goes on (Kevin 2026-12-18, Richman's two 6.6KV SL CONTROL lines on Euclid: Ash's 2.4KV SL
    # comes in along Valencia from the east and runs 7 ft east of the pair, as Ash drew it). A single line keeps its own
    # side; lying exactly on the neighbour, it goes to the side where the rest of our cables are.
    SEP = 7.0
    NBP = [[(p_[0], p_[1]) for p_ in nc] for nc in NB_CAB]
    NBS = [(nc[j][:2], nc[j + 1][:2], pi_) for pi_, nc in enumerate(NB_CAB) for j in range(len(nc) - 1)
           if not nc[j][2] and math.dist(nc[j][:2], nc[j + 1][:2]) > 1.0]
    OURS = lambda: [i for i, c_ in enumerate(creates) if c_.get("type") == "polyline" and c_.get("layer", "").startswith("CIRCUIT")]
    def _pts(i_): return [(q["x"], q["y"]) for q in creates[i_]["points"]], [q.get("bulge") for q in creates[i_]["points"]]
    def _ours_near(m_, i_skip, R_=40.0):
        return [q for i2 in OURS() if i2 != i_skip for q in _pts(i2)[0] if math.dist(q, m_) < R_]
    def _stretch(i_, k_, p_, q_):
        """the part of our segment k_ alongside the neighbour piece p_-q_ (3 ft past each end): (s0, s1, a, u) or None"""
        P_, B_ = _pts(i_)
        if B_[k_]: return None
        a_, b_ = P_[k_], P_[k_ + 1]; L_ = math.dist(a_, b_)
        if L_ < 15: return None
        u_ = ((b_[0] - a_[0]) / L_, (b_[1] - a_[1]) / L_)
        sp = sorted(((x[0] - a_[0]) * u_[0] + (x[1] - a_[1]) * u_[1]) for x in (p_, q_))
        s0, s1 = max(0.0, sp[0] - 3.0), min(L_, sp[1] + 3.0)
        at_nbp = lambda z: any(math.dist(z, q) < 0.5 for q in NB_POLE_PTS + list(OUR_POLES))   # a pole on the shared route moves with it
        # a shared route, not a short stretch by a crossing (Royer's 35 / 83 ft beside Ash's corners near (830, 26000) were
        # triaged as they are, 2026-12-17); a route broken at poles the neighbour drew counts whole (linking: Hunt beside
        # Richman on 85574E - 4403252E)
        if s1 - s0 < 100 and not (s1 - s0 >= 15 and (at_nbp(a_) or at_nbp(b_)) and SHARED.get(pi_cur[0], 0) >= 100): return None
        if (k_ == 0 and s0 < 10 and not at_nbp(a_)) or (k_ + 1 == len(P_) - 1 and s1 > L_ - 10 and not at_nbp(b_)): return None     # near a terminal end
        return s0, s1, a_, u_, L_
    def _shift(i_, k_, st_, disp):
        """move the stretch st_ of segment k_ by the vector disp, stepping out square at its ends"""
        P_, B_ = _pts(i_); s0, s1, a_, u_, L_ = st_; b_ = P_[k_ + 1]
        head, tail = s0 < 3.0, s1 > L_ - 3.0
        nbp_ = lambda z: any(math.dist(z, q) < 0.5 for q in NB_POLE_PTS + list(OUR_POLES))
        if (head and k_ == 0 and not nbp_(a_)) or (tail and k_ + 1 == len(P_) - 1 and not nbp_(b_)): return False   # a terminal end stays put
                                                                                     # (not at a pole the neighbour drew)
        sh = lambda pt: (pt[0] + disp[0], pt[1] + disp[1]); at = lambda s__: (a_[0] + u_[0] * s__, a_[1] + u_[1] * s__)
        mid = [sh(a_) if head else sh(at(s0)), sh(b_) if tail else sh(at(s1))]
        new = P_[:k_] + ([] if head else [a_, at(s0)]) + mid + ([] if tail else [at(s1), b_]) + P_[k_ + 2:]
        m_n = len(new) - len(P_[:k_]) - len(P_[k_ + 2:])
        nb = B_[:k_] + [None] * (m_n - 1) + [B_[k_ + 1]] + B_[k_ + 2:]   # the point replacing b_ keeps its bulge
        creates[i_]["points"] = [dict({"x": round(x, 4), "y": round(y, 4)}, **({"bulge": bb} if bb else {})) for (x, y), bb in zip(new, nb)]
        # one of our poles at a moved end goes with the line, once, and every other cable of ours ending there follows it
        for z_, moved_ in ((a_, head), (b_, tail)):
            q_ = next((q for q in OUR_POLES if math.dist(q, z_) < 0.5), None)
            if not moved_ or q_ is None or q_ in POLE_MOVED: continue
            POLE_MOVED[q_] = disp; move_dev_block(OUR_POLES[q_], *disp)
            for i2 in OURS():
                if i2 == i_: continue
                pts2 = creates[i2]["points"]
                for qq in (pts2[0], pts2[-1]):
                    if math.dist((qq["x"], qq["y"]), q_) < 0.5: qq["x"], qq["y"] = round(qq["x"] + disp[0], 4), round(qq["y"] + disp[1], 4)
        warnings.append(f"{creates[i_].get('linetype')} run moved {math.hypot(*disp):.1f} ft off the neighbour's cable along it ({s1 - s0:.0f} ft)")
        return True
    OUR_POLES = {tuple(x["pos"]): x for x in PLACE if x["block"] == "SGL_PO_WD_JO_IN" and D.get(x["dev"] or "", {}).get("kind") == "pole"} if NB_CAB else {}
    POLE_MOVED = {}
    SHARED, pi_cur = collections.Counter(), [None]       # ft of our cables lying along each neighbour cable (within SEP)
    for i in OURS():
        P_, B_ = _pts(i)
        for k in range(len(P_) - 1):
            a_, b_ = P_[k], P_[k + 1]; L0 = math.dist(a_, b_)
            if B_[k] or L0 < 1: continue
            for p_, q_, pi_ in NBS:
                M_ = math.dist(p_, q_); w_ = ((q_[0] - p_[0]) / M_, (q_[1] - p_[1]) / M_); Nn = (-w_[1], w_[0])
                if abs(((b_[0] - a_[0]) * w_[0] + (b_[1] - a_[1]) * w_[1]) / L0) < 0.995: continue
                if max(abs((z[0] - p_[0]) * Nn[0] + (z[1] - p_[1]) * Nn[1]) for z in (a_, b_)) >= SEP - 0.5: continue
                sp = sorted(((z[0] - p_[0]) * w_[0] + (z[1] - p_[1]) * w_[1]) for z in (a_, b_))
                SHARED[pi_] += max(0.0, min(sp[1], M_) - max(sp[0], 0.0))
    for _ in range(12) if NBS else []:
        moved = False
        for i in OURS():
            P_, B_ = _pts(i)
            for k in range(len(P_) - 1):
                for p_, q_, pi_ in NBS:
                    M_ = math.dist(p_, q_); w_ = ((q_[0] - p_[0]) / M_, (q_[1] - p_[1]) / M_); Nn = (-w_[1], w_[0])
                    a_, b_ = P_[k], P_[k + 1]; L0 = math.dist(a_, b_)
                    if L0 < 15 or abs(((b_[0] - a_[0]) * w_[0] + (b_[1] - a_[1]) * w_[1]) / L0) < 0.995: continue
                    pi_cur[0] = pi_; st = _stretch(i, k, p_, q_)
                    if not st: continue
                    off = lambda pt: (pt[0] - p_[0]) * Nn[0] + (pt[1] - p_[1]) * Nn[1]   # across the neighbour's cable
                    st_end = lambda s__: (st[2][0] + st[3][0] * st[0 if s__ == 0 else 1], st[2][1] + st[3][1] * st[0 if s__ == 0 else 1])
                    o0, o1 = off(st_end(0)), off(st_end(1))
                    if min(abs(o0), abs(o1)) >= SEP - 0.5 or o0 * o1 < -0.25: continue
                    on = o0 if abs(o0) < abs(o1) else o1
                    # a partner: another of our lines along the same stretch, on the neighbour's other side
                    best = None
                    for j in OURS():
                        Q_, C_ = _pts(j)
                        for m in range(len(Q_) - 1):
                            if (j, m) == (i, k) or C_[m]: continue
                            c_, d_ = Q_[m], Q_[m + 1]; Lm = math.dist(c_, d_)
                            if Lm < 15 or abs(((d_[0] - c_[0]) * w_[0] + (d_[1] - c_[1]) * w_[1]) / Lm) < 0.995: continue
                            om = off(((c_[0] + d_[0]) / 2, (c_[1] + d_[1]) / 2))
                            if om * on >= 0 or abs(om) >= SEP + 12: continue
                            sp_ = sorted(((x[0] - p_[0]) * w_[0] + (x[1] - p_[1]) * w_[1]) for x in (c_, d_))
                            if min(sp_[1], M_) - max(sp_[0], 0.0) < 60: continue
                            pi_cur[0] = pi_; stm = _stretch(j, m, p_, q_)
                            if stm and (best is None or abs(om) < abs(best[2])): best = (j, m, om, stm)
                    if best:
                        # where the neighbour's cable goes on: 20 ft along its pieces before p_ and after q_
                        NP_ = NBP[pi_]; ip_ = min(range(len(NP_)), key=lambda z: math.dist(NP_[z], p_)); iq_ = min(range(len(NP_)), key=lambda z: math.dist(NP_[z], q_))
                        cont = []
                        for e0_, nx_ in ((ip_, ip_ - 1 if ip_ < iq_ else ip_ + 1), (iq_, iq_ + 1 if iq_ > ip_ else iq_ - 1)):
                            if 0 <= nx_ < len(NP_):
                                g0, g1 = NP_[e0_], NP_[nx_]; Lg = math.dist(g0, g1) or 1
                                cont.append((g0[0] + (g1[0] - g0[0]) * min(1, 20 / Lg), g0[1] + (g1[1] - g0[1]) * min(1, 20 / Lg)))
                        ms = sum(off(x) for x in cont) / len(cont) if cont else 0.0
                        if abs(ms) > 1: sg = -1 if ms > 0 else 1
                        else:
                            m_ = st_end(0); sides = [off(x) - off(m_) for x in _ours_near(m_, i)]
                            sg = -1 if sum(1 for v in sides if v < -1) > sum(1 for v in sides if v > 1) else 1
                        sp = abs(on - best[2])
                        tgt = lambda o_: sg * SEP if (o_ > 0) != (sg > 0) else sg * (SEP + sp)   # order and spacing kept
                        j, m, om, stm = best
                        ext = lambda a__, b__, t_: (min(a__, b__) if t_ > 0 else max(a__, b__))
                        oj0, oj1 = off((stm[2][0] + stm[3][0] * stm[0], stm[2][1] + stm[3][1] * stm[0])), off((stm[2][0] + stm[3][0] * stm[1], stm[2][1] + stm[3][1] * stm[1]))
                        dl_i = tgt(on) - ext(o0, o1, tgt(on)); dl_j = tgt(om) - ext(oj0, oj1, tgt(om))
                        jobs_ = sorted([(i, k, st, dl_i), (j, m, stm, dl_j)], key=lambda x: (x[0], -x[1]))   # later index first on one run
                        if j == i: jobs_ = sorted(jobs_, key=lambda x: -x[1])
                        for ii, kk, ss, dd in jobs_: _shift(ii, kk, ss, (Nn[0] * dd, Nn[1] * dd))
                    else:
                        if abs(on) > 0.5: sg = 1 if on > 0 else -1
                        else:
                            m_ = st_end(0); sides = [off(x) - off(m_) for x in _ours_near(m_, i)]
                            sg = -1 if sum(1 for v in sides if v < -1) > sum(1 for v in sides if v > 1) else 1
                        dl = sg * SEP - (min(o0, o1) if sg > 0 else max(o0, o1))
                        # the side clear of the neighbour's blocks wins (Hunt beside Richman: PD 6397's circle hangs under the line)
                        def hits_nb(dl_):                      # the neighbour's blocks on that side of its whole cable, 15 ft out
                            NP_ = NBP[pi_]; sd_ = 1 if dl_ > 0 else -1; n_ = 0
                            for x_ in NB_PL:
                                if not x_["block"].startswith(("SGL_PO_SW", "SGL_PH", "SGL_BOX", "SGL_SW_", "SGL_TRAN", "SGL_PMH")): continue
                                fp_ = footprint(x_); cx_ = ((fp_[0] + fp_[2]) / 2, (fp_[1] + fp_[3]) / 2)
                                for g0, g1 in zip(NP_, NP_[1:]):
                                    Lg = math.dist(g0, g1)
                                    if Lg < 1: continue
                                    ug = ((g1[0] - g0[0]) / Lg, (g1[1] - g0[1]) / Lg); t_ = (cx_[0] - g0[0]) * ug[0] + (cx_[1] - g0[1]) * ug[1]
                                    o_ = (cx_[0] - g0[0]) * Nn[0] + (cx_[1] - g0[1]) * Nn[1]
                                    if -3 <= t_ <= Lg + 3 and 1.0 < o_ * sd_ < 15: n_ += 1; break
                            return n_
                        dl2 = -sg * SEP - (min(o0, o1) if -sg > 0 else max(o0, o1))
                        if hits_nb(dl) > hits_nb(dl2): dl = dl2
                        if not _shift(i, k, st, (Nn[0] * dl, Nn[1] * dl)): continue
                    moved = True; break
                if moved: break
            if moved: break
        if not moved: break

    # ------------------------------------------------ bends: the map's rounded UG corners drawn as arcs
    for eid, bl in BENDS.items():
        ci = CIDX.get(eid)
        if ci is None: continue
        for V, r_ in bl:
            pts = creates[ci]["points"]
            ks = [k for k in range(1, len(pts) - 1) if not pts[k].get("bulge") and not pts[k - 1].get("bulge")]
            k = min(ks, key=lambda k: math.dist((pts[k]["x"], pts[k]["y"]), V), default=None)
            if k is None or math.dist((pts[k]["x"], pts[k]["y"]), V) > 10:
                issues.append(f"{eid}: the map bends at ({V[0]:.0f},{V[1]:.0f}) but the drawn run has no corner there"); continue
            creates[ci]["points"] = fillet(pts, k, r_)

    # ------------------------------------------------ fuses on a cable: onto the drawn cable (corner first, 8 ft)
    for ix in SNAP:
        pl = PLACE[ix]; z = tuple(pl["pos"]); best = None
        if ix in CORNERF and CORNERF[ix][0] in CIDX:          # the map's corner of its way's cable, counted from the way
            eid_, from_a, nth = CORNERF[ix]
            pts = [(p_["x"], p_["y"]) for p_ in creates[CIDX[eid_]]["points"]]
            cs = corners(pts if from_a else pts[::-1])
            if 0 <= nth < len(cs): best = (0, 0.0, cs[nth])
            else: issues.append(f"{pl['dev']}: the map hangs it on corner {nth + 1} of {eid_}, drawn with {len(cs)} corners")
        for c_ in (creates if best is None else []):
            if c_.get("type") != "polyline" or not c_.get("layer", "").startswith("CIRCUIT"): continue
            pts = [(p_["x"], p_["y"]) for p_ in c_["points"]]
            for q in pts[1:-1]:                                # a corner within 8 ft wins (the map hangs it there)
                if math.dist(q, z) <= 8 and (best is None or best[0] > 0 or math.dist(q, z) < best[1]): best = (0, math.dist(q, z), q)
            for a_, b_ in zip(pts, pts[1:]):
                dx, dy = b_[0] - a_[0], b_[1] - a_[1]; L2 = dx * dx + dy * dy
                t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((z[0] - a_[0]) * dx + (z[1] - a_[1]) * dy) / L2))
                f_ = (a_[0] + t * dx, a_[1] + t * dy)
                if math.dist(f_, z) <= 8 and (best is None or (best[0] == 1 and math.dist(f_, z) < best[1])): best = (1, math.dist(f_, z), f_)
        if not best: issues.append(f"{pl['dev']}: fuse with no drawn cable within 8 ft"); continue
        q = best[2]; dx, dy = q[0] - z[0], q[1] - z[1]
        pl["pos"] = [round(q[0], 3), round(q[1], 3)]; copies[pl["cid"]]["dx"] = round(copies[pl["cid"]]["dx"] + dx, 4); copies[pl["cid"]]["dy"] = round(copies[pl["cid"]]["dy"] + dy, 4)
        # the fuse never lies along a cable leaving the point it hangs from: point it the square way that clears every
        # leg there, the map's own side first (Complex FUSE2 hangs below a corner whose legs run up and right)
        legs_ = []
        for c_ in creates:
            if c_.get("type") != "polyline" or not c_.get("layer", "").startswith("CIRCUIT"): continue
            P2 = [(p_["x"], p_["y"]) for p_ in c_["points"]]
            for k2, w2 in enumerate(P2):
                if math.dist(w2, q) < 0.3:
                    for k3 in (k2 - 1, k2 + 1):
                        if 0 <= k3 < len(P2) and math.dist(P2[k3], q) > 0.3: legs_.append(math.degrees(math.atan2(P2[k3][1] - q[1], P2[k3][0] - q[0])))
            for a_, b_ in zip(P2, P2[1:]):                      # passing straight through q
                if min(math.dist(a_, q), math.dist(b_, q)) > 0.3 and abs((b_[0] - a_[0]) * (q[1] - a_[1]) - (b_[1] - a_[1]) * (q[0] - a_[0])) / (math.dist(a_, b_) or 1) < 0.3 \
                   and min(a_[0], b_[0]) - 0.3 <= q[0] <= max(a_[0], b_[0]) + 0.3 and min(a_[1], b_[1]) - 0.3 <= q[1] <= max(a_[1], b_[1]) + 0.3:
                    legs_ += [math.degrees(math.atan2(b_[1] - a_[1], b_[0] - a_[0])), math.degrees(math.atan2(a_[1] - b_[1], a_[0] - b_[0]))]
        ang_ = lambda u, v: abs((u - v + 180) % 360 - 180)
        r0 = pl.get("rot") or 0.0
        if legs_ and min(ang_(r0, l_) for l_ in legs_) < 30:
            side_ = math.degrees(math.atan2(z[1] - q[1], z[0] - q[0])) if math.dist(z, q) > 0.3 else r0   # where the map has it
            opts = sorted([r_ for r_ in (0.0, 90.0, 180.0, 270.0) if min(ang_(r_, l_) for l_ in legs_) >= 45], key=lambda r_: ang_(r_, side_))
            if opts:
                pl["rot"] = opts[0]
                e_ = next((e for e in edits if e["ref"].startswith(f"b{pl['cid']}:")), None)
                if e_ is None: e_ = {"ref": f"b{pl['cid']}:{pl['template']}"}; edits.append(e_)
                e_["rotationDeg"] = round(opts[0] % 360, 4)
        for t in texts:
            if t["dev"] == pl["dev"]: t["pos"] = (t["pos"][0] + dx, t["pos"][1] + dy)

    # ------------------------------------------------ TAPs: the X's crossing point on the conduit (Kevin 2026-12-08)
    for ix in TAPS:
        pl = PLACE[ix]; dd = D.get(pl["dev"], {}); z = attach_point(pl); best = None
        ids = [CIDX[dd["on_edge"]]] if dd.get("on_edge") in CIDX else [i for i, c_ in enumerate(creates) if c_.get("type") == "polyline" and c_.get("layer", "").startswith("CIRCUIT")]
        for ci in ids:
            pts = [(q["x"], q["y"]) for q in creates[ci]["points"]]
            for a_, b_ in zip(pts, pts[1:]):
                dx, dy = b_[0] - a_[0], b_[1] - a_[1]; L2 = dx * dx + dy * dy
                if L2 < 1e-9: continue
                t = max(0.0, min(1.0, ((z[0] - a_[0]) * dx + (z[1] - a_[1]) * dy) / L2)); f_ = (a_[0] + t * dx, a_[1] + t * dy)
                if best is None or math.dist(f_, z) < best[0]: best = (math.dist(f_, z), f_, math.degrees(math.atan2(dy, dx)))
        if not best: issues.append(f"{pl['dev']}: TAP with no conduit"); continue
        # rotation = the run's own angle: the TAP block carries the map's slant (Kevin's close-up 2026-12-17: Ash ~0 on a
        # level run matches the map's slash; run + 60 leaned it the wrong way)
        r_ = best[2] % 180; av = rot(ATTACH["TAP"], r_); pos_ = (best[1][0] - av[0], best[1][1] - av[1])
        cr = creates[pl["create"]]; cr["position"] = {"x": round(pos_[0], 4), "y": round(pos_[1], 4)}; cr["rotationDeg"] = round(r_, 4)
        pl["pos"] = [round(pos_[0], 3), round(pos_[1], 3)]; pl["rot"] = round(r_, 3)

    # ------------------------------------------------ vaults: one box round everything a vault holds (QC4 3)
    # its switches and bars, the fuses / grounds / elbows / transformers hung on their ways, their labels, and the
    # cables that run between its own ways; 2 ft to spare; the V# above the box
    CUR[0] = None
    for v in sorted(set(VMEM) | set(VAULT)):
        mem = set(VMEM[v]); hung = {x["id"] for x in D.values() if (x.get("on") or "").split(".")[0] in mem and x["kind"] != "tie"}
        P_ = list(VAULT.get(v, []))
        for pl in PLACE:
            if pl["dev"] in mem | hung and pl["block"] != "SGL_BOX":
                fp = footprint(pl); P_ += [(fp[0], fp[1]), (fp[2], fp[3])]
        for t in texts:
            if t["dev"] in mem | hung:
                w_ = CW * len(t["text"]); P_ += [tuple(t["pos"]), (t["pos"][0] + w_, t["pos"][1] + H)]
        for eid in INTERNAL.get(v, []): P_ += [tuple(q) for q in DRAWN[eid]]
        if not P_: continue
        cx0, cy0, cx1, cy1 = min(q[0] for q in P_), min(q[1] for q in P_), max(q[0] for q in P_), max(q[1] for q in P_)
        x0, y0, x1, y1 = cx0 - 2.5, cy0 - 2.5, cx1 + 2.5, cy1 + 2.5          # 2.5 ft: over the 2 ft edge rule
        # a cable along the box is moved off it into a lane (next pass), not taken into the box
        bw, bh = x1 - x0, y1 - y0
        CUR[0] = sorted(mem)[0]
        for m_ in sorted(mem)[1:]: DEVB[m_].append("SGL_BOX")
        ins("SGL_BOX", (x0 + 10, y0 + 7.2), dyn={"Distance1": round(bh, 3), "Distance2": round(bw, 3)})
        PLACE[-1]["vault"] = v
        text(v, ((x0 + x1) / 2, y1 + 1.0 + H / 2))
    CUR[0] = None

    # ------------------------------------------------ a cable along a box keeps 3 ft off it, in its own lane (QC5 8)
    # the run's piece beside the box slides out to 3 / 6 / 9 ft, when the pieces either side are square to it
    internal_ids = {CIDX[e_] for v_ in INTERNAL for e_ in INTERNAL[v_] if e_ in CIDX}
    for pl in [x for x in PLACE if x["block"] == "SGL_BOX"]:
        fp = footprint(pl); lanes_used = collections.defaultdict(int)
        for ci_, c_ in enumerate(creates):
            if c_.get("type") != "polyline" or not c_.get("layer", "").startswith("CIRCUIT") or ci_ in internal_ids: continue
            pts = c_["points"]
            for k in range(1, len(pts) - 2):
                A, B = (pts[k]["x"], pts[k]["y"]), (pts[k + 1]["x"], pts[k + 1]["y"])
                if pts[k - 1].get("bulge") or pts[k].get("bulge") or pts[k + 1].get("bulge"): continue
                P0, P3 = (pts[k - 1]["x"], pts[k - 1]["y"]), (pts[k + 2]["x"], pts[k + 2]["y"])
                for ax_ in (1, 0):                             # 1: a horizontal piece (y slides), 0: vertical (x slides)
                    o = 1 - ax_
                    if abs(A[ax_] - B[ax_]) > 0.05: continue
                    lo, hi = (fp[0], fp[2]) if ax_ == 1 else (fp[1], fp[3])
                    if min(max(A[o], B[o]), hi) - max(min(A[o], B[o]), lo) <= 3: continue
                    e0, e1 = (fp[1], fp[3]) if ax_ == 1 else (fp[0], fp[2])
                    side = -1 if abs(A[ax_] - e0) < 2.0 else 1 if abs(A[ax_] - e1) < 2.0 else 0
                    if not side: continue
                    sq = lambda U, V: abs(U[o] - V[o]) <= 0.06 * abs(U[ax_] - V[ax_])      # square to it (within ~3 deg)
                    if abs(P0[ax_] - A[ax_]) < 0.5 or abs(P3[ax_] - B[ax_]) < 0.5 or not sq(P0, A) or not sq(P3, B):
                        continue                               # not a slidable piece: the guard reports it
                    lanes_used[side] += 1
                    target = (e0 - 3.0 * lanes_used[side]) if side < 0 else (e1 + 3.0 * lanes_used[side])
                    for kk in (k, k + 1): pts[kk]["y" if ax_ == 1 else "x"] = round(target, 4)

    box_jogs()                                           # again, after the passes that slide run ends

    # ------------------------------------------------ a cable crosses a tie arrow on its line, never its head
    # (Kevin 2026-12-08: the 350 CLP hops at OS2899 sat on the arrowheads). The arrow slides on along its own axis and
    # the line leading into it grows with it, until every crossing is ARR_CROSS_MAX or less from the insertion.
    for _ in range(6):
        moved = False
        for pl in [x for x in PLACE if x["block"] == "SGL_SYM_ARR_DC"]:
            u_ = rot((1.0, 0.0), pl["rot"]); o_ = tuple(pl["pos"])
            far = (o_[0] + u_[0] * (ARR_LEN + 2.0), o_[1] + u_[1] * (ARR_LEN + 2.0))
            worst = 0.0
            for c_ in creates:
                if c_.get("type") != "polyline" or not c_.get("layer", "").startswith("CIRCUIT"): continue
                pts = [(p_["x"], p_["y"]) for p_ in c_["points"]]
                if any(math.dist(q_, o_) < 0.1 for q_ in (pts[0], pts[-1])): continue      # the line leading in
                for a_, b_ in zip(pts, pts[1:]):
                    x_ = crosses_interior(a_, b_, o_, far, 0.0)
                    if x_: worst = max(worst, (x_[0] - o_[0]) * u_[0] + (x_[1] - o_[1]) * u_[1])
            if worst <= ARR_CROSS_MAX: continue
            sh = worst - ARR_CROSS_MAX + 0.5; dx, dy = u_[0] * sh, u_[1] * sh
            for c_ in creates:                                 # the line leading in: its end follows the arrow
                if c_.get("type") != "polyline" or not c_.get("layer", "").startswith("CIRCUIT"): continue
                P_ = c_["points"]
                for ix_ in (0, -1):
                    if math.dist((P_[ix_]["x"], P_[ix_]["y"]), o_) < 0.1:
                        nb = P_[1 if ix_ == 0 else -2]; v_ = (o_[0] - nb["x"], o_[1] - nb["y"])
                        if abs(v_[0] * u_[1] - v_[1] * u_[0]) < 1e-3 * max(1.0, math.hypot(*v_)):
                            P_[ix_]["x"] = round(P_[ix_]["x"] + dx, 4); P_[ix_]["y"] = round(P_[ix_]["y"] + dy, 4)
                        else:
                            nv = {"x": round(o_[0] + dx, 4), "y": round(o_[1] + dy, 4)}
                            if ix_ == 0: P_.insert(0, nv)
                            else: P_.append(nv)
            CUR_ = pl["dev"]; move_dev(CUR_, dx, dy); moved = True
        if not moved: break

    # ------------------------------------------------ a PD / PS circle sits clear of every line (QC Ash 1: PD 0087 on
    # the 2.4KV SL, PD 0021 on both runs): further out on its side, else the other side, within G18's 16 ft
    segs_c = [((a_["x"], a_["y"]), (b_["x"], b_["y"])) for c_ in creates if c_.get("type") == "polyline" and c_.get("layer", "").startswith("CIRCUIT")
              for a_, b_ in zip(c_["points"], c_["points"][1:])]
    for pl in [x for x in PLACE if x["block"] == "SGL_PO_SW"]:
        sw = next((x for x in PLACE if x["dev"] == pl["dev"] and x["block"] in ("SGL_SW_CL_POLE", "SGL_SW_PO_OPEN")), None)
        if not sw: continue
        ny_ = 11.521 if (pl["dyn"].get("Position1 Y") or -11.521) > 0 else -11.521
        num_ = pl["attrs"].get("POLE_NUMBER") or ""
        def hits(pos):
            q = dict(pl, pos=list(pos)); fp = footprint(q); inner = (fp[0] + 0.5, fp[1] + 0.5, fp[2] - 0.5, fp[3] - 0.5)
            boxes = [inner]
            if num_:                                       # the pole number printed with it is part of it (QC Ash 2)
                w_ = CW * len(num_) / 2; boxes.append((pos[0] - w_ - 0.25, pos[1] + ny_ - 1.85, pos[0] + w_ + 0.25, pos[1] + ny_ + 1.85))
            return any(box_overlap(poly_box([a_, b_]), bx) and poly_hits_box([a_, b_], bx) for a_, b_ in segs_c for bx in boxes)
        if not hits(pl["pos"]): continue
        nv = (pl["pos"][0] - sw["pos"][0], pl["pos"][1] - sw["pos"][1]); L0 = math.hypot(*nv) or 1; nv = (nv[0] / L0, nv[1] / L0)
        # out on its own (the map's) side, past whatever line is in the way: never flipped (QC Ash 2: PD 0083)
        spot = next(((sw["pos"][0] + nv[0] * dd, sw["pos"][1] + nv[1] * dd) for dd in [13.0 + 1.5 * k_ for k_ in range(16)]
                     if not hits((sw["pos"][0] + nv[0] * dd, sw["pos"][1] + nv[1] * dd))), None)
        if spot: move_dev_block(pl, spot[0] - pl["pos"][0], spot[1] - pl["pos"][1])
        else: warnings.append(f"{pl['dev']}: no clear spot for its circle")

    # ------------------------------------------------ a cable crossing another right at its terminal slides clear: the
    # hop needs half its width plus 2 ft of straight line off the terminal (Royer: the 1000 CLP crossed on 1748173E's tip)
    def cabs_():
        return [c_ for c_ in creates if c_.get("type") == "polyline" and c_.get("layer", "").startswith("CIRCUIT")]
    for c_ in cabs_():
        P_ = c_["points"]
        for i in range(1, len(P_) - 2):
            a_, b_ = P_[i], P_[i + 1]
            if any(P_[q].get("bulge") for q in (i - 1, i, i + 1)): continue
            for ax, oth in (("y", "x"), ("x", "y")):
                if abs(a_[ax] - b_[ax]) > 0.05 or abs(P_[i - 1][oth] - a_[oth]) > 0.05 or abs(P_[i + 2][oth] - b_[oth]) > 0.05: continue
                lo, hi = sorted((a_[oth], b_[oth])); sh = 0.0
                for o_ in cabs_():
                    if o_ is c_: continue
                    Q_ = o_["points"]
                    for e0, e1 in ((Q_[0], Q_[1]), (Q_[-1], Q_[-2])):      # the terminal end of the other cable
                        if abs(e0[oth] - e1[oth]) > 0.05 or not lo + 0.5 < e0[oth] < hi - 0.5: continue
                        s_ = 1 if e1[ax] > e0[ax] else -1; d_ = (a_[ax] - e0[ax]) * s_; need = 2.665 + 2.0
                        if -3.0 < d_ < 2.665 + 0.3 and abs(e1[ax] - e0[ax]) > 2 * need and abs(need - d_) > abs(sh): sh = (need - d_) * s_
                if not sh: continue
                if (P_[i - 1][ax] - a_[ax]) * sh > 0 and abs(P_[i - 1][ax] - a_[ax]) < abs(sh) + 3: continue   # no room to slide
                for t in texts:                                # the text on that piece goes with it
                    if t["dev"]: continue
                    u_ = rot((1, 0), t["rot"] or 0); v_ = rot((0, 1), t["rot"] or 0); w_ = CW * len(t["text"]) / 2
                    tc = {"x": t["pos"][0] + u_[0] * w_ + v_[0] * H / 2, "y": t["pos"][1] + u_[1] * w_ + v_[1] * H / 2}
                    if abs(tc[ax] - a_[ax]) < 6 and lo < tc[oth] < hi: t["pos"] = (t["pos"][0] + (sh if ax == "x" else 0), t["pos"][1] + (sh if ax == "y" else 0))
                a_[ax] = round(a_[ax] + sh, 4); b_[ax] = round(b_[ax] + sh, 4)

    # a cable into a recloser comes straight down past its right edge and in level to its terminal (Ash RSR 6430): an L
    # from its other end, never the map's diagonal through the block
    for eid, k, T_ in RSR_L:
        ci = CIDX.get(eid)
        if ci is None: continue
        P_ = creates[ci]["points"]
        if any(q.get("bulge") for q in P_): continue
        far = P_[-1] if k == 0 else P_[0]; F_ = (far["x"], far["y"])
        L_ = [F_, (F_[0], T_[1]), T_] if abs(F_[0] - T_[0]) > 0.3 else [F_, T_]
        L_ = L_ if k == -1 else L_[::-1]
        creates[ci]["points"] = [{"x": round(x, 4), "y": round(y, 4)} for x, y in L_]

    # ------------------------------------------------ a label's span: stretch a run that leaves the sheet (rules §7)
    # A label needs its longest label x 2.412 ft + 6 ft of straight line. Where the run is too short and one end leaves the
    # sheet, that end piece reaches further out: nothing hangs on a sheet edge (Roma C11 '1000 CLP' off the bottom edge)
    for e in E:
        labs_ = [l["text"] for l in e.get("labels", [])]
        ci = CIDX.get(e["id"])
        if not labs_ or ci is None: continue
        need = max(len(t) for t in labs_) * CW + 6.0
        P_ = creates[ci]["points"]
        if len(P_) < 2 or any(q.get("bulge") for q in P_): continue
        if max(math.dist((a_["x"], a_["y"]), (b_["x"], b_["y"])) for a_, b_ in zip(P_, P_[1:])) >= need: continue
        # a pole switch at one end slides along its line, away from the span, when its other side has room (Putter B2
        # PS 0181: its arm left '4/0 A' 0.8 ft short; the line beyond runs on to the tie arrow)
        short_ = need - max(math.dist((a_["x"], a_["y"]), (b_["x"], b_["y"])) for a_, b_ in zip(P_, P_[1:]))
        slid_ = False
        for key, ix, nx in (("a", 0, 1), ("b", -1, -2)):
            sw_ = str(e[key]).split(".")[0]
            if short_ > 3.0 or D.get(sw_, {}).get("kind") != "pole_switch": continue
            pe, pn = (P_[ix]["x"], P_[ix]["y"]), (P_[nx]["x"], P_[nx]["y"]); L_ = math.dist(pe, pn)
            if L_ < 0.5: continue
            u_ = ((pe[0] - pn[0]) / L_, (pe[1] - pn[1]) / L_); dlt = short_ + 0.5; mv = (u_[0] * dlt, u_[1] * dlt)
            oth = [(f["id"], k2) for f in E for k2, n2 in ((0, f["a"]), (-1, f["b"])) if f["id"] != e["id"] and str(n2).split(".")[0] == sw_ and CIDX.get(f["id"]) is not None]
            ok_ = True
            for fid, k2 in oth:                          # the other side's first piece keeps 3 ft and has no label of its own
                Q_ = creates[CIDX[fid]]["points"]; q0, q1 = (Q_[0], Q_[1]) if k2 == 0 else (Q_[-1], Q_[-2])
                if math.dist((q0["x"], q0["y"]), (q1["x"], q1["y"])) < dlt + 3 or next((f for f in E if f["id"] == fid), {}).get("labels"): ok_ = False
            if not ok_ or any(q.get("bulge") for q in P_): continue
            hung_ = {x_["id"] for x_ in D.values() if (x_.get("on") or "").split(".")[0] == sw_}   # its tie arrow moves too
            for pl_ in [x for x in PLACE if x["dev"] == sw_ or x["dev"] in hung_]: move_dev_block(pl_, *mv)
            for wk_ in [k_ for k_ in WAYPT if k_.split(".")[0] == sw_]: WAYPT[wk_] = (WAYPT[wk_][0] + mv[0], WAYPT[wk_][1] + mv[1])
            P_[ix]["x"], P_[ix]["y"] = round(pe[0] + mv[0], 4), round(pe[1] + mv[1], 4)
            for fid, k2 in oth:
                Q_ = creates[CIDX[fid]]["points"]; q0 = Q_[0] if k2 == 0 else Q_[-1]; q0["x"], q0["y"] = round(q0["x"] + mv[0], 4), round(q0["y"] + mv[1], 4)
            warnings.append(f"{sw_}: slid {dlt:.1f} ft along its line to give '{max(labs_, key=len)}' its span"); slid_ = True; break
        if slid_: continue
        for key, ix, nx in (("a", 0, 1), ("b", -1, -2)):
            if not str(e[key]).startswith("E"): continue
            pe, pn = (P_[ix]["x"], P_[ix]["y"]), (P_[nx]["x"], P_[nx]["y"]); L_ = math.dist(pe, pn)
            if L_ < 0.5 or L_ >= need: continue
            u_ = ((pe[0] - pn[0]) / L_, (pe[1] - pn[1]) / L_)
            P_[ix]["x"], P_[ix]["y"] = round(pn[0] + u_[0] * (need + 0.5), 4), round(pn[1] + u_[1] * (need + 0.5), 4)
            warnings.append(f"{e['id']}: stretched {need + 0.5 - L_:.1f} ft out past the sheet edge to hold '{max(labs_, key=len)}'"); break

    # ------------------------------------------------ hops: no two cables cross without one (QC4 1)
    # a 5.33 ft semicircle (bulge 1) on one of the two: a horizontal line hops up, a vertical line hops left; the hop
    # goes on the line that has room for it (2.67 ft clear of its own corners), preferring the horizontal one
    HALF = 2.665
    cab_i = [i for i, c in enumerate(creates) if c.get("type") == "polyline" and c.get("layer", "").startswith("CIRCUIT")]
    def segs_of(i):
        pts = creates[i]["points"]
        return [(j, (pts[j]["x"], pts[j]["y"]), (pts[j + 1]["x"], pts[j + 1]["y"])) for j in range(len(pts) - 1) if not pts[j].get("bulge")]
    STEM = 31.2
    stems = []
    for pl in PLACE:
        if pl["block"] == "SGL_SYM_ARR_DC":
            v_ = rot((STEM, 0.0), pl["rot"]); stems.append((tuple(pl["pos"]), (pl["pos"][0] + v_[0], pl["pos"][1] + v_[1])))
    for nc in NB_CAB:                                      # the neighbour's drawn cables: this sheet hops over them
        for p_, q_ in zip(nc, nc[1:]):
            if not p_[2]: stems.append(((p_[0], p_[1]), (q_[0], q_[1])))
    for _ in range(200):
        hit = None
        for i in cab_i:                                    # a cable across a tie arrow's stem hops over it
            for j, p, q in segs_of(i):
                for r, t_ in stems:
                    x = crosses_interior(p, q, r, t_)
                    if not x: continue
                    if min(math.dist(x, p), math.dist(x, q)) >= HALF + 0.3: hit = (i, j, p, q, None, None, r, t_, x); break
                    # too close to a hop already there (two stems 3.8 ft apart): that hop widens to take both (QC5)
                    pts_ = creates[i]["points"]; u_ = ((q[0] - p[0]) / math.dist(p, q), (q[1] - p[1]) / math.dist(p, q))
                    if j + 2 < len(pts_) and pts_[j + 1].get("bulge") and math.dist(x, q) < HALF + 0.3:
                        pts_[j + 1]["x"], pts_[j + 1]["y"] = round(x[0] - u_[0] * HALF, 4), round(x[1] - u_[1] * HALF, 4); hit = "widened"; break
                    if j >= 1 and pts_[j - 1].get("bulge") and math.dist(x, p) < HALF + 0.3:
                        pts_[j]["x"], pts_[j]["y"] = round(x[0] + u_[0] * HALF, 4), round(x[1] + u_[1] * HALF, 4); hit = "widened"; break
                    # a corner too close to the stem for a hop: the leg through that corner slides clear, parallel to
                    # itself, when its far end is a corner too (Putter A1: C6 stepped 1.2 ft beside GS5700's TIE1 stem)
                    near_ = j if math.dist(x, p) < math.dist(x, q) else j + 1; sg_ = -1 if near_ == j else 1
                    far_ = near_ - 1 if near_ == j else near_ + 1
                    if 0 < near_ < len(pts_) - 1 and 0 < far_ < len(pts_) - 1 and not any(pts_[t].get("bulge") for t in (near_ - 1, near_, far_)):
                        d_ = HALF + 0.6 - math.dist(x, (pts_[near_]["x"], pts_[near_]["y"]))
                        for t in (near_, far_): pts_[t]["x"], pts_[t]["y"] = round(pts_[t]["x"] + sg_ * u_[0] * d_, 4), round(pts_[t]["y"] + sg_ * u_[1] * d_, 4)
                        hit = "widened"; break
                if hit: break
            if hit: break
        if hit == "widened": continue
        for ii, i in enumerate(cab_i if not hit else []):
            for i2 in cab_i[ii + 1:]:
                for j, p, q in segs_of(i):
                    for j2, r, t_ in segs_of(i2):
                        x = crosses_interior(p, q, r, t_)
                        if x: hit = (i, j, p, q, i2, j2, r, t_, x); break
                    if hit: break
                if hit: break
            if hit: break
        if not hit: break
        i, j, p, q, i2, j2, r, t_, x = hit
        def room(p, q): return min(math.dist(x, p), math.dist(x, q)) >= HALF + 0.3
        def horiz(p, q): return abs(q[1] - p[1]) <= abs(q[0] - p[0])
        cand = [(i, j, p, q)] + ([(i2, j2, r, t_)] if i2 is not None else [])
        cand.sort(key=lambda c_: (not room(c_[2], c_[3]), not horiz(c_[2], c_[3])))
        ci, cj, cp, cq = cand[0]
        if not room(cp, cq): issues.append(f"hop at ({x[0]:.1f},{x[1]:.1f}): no room on either line"); break
        u = ((cq[0] - cp[0]) / math.dist(cp, cq), (cq[1] - cp[1]) / math.dist(cp, cq))
        want = (0.0, 1.0) if horiz(cp, cq) else (-1.0, 0.0)          # H hops up, V hops left
        right = (u[1], -u[0])                                         # a positive (CCW) bulge lies right of travel
        b_ = 1.0 if want[0] * right[0] + want[1] * right[1] > 0 else -1.0
        h0 = {"x": round(x[0] - u[0] * HALF, 4), "y": round(x[1] - u[1] * HALF, 4), "bulge": b_}
        h1 = {"x": round(x[0] + u[0] * HALF, 4), "y": round(x[1] + u[1] * HALF, 4)}
        creates[ci]["points"][cj + 1:cj + 1] = [h0, h1]
    for eid, ci in CIDX.items(): DRAWN[eid] = [[p_["x"], p_["y"]] for p_ in creates[ci]["points"]]
    BULGES = {eid: [p_.get("bulge", 0) for p_ in creates[ci]["points"]] for eid, ci in CIDX.items()}

    # ------------------------------------------------ labels clear of lines, blocks and each other (QC4 7)
    # each label keeps its preferred spot when that is clear; otherwise the nearest clear spot round it (sideways
    # first: a number on a vertical run goes beside the pole), never more than 20 ft away; a label of vault equipment
    # stays inside its vault box. Same tests as the geometry guard (G6).
    lines_all = []
    for c_ in creates:
        if c_.get("type") == "polyline":
            pts = [(p_["x"], p_["y"]) for p_ in c_["points"]]; lines_all += list(zip(pts, pts[1:]))
    for nc in NB_CAB: lines_all += [((p_[0], p_[1]), (q_[0], q_[1])) for p_, q_ in zip(nc, nc[1:])]
    for f_ in a.roads:                                     # Kevin: labels move off the road
        rr_ = json.load(open(f_))
        for ln_ in [r_["pts"] for r_ in rr_["roads"]] + rr_["rr"]: lines_all += [(tuple(p_), tuple(q_)) for p_, q_ in zip(ln_, ln_[1:])]
        NB_TX += [{"text": n_["text"], "rot": n_["rot"], "layer": SL, "dev": None, "pos": (n_["c"][0] - rot((CW * len(n_["text"]) / 2, H / 2), n_["rot"])[0], n_["c"][1] - rot((CW * len(n_["text"]) / 2, H / 2), n_["rot"])[1])} for n_ in rr_["names"]]
    solid = [footprint(pl) for pl in PLACE + NB_PL if pl["block"] != "SGL_BOX"]
    vbox = {}
    for pl in PLACE:
        if pl["block"] == "SGL_BOX":
            b = footprint(pl); lines_all += [((b[0], b[1]), (b[2], b[1])), ((b[2], b[1]), (b[2], b[3])), ((b[2], b[3]), (b[0], b[3])), ((b[0], b[3]), (b[0], b[1]))]
            if pl.get("vault"): vbox[pl["vault"]] = b
    def clear(t, pos, placed, air=0.25):
        bb = poly_box(text_poly(pos, t["rot"], t["text"])); gi = 0.3 if air < 1 else -0.8                    # with air: 0.8 ft off every block too
        inner = (bb[0] + gi, bb[1] + gi, bb[2] - gi, bb[3] - gi)
        lbox = (bb[0] - air, bb[1] - air, bb[2] + air, bb[3] + air)
        if any(box_overlap(poly_box([p_, q_]), lbox) and poly_hits_box([p_, q_], lbox) for p_, q_ in lines_all): return False
        if any(box_overlap(fp, inner) for fp in solid): return False
        tb = text_box(pos, t["rot"], t["text"], TEXT_GAP / 2)
        if any(box_overlap(o, tb) for o in placed): return False
        return True
    # a device's labels are one stack (P# over PME#, a tie's name block, a pad's two lines): they move together
    placed = [text_box(t["pos"], t.get("rot") or 0, t["text"], TEXT_GAP / 2) for t in NB_TX if t.get("layer") != "NO-PLOT"]; moved = 0
    stacks = collections.OrderedDict()
    for t in texts:
        if t["layer"] == "NO-PLOT": continue
        key = (t["dev"], t["layer"], round(t["rot"] or 0)) if t["dev"] else (id(t),)
        stacks.setdefault(key, []).append(t)
    for grp in stacks.values():
        t0 = grp[0]; dv_ = D.get(t0["dev"] or "", {}); vb = vbox.get(dv_.get("vault")) if dv_ else None
        if any(t["text"] in vbox for t in grp): vb = None                 # the V# itself sits outside, above its box
        u, v = rot((1, 0), t0["rot"]), rot((0, 1), t0["rot"])
        best = None
        # first a spot with real air round it (QC Royer 1: five numbers sat 0.4 ft off their own cable; Kevin's rule is
        # 0.9), and only in a crowded spot the bare minimum
        for air_, d_ in [(1.0, x) for x in (0, 1, 2, 3, 4, 6, 8, 10, 11, 12, 13, 14, 16, 18, 20, 22, 24, 25, 26)] + [(0.25, x) for x in (0, 2, 4, 6, 8, 10, 12, 14, 16, 18, 20, 23, 26, 30)]:     # up to 30 ft in crowded spots (Ash P5704449)
            for dx, dy in ((0, 0),) if d_ == 0 else ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, 1), (1, -1), (-1, -1)):
                off = (u[0] * dx * d_ + v[0] * dy * d_ * 0.6, u[1] * dx * d_ + v[1] * dy * d_ * 0.6)
                ok = True; tried = []
                for t in grp:
                    pos = (t["pos"][0] + off[0], t["pos"][1] + off[1])
                    if vb:
                        bb = poly_box(text_poly(pos, t["rot"], t["text"]))
                        if not (bb[0] > vb[0] + 0.3 and bb[1] > vb[1] + 0.3 and bb[2] < vb[2] - 0.3 and bb[3] < vb[3] - 0.3): ok = False; break
                    if not clear(t, pos, placed + [text_box(q, t2["rot"], t2["text"], TEXT_GAP / 2) for t2, q in tried], air_): ok = False; break
                    tried.append((t, pos))
                if ok: best = off; break
            if best: break
        if best is None: warnings.append(f"labels {[t['text'] for t in grp]}: no clear spot within 20 ft"); best = (0.0, 0.0)
        if best != (0.0, 0.0): moved += len(grp)
        for t in grp:
            t["pos"] = (t["pos"][0] + best[0], t["pos"][1] + best[1]); placed.append(text_box(t["pos"], t["rot"], t["text"], TEXT_GAP / 2))
    LABELS_MOVED = moved

    # ------------------------------------------------ one polyline per run: two cables of one linetype that meet end
    # to end where nothing else ends or passes are joined (QC Ash 1: 191 runs at 2.5 vertices, Ash 90)
    def _key(c_, ix_): return (round(c_["points"][ix_]["x"], 2), round(c_["points"][ix_]["y"], 2))
    _cobj = [(pl, creates[pl["create"]]) for pl in PLACE if pl.get("create") is not None]
    creates[:] = [c_ for c_ in creates if c_.get("type") != "dropped"]          # the swallowed spans
    for _ in range(400):
        cab_ = [c_ for c_ in creates if c_.get("type") == "polyline" and c_.get("layer", "").startswith("CIRCUIT") and len(c_["points"]) >= 2]
        ends_ = collections.defaultdict(list)
        for c_ in cab_:
            ends_[_key(c_, 0)].append((c_, 0)); ends_[_key(c_, -1)].append((c_, -1))
        blk = [tuple(x["pos"]) for x in PLACE if x["block"] not in ("SGL_PO_WD_JO_IN", "TAP")]
        done_ = False
        for k_, lst in ends_.items():
            if len(lst) != 2: continue
            (c1, i1), (c2, i2) = lst
            if c1 is c2 or c1["layer"] != c2["layer"] or c1.get("linetype") != c2.get("linetype"): continue
            if any(math.dist(k_, b_) < 1.0 for b_ in blk): continue          # a device sits there: keep the break
            p1 = c1["points"] if i1 == -1 else c1["points"][::-1]
            p2 = c2["points"] if i2 == 0 else c2["points"][::-1]
            if (i1 == 0 and any(q.get("bulge") for q in c1["points"])) or (i2 == -1 and any(q.get("bulge") for q in c2["points"])):
                continue                                       # reversing a run with hops would flip them: leave it
            c1["points"] = [dict(q) for q in p1[:-1]] + [dict(q) for q in p2]
            creates.remove(c2); done_ = True; break
        if not done_: break
    for pl, obj in _cobj: pl["create"] = next(i for i, c_ in enumerate(creates) if c_ is obj)   # indices after the joins

    # a box grown for a turn that a later pass took away goes back to its size (Putter B2 X5639870: its three cables
    # end at its old centre, nothing turns inside the 8.8 ft box)
    for pl, dyn0, ll0 in GROWN:
        fp = footprint(pl); turn_ = False
        for c_ in [c_ for c_ in creates if c_.get("type") == "polyline" and c_.get("layer", "").startswith("CIRCUIT")]:
            P_ = [(q["x"], q["y"]) for q in c_["points"]]
            for a_, b_, d_ in zip(P_, P_[1:], P_[2:]):
                if not (fp[0] < b_[0] < fp[2] and fp[1] < b_[1] < fp[3]): continue
                u_, v_ = (b_[0] - a_[0], b_[1] - a_[1]), (d_[0] - b_[0], d_[1] - b_[1])
                if abs(math.degrees(math.atan2(u_[0] * v_[1] - u_[1] * v_[0], u_[0] * v_[0] + u_[1] * v_[1]))) >= 30: turn_ = True
        if turn_: continue
        ll_ = footprint(pl)[:2]; pl["dyn"].update(dyn0)
        e_ = next((e for e in edits if e["ref"].startswith(f"b{pl['cid']}:")), None)
        if e_ is not None: e_.setdefault("dynamicProperties", {}).update({k_: dyn0[k_] for k_ in ("Distance1", "Distance2") if k_ in dyn0})
        move_dev_block(pl, ll0[0] - ll_[0], ll0[1] - ll_[1])
        warnings.append(f"{pl['dev']}: back to {dyn0.get('Distance2')} x {dyn0.get('Distance1')} ft (no turn left inside it)")

    # texts -> copies of the template Standard text
    s_ = TPL[TXT_SRC]
    for t in texts:
        cid = f"t{len(copies)}"
        fx_ = text_turn_fix(t["rot"])
        copies.append({"id": cid, "handles": [TXT_SRC], "dx": round(t["pos"][0] + fx_[0] - s_["position"]["x"], 4), "dy": round(t["pos"][1] + fx_[1] - s_["position"]["y"], 4)})
        ed = {"ref": f"{cid}:{TXT_SRC}", "text": t["text"]}
        if t["rot"]: ed["rotationDeg"] = round(t["rot"] % 360, 4)
        if t["layer"] != s_["layer"]: ed["layer"] = t["layer"]
        if t["color"] is not None: ed["colorIndex"] = t["color"]
        edits.append(ed)
    erase = []
    if a.erase:
        q = json.load(open(a.erase)); ents = q.get("entities") or q.get("result", {}).get("entities", [])
        erase = [e["handle"] for e in ents]
    # a redraw (--erase) comes after these are gone already; a staged sheet linked into the main frame (--link) erases its
    # staged copy and retires the neighbours' arrows to it in the same apply (Kevin 2026-12-18: stage, then link)
    if RET_H and (not a.erase or a.link): erase += RET_H
    job = {"version": 1, "creates": creates, "copies": copies, "edits": edits, "erase": erase}
    json.dump(job, open(a.out, "w"), indent=1)
    JOINED = sorted(d["id"] for d in D.values() if d["kind"] == "tie" and not any(x["dev"] == d["id"] for x in PLACE))
    rep = {"retired": RETIRED, "by_neighbor": sorted(OWNED) + (JOINED if OWNED else []), "blocks": dict(stat), "labels_moved": LABELS_MOVED, "loose_ends": loose, "issues": issues, "warnings": warnings, "device_blocks": dict(DEVB), "placements": PLACE,
           "texts": [{"text": t["text"], "layer": t["layer"], "dev": t.get("dev"), "pos": [round(t["pos"][0], 3), round(t["pos"][1], 3)], "rot": t["rot"]} for t in texts], "cables": [[[p["x"], p["y"]] for p in c["points"]] for c in creates if c.get("type") == "polyline" and c.get("layer", "").startswith("CIRCUIT")], "origin": [OX, OY],
           "terminals": {k: [round(v[0], 4), round(v[1], 4)] for k, v in WAYPT.items()}, "edges": DRAWN, "edge_bulges": BULGES}
    json.dump(rep, open(a.out.replace(".json", ".report.json"), "w"), indent=1)
    xs = [p["x"] for c in creates for p in c.get("points", [])]; ys = [p["y"] for c in creates for p in c.get("points", [])]
    print(f"{len(creates)} cables, {sum(stat.values())} blocks, {len(texts)} texts, erase {len(erase)}; "
          f"extents {min(xs):.0f},{min(ys):.0f} .. {max(xs):.0f},{max(ys):.0f}")
    print(f"loose ends (open in the netlist): {len(loose)}; drafting issues: {len(issues)}")
    for i in issues: print("  ", i)


if __name__ == "__main__":
    main()
