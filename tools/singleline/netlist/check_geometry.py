"""Guard 5: the drawn GEOMETRY is clean (QC4, 2026-12-07: the netlist, coverage, binding and known-answer guards all
passed while the drawing had no hops, spiked runs, vaults that did not hold their switches, symbols off their
terminals and labels missing, doubled or sitting on lines). Reads the job that will be applied, not the drafter's
intent. Exit 1 on any ERROR.

    python check_geometry.py <netlist.json> <job.json> [--json out]      (the job's .report.json beside it)

G1 hops: two cables never cross without a hop (a bulged chord); tie-arrow stems are cables
G2 clean runs: no cable doubles back (turn over 150 deg) and no straight piece is under 3 ft (hop chords and the
   pieces either side of a hop excepted)
G3 vaults: one box per V# (a structure box carrying a vault's number is that vault); every block of a vault's equipment (switch, bar, the fuse / cap / elbow / transformer hung on its ways)
   lies inside the vault box with 0.75 ft to spare; a cable between two ways of one vault stays inside the box; the box's
   own label is not inside another label; no box edge lies along a cable (within 0.75 ft for over 3 ft)
G4 hosted symbols: a ground / elbow on a terminal of its host's DRAWN block (block definition, not the drafter's
   terminal list); a fuse / tap on a DRAWN cable (0.2 ft); a tie arrow (or its stem) on its way / pole-switch arm end
G2 also: no hook (two same-way turns over 150 deg round a piece under 6 ft), no two cables on top of each other
G10 an in-line switch's arms never cover a pole
G11 a cable never passes through a block it does not end at
G13 a pad (TRAN_DE / TRAN_PM) is square, or (more than 20 deg off square) faces its own cable's run
G1 also: a tie arrow's 31.2 ft stem is a crossing line (block_conventions)
G5 every text the netlist read from the map is drawn (as text or a block attribute) exactly as often as the map has
   it: device labels, P#, V#, fuse ids (FD), kVA, amps, kvar, structure; tie names once per name block (ties on one
   switch with the same names share one block). Attributes that only name the host pole (STRUCTURE_NUMBER,
   POLE_NUMBER) are references and not counted.
G6 labels are clear: a text never crosses a cable, sits on a block, or comes within 0.5 ft of another text
G9 a conduit bends in an arc: where the map rounds a UG run's corner (geom.map_bends on the map geometry), the
   drawn run has an arc there, not a corner or a chord (Kevin 2026-12-07, P5091324 loop)
G14 blocks of different devices never overlap; G15 a cable ends on a circle symbol's edge; G16 a cable leaves a
   pothead's tip straight along it (4 ft); G17 end equipment on one cable is not reached through a jog of 15 ft or
   less; G18 a pole switch's circle within 16 ft of the switch (Kevin 2026-12-08)
G8 no symbol without map evidence: every SGL_LBE comes from an elbow the map draws (Kevin 2026-12-07: the 1-phase
   TRAN_BP pads had elbows the PDF does not show)
G7 a box's through-pairs are drawn apart: the two cables of one pair meet at one point, other pairs' points are
   at least 2 ft away
"""
import json, math, sys, argparse, os, collections, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from geom import ARR_LEN, ARR_CROSS_MAX, tpl, TERM, block_terminals, rot, map_bends, TEXT_GAP, text_box, attach_point, footprint, text_poly, crosses_interior, poly_hits_box, box_overlap, poly_box, seg_x

HOSTED = ("cap_ground", "fuse", "elbow", "tap_tran")


