"""TD2564437 existing + proposed single line (Sinaloa 16KV o/o Royal Sub), drawn in singleLineTemplate.dwg.

Source: TD2564437_ SINGLE LINE_AH.pdf page 1, the red-boxed EXISTING / PROPOSED panels with the planner's redlines
applied (gray outs, 'DELETE XFMR SYMBOL', 'ADD THIS PORTION' fuse branch at 1096174E, EX/IN kVA and conductor notes).
Geometry is read from the PDF (points, existing panel frame) and drawn at K ft per point.
Blocks are copies of the template samples (insert by name draws invisible blocks in this template).

    python build_td2564437.py <out job.json>
"""
import json, math, sys

K = 1.25                       # ft per PDF point
MX, MY = 1221.4, 1222.0        # PDF reference point (main line x, top arrow tip y)
OX = 25300.0
PANELS = {"EXISTING": 13700.0, "PROPOSED": 14950.0}   # OY of each panel (proposed above existing, Kevin's rule)
H, CW = 3.2, 2.412
SL, CIR = "SingleLine", "CIRCUIT-1"
GRAY = 8
ROAD = 157
BOLD = 90                      # Kevin 2026-12-14: TO BE REPLACED (a removal) and IN: (installed) text plots bold


def is_bold(s):
    return "TO BE REPLACED" in s or "IN:" in s
TPL = {e["handle"]: e for e in json.load(open(r"C:/civ3dmcp/jobs/Singleline/_analysis/template_v2.json"))["entities"]}
SRC = {"POLE": "6B4B", "ARR": "6B46", "BLF": "6B6F", "PS": "6BD7", "CLPOLE": "6BEE", "RAR": "7499",
       "PHF": "707D", "BOX": "708C", "CAP": "6B50", "TXT": "6C79"}

creates, copies, edits, hatches = [], [], [], []
MARGIN = 3.0                   # clear line each side of a conductor label, inside its own span
BLF_HALF = 7.6                 # SGL_BLF body half length (template extents); terminals at +-5
MISFIT = []                    # labels longer than their span: the build fails (Kevin 2026-12-14: stretch the span)


def span_for(*labels):
    """length a conductor span needs so its text fits on it (Kevin 2026-12-14: the drawing departs from the PDF length
    to make the text fit; stretch the conduit, never squeeze or overrun the text)"""
    return max(len(s) for s in labels) * CW + 2 * MARGIN


def rot(v, deg):
    a = math.radians(deg); return (v[0] * math.cos(a) - v[1] * math.sin(a), v[0] * math.sin(a) + v[1] * math.cos(a))


def build(panel, OY):
    P = panel == "PROPOSED"
    W = lambda x, y: (OX + (x - MX) * K, OY - (y - MY) * K)

    def block(key, p, r=0.0, attrs=None, dyn=None, color=None, layer=SL, mirror=False):
        h = SRC[key]; s = TPL[h]; cid = f"b{len(copies)}"
        cp = {"id": cid, "handles": [h], "dx": round(p[0] - s["position"]["x"], 4), "dy": round(p[1] - s["position"]["y"], 4)}
        if mirror: cp["mirrorX"] = round(p[0], 4)
        copies.append(cp)
        e = {"ref": f"{cid}:{h}"}
        if r: e["rotationDeg"] = round(r % 360, 4)
        if attrs: e["attributes"] = attrs
        if dyn: e["dynamicProperties"] = dyn
        if color is not None: e["colorIndex"] = color
        if layer != s["layer"]: e["layer"] = layer
        if len(e) > 1: edits.append(e)

    def text(s, p, r=0.0, al="c", color=None, layer=SL, h=H):
        if is_bold(s) and color != GRAY: color = BOLD
        cw = CW * h / H; w = cw * len(s); u, v = rot((1, 0), r), rot((0, 1), r)
        off = {"c": w / 2, "l": 0.0, "r": w}[al]
        pos = (p[0] - u[0] * off - v[0] * h / 2, p[1] - u[1] * off - v[1] * h / 2)
        if h == H:
            s_ = TPL[SRC["TXT"]]; cid = f"t{len(copies)}"
            copies.append({"id": cid, "handles": [SRC["TXT"]], "dx": round(pos[0] - s_["position"]["x"], 4),
                           "dy": round(pos[1] - s_["position"]["y"], 4)})
            e = {"ref": f"{cid}:{SRC['TXT']}", "text": s}
            if r: e["rotationDeg"] = round(r % 360, 4)
            if color is not None: e["colorIndex"] = color
            if layer != SL: e["layer"] = layer
            edits.append(e)
        else:
            c = {"type": "text", "layer": layer, "text": s, "height": h, "position": {"x": round(pos[0], 4), "y": round(pos[1], 4)}}
            if r: c["rotationDeg"] = round(r % 360, 4)
            if color is not None: c["colorIndex"] = color
            creates.append(c)

    def stack(lines, p, al="l", color=None, pitch=5.0):
        """lines top to bottom, p = middle of the first line"""
        for i, s in enumerate(lines): text(s, (p[0], p[1] - i * pitch), 0, al, color)

    def garrow(p, r):
        u = rot((1, 0), r); v = rot((0, 1), r)
        q = lambda a, b: (p[0] + u[0] * a + v[0] * b, p[1] + u[1] * a + v[1] * b)
        pl([q(0, 0), q(18.1, 0)], layer=SL, color=GRAY)
        tri = [q(18.1, 2.22), q(31.2, 0), q(18.1, -2.22)]
        pl(tri, layer=SL, color=GRAY); creates[-1]["closed"] = True
        hatches.append({"loops": [[{"x": round(x, 4), "y": round(y, 4)} for x, y in tri]], "pattern": "SOLID", "colorIndex": GRAY, "layer": SL})

    def pl(pts, lt=None, layer=CIR, color=None, bulges=None):
        c = {"type": "polyline", "layer": layer, "points": [{"x": round(x, 4), "y": round(y, 4)} for x, y in pts]}
        if bulges:
            for i, b in bulges.items(): c["points"][i]["bulge"] = b
        if lt: c["linetype"] = lt
        if color is not None: c["colorIndex"] = color
        creates.append(c)

    def along(s, a, b, side=1, off=2.7, color=None, t=0.5):
        """line text centred on segment a-b (drawing ft), readable, on its 'up' side (side=-1: other side)"""
        ang = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
        while ang <= -90: ang += 180
        while ang > 90: ang -= 180
        n = rot((0, 1), ang); c = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
        if math.dist(a, b) < len(s) * CW + 2 * MARGIN:
            MISFIT.append(f"{panel}: '{s}' needs {len(s) * CW + 2 * MARGIN:.1f} ft, span is {math.dist(a, b):.1f} ft")
        o = off + H / 2
        text(s, (c[0] + n[0] * o * side, c[1] + n[1] * o * side), ang, "c", color)

    def pole(p, num, kva, where, color=None):
        block("POLE", p, color=color)
        x, y = p
        if where == "r":
            text(num, (x + 5.5, y), al="l", color=color); text(kva, (x + 5.5, y - 5.0), al="l", color=color)
        elif where == "l":
            text(num, (x - 5.5, y), al="r", color=color); text(kva, (x - 5.5, y - 5.0), al="r", color=color)
        elif where == "u":
            text(num, (x, y + 7.0), color=color); text(kva, (x, y + 11.5), color=color)
        elif where == "d":
            text(num, (x, y - 7.0), color=color); text(kva, (x, y - 11.5), color=color)

    # ---------- titles ----------
    text(f"{panel} SINGLE LINE", W(1317, 1038), h=7.0)
    text("SINALOA 16KV o/o ROYAL SUB", W(1317, 1063), h=5.0)
    text("TD2564437", W(1096, 1091.5), al="l", h=8.0)
    text("NTS", W(1483, 1913), h=5.0)

    # ---------- streets (SingleLine, colour 157), as the panel draws them ----------
    pl([W(1244.2, 1230.6), W(1244.2, 1827.3), W(1236.9, 1846.0), W(1225.0, 1862.0), W(1205.0, 1880.0), W(1195.0, 1895.0), W(1192.2, 1910.4)], layer=SL, color=ROAD)
    pl([W(1282.6, 1149.7), W(1282.6, 1805.2)], layer=SL, color=ROAD)
    pl([W(1130.7, 1363.8), W(1244.2, 1363.8)], layer=SL, color=ROAD)
    pl([W(1226.0, 1552.8), W(1296.7, 1552.8), W(1310.0, 1558.0), W(1318.0, 1567.0), W(1321.3, 1577.6)], layer=SL, color=ROAD)
    pl([W(1117.2, 1653.8), W(1183.3, 1729.5), W(1191.7, 1730.0), W(1244.2, 1730.0)], layer=SL, color=ROAD)
    text("LAGUNA DR.", (W(1244.2, 0)[0] + 2.7 + H / 2, W(0, 1440)[1]), 270, color=ROAD)
    text("SINALOA RD.", (W(1282.6, 0)[0] + 2.7 + H / 2, W(0, 1440)[1]), 270, color=ROAD)
    text("ALTA MIRA ST.", (W(1262, 0)[0], W(0, 1552.8)[1] - 2.7 - H / 2), color=ROAD)
    a, b = W(1117.2, 1653.8), W(1183.3, 1729.5)
    along("LAGUNA TER.", a, b, side=1, color=ROAD, t=0.35)

    # ---------- main line (CIRCUIT-1, 4A to be replaced / 1/0AWCC installed) ----------
    xm = W(MX, 0)[0]
    Y = lambda y: W(0, y)[1]
    tee_n, sw, tee_w, tee_e, tee_f = Y(1263.4), Y(1288.8), Y(1368.7), Y(1541.4), Y(1738.7)
    ph_tail = Y(1797.0)
    block("ARR", (xm, Y(1222.0) - 31.2), 90)                                   # TO 1159574E PS0423 & TO SUB
    stack(["TO 1159574E", "PS0423 (CLOSED)", "& TO SUB"], W(1161.8, 1206.0))
    WN = "SGL-OH3PHwN"
    pl([(xm, Y(1222.0) - 31.2), (xm, sw + 13.5)], WN)                          # arrow tail -> tee -> switch arm
    block("CLPOLE", (xm, sw), 90)                                              # PS0424 closed
    block("PS", (xm - 16.0, sw), dyn={"Visibility1": "PS", "Position1 X": -17.1071, "Position1 Y": -17.0}, attrs={"DEVICE_NUMBER": "0424", "POLE_NUMBER": "4962347E"})
    text("LOAD BREAK", (xm - 16.0, sw - 11.5))
    text("EX:", (xm - 16.0, sw + 11.5))
    pl([(xm, sw - 13.5), (xm, ph_tail)], WN)                                   # switch arm -> pothead tail
    block("PHF", (xm, ph_tail), 270)                                           # FD35611
    stack((["EX:"] if P else []) + ["1096173E", "FD35611", "80E"], (xm - 6.0, ph_tail - 8.0 + (5.0 if P else 0)), al="r")

    # main line text, on the left reading up (one per span, as the panel)
    lab = "IN:1/0AWCC" if P else "TO BE REPLACED:4A"
    # the tee -> 1/0ATW tee run carries two labels (across PS0424, then below it); split it where both fit
    ysp = tee_n - span_for(lab)
    along(lab, (xm, tee_n), (xm, ysp), off=3.6)          # across the tee and PS0424, as the panel prints it
    along(lab, (xm, ysp), (xm, tee_w))
    for y1, y2 in ( (1376.9, 1491.6), (1491.6, 1541.4), (1541.4, 1640.2), (1689.6, 1738.7)):
        along(lab, (xm, Y(y1)), (xm, Y(y2)))
    yF = (Y(1750.8) + ph_tail) / 2
    if not P:
        along("#4A", (xm, Y(1750.8)), (xm, ph_tail))
        text("TO BE REPLACED", (xm - 9.0, yF - 7.0), al="r")
    block_c = (xm + 10.0, yF)
    creates.append({"type": "circle", "layer": SL, "center": {"x": block_c[0], "y": block_c[1]}, "radius": 4.5})
    text("1", block_c)

    # poles on the main (labels right of the line: line text owns the left)
    pole((xm, Y(1376.9)), "983954E", "EX:25KVA", "r")
    pole((xm, Y(1491.6)), "1096166E", "EX:25KVA", "r")
    pole((xm, Y(1640.2)), "1096170E", "EX:25KVA", "r")
    pole((xm, Y(1750.8)), "1096172E", "IN:75KVA" if P else "EX:75KVA", "r")

    # ---------- 336ATW tap to RAR 1711 and Sinaloa Rd ----------
    t0, j = (xm, tee_n), W(1305.6, 1227.0)
    th = 0.0                                       # upright: its callouts stay readable; the tap is levelled at the RAR
    c = W(1263.7, 1245.15)                         # line point at the RAR's middle
    ins = (c[0] - rot((0.05, -3.76), th)[0], c[1] - rot((0.05, -3.76), th)[1])
    tL = (ins[0] + rot((-13.9, -3.76), th)[0], ins[1] + rot((-13.9, -3.76), th)[1])
    tR = (ins[0] + rot((14.0, -3.76), th)[0], ins[1] + rot((14.0, -3.76), th)[1])
    block("RAR", ins, th, attrs={"RAR_VAL": "1711", "CALLOUT_RAR_VAL": "1711", "RSR_VAL": "1711", "CALLOUT_RSR_VAL": "1711",
                                  "PHASE_VAL": "", "GRND_VAL": ""})
    circ = (ins[0] + rot((0, 15.32), th)[0], ins[1] + rot((0, 15.32), th)[1])
    text("983951E", (circ[0], circ[1] + 9.5))
    pl([t0, (tL[0] - 6.0, tL[1]), tL], "SGL-OH3PH"); pl([tR, (tR[0] + 6.0, tR[1]), j], "SGL-OH3PH")
    along("336ATW", t0, (tL[0] - 6.0, tL[1]), side=-1); along("336ATW", (tR[0] + 6.0, tR[1]), j, side=-1)

    # Sinaloa Rd 336A line: GRAY OUT
    xs = j[0]
    garrow((xs, Y(1165.2) - 31.2), 90)
    garrow((xs, Y(1290.4) + 31.2), 270)
    pl([(xs, Y(1165.2) - 31.2), (xs, Y(1290.4) + 31.2)], "SGL-OH3PH", color=GRAY)
    pole((xs, Y(1213.5)), "1538852E", "EX:50KVA", "r", color=GRAY)
    s336 = "336AWCC" if P else "336A"
    along(s336, (xs, Y(1213.5) + 4), (xs, Y(1165.2) - 31.2), color=GRAY)
    along(s336, (xs, j[1] - 4), (xs, Y(1290.4) + 31.2), color=GRAY)
    stack(["TO 4951212E", "PS0421 (CLOSED)", "& TO SUB"], W(1294.4, 1139.1), color=GRAY)
    stack(["TO 4438878E", "RCS0417 (CLOSED)", "& TO LOAD"], W(1288.5, 1298.0), color=GRAY)

    # ---------- 1/0ATW west branch: BF02333 fuse, 983956E, 983957E, 983959E ----------
    fx = W(1203.8, 0)[0]
    pl([(xm, tee_w), (fx + 5.0, tee_w)], "SGL-OH3PH")
    block("BLF", (fx, tee_w))
    stack(["983955E", "BF02333", "12A CL"], (fx - 6.8, tee_w - 5.7), pitch=4.7)
    p956, p957, p959 = (W(1181.5, 0)[0], tee_w), (W(1147.8, 0)[0], tee_w), W(1114.9, 1345.1)
    pl([(fx - 5.0, tee_w), p957, p959], "SGL-OH3PH")
    pole(p956, "983956E", "EX:25KVA", "d")
    pole(p957, "983957E", "EX:50KVA", "d")
    block("POLE", p959); text("983959E", (p959[0], p959[1] + 7.0)); text("EX:50KVA", (p959[0] - 5.5, p959[1]), al="r")
    along("1/0ATW", p957, p959)

    # ---------- 1/0ATW east branch to 1665549E ----------
    p549 = (W(1270.5, 0)[0], tee_e)
    pl([(xm, tee_e), p549], "SGL-OH3PH")
    block("POLE", p549); text("1665549E", (p549[0], p549[1] + 7.0)); text("EX:25KVA", (p549[0] + 5.5, p549[1]), al="l")
    text("1/0ATW", (W(1250.0, 0)[0], tee_e - 2.7 - H / 2))

    # ---------- capacitor bank 0014432 (A = Automatic) ----------
    capi = W(1191.3, 1676.9)
    block("CAP", capi, attrs={"Equipment #": "0014432", "Kvar": "1200", "Structure #": "1096171E"},
          dyn={"Autometed/Switched/Fixed": "Automatic"})
    pl([capi, (capi[0] + 4.0, capi[1]), (xm, Y(1689.6))], layer=SL)
    text("EX:", (capi[0] - 18.0, capi[1] + 14.5))

    # ---------- ADD THIS PORTION: fuse 1096174E BF35152 25A, branch west (GRAY OUT: installed on TD2564447) ----------
    # stub main -> fuse body stretched to hold its conductor text (both panels share the geometry)
    bx = xm - span_for("TO BE REPLACED:4A", "IN:1/0AWCC") - BLF_HALF
    sh = bx - W(1205.0, 0)[0]                      # everything west of the fuse moves with it
    LT1 = "SGL-OH1"                                  # map/redline draw it dashed: 1-phase OH (check in GeoView)
    pl([(xm, tee_f), (bx + 5.0, tee_f)], "SGL-OH3PH")
    block("BLF", (bx, tee_f))
    stack(["1096174E", "BF35152", "25A"], (bx - 6.8, tee_f - 5.7), pitch=4.7)
    k1, p175 = (W(1168.0, 0)[0] + sh, tee_f), (W(1155.3, 1725.3)[0] + sh, W(1155.3, 1725.3)[1])
    d = (-0.658, 0.753)
    a1 = (p175[0] + d[0] * 25.0, p175[1] + d[1] * 25.0)
    pl([(bx - 5.0, tee_f), k1, p175, a1], LT1, color=GRAY)
    garrow(a1, math.degrees(math.atan2(d[1], d[0])))
    tip = (a1[0] + d[0] * 31.2, a1[1] + d[1] * 31.2)
    text("TO LOAD", (tip[0] - 4.0, tip[1] + 4.5), al="r", color=GRAY)
    block("POLE", p175, color=GRAY)
    text("1096175E", (p175[0] - 5.5, p175[1]), al="r", color=GRAY)
    text("EX:37.5KVA", (p175[0] - 5.5, p175[1] - 5.0), al="r", color=GRAY)
    along("1/0AWCC" if P else "4A", p175, a1, side=1, color=GRAY)
    along("IN:1/0AWCC" if P else "TO BE REPLACED:4A", (bx + BLF_HALF, tee_f), (xm, tee_f))

    # ---------- pothead -> UG -> X5027550 -> TO LOAD ----------
    tipP = (xm, ph_tail - 16.0)
    bxc = W(1213.0, 1842.2)
    u1 = W(1201.9, 1859.3)
    at = (W(1172.0, 0)[0], u1[1] - 26.0)
    pl([tipP, (tipP[0], tipP[1] - 6.0), bxc, u1, at], "SGL-UG3PH", bulges={3: 0.145})
    block("BOX", (bxc[0] + 10 - 6.0, bxc[1] + 7.2 - 6.0), dyn={"Distance1": 12.0, "Distance2": 12.0})
    text("X5027550", (bxc[0] - 9.0, bxc[1]), al="r")
    block("ARR", at, 270)
    text("TO LOAD", (at[0], at[1] - 31.2 - 5.0))

    # ---------- notes and legend (planner redline text) ----------
    if P:
        stack(["NOTE:", "-CONDUCTOR NORTH OF 1159574E", "TO BE INSTALLED ON TD2564439"], W(1104.0, 1140.0))
        stack(["NOTE:", "-CONDUCTOR WEST OF 1096174E", "TO BE INSTALLED ON TD2564447"], W(1295.0, 1815.0))
        stack(["-CONDUCTOR LEGEND:", "1-IN:1/0AWCC"], W(1295.0, 1862.0))
    else:
        stack(["-CONDUCTOR LEGEND:", "1-TO BE REPLACED:4A"], W(1295.0, 1862.0))


for name, oy in PANELS.items():
    build(name, oy)
bad = [e.get("text") for e in edits if e.get("text") and is_bold(e["text"]) and e.get("colorIndex") not in (BOLD, GRAY)]
bad += [c["text"] for c in creates if c.get("type") == "text" and is_bold(c["text"]) and c.get("colorIndex") not in (BOLD, GRAY)]
if bad:
    print("REMOVAL / INSTALL TEXT NOT COLOUR 90:", bad); sys.exit(1)
if MISFIT:
    print("LABELS DO NOT FIT THEIR SPAN (stretch the span):"); [print("  ", m) for m in MISFIT]; sys.exit(1)
erase = []
if len(sys.argv) > 2:
    R = json.load(open(sys.argv[2]))
    erase = list(R["createdHandles"]) + list(R.get("hatchHandles") or []) + [h for m in R["handles"].values() for h in m.values()]
job = {"version": 1, "creates": creates, "copies": copies, "edits": edits, "hatches": hatches, "erase": erase}
json.dump(job, open(sys.argv[1], "w"), indent=1)
print(f"{len(creates)} creates, {len(copies)} copies, {len(edits)} edits")