def poly_dist(z, p, q):
    dx, dy = q[0] - p[0], q[1] - p[1]; L2 = dx * dx + dy * dy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((z[0] - p[0]) * dx + (z[1] - p[1]) * dy) / L2))
    return math.dist(z, (p[0] + t * dx, p[1] + t * dy))


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("net"); ap.add_argument("job"); ap.add_argument("--json")
    ap.add_argument("--roads", action="append", default=[])
    ap.add_argument("--neighbor", action="append", default=[], help="netlist.json,job.json of a sheet already drawn on shared ground")
    a = ap.parse_args()
    N = json.load(open(a.net)); D = N["devices"]; J = json.load(open(a.job))
    R = json.load(open(a.job.replace(".json", ".report.json")))
    P = R["placements"]; T = R["texts"]; TERMS = R.get("terminals", {}); EDG = R.get("edges", {})
    F = []
    TERM_BLOCKS = set(TERM)
    hosted_of = {d["id"]: (d.get("on") or "").split(".")[0] for d in D.values() if d.get("on")}
    def add(lv, rule, where, msg): F.append({"level": lv, "rule": rule, "where": where, "msg": msg})

    # cables as they will be drawn: straight pieces and hop chords
    cab = []
    for c in J["creates"]:
        if c.get("type") != "polyline" or not c.get("layer", "").startswith("CIRCUIT"): continue
        pts = [(p["x"], p["y"]) for p in c["points"]]; bul = [p.get("bulge", 0) or 0 for p in c["points"]]
        cab.append((pts, bul))
    straight = [(i, p, q) for i, (pts, bul) in enumerate(cab) for p, q, b in zip(pts, pts[1:], bul) if not b]
    STEM = 31.2
    for pl in P:                                         # a tie arrow's stem is a line other cables hop over
        if pl["block"] == "SGL_SYM_ARR_DC":
            v = rot((STEM, 0.0), pl.get("rot") or 0); q = (pl["pos"][0] + v[0], pl["pos"][1] + v[1])
            straight.append((-1 - len(straight), tuple(pl["pos"]), q))

    # G1
    seen = set()
    for k, (i, p, q) in enumerate(straight):
        for j, r, s in straight[k + 1:]:
            if i == j: continue
            x = crosses_interior(p, q, r, s)
            if x:
                key = (round(x[0]), round(x[1]))
                if key not in seen: seen.add(key); add("ERROR", "G1 crossing without hop", list(key), f"cables cross at ({x[0]:.1f},{x[1]:.1f}) with no hop")
    # G2
    for pts, bul in cab:
        for i, (p, q) in enumerate(zip(pts, pts[1:])):
            near_hop = bul[i] or (i > 0 and bul[i - 1]) or (i + 1 < len(bul) and bul[i + 1])
            if not near_hop and math.dist(p, q) < 3.0 and len(pts) > 2:
                add("ERROR", "G2 short piece", [round(p[0], 1), round(p[1], 1)], f"{math.dist(p, q):.1f} ft piece at ({p[0]:.1f},{p[1]:.1f})")
        for a_, b_, c_ in zip(pts, pts[1:], pts[2:]):
            u = (b_[0] - a_[0], b_[1] - a_[1]); v = (c_[0] - b_[0], c_[1] - b_[1]); Lu, Lv = math.hypot(*u), math.hypot(*v)
            if Lu > 1e-6 and Lv > 1e-6 and (u[0] * v[0] + u[1] * v[1]) / Lu / Lv < math.cos(math.radians(150)):
                add("ERROR", "G2 doubles back", [round(b_[0], 1), round(b_[1], 1)], f"cable turns back at ({b_[0]:.1f},{b_[1]:.1f})")

    # G2 hooks: two turns the same way, together over 150 deg, round a piece under 6 ft (a run that overshoots and
    # comes back, QC5 14C284); overlaps: two cables on top of each other for over 1 ft (QC5 14C286)
    def head(a, b): return math.atan2(b[1] - a[1], b[0] - a[0])
    def dt(a, b, c):
        d = head(b, c) - head(a, b)
        while d > math.pi: d -= 2 * math.pi
        while d < -math.pi: d += 2 * math.pi
        return d
    for pts, bul in cab:
        for i in range(1, len(pts) - 2):
            if bul[i - 1] or bul[i] or bul[i + 1] or math.dist(pts[i], pts[i + 1]) >= 6: continue
            if (i == 1 and math.dist(pts[0], pts[1]) <= 4) or (i + 2 == len(pts) - 1 and math.dist(pts[-1], pts[-2]) <= 4): continue   # a stub into a side terminal
            t1, t2 = dt(pts[i - 1], pts[i], pts[i + 1]), dt(pts[i], pts[i + 1], pts[i + 2])
            # a turn inside a structure box is the map's own turn through it (G31; Raybestos V5524638: up into the box, out, down)
            if any(fb_[0] - 0.1 <= pts[i][0] <= fb_[2] + 0.1 and fb_[1] - 0.1 <= pts[i][1] <= fb_[3] + 0.1
                   for fb_ in [footprint(x) for x in P if x["block"] == "SGL_BOX" and not x.get("vault")]): continue
            if (t1 > 0) == (t2 > 0) and abs(math.degrees(t1 + t2)) > 150:
                add("ERROR", "G2 hook", [round(pts[i][0], 1), round(pts[i][1], 1)], f"cable turns back round a {math.dist(pts[i], pts[i + 1]):.1f} ft piece at ({pts[i][0]:.1f},{pts[i][1]:.1f})")
    segs_i = [(i, p, q) for i, (pts, bul) in enumerate(cab) for p, q, b in zip(pts, pts[1:], bul) if not b and math.dist(p, q) > 0.5]
    for k, (i, p, q) in enumerate(segs_i):
        u = ((q[0] - p[0]) / math.dist(p, q), (q[1] - p[1]) / math.dist(p, q))
        for j, r, t_ in segs_i[k + 1:]:
            if i == j: continue
            v = ((t_[0] - r[0]) / math.dist(r, t_), (t_[1] - r[1]) / math.dist(r, t_))
            if abs(u[0] * v[0] + u[1] * v[1]) < 0.999: continue
            if abs((r[0] - p[0]) * u[1] - (r[1] - p[1]) * u[0]) > 0.3: continue
            a0, a1 = sorted([0.0, (q[0] - p[0]) * u[0] + (q[1] - p[1]) * u[1]])
            b0, b1 = sorted([(r[0] - p[0]) * u[0] + (r[1] - p[1]) * u[1], (t_[0] - p[0]) * u[0] + (t_[1] - p[1]) * u[1]])
            if min(a1, b1) - max(a0, b0) > 1.0:
                add("ERROR", "G2 cables overlap", [round(p[0], 1), round(p[1], 1)], f"two cables lie on top of each other for {min(a1, b1) - max(a0, b0):.1f} ft near ({max(a0, b0) * u[0] + p[0]:.1f},{max(a0, b0) * u[1] + p[1]:.1f})")
    # G2 close: two different cables never run within 1 ft of each other for 5 ft or more, even when not exactly
    # parallel (QC Ash 1: the green Valencia run flattened onto the 2.4KV SL for 65 ft, 0.3 ft apart at PD 0021)
    def _pd(z, a_, b_):
        dx, dy = b_[0] - a_[0], b_[1] - a_[1]; L2 = dx * dx + dy * dy
        t = 0 if not L2 else max(0, min(1, ((z[0] - a_[0]) * dx + (z[1] - a_[1]) * dy) / L2))
        return math.dist(z, (a_[0] + t * dx, a_[1] + t * dy))
    ends_all = [z for pts, _ in cab for z in (pts[0], pts[-1])]
    seen_c = set()
    for k, (i, p, q) in enumerate(segs_i):
        L = math.dist(p, q); n_ = int(L)
        if n_ < 5: continue
        bb = (min(p[0], q[0]) - 1, min(p[1], q[1]) - 1, max(p[0], q[0]) + 1, max(p[1], q[1]) + 1)
        for j, r, t_ in segs_i:
            if j == i or not box_overlap(bb, poly_box([r, t_])): continue
            run = best = 0
            for m in range(n_ + 1):
                z = (p[0] + (q[0] - p[0]) * m / n_, p[1] + (q[1] - p[1]) * m / n_)
                if _pd(z, r, t_) < 1.0 and min(math.dist(z, e_) for e_ in ends_all) > 3.0: run += 1; best = max(best, run)
                else: run = 0
            if best >= 5 and (min(i, j), max(i, j)) not in seen_c:
                seen_c.add((min(i, j), max(i, j)))
                add("ERROR", "G2 cables too close", [round(p[0], 1), round(p[1], 1)], f"two cables run within 1 ft of each other for {best} ft near ({p[0]:.0f},{p[1]:.0f})")
    # G2 tent: a map hop arc copied as a short bump (chord 25 ft or less, 1 ft or more off it) with another cable through
    # the chord: the crossing must be one standard hop, not a bump plus a hop (QC Ash 1: 1005340E tent, 15574A hexagon)
    for ci_, (pts, bul) in enumerate(cab):
        for i in range(len(pts) - 2):
            for j in range(i + 2, min(len(pts), i + 6)):
                a_, d_ = pts[i], pts[j]; ch = math.dist(a_, d_)
                if ch > 25 or ch < 1 or any(bul[i:j]): continue
                dev_ = max(_pd(pts[k], a_, d_) for k in range(i + 1, j))
                if dev_ < max(1.0, 0.12 * ch): continue         # a gentle bend is no copied arc (Putter B2 C140: 1.8 ft off 24 ft)
                # a copied arc leaves and rejoins one line: the run goes on along the chord on at least one side (an L-turn
                # out of a way past a crossing is not a tent: Hunt GS4802 way 3)
                cu_ = lambda u, v: (u[0] * v[0] + u[1] * v[1]) / ((math.hypot(*u) * math.hypot(*v)) or 1)
                ch_v = (d_[0] - a_[0], d_[1] - a_[1])
                on_line = (i > 0 and cu_((a_[0] - pts[i - 1][0], a_[1] - pts[i - 1][1]), ch_v) > 0.95) or \
                          (j < len(pts) - 1 and cu_((pts[j + 1][0] - d_[0], pts[j + 1][1] - d_[1]), ch_v) > 0.95)
                if not on_line: continue
                if any(crosses_interior(a_, d_, p2, q2, 0.0) for cj, (pts2, b2) in enumerate(cab) if cj != ci_ for p2, q2 in zip(pts2, pts2[1:])):
                    add("ERROR", "G2 tent", [round(a_[0], 1), round(a_[1], 1)], f"a {ch:.0f} ft bump straddles another cable at ({a_[0]:.0f},{a_[1]:.0f}): one hop, not a copied map arc"); break
    # G23 one polyline per run: no two cables of one linetype meet end to end where no block sits (QC Ash 1)
    ends23 = collections.defaultdict(list)
    for c in J["creates"]:
        if c.get("type") == "polyline" and c.get("layer", "").startswith("CIRCUIT"):
            for ix in (0, -1): ends23[(round(c["points"][ix]["x"], 2), round(c["points"][ix]["y"], 2))].append(c)
    blk23 = [tuple(x["pos"]) for x in P if x["block"] not in ("SGL_PO_WD_JO_IN", "TAP")]
    for k23, lst in ends23.items():
        if len(lst) == 2 and lst[0] is not lst[1] and lst[0].get("linetype") == lst[1].get("linetype") and lst[0]["layer"] == lst[1]["layer"]            and not any(math.dist(k23, b) < 1.0 for b in blk23) and not any(q.get("bulge") for c in lst for q in c["points"]):
            add("ERROR", "G23 run split", list(k23), f"two {lst[0].get('linetype')} cables meet end to end at ({k23[0]:.0f},{k23[1]:.0f}): one polyline")
    # G0 the job applies what the report says: each placed block's dynamic sizes and rotation are the edit the job carries
    # (Richman / Hunt boxes were resized in the report only, 2026-12-18)
    ED_ = {e_["ref"].split(":")[0]: e_ for e_ in J.get("edits", []) if isinstance(e_.get("ref"), str)}
    for pl in [x for x in P if x.get("cid") is not None and x.get("create") is None]:   # copies only (TAP is inserted, rules §9)
        e_ = ED_.get(f"b{pl.get('cid')}") or {}
        for k_, v_ in (pl.get("dyn") or {}).items():
            if isinstance(v_, (int, float)) and abs((e_.get("dynamicProperties") or {}).get(k_, 1e9) - v_) > 1e-3:
                add("ERROR", "G0 job differs from report", pl["dev"], f"{pl['block']} {pl['dev']}: {k_} {v_} in the report, {(e_.get('dynamicProperties') or {}).get(k_)} in the job")
        if abs(((pl.get("rot") or 0) - (e_.get("rotationDeg") or 0) + 180) % 360 - 180) > 0.01:
            add("ERROR", "G0 job differs from report", pl["dev"], f"{pl['block']} {pl['dev']}: rotation {pl.get('rot')} in the report, {e_.get('rotationDeg')} in the job")
    # G24 a small structure box (not a vault, no through-pairs) is 8 x 6 ft (BC SGL_BOX; QC Ash 1)
    for pl in P:
        dd = D.get(pl["dev"] or "", {})
        if pl["block"] == "SGL_BOX" and not pl.get("vault") and dd.get("kind") == "box" and not dd.get("pairs"):
            w_, h_ = pl["dyn"].get("Distance2", 0), pl["dyn"].get("Distance1", 0)
            # wider only to hold two cables standing side by side in it (QC Royer 1: X5640163, 14 ft; Ash 14.6)
            fp_ = footprint(pl); up_ = [p[0] for pts, _ in cab for p, q in list(zip(pts, pts[1:])) + list(zip(pts[1:], pts)) if fp_[0] < p[0] < fp_[2] and fp_[1] - 0.1 < p[1] < fp_[3] + 0.1 and abs(p[0] - q[0]) < 1.5 and abs(q[1] - p[1]) > 8]
            if h_ <= 8.5 and up_ and max(up_) - min(up_) > 4 and w_ <= max(up_) - min(up_) + 8.5: continue
            # taller only to hold a run that steps inside it, its two levels 2.5 ft clear of the walls (Richman V5565002)
            lv_ = [p[1] for pts, _ in cab for p, q in list(zip(pts, pts[1:])) + list(zip(pts[1:], pts)) if abs(p[1] - q[1]) < 0.2 and fp_[0] - 0.1 < p[0] < fp_[2] + 0.1 and fp_[1] < p[1] < fp_[3]]
            if w_ <= 8.5 and lv_ and max(lv_) - min(lv_) > 0.5 and h_ <= max(lv_) - min(lv_) + 6.6: continue
            lu_ = [p[0] for pts, _ in cab for p, q in list(zip(pts, pts[1:])) + list(zip(pts[1:], pts)) if abs(p[0] - q[0]) < 0.2 and fp_[1] - 0.1 < p[1] < fp_[3] + 0.1 and fp_[0] < p[0] < fp_[2]]
            if h_ <= 8.5 and lu_ and max(lu_) - min(lu_) > 0.5 and w_ <= max(lu_) - min(lu_) + 6.6: continue   # an upright run's step (Raybestos V5524638)
            # grown to hold a cable's turn inside it, on its centre line, 2.5 ft clear of the wall it grew past (the drafter's
            # box_turns: Roma X5557942, Putter B2 X5744003 / X5639870)
            c24 = ((fp_[0] + fp_[2]) / 2, (fp_[1] + fp_[3]) / 2); turned = False
            for pts, _ in cab:
                for a_, b_, c_ in zip(pts, pts[1:], pts[2:]):
                    if not (fp_[0] < b_[0] < fp_[2] and fp_[1] < b_[1] < fp_[3]): continue
                    u_, v_ = (b_[0] - a_[0], b_[1] - a_[1]), (c_[0] - b_[0], c_[1] - b_[1])
                    if abs(math.degrees(math.atan2(u_[0] * v_[1] - u_[1] * v_[0], u_[0] * v_[0] + u_[1] * v_[1]))) < 30: continue
                    if (w_ <= 8.5 and abs(b_[0] - c24[0]) < 1.0 and 1.9 <= min(b_[1] - fp_[1], fp_[3] - b_[1]) <= 3.1) or \
                       (h_ <= 8.5 and abs(b_[1] - c24[1]) < 1.0 and 1.9 <= min(b_[0] - fp_[0], fp_[2] - b_[0]) <= 3.1): turned = True
            if turned: continue
            if max(w_, h_) > 8.5: add("ERROR", "G24 box too big", pl["dev"], f"{pl['dev']} box {w_:.1f} x {h_:.1f} ft, want 8 x 6")
    # G25 text never reads downward or upside down: its angle is within (-80, 100] (drafting rules; QC Ash 1)
    for t in T:
        r_ = ((t.get("rot") or 0) + 360) % 360
        if 100.5 < r_ < 279.5: add("ERROR", "G25 text reads down", t["text"], f"'{t['text']}' at ({t['pos'][0]:.0f},{t['pos'][1]:.0f}) is turned {r_:.0f} deg")
    # G26 a line through a pothead's overhead side runs straight past it: where two cables meet at a pothead's base,
    # they leave it in opposite directions (Ash 1005340E: the Highland drop detoured 10 ft to the pothead and back)
    for pl in [x for x in P if x["block"] in ("SGL_PH", "SGL_PH_FUSED")]:
        b_ = tuple(pl["pos"]); legs = []
        for pts, _ in cab:
            if math.dist(pts[0], b_) < 0.3: legs.append(pts[1])
            elif math.dist(pts[-1], b_) < 0.3: legs.append(pts[-2])
        if len(legs) == 2:
            u1 = (legs[0][0] - b_[0], legs[0][1] - b_[1]); u2 = (legs[1][0] - b_[0], legs[1][1] - b_[1])
            c_ = (u1[0] * u2[0] + u1[1] * u2[1]) / ((math.hypot(*u1) * math.hypot(*u2)) or 1)
            ax_ = rot((1.0, 0.0), pl.get("rot") or 0)                 # a detour: a short piece (15 ft or less) straight back
            back = any(math.hypot(*u) <= 15 and (u[0] * ax_[0] + u[1] * ax_[1]) / (math.hypot(*u) or 1) < -0.7 for u in (u1, u2))
            if c_ > -0.9 and back: add("ERROR", "G26 line detours to a pothead", pl["dev"], f"the line through {pl['dev']}'s overhead side turns {math.degrees(math.acos(max(-1, min(1, c_)))):.0f} deg at it: it should run straight past")
    # G27 a PD / PS circle's pole number (block attribute) is clear of every cable (QC Ash 2: 1204066E on the 2.4KV SL)
    allsegs27 = [(p, q) for pts, _ in cab for p, q in zip(pts, pts[1:])]
    for pl in [x for x in P if x["block"] == "SGL_PO_SW" and (x["attrs"] or {}).get("POLE_NUMBER")]:
        num = pl["attrs"]["POLE_NUMBER"]; ny = 11.521 if (pl["dyn"].get("Position1 Y") or -11.521) > 0 else -11.521
        w_ = 2.412 * len(num) / 2; bx = (pl["pos"][0] - w_ - 0.25, pl["pos"][1] + ny - 1.85, pl["pos"][0] + w_ + 0.25, pl["pos"][1] + ny + 1.85)
        if any(box_overlap(poly_box([p, q]), bx) and poly_hits_box([p, q], bx) for p, q in allsegs27):
            add("ERROR", "G27 circle number on a line", pl["dev"], f"{pl['dev']}'s pole number {num} touches a cable")
    # G28 cables crossing inside a structure box meet there: two cables that touch or cross inside a box's outline,
    # away from their ends, are an unjoined crossing (Kevin 2026-12-09: Highland at V5476301 / V5476300 is a junction,
    # like Ash; parallel through-pairs, M5091494, never touch)
    for pl in [x for x in P if x["block"] == "SGL_BOX" and not x.get("vault")]:
        fb = footprint(pl)
        inb = lambda z: fb[0] - 0.05 <= z[0] <= fb[2] + 0.05 and fb[1] - 0.05 <= z[1] <= fb[3] + 0.05
        segs28 = [(ci, p, q) for ci, (pts, bul) in enumerate(cab) for p, q, b in zip(pts, pts[1:], bul)
                  if not b and box_overlap(poly_box([p, q]), fb)]
        hit = False
        for k, (ci, p, q) in enumerate(segs28):
            for cj, r, t_ in segs28[k + 1:]:
                if ci == cj: continue
                for z in [p, q]:
                    if inb(z) and _pd(z, r, t_) < 0.3 and min(math.dist(z, r), math.dist(z, t_)) > 0.3:
                        hit = True
                x = crosses_interior(p, q, r, t_, 0.0)
                if x and inb(x) and min(math.dist(x, e_) for e_ in (p, q, r, t_)) > 0.3: hit = True
        if hit: add("ERROR", "G28 crossing inside a box", pl["dev"], f"cables cross inside box {pl['dev']} without meeting")
    # G22 an in-line pole switch sits on its own line: a cable ends at each arm tip, and the line goes on straight past
    # the arm, with no jog of 15 ft or less in the next 25 ft (QC Ash 1: PD 0034's feeder climbed 11 ft to reach it)
    for pl in [x for x in P if x["block"] in ("SGL_SW_CL_POLE", "SGL_SW_PO_OPEN")]:
        half = {"SGL_SW_CL_POLE": 13.5, "SGL_SW_PO_OPEN": 8.0}[pl["block"]]; u = rot((1.0, 0.0), pl.get("rot") or 0)
        for sg in (1, -1):
            tip = (pl["pos"][0] + sg * half * u[0], pl["pos"][1] + sg * half * u[1])
            hit = [(pts if math.dist(pts[0], tip) < 0.3 else pts[::-1]) for pts, _ in cab if min(math.dist(pts[0], tip), math.dist(pts[-1], tip)) < 0.3]
            if not hit and any(x["block"] == "SGL_SYM_ARR_DC" and math.dist(x["pos"], tip) < 0.3 for x in P): continue   # a tie arrow off the arm (PS 0906)
            if not hit:                                    # a junction right at the arm tip: two joined cables turn there
                # (Raybestos PS 7433): follow the branch that goes on straight away from the switch
                hit = [g2 for pts, _ in cab for k in range(1, len(pts) - 1) if math.dist(pts[k], tip) < 0.3
                       for g2 in (pts[k:], pts[k::-1]) if math.dist(g2[0], g2[1]) > 0.1
                       and ((g2[1][0] - g2[0][0]) * u[0] + (g2[1][1] - g2[0][1]) * u[1]) * sg > 0.9 * math.dist(g2[0], g2[1])]
            if not hit and any(x["dev"] != pl["dev"] and x["block"] in ("SGL_PH", "SGL_PH_FUSED", "SGL_BOX") and
                               min(math.dist(tip, q_) for q_ in [x["pos"]] + [attach_point(x)]) < 2.0 for x in P): continue   # the next device right at the arm (Ash pothead 4346516E)
            if not hit:
                add("ERROR", "G22 switch off its line", pl["dev"], f"{pl['dev']}: no cable ends at its arm tip ({tip[0]:.0f},{tip[1]:.0f})"); continue
            g_ = hit[0]; walked = 0.0
            for a_, b_ in zip(g_, g_[1:]):
                Ls = math.dist(a_, b_); d_ = ((b_[0] - a_[0]) / (Ls or 1), (b_[1] - a_[1]) / (Ls or 1))
                if walked < 25 and Ls <= 15 and abs(d_[0] * u[0] + d_[1] * u[1]) < 0.3:
                    add("ERROR", "G22 switch off its line", pl["dev"], f"{pl['dev']}: the line jogs {Ls:.0f} ft just past its arm"); break
                walked += Ls
    # G10 an in-line switch's arms never cover a pole (QC5: PS 0365 drawn 10 ft off its map X, arm over the next pole)
    poles = [footprint(pl) for pl in P if pl["block"] == "SGL_PO_WD_JO_IN"]
    for pl in P:
        if pl["block"] in ("SGL_SW_CL_POLE", "SGL_SW_PO_OPEN", "SGL_BLF"):
            fp = footprint(pl)
            if any(box_overlap(fp, pb) for pb in poles):
                add("ERROR", "G10 switch over a pole", pl["dev"], f"{pl['block']} of {pl['dev']} covers a pole")
    # G11 a cable never passes through a block it does not end in (QC5: the J496 cable through BS0184's circle)
    THRU_OK = {"SGL_BOX", "SGL_SYM_ARR_DC", "SGL_OH_FI", "SGL_CAPBANK", "SGL_SUB_SOURCE", "TAP"}   # PS/PD circles count (QC Ash 1: PD 0087 on the SL)
    for pl in P:
        if pl["block"] in THRU_OK: continue
        fp = footprint(pl); inner = (fp[0] + 0.5, fp[1] + 0.5, fp[2] - 0.5, fp[3] - 0.5)
        # a symbol hung on a way may cross the cable from a neighbouring way of the same bar (Ash J496; Kevin
        # 2026-12-08: it hangs down, attached, rather than turning away)
        host_ = hosted_of.get(pl["dev"] or "") if ".way" in (D.get(pl["dev"] or "", {}).get("on") or "") else None
        host_terms = [t for x in P if x["dev"] == host_ and x["block"] in TERM_BLOCKS for t in block_terminals(x)] if host_ else []
        if inner[2] <= inner[0] or inner[3] <= inner[1]: continue
        for pts, bul in cab:
            for kk, ((p, q), b) in enumerate(zip(zip(pts, pts[1:]), bul)):
                if b: continue
                inside = lambda z: fp[0] - 0.05 <= z[0] <= fp[2] + 0.05 and fp[1] - 0.05 <= z[1] <= fp[3] + 0.05
                # only the run's final approach to a terminal of this block may enter it (QC5: the whole run used to be
                # excused, and J496's cable crossed BS0184's circle on its way to the L terminal)
                if (kk == 0 and inside(p)) or (kk == len(pts) - 2 and inside(q)): continue
                if host_terms and any(math.dist(pts[0], t) < 0.2 or math.dist(pts[-1], t) < 0.2 for t in host_terms): continue
                if pl["block"] in ("SGL_PO_WD_JO_IN", "SGL_TRAN_BP") and (inside(p) or inside(q)): continue   # lines pass through poles
                # elbows at a box's wall sit on the final approach into that box (Putter B2 X5649209; Ash X5600261)
                if pl["block"] == "SGL_LBE" and D.get(hosted_of.get(pl["dev"] or "", ""), {}).get("kind") == "box" and kk in (0, len(pts) - 2): continue
                if poly_hits_box([p, q], inner):
                    add("ERROR", "G11 cable through a block", pl["dev"], f"a cable passes through {pl['block']} of {pl['dev']} near ({(p[0] + q[0]) / 2:.0f},{(p[1] + q[1]) / 2:.0f})"); break
    # G19 a cable crosses a tie arrow on its line, a hop plus 2 ft clear of the filled head (Kevin 2026-12-08: the
    # 350 CLP hops at OS2899 ways 1 and 3 sat on the arrowheads)
    for pl in P:
        if pl["block"] != "SGL_SYM_ARR_DC": continue
        u = rot((1.0, 0.0), pl.get("rot") or 0); o = tuple(pl["pos"]); far = (o[0] + u[0] * (ARR_LEN + 2.0), o[1] + u[1] * (ARR_LEN + 2.0))
        for pts, bul in cab:
            if any(math.dist(z, o) < 0.1 for z in (pts[0], pts[-1])): continue
            for (p, q), b in zip(zip(pts, pts[1:]), bul):
                ends = [p, q]
                if b:                                      # a hop: its chord ends lie either side of the line it hops
                    m = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2); t = (m[0] - o[0]) * u[0] + (m[1] - o[1]) * u[1]
                    side = abs((m[0] - o[0]) * u[1] - (m[1] - o[1]) * u[0])
                    if side < 0.3 and ARR_CROSS_MAX + 0.01 < t <= ARR_LEN + 2.0:
                        add("ERROR", "G19 cable over an arrowhead", pl["dev"], f"a hop crosses tie arrow {pl['dev']} {t:.1f} ft along it; the head starts past {ARR_CROSS_MAX:.1f} ft"); break
                    continue
                x = crosses_interior(p, q, o, far, 0.0)
                if x:
                    t = (x[0] - o[0]) * u[0] + (x[1] - o[1]) * u[1]
                    if t > ARR_CROSS_MAX + 0.01:
                        add("ERROR", "G19 cable over an arrowhead", pl["dev"], f"a cable crosses tie arrow {pl['dev']} {t:.1f} ft along it; the head starts past {ARR_CROSS_MAX:.1f} ft"); break
    # G20 sheets on shared ground (Kevin 2026-12-09, Ash beside Lawrence): read from the neighbour's own job and report,
    # this sheet must not draw a device the neighbour drew, must end its cables on the neighbour's block for it, must
    # hop the neighbour's cables, keep its cables out of the neighbour's blocks, its blocks off them and its labels clear.
    NB_STR = []                                        # every neighbour's straight cable pieces (G30 steps clearing them)
    for spec in a.neighbor:
        nf, jf = spec.split(","); NN = json.load(open(nf)); NJ = json.load(open(jf)); NR = json.load(open(jf[:-5] + ".report.json"))
        gone = {r_["dev"] for r_ in R.get("retired", []) if r_["job"] == jf}      # arrows this job erases: circuits now joined
        npl = [x for x in NR["placements"] if x["dev"] not in gone]; ntx = [t for t in NR.get("texts", []) if t.get("layer") != "NO-PLOT" and t.get("dev") not in gone]
        ncab = []
        for c in NJ["creates"]:
            if c.get("type") == "polyline" and c.get("layer", "").startswith("CIRCUIT"):
                ncab.append(([(p["x"], p["y"]) for p in c["points"]], [p.get("bulge", 0) or 0 for p in c["points"]]))
        nstr = [(p, q) for pts, bul in ncab for p, q, b in zip(pts, pts[1:], bul) if not b]; NB_STR += nstr
        # our cable never runs along the edge of a neighbour's box (Richman GS4613 way 2 under Ash's V5476302 floor)
        for pl in [x for x in npl if x["block"] == "SGL_BOX"]:
            bx0, by0, bx1, by1 = footprint(pl)
            for pts, bul in cab:
                for p, q, b in zip(pts, pts[1:], bul):
                    if b: continue
                    if abs(p[1] - q[1]) < 0.2 and min(abs(p[1] - by0), abs(p[1] - by1)) < 1.5 and min(max(p[0], q[0]), bx1) - max(min(p[0], q[0]), bx0) > 3:
                        add("ERROR", "G20 cable along a neighbour's box", pl.get("vault") or pl["dev"], f"a cable runs along the edge of the neighbour's box {pl.get('vault') or pl['dev']} at y {p[1]:.1f}")
                    if abs(p[0] - q[0]) < 0.2 and min(abs(p[0] - bx0), abs(p[0] - bx1)) < 1.5 and min(max(p[1], q[1]), by1) - max(min(p[1], q[1]), by0) > 3:
                        add("ERROR", "G20 cable along a neighbour's box", pl.get("vault") or pl["dev"], f"a cable runs along the edge of the neighbour's box {pl.get('vault') or pl['dev']} at x {p[0]:.1f}")
        # a tie is the same device only on the same host (several ties share a far circuit's name: WEALTH at PD 0021 / PD 0025)
        hl_ = lambda x, DD: (DD.get((x.get("on") or "").split(".")[0]) or {}).get("label") if x["kind"] == "tie" else None
        nlab = {(d["kind"], d["label"], hl_(d, NN["devices"])): d["id"] for d in NN["devices"].values() if d.get("label")}
        owned = {d["id"]: nlab[(d["kind"], d["label"], hl_(d, D))] for d in D.values() if d.get("label") and (d["kind"], d["label"], hl_(d, D)) in nlab}
        for did, nid in owned.items():
            mine = [pl for pl in P if pl["dev"] == did]
            if mine: add("ERROR", "G20 drawn twice", did, f"{D[did]['label']} is drawn by this sheet and by the neighbour ({mine[0]['block']})")
            nb = [pl for pl in npl if pl["dev"] == nid]
            if not nb: continue
            fp = footprint(nb[0]); c0 = ((fp[0] + fp[2]) / 2, (fp[1] + fp[3]) / 2); reach = max(fp[2] - fp[0], fp[3] - fp[1]) / 2 + 6.0
            for e in N["edges"]:
                for k, n in ((0, e["a"]), (-1, e["b"])):
                    if n.split(".")[0] != did or e["id"] not in EDG: continue
                    z = EDG[e["id"]][k]
                    if math.dist(z, c0) > reach: add("ERROR", "G20 not on the neighbour's block", e["id"], f"{e['id']} ends {math.dist(z, c0):.0f} ft from the neighbour's {nb[0]['block']} for {D[did]['label']}")
        seen20 = set()
        for (i, p, q) in straight:
            if i < 0: continue
            for r, s_ in nstr:
                x = crosses_interior(p, q, r, s_)
                if x and (round(x[0]), round(x[1])) not in seen20:
                    seen20.add((round(x[0]), round(x[1]))); add("ERROR", "G20 crossing without hop", [round(x[0]), round(x[1])], f"crosses a neighbour cable at ({x[0]:.1f},{x[1]:.1f}) with no hop")
        nfp = [(pl, footprint(pl)) for pl in npl if pl["block"] not in ("SGL_BOX",) and pl["block"] != "TAP"]
        for pl, fp in nfp:
            inner = (fp[0] + 0.5, fp[1] + 0.5, fp[2] - 0.5, fp[3] - 0.5)
            if inner[2] <= inner[0] or inner[3] <= inner[1]: continue
            ownd = pl["dev"] in owned.values()
            for pts, bul in cab:
                for kk, ((p, q), b) in enumerate(zip(zip(pts, pts[1:]), bul)):
                    if b: continue
                    if ownd and (kk == 0 or kk == len(pts) - 2): continue              # the approach to the owned block
                    if poly_hits_box([p, q], inner):
                        add("ERROR", "G20 cable through a neighbour block", pl["dev"], f"a cable passes through the neighbour's {pl['block']} of {pl['dev']}"); break
        for pl in P:
            if pl["block"] in ("TAP",): continue
            fa = footprint(pl); ia = (fa[0] + 0.3, fa[1] + 0.3, fa[2] - 0.3, fa[3] - 0.3)
            for npl_, fb in nfp:
                if box_overlap(ia, (fb[0] + 0.3, fb[1] + 0.3, fb[2] - 0.3, fb[3] - 0.3)):
                    add("ERROR", "G20 block on a neighbour block", pl["dev"], f"{pl['block']} of {pl['dev']} overlaps the neighbour's {npl_['block']} of {npl_['dev']}")
        nsegs = [(p, q) for pts, _ in ncab for p, q in zip(pts, pts[1:])]
        nboxes = [text_box(t["pos"], t.get("rot"), t["text"], TEXT_GAP / 2) for t in ntx]
        for t in T:
            if t.get("layer") == "NO-PLOT": continue
            bb = poly_box(text_poly(t["pos"], t.get("rot"), t["text"])); lbox = (bb[0] - 0.25, bb[1] - 0.25, bb[2] + 0.25, bb[3] + 0.25)
            inner = (bb[0] + 0.3, bb[1] + 0.3, bb[2] - 0.3, bb[3] - 0.3); tb = text_box(t["pos"], t.get("rot"), t["text"], TEXT_GAP / 2)
            if any(poly_hits_box([p, q], lbox) for p, q in nsegs if box_overlap(poly_box([p, q]), lbox)) or any(box_overlap(fp, inner) for _, fp in nfp)                or any(box_overlap(tb, o) for o in nboxes):
                add("ERROR", "G20 label on the neighbour", t["text"], f"'{t['text']}' touches the neighbour's cable, block or label")
        # this sheet's structure boxes off the neighbour's cables (X5640166 had Ash's line through it)
        for pl in P:
            if pl["block"] != "SGL_BOX" or pl.get("vault"): continue
            fp = footprint(pl)
            if any(poly_hits_box([p, q], fp) for p, q in nstr if box_overlap(poly_box([p, q]), fp)):
                add("ERROR", "G20 box on a neighbour cable", pl["dev"], f"a neighbour's cable runs through the box of {pl['dev']}")
        # the neighbour's labels clear of this sheet's cables
        for t in ntx:
            bb = poly_box(text_poly(t["pos"], t.get("rot"), t["text"])); lbox = (bb[0] - 0.25, bb[1] - 0.25, bb[2] + 0.25, bb[3] + 0.25)
            if any(poly_hits_box([p, q], lbox) for pts, _ in cab for p, q in zip(pts, pts[1:]) if box_overlap(poly_box([p, q]), lbox)):
                add("ERROR", "G20 cable on a neighbour label", t["text"], f"a cable crosses the neighbour's label '{t['text']}'")
    # G13 a pad is square, or keeps the map's tilt: more than 20 deg off square, its +y faces the run of a cable that
    # ends at it (P5438567 on a curved street, Kevin's triage 2026-12-17). Near-square tilts are drafting noise.
    for pl in P:
        if pl["block"] not in ("SGL_TRAN_DE", "SGL_TRAN_PM"): continue
        off = abs(((pl["rot"] + 45) % 90) - 45)
        if off <= 0.5: continue
        faces = False
        if off > 20:
            want = (pl["rot"] + 90) % 360
            for pts, _ in cab:
                for o, seq in ((pts[0], pts[1:]), (pts[-1], pts[-2::-1])):
                    if math.dist(o, pl["pos"]) > 8: continue
                    q = next((q for q in seq if math.dist(o, q) > 2.0), None)
                    if q and abs((math.degrees(math.atan2(q[1] - o[1], q[0] - o[0])) - want + 180) % 360 - 180) <= 8: faces = True   # the end is re-squared onto the feed after placing
        if not faces:
            add("ERROR", "G13 pad rotation", pl["dev"], f"{pl['block']} {pl['dev']} r{pl['rot']:.1f}: a pad is square, or more than 20 deg off square facing its own cable")

    # G3
    vaults = collections.defaultdict(list)
    for d in D.values():
        if d.get("vault"): vaults[d["vault"]].append(d["id"])
    hosted_on = {d["id"]: (d.get("on") or "").split(".")[0] for d in D.values() if d["kind"] in HOSTED + ("tie",)}
    NBV = {v for v, mem in vaults.items() if any(m in R.get("by_neighbor", []) for m in mem)}   # vaults a neighbour drew (G20)
    for v, mem in vaults.items():
        if v in NBV: continue
        boxes = [pl for pl in P if pl["block"] == "SGL_BOX" and pl.get("vault") == v]
        if len(boxes) != 1: add("ERROR", "G3 vault box", v, f"{v} drawn as {len(boxes)} boxes"); continue
        bx = footprint(boxes[0])
        allm = set(mem) | {h for h, host in hosted_on.items() if host in mem and D[h]["kind"] != "tie"}
        for pl in P:
            if pl["dev"] in allm and pl["block"] != "SGL_BOX":
                fp = footprint(pl)
                if not (fp[0] >= bx[0] + 0.7 and fp[1] >= bx[1] + 0.7 and fp[2] <= bx[2] - 0.7 and fp[3] <= bx[3] - 0.7):
                    add("ERROR", "G3 block outside vault", pl["dev"], f"{pl['block']} of {pl['dev']} not inside {v} box with 0.75 ft to spare")
        for e in N["edges"]:
            ea, eb = e["a"].split(".")[0], e["b"].split(".")[0]
            if ea in mem and eb in mem and e["id"] in EDG:
                g = EDG[e["id"]]
                if any(not (bx[0] < x < bx[2] and bx[1] < y < bx[3]) for x, y in g):
                    add("ERROR", "G3 cable leaves its vault", e["id"], f"{e['id']} {e['a']} -> {e['b']} leaves {v} and comes back")
    # a box edge never lies along a cable (the two lines merge): no cable piece parallel to an edge, within 2 ft (QC5)
    # of it, for more than 3 ft
    for pl in P:
        if pl["block"] != "SGL_BOX": continue
        b = footprint(pl)
        for pts, bul in cab:
            for (p, q), bb in zip(zip(pts, pts[1:]), bul):
                if bb: continue
                if abs(p[1] - q[1]) < 0.05:
                    ov = min(max(p[0], q[0]), b[2]) - max(min(p[0], q[0]), b[0])
                    if ov > 3 and min(abs(p[1] - b[1]), abs(p[1] - b[3])) < 2.0:
                        add("ERROR", "G3 cable along box edge", pl["dev"], f"cable runs along the edge of the box of {pl.get('vault') or pl['dev']} at y {p[1]:.1f}")
                elif abs(p[0] - q[0]) < 0.05:
                    ov = min(max(p[1], q[1]), b[3]) - max(min(p[1], q[1]), b[1])
                    if ov > 3 and min(abs(p[0] - b[0]), abs(p[0] - b[2])) < 2.0:
                        add("ERROR", "G3 cable along box edge", pl["dev"], f"cable runs along the edge of the box of {pl.get('vault') or pl['dev']} at x {p[0]:.1f}")
    # one box per vault number: a structure box labelled with a vault's V# is that vault
    vlab = collections.Counter()
    for pl in P:
        if pl["block"] != "SGL_BOX": continue
        v = pl.get("vault") or (D.get(pl["dev"]) or {}).get("label")
        if v and str(v).startswith("V"): vlab[v] += 1
    for v, n in vlab.items():
        if n > 1: add("ERROR", "G3 vault box", v, f"{v} drawn as {n} boxes")
    # G4 (QC5: checked against the drafter's own terminal list it passed while grounds sat off the block)
    # a ground / elbow sits on a terminal of its host's DRAWN block (from the block definition); a fuse or tap sits
    # on a DRAWN cable
    allpts = [(p, q) for pts, _ in cab for p, q in zip(pts, pts[1:])]
    def on_cable(z): return min((poly_dist(z, p, q) for p, q in allpts), default=99)
    for d in D.values():
        if d["kind"] not in HOSTED: continue
        on = d.get("on") or ""; host = on.split(".")[0]
        if d["kind"] == "elbow" and D.get(host, {}).get("kind") in ("transformer", "box", "pothead"): continue   # chevrons into it
        pls = [x for x in P if x["dev"] == d["id"] and x["block"] in ("SGL_CAP", "SGL_LBE", "SGL_TRAN_FUSED", "SGL_TRAN")]
        if not pls: add("ERROR", "G4 hosted symbol", d["id"], f"{d['id']} on {on}: not drawn"); continue
        pl = pls[0]; ap = attach_point(pl)
        on_way = ".way" in on and D.get(host, {}).get("kind") == "gear_switch"   # hung on a switch way: its terminal
        if d["kind"] in ("cap_ground", "elbow") or on_way:
            hp = [x for x in P if x["dev"] == host and x["block"] in TERM_BLOCKS]
            tps = [t for x in hp for t in block_terminals(x)]
            if not tps: add("ERROR", "G4 hosted symbol", d["id"], f"{d['id']}: host {host} has no block with terminals"); continue
            mcorner = d["kind"] == "fuse" and any(
                math.dist(d["pos"], pts_[0]) > 1.0 and any(math.dist(d["pos"], q_) <= 0.6 for q_ in pts_[1:-1])
                for e_ in N["edges"] for n_, pts_ in ((e_["a"], e_["pts"]), (e_["b"], e_["pts"][::-1])) if n_ == on)
            if mcorner:
                # the map hangs this fuse at a corner of its way's cable (Kevin 2026-12-08, GS2898 way 1): it sits on a
                # turning vertex of a drawn cable that starts at the way's terminal, and the cable is not cut by it
                ok = False
                for pts, _ in cab:
                    if min(math.dist(pts[0], t) for t in tps) > 0.1 and min(math.dist(pts[-1], t) for t in tps) > 0.1: continue
                    for a_, b_, c_ in zip(pts, pts[1:], pts[2:]):
                        u_ = (b_[0] - a_[0], b_[1] - a_[1]); v_ = (c_[0] - b_[0], c_[1] - b_[1])
                        if math.dist(b_, ap) <= 0.1 and abs(math.degrees(math.atan2(u_[0] * v_[1] - u_[1] * v_[0], u_[0] * v_[0] + u_[1] * v_[1]))) >= 10: ok = True
                if not ok: add("ERROR", "G4 corner fuse", d["id"], f"SGL_TRAN_FUSED {d['id']}: the map hangs it at a corner of the {on} cable; drawn at ({ap[0]:.1f},{ap[1]:.1f}), not on a corner of a cable from that terminal")
                continue
            if d["kind"] == "tap_tran":
                # a transformer hung on a way hangs from a stem conduit, below the way's elbow (Kevin 2026-12-08:
                # the PDF draws a tiny conduit from J496 way 3 to the SGL_TRAN)
                stem = [pts for pts, _ in cab if min(math.dist(pts[0], t) for t in tps) < 0.1 and math.dist(pts[-1], ap) < 0.1]
                if not stem or sum(math.dist(a_, b_) for a_, b_ in zip(stem[0], stem[0][1:])) < 3.0:
                    add("ERROR", "G4 hung transformer stem", d["id"], f"SGL_TRAN {d['id']} on {on}: no stem conduit of 3 ft or more from the terminal to its attach point")
                fp_t = footprint(pl)
                # the conduit ends ON the drawn symbol, read from its template extents, not the drafter's attach table
                if stem:
                    z = stem[0][-1]; inb = fp_t[0] - 0.1 <= z[0] <= fp_t[2] + 0.1 and fp_t[1] - 0.1 <= z[1] <= fp_t[3] + 0.1
                    edge = min(abs(z[0] - fp_t[0]), abs(z[0] - fp_t[2]), abs(z[1] - fp_t[1]), abs(z[1] - fp_t[3]))
                    if not inb or edge > 0.1:
                        add("ERROR", "G4 hung transformer stem", d["id"], f"SGL_TRAN {d['id']}: its stem conduit ends ({z[0]:.1f},{z[1]:.1f}) off the symbol")
                for x in P:
                    if x["block"] == "SGL_LBE" and (D.get(x["dev"] or "", {}).get("on") == on) and box_overlap(footprint(x), fp_t):
                        add("ERROR", "G4 hung transformer stem", d["id"], f"SGL_TRAN {d['id']} overlaps the elbow on {on}")
                continue
            dd = min(math.dist(ap, t) for t in tps)
            if dd > 0.1: add("ERROR", "G4 symbol off terminal", d["id"], f"{pl['block']} {d['id']} is {dd:.1f} ft from every terminal of {host}'s block")
        else:
            dd = on_cable(ap)
            if dd > 0.2: add("ERROR", "G4 symbol off cable", d["id"], f"{pl['block']} {d['id']} at ({ap[0]:.1f},{ap[1]:.1f}) is {dd:.1f} ft from any drawn cable")
    for d in D.values():
        if d["kind"] != "tie": continue
        tp = TERMS.get(d.get("on") or "") or TERMS.get(f"{d.get('on')}.arm")
        pl = next((x for x in P if x["dev"] == d["id"]), None)
        if not tp or not pl: continue
        stems = [pts for pts, _ in cab if math.dist(pts[0], tp) < 0.1 and math.dist(pts[-1], pl["pos"]) < 0.1]
        if math.dist(tp, pl["pos"]) > 0.1 and not stems:
            add("ERROR", "G4 tie arrow off terminal", d["id"], f"tie arrow {d['id']} ({d.get('label')}) is {math.dist(tp, pl['pos']):.1f} ft from {d.get('on')} with no stem")

    # G5
    drawn = collections.Counter(t["text"] for t in T if t.get("layer") != "NO-PLOT")
    REF_ATTRS = {"STRUCTURE_NUMBER", "POLE_NUMBER"}   # a block naming the pole it hangs on: a reference, not the label
    for pl in P:
        for k, v in (pl.get("attrs") or {}).items():
            if v and k not in REF_ATTRS: drawn[str(v)] += 1
        if pl["block"] == "SGL_PO_NA_SW" and (pl.get("attrs") or {}).get("RCS_Number"): drawn[f"RCS {pl['attrs']['RCS_Number']}"] += 1
        if pl["block"] == "SGL_RSR_RAR" and (pl.get("attrs") or {}).get("RSR_VAL"): drawn[f"RSR {pl['attrs']['RSR_VAL']}"] += 1
    want = collections.Counter()
    NB_KL = set()                                      # devices a neighbour sheet drew: their labels are its (G20)
    for spec in a.neighbor:
        NB_KL |= {(d["kind"], d.get("label")) for d in json.load(open(spec.split(",")[0]))["devices"].values() if d.get("label")}
    for d in D.values():
        if d["kind"] == "tie" or (d["kind"], d.get("label")) in NB_KL or d["id"] in R.get("by_neighbor", []): continue
        vals = [d.get(k) for k in ("label", "pnum", "fd", "kva", "label2", "amps", "kvar", "structure")
                if not (k == "structure" and d["kind"] == "fi")]   # an FI's structure is its STRUCTURE_NUMBER attribute (a reference)
        for s in vals + list(d.get("notes") or []):
            if s: want[s] += 1
    for v in vaults:
        if v not in NBV: want[v] = 1                       # a structure box printed with a vault's V# is that vault: one label
    groups = {((D[t].get("on") or "").split(".")[0], tuple(D[t].get("name_block") or [D[t].get("label")])) for t in D if D[t]["kind"] == "tie" and t not in R.get("by_neighbor", [])}
    for host, nb in groups:
        for ln in nb: want[ln] += 1
    for s, n in want.items():
        alt = s.replace("PS ", "").replace("PD ", "").strip()
        got = drawn[s] or (drawn[alt] if alt != s else 0)
        if got < n: add("ERROR", "G5 text missing", s, f"'{s}' read from the map {n}x, drawn {got}x")
        # and never more often than the map (Ash 2026-12-09: 4320785E / RCOC drawn at the meter and again at a pole)
        if got > n and len(s) >= 4 and not re.fullmatch(r"\d+(/0)? ?[A-Z]{1,3}|[ABC]{1,3}Ø?|\d(\.\d)?KV SL( CONTROL)?", s):
            add("ERROR", "G5 text drawn twice", s, f"'{s}' read from the map {n}x, drawn {got}x")
        elif got > n: add("ERROR", "G5 text doubled", s, f"'{s}' read from the map {n}x, drawn {got}x")

    # G6
    segs = [(p, q) for pts, _ in cab for p, q in zip(pts, pts[1:])]
    solid = [(footprint(pl), pl) for pl in P if pl["block"] != "SGL_BOX"]
    frames = [footprint(pl) for pl in P if pl["block"] == "SGL_BOX"]
    for b in frames:
        segs_b = [((b[0], b[1]), (b[2], b[1])), ((b[2], b[1]), (b[2], b[3])), ((b[2], b[3]), (b[0], b[3])), ((b[0], b[3]), (b[0], b[1]))]
        segs += segs_b
    tps = []
    for t in T:
        if t.get("layer") == "NO-PLOT": continue
        poly = text_poly(t["pos"], t.get("rot"), t["text"]); bb = poly_box(poly)
        inner = (bb[0] + 0.3, bb[1] + 0.3, bb[2] - 0.3, bb[3] - 0.3); tps.append((t, inner))
        lbox = (bb[0] - 0.25, bb[1] - 0.25, bb[2] + 0.25, bb[3] + 0.25)          # QC5: "750 CLP" touching a leg passed
        if any(poly_hits_box([p, q], lbox) for p, q in segs if box_overlap(poly_box([p, q]), lbox)):
            add("ERROR", "G6 text on a line", t["text"], f"'{t['text']}' at ({t['pos'][0]:.0f},{t['pos'][1]:.0f}) crosses a cable or box edge")
        for fp, pl in solid:
            if box_overlap(fp, inner):
                add("ERROR", "G6 text on a block", t["text"], f"'{t['text']}' sits on {pl['block']} of {pl['dev']}"); break
    gb = [(t, text_box(t["pos"], t.get("rot"), t["text"], TEXT_GAP / 2)) for t, _ in tps]
    for i, (t1, b1) in enumerate(gb):
        for t2, b2 in gb[i + 1:]:
            if box_overlap(b1, b2): add("ERROR", "G6 text on text", t1["text"], f"'{t1['text']}' is within {TEXT_GAP} ft of '{t2['text']}'")

    # G31 a cable the map turns inside a structure box turns inside the drawn box (QC Royer 1: X5640163)
    OX_, OY_ = R["origin"]
    for d in D.values():
        pl = next((x for x in P if x["dev"] == d["id"] and x["block"] == "SGL_BOX" and not x.get("vault")), None)
        if d["kind"] != "box" or not pl or not d.get("w"): continue
        fp = footprint(pl); mc = (OX_ + d["pos"][0] * 3, OY_ - d["pos"][1] * 3)
        for e in N["edges"]:
            for k, n in ((0, e["a"]), (-1, e["b"])):
                if n.split(".")[0] != d["id"] or e["id"] not in EDG: continue
                g = EDG[e["id"]] if k == 0 else EDG[e["id"]][::-1]
                for q in g[1:3]:                               # corners of ours that lie in the map's box but outside the drawn one
                    if abs(q[0] - mc[0]) <= d["w"] * 1.5 and abs(q[1] - mc[1]) <= 1.0 and not (fp[0] < q[0] < fp[2] and fp[1] < q[1] < fp[3]):
                        add("ERROR", "G31 cable turns outside its box", d["id"], f"{e['id']} turns at ({q[0]:.1f},{q[1]:.1f}), inside {d.get('label')}'s box on the map but outside the drawn one")

    # G32 no road line through a label (drafting rules: labels move off the road)
    for f_ in a.roads:
        rr_ = json.load(open(f_)); rs = [(tuple(p), tuple(q)) for ln in [r_["pts"] for r_ in rr_["roads"]] + rr_["rr"] for p, q in zip(ln, ln[1:])]
        for t in T:
            if t.get("layer") == "NO-PLOT": continue
            bb = poly_box(text_poly(t["pos"], t.get("rot"), t["text"]))
            if any(box_overlap(poly_box([p, q]), bb) and poly_hits_box([p, q], bb) for p, q in rs): add("ERROR", "G32 label on a road", t["text"], f"'{t['text']}' at ({t['pos'][0]:.0f},{t['pos'][1]:.0f}) has a road through it")

    # G29 a conductor's size text fits on its own span (Kevin 2026-12-14): its straight piece is as long as the text plus
    # 3 ft each side, else the span must be stretched (lengths may leave the map's)
    n29 = 0
    for e in N["edges"]:
        g = EDG.get(e["id"])
        if not g: continue
        longest = max(math.dist(p, q) for p, q in zip(g, g[1:]))
        for l in e.get("labels", []):
            n29 += 1; w = len(l["text"]) * 2.412
            if longest < w + 6: add("ERROR", "G29 label longer than its span", e["id"], f"'{l['text']}' needs {w + 6:.1f} ft of straight line, {e['id']} ({e['a']} -> {e['b']}) has {longest:.1f}: stretch the span")
    print(f"G29: {n29} conductor labels measured against their spans")

    # G30 a conduit keeps the map's heading: no right-angled step where the map runs on diagonally or nearly level
    # (Royer X5640164's conduit squared into two 60 ft legs; a 3.8 ft step before X5640165)
    Wg = lambda q: (R["origin"][0] + q[0] * 3.0, R["origin"][1] - q[1] * 3.0)
    for e in N["edges"]:
        g = EDG.get(e["id"])
        if not g: continue
        mp = [Wg(q) for q in e["pts"]]
        for q in g[1:-1]:
            dd = min(math.dist(q, (p0[0] + t * (p1[0] - p0[0]), p0[1] + t * (p1[1] - p0[1]))) for p0, p1 in zip(mp, mp[1:]) for t in [i / 10 for i in range(11)])
            if dd > 20: add("ERROR", "G30 corner off the map's line", e["id"], f"{e['id']} ({e['a']} -> {e['b']}) turns at ({q[0]:.0f},{q[1]:.0f}), {dd:.0f} ft from where the map runs it")
        for i in range(1, len(g) - 2):
            L_ = math.dist(g[i], g[i + 1])
            if not 0.5 < L_ < 5: continue
            h = [math.atan2(g[j + 1][1] - g[j][1], g[j + 1][0] - g[j][0]) for j in (i - 1, i, i + 1)]
            t1, t2 = [math.degrees((b - a_ + math.pi) % (2 * math.pi) - math.pi) for a_, b in ((h[0], h[1]), (h[1], h[2]))]
            # a step that takes one leg 7 ft off a neighbour's cable it runs beside is the two-circuit spacing (rules §5)
            def _beside(p0, p1):
                L0 = math.dist(p0, p1)
                if L0 < 15: return False
                u0 = ((p1[0] - p0[0]) / L0, (p1[1] - p0[1]) / L0); m0 = ((p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2)
                for a2, b2 in NB_STR:
                    M2 = math.dist(a2, b2)
                    if M2 < 1: continue
                    w2 = ((b2[0] - a2[0]) / M2, (b2[1] - a2[1]) / M2); t_ = (m0[0] - a2[0]) * w2[0] + (m0[1] - a2[1]) * w2[1]
                    if abs(u0[0] * w2[0] + u0[1] * w2[1]) > 0.995 and -3 <= t_ <= M2 + 3 and 6.0 <= abs((m0[0] - a2[0]) * -w2[1] + (m0[1] - a2[1]) * w2[0]) <= 7.6: return True
                return False
            if _beside(g[i - 1], g[i]) or _beside(g[i + 1], g[i + 2]): continue
            if abs(t1) > 60 and abs(t2) > 60 and t1 * t2 < 0 and min(math.dist(g[i - 1], g[i]), math.dist(g[i + 1], g[i + 2])) > 15:
                add("ERROR", "G30 step in a run", e["id"], f"{e['id']} steps {L_:.1f} ft sideways at ({g[i][0]:.0f},{g[i][1]:.0f})")

    # G7
    for d in D.values():
        if d["kind"] != "box" or not d.get("pairs"): continue
        ends = collections.defaultdict(list)
        for e in N["edges"]:
            for k, n in ((0, e["a"]), (-1, e["b"])):
                if n.startswith(d["id"] + ".t") and e["id"] in EDG: ends[n].append(EDG[e["id"]][k])
        pts_ = {n: v for n, v in ends.items()}
        for n, v in pts_.items():
            if len(v) == 2 and math.dist(v[0], v[1]) > 0.1: add("ERROR", "G7 pair apart", d["id"], f"{d.get('label')} {n}: its two cables do not meet")
        ks = list(pts_)
        for i in range(len(ks)):
            for j in range(i + 1, len(ks)):
                if any(math.dist(p, q) < 2.0 for p in pts_[ks[i]] for q in pts_[ks[j]]):
                    add("ERROR", "G7 pairs share a point", d["id"], f"{d.get('label')} {ks[i]} and {ks[j]} meet at one point: the pairing reads wrong")

    # G9 a conduit bends in an arc: where the map rounds a UG run's corner, the drawn run has an arc there
    OXY = R["origin"]; Wm = lambda q: (OXY[0] + q[0] * 3.0, OXY[1] - q[1] * 3.0)
    BUL = R.get("edge_bulges", {})
    for e in N["edges"]:
        if "UG" not in e["linetype"] or e["id"] not in EDG: continue
        g = EDG[e["id"]]; bl = BUL.get(e["id"]) or [0] * len(g)
        for i0, i1, V, r_, tt in map_bends([Wm(q) for q in e["pts"]]):
            arcs = [((g[k][0] + g[k + 1][0]) / 2, (g[k][1] + g[k + 1][1]) / 2) for k in range(len(g) - 1) if bl[k] and abs(bl[k]) < 0.99]
            if not any(math.dist(m, V) <= max(10.0, r_) for m in arcs):
                add("ERROR", "G9 bend not an arc", e["id"], f"{e['id']}: the map bends {abs(tt):.0f} deg at ({V[0]:.0f},{V[1]:.0f}); the drawn conduit has no arc there")
    # ---------------- Kevin's review 2026-12-08
    devpl = collections.defaultdict(list)
    for pl in P: devpl[pl["dev"]].append(pl)
    MAIN = {"SGL_PO_WD_JO_IN", "SGL_PH", "SGL_PH_FUSED", "SGL_TRAN_DE", "SGL_TRAN_PM", "SGL_TRAN_BP", "SGL_SUB_CUST_PP",
            "SGL_SUB_SOURCE", "SGL_BLF", "SGL_SW_CL_POLE", "SGL_SW_PO_OPEN", "SGL_SW_3W", "SGL_BURD_SW_FUSED"} | set(TERM)
    # G14 blocks of different devices never overlap (X5177783's box over pothead 1659859E); structure boxes count
    mains = [(pl, footprint(pl)) for pl in P if pl["block"] in MAIN or (pl["block"] == "SGL_BOX" and not pl.get("vault") and D.get(pl["dev"] or "", {}).get("kind") == "box")]
    for i, (a_, fa) in enumerate(mains):
        for b_, fb in mains[i + 1:]:
            if a_["dev"] == b_["dev"] or hosted_of.get(a_["dev"]) == b_["dev"] or hosted_of.get(b_["dev"]) == a_["dev"]: continue
            if D.get(a_["dev"] or "", {}).get("vault") and D.get(a_["dev"] or "", {}).get("vault") == D.get(b_["dev"] or "", {}).get("vault"): continue
            ins_ = (fa[0] + 0.3, fa[1] + 0.3, fa[2] - 0.3, fa[3] - 0.3)
            if box_overlap(ins_, (fb[0] + 0.3, fb[1] + 0.3, fb[2] - 0.3, fb[3] - 0.3)):
                add("ERROR", "G14 blocks overlap", a_["dev"], f"{a_['block']} of {a_['dev']} overlaps {b_['block']} of {b_['dev']}")
    # G15 a cable ends on the edge of a circle symbol, never inside it (P5435982's conduit into the C circle)
    CIRC = {"SGL_SUB_CUST_PP", "SGL_TRAN_BP", "SGL_SUB_SOURCE"}
    for pl in P:
        if pl["block"] not in CIRC: continue
        fp = footprint(pl); c0 = ((fp[0] + fp[2]) / 2, (fp[1] + fp[3]) / 2); r0 = min(fp[2] - fp[0], fp[3] - fp[1]) / 2
        for pts, _ in cab:
            for e_ in (pts[0], pts[-1]):
                if math.dist(e_, c0) < r0 - 0.3:
                    add("ERROR", "G15 cable into a circle", pl["dev"], f"a cable ends {math.dist(e_, c0):.1f} ft from the centre of {pl['block']} {pl['dev']} (radius {r0:.1f})")
    # G16 a cable leaves a pothead's tip straight along the pothead for at least 4 ft (2281297E -> P5631867)
    for d in D.values():
        if d["kind"] != "pothead": continue
        pl = next((x for x in devpl[d["id"]] if x["block"] in ("SGL_PH", "SGL_PH_FUSED")), None)
        if not pl: continue
        ax_ = rot((1.0, 0.0), pl["rot"]); L_ = 16.1 if pl["block"] == "SGL_PH_FUSED" else 10.5
        tip = (pl["pos"][0] + ax_[0] * L_, pl["pos"][1] + ax_[1] * L_)
        for pts, _ in cab:
            for seq in (pts, pts[::-1]):
                if math.dist(seq[0], tip) > 0.2 or len(seq) < 2: continue
                u = (seq[1][0] - seq[0][0], seq[1][1] - seq[0][1]); Lu = math.hypot(*u)
                if Lu < 1e-6: continue
                along = (u[0] * ax_[0] + u[1] * ax_[1]) / Lu
                if along < 0.99 or (Lu < 4.0 and len(seq) > 2):
                    add("ERROR", "G16 pothead exit", d["id"], f"cable leaves {d.get('label')}'s tip {'sideways' if along < 0.99 else f'straight for only {Lu:.1f} ft'}")
    # G17 end equipment sits on its conduit: a device on one cable is not reached through a jog of 15 ft or less
    ncab = collections.Counter(x.split(".")[0] for e in N["edges"] for x in (e["a"], e["b"]))
    for e in N["edges"]:
        if e["id"] not in EDG: continue
        for k, n in ((0, e["a"]), (-1, e["b"])):
            dv = n.split(".")[0]; d = D.get(dv)
            if not d or d["kind"] not in ("transformer", "cust_sub") or ncab[dv] != 1: continue
            g = EDG[e["id"]]; g = g if k == -1 else g[::-1]          # from the far end to the device
            # collinear vertices are no corners (Roma C45: the way drop kept three; its last 4.2 ft read as a jog)
            g2_ = [g[0]]
            for j_ in range(1, len(g) - 1):
                u_ = (g[j_][0] - g2_[-1][0], g[j_][1] - g2_[-1][1]); v_ = (g[j_ + 1][0] - g[j_][0], g[j_ + 1][1] - g[j_][1])
                if abs(u_[0] * v_[1] - u_[1] * v_[0]) > 0.05 * (math.hypot(*u_) * math.hypot(*v_) or 1) or math.hypot(*u_) < 1e-6: g2_.append(g[j_])
            g = g2_ + [g[-1]]
            if len(g) < 3: continue
            far = (e["b"] if k == 0 else e["a"]).split(".")[0]
            i0_ = next((j for j in range(len(g) - 1) if math.dist(g[j], g[j + 1]) >= 0.05), 0)   # first real piece
            for i in range(len(g) - 1):
                a_, b_ = g[i], g[i + 1]; L_ = math.dist(a_, b_)
                if L_ > 15 or L_ < 0.05: continue
                if i <= i0_: continue                              # the far end's own exit (a pothead stub, a PME end, a way drop)
                prev_ = g[i - 1] if i > 0 else None; nxt = g[i + 2] if i + 2 < len(g) else None
                perp = lambda p_, q_: abs(((q_[0] - p_[0]) * (b_[0] - a_[0]) + (q_[1] - p_[1]) * (b_[1] - a_[1]))) < 0.1 * math.dist(p_, q_) * L_
                if (prev_ and perp(prev_, a_)) or (nxt and perp(b_, nxt)):
                    add("ERROR", "G17 equipment off its conduit", dv, f"{d.get('label') or dv} is reached through a {L_:.1f} ft jog: move it onto the conduit"); break
    # G18 a pole switch's circle sits beside its switch (within 16 ft; up to 36 just past a line in the way: QC Ash 1/2
    # PD 0087 between two runs 16 ft apart; 2029249E was 44 ft away)
    for d in D.values():
        if d["kind"] != "pole_switch": continue
        sw = next((x for x in devpl[d["id"]] if x["block"] in ("SGL_SW_CL_POLE", "SGL_SW_PO_OPEN")), None)
        ci = next((x for x in devpl[d["id"]] if x["block"] in ("SGL_PO_SW", "SGL_PO_NA_SW")), None)
        if not (sw and ci): continue
        dd18 = math.dist(sw["pos"], ci["pos"])
        between = any(crosses_interior(tuple(sw["pos"]), tuple(ci["pos"]), p, q, 0.0) for p, q in [(p, q) for pts, _ in cab for p, q in zip(pts, pts[1:])])
        if dd18 > (36.5 if between or ci["block"] == "SGL_PO_NA_SW" else 16.5):   # an RCS circle sits 25.7 ft off (Ash)          # past a line in the way: up to 36 ft (QC Ash 2, PD 0087 / 0021)
            add("ERROR", "G18 PS circle far", d["id"], f"{d['id']} circle is {dd18:.0f} ft from its switch")
        # and on the map's side of its switch (QC Ash 2: PD 0083 drawn above, the map has it below)
        if d.get("circle"):
            u18 = rot((1.0, 0.0), sw.get("rot") or 0); n18 = (-u18[1], u18[0])
            mv = (d["circle"][0] - d["pos"][0], -(d["circle"][1] - d["pos"][1]))        # ref y down -> drawing y up
            dv = (ci["pos"][0] - sw["pos"][0], ci["pos"][1] - sw["pos"][1])
            sm, sd18 = mv[0] * n18[0] + mv[1] * n18[1], dv[0] * n18[0] + dv[1] * n18[1]
            if abs(sm) > 1.0 and sm * sd18 < 0: add("ERROR", "G18 PS circle side", d["id"], f"{d['id']} circle is on the other side of its switch from the map")
    # G4 also: a TAP's crossing point sits on the conduit
    for pl in P:
        if pl["block"] == "TAP":
            dd = on_cable(attach_point(pl))
            if dd > 0.2: add("ERROR", "G4 symbol off cable", pl["dev"], f"TAP {pl['dev']} centre is {dd:.1f} ft off the conduit")

    # G8b a block is copied from a template sample already in the wanted visibility state; a visibility edit on a copy
    # is not relied on (Kevin 2026-12-08: P5528419 TRAN_PM copied from the ELBOWS-ON sample still showed its elbows)
    TPLS = tpl()
    for pl in P:
        want = (pl.get("dyn") or {}).get("Visibility1")
        have = ((TPLS.get(pl.get("template")) or {}).get("dynamicProperties") or {}).get("Visibility1")
        if want and have and want.upper() != have.upper():
            add("ERROR", "G8 visibility by edit", pl["dev"], f"{pl['block']} {pl['dev']} wants {want} but is copied from a {have} sample")
    # G8 no symbol without map evidence: an elbow (SGL_LBE) is drawn only for an elbow the map shows
    for pl in P:
        if pl["block"] == "SGL_LBE" and (D.get(pl["dev"] or "") or {}).get("kind") != "elbow":
            add("ERROR", "G8 symbol not on the map", pl["dev"], f"SGL_LBE drawn on {pl['dev']} at ({pl['pos'][0]:.0f},{pl['pos'][1]:.0f}) but the map shows no elbow there")
    cnt = collections.Counter(f["rule"] for f in F)
    print(f"geometry check: {sum(f['level'] == 'ERROR' for f in F)} errors, {sum(f['level'] == 'WARN' for f in F)} warnings {dict(cnt)}")
    for f in F: print(f"  {f['level']:5} {f['rule']:26} {f['msg']}")
    if a.json: json.dump(F, open(a.json, "w"), indent=1)
    sys.exit(1 if any(f["level"] == "ERROR" for f in F) else 0)


if __name__ == "__main__":
    main()
