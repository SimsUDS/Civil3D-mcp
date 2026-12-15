"""Roads: the street model drawn as single-line roads beside the drawn cables (Kevin's road rules), plus the railroad.

    python roads.py <streets.json> <netlist.json> <netlist job.report.json> <out roads_job.json> --pdf <pdf> --page n
                    --to-ref s,ax,ay,bx,by [--erase <query.json>]

Rules (drafting-rules memory, Ash Lawrence):
 R-SHIFT  a street is moved sideways AS A WHOLE (never copying the cable's jogs) to the nearest place that is at least
          7 ft from every cable running along it: 7 ft off the cable on the street's side, never between two cables
          that follow it. A street no cable follows stays where the map has it.
 R-CLIP   roads stop at the scope cloud.
 R-TEE    a street that ends on another street on the map ends on that street's drawn road; an end the map stops at
          the edge of (or short of) a wider street counts when its line runs into that street within half its width + 6 ft.
 R-NAME   one name per map label, Ash form (N LEMON ST.), TEXT 3.2 colour 157 on top of the road (2.7 ft off), at the
          map's spot slid along the road to the nearest place clear of cables, blocks and other text.
 R-RR     two rails -> one RR centreline on MISC (linetype RR), label 6.5 ft off; it bows round any vault box.
Everything in drawing feet from the netlist drafter's origin; colour 157, layer SingleLine.
"""
import json, math, sys, argparse, collections, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from streets import dist, unit, plen, proj, poly_proj, simplify, in_poly
from geom import footprint, text_turn_fix

FT = 3.0; OFF = 7.0; PAR = 0.96; RUN = 8.0; MAXSHIFT = 20.0; H = 3.2; CW = 2.412; COL = 157; SL = "SingleLine"
TPL_FILE = r"C:/civ3dmcp/jobs/Singleline/_analysis/template_v2.json"; TXT_SRC = "6C79"


def offset_poly(P, d):
    """polyline moved sideways by d (left of travel positive), mitred."""
    if abs(d) < 1e-9: return list(P)
    out = []
    for i, p in enumerate(P):
        ns = []
        if i > 0: u = unit(P[i - 1], p); ns.append((-u[1], u[0]))
        if i < len(P) - 1: u = unit(p, P[i + 1]); ns.append((-u[1], u[0]))
        nx, ny = sum(n[0] for n in ns), sum(n[1] for n in ns); L = math.hypot(nx, ny) or 1
        nx, ny = nx / L, ny / L
        c = max(0.5, (nx * ns[0][0] + ny * ns[0][1]))
        out.append((p[0] + nx * d / c, p[1] + ny * d / c))
    return out


def clip_to(P, poly, out_of=()):
    """the parts of polyline P inside polygon poly and outside every polygon in out_of (ground another sheet's roads cover)."""
    pts = []
    for a, b in zip(P, P[1:]):
        n = max(1, int(dist(a, b) / 1.0))
        for k in range(n): pts.append((a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n))
    pts.append(P[-1])
    out, cur = [], []
    for q in pts:
        if in_poly(q, poly) and not any(in_poly(q, o) for o in out_of): cur.append(q)
        elif cur: out.append(cur); cur = []
    if cur: out.append(cur)
    return [simplify(c, 0.3) for c in out if plen(c) >= 4]


def unloop(P):
    """a polyline without the small loops that offsetting a tight corner leaves: where it crosses itself, the loop goes"""
    P = [p for i, p in enumerate(P) if i == 0 or dist(p, P[i - 1]) > 0.05]; i = 1
    while i < len(P) - 1:                                  # an overshoot past the corner and straight back
        a1, a2 = unit(P[i - 1], P[i]), unit(P[i], P[i + 1])
        if a1[0] * a2[0] + a1[1] * a2[1] < math.cos(math.radians(100)) and min(dist(P[i - 1], P[i]), dist(P[i], P[i + 1])) < 25: del P[i]; i = max(1, i - 1)
        else: i += 1
    i = 0
    while i < len(P) - 3:
        for j in range(len(P) - 2, i + 1, -1):
            uv = seg_x(P[i], P[i + 1], P[j], P[j + 1])
            if uv and 0 < uv[0] < 1 and 0 < uv[1] < 1 and plen(P[i:j + 2]) < 80:
                P[i + 1:j + 1] = [(P[i][0] + uv[0] * (P[i + 1][0] - P[i][0]), P[i][1] + uv[0] * (P[i + 1][1] - P[i][1]))]; break
        i += 1
    return P


def lane_d(x, lanes):
    """distance from offset x to the nearest followed cable (its span of offsets along the block)."""
    return min((0.0 if lo <= x <= hi else min(abs(x - lo), abs(x - hi)) for lo, hi in lanes), default=99.0)


def tee_ahead(e, e_in, lines, reach=30.0):
    """the nearest drawn line that a road end's own direction runs into within reach ft: (distance, index, point)."""
    best = None; L_ = dist(e_in, e)
    if L_ < 1e-9: return None
    for j, Q in enumerate(lines):
        for p, q in zip(Q, Q[1:]):
            uv = seg_x(e_in, e, p, q)
            if uv and 0 <= uv[1] <= 1 and uv[0] > 1:
                dd = (uv[0] - 1) * L_
                if dd <= reach and (best is None or dd < best[0]):
                    best = (dd, j, (e_in[0] + (e[0] - e_in[0]) * uv[0], e_in[1] + (e[1] - e_in[1]) * uv[0]))
    return best


def seg_x(p, q, r, s):
    d = (q[0] - p[0]) * (s[1] - r[1]) - (q[1] - p[1]) * (s[0] - r[0])
    if abs(d) < 1e-12: return None
    u = ((r[0] - p[0]) * (s[1] - r[1]) - (r[1] - p[1]) * (s[0] - r[0])) / d
    v = ((r[0] - p[0]) * (q[1] - p[1]) - (r[1] - p[1]) * (q[0] - p[0])) / d
    return u, v


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("streets"); ap.add_argument("net"); ap.add_argument("report"); ap.add_argument("out")
    ap.add_argument("--pdf"); ap.add_argument("--page", type=int); ap.add_argument("--to-ref"); ap.add_argument("--erase")
    ap.add_argument("--neighbor", action="append", default=[], help="netlist.json,job.report.json of a sheet drawn on shared ground: its cables, blocks and labels are kept clear of")
    ap.add_argument("--drawn", action="append", default=[], help="roads report of a sheet whose roads are drawn: its ground is left to it and our roads join its roads at the edge")
    ap.add_argument("--names", help="JSON {name read: name drawn} from the sheet config, with a reason in the config")
    a = ap.parse_args()
    SM = json.load(open(a.streets)); N = json.load(open(a.net)); R = json.load(open(a.report))
    OX, OY = R["origin"]; W = lambda q: (OX + q[0] * FT, OY - q[1] * FT)
    cloud = [W(p) for p in N["cloud"]]
    NAMES = json.loads(a.names) if a.names else {}
    for spec in a.neighbor:                                # (roads beside, not only their own circuit's cables)
        nf, rf = spec.split(","); NR = json.load(open(rf))
        R["cables"] = R["cables"] + NR["cables"]; R["texts"] = R["texts"] + NR["texts"]
        R["placements"] = R["placements"] + [dict(x, dev=x["dev"] and f"{x['dev']}") for x in NR["placements"]]
        for k_, v_ in json.load(open(nf))["devices"].items(): N["devices"].setdefault(k_, v_)
    DR = [json.load(open(f)) for f in a.drawn]; COVER = [[tuple(p) for p in d["cloud"]] for d in DR]
    DROADS = [[tuple(p) for p in r["pts"]] for d in DR for r in d["roads"]]; DRR = [[tuple(p) for p in r] for d in DR for r in d["rr"]]
    DNAMES = [n for d in DR for n in d["names"]]
    def meet(lines, gap=20.0):
        """tracks that stop facing each other are one line; a branch that stops beside a track starts on it"""
        L = [list(p) for p in lines]; go = True
        while go:
            go = False
            for i in range(len(L)):
                for j in range(i + 1, len(L)):
                    for A in (L[i], L[i][::-1]):
                        for B in (L[j], L[j][::-1]):
                            u, v = unit(A[-2], A[-1]), unit(B[0], B[1])
                            if dist(A[-1], B[0]) <= gap and u[0] * v[0] + u[1] * v[1] > 0.96:
                                # of two tracks at one spot the straightest pair joins
                                alt = max((u[0] * unit(C[0], C[1])[0] + u[1] * unit(C[0], C[1])[1] for k, M in enumerate(L) if k not in (i, j) for C in (M, M[::-1]) if dist(A[-1], C[0]) <= gap), default=-1)
                                if alt > u[0] * v[0] + u[1] * v[1]: continue
                                L[i] = A + B[(1 if dist(A[-1], B[0]) < 3 else 0):]; del L[j]; go = True; break
                        if go: break
                    if go: break
                if go: break
        for i, P in enumerate(L):
            for k in (0, -1):
                pp = min((poly_proj(P[k], Q) for j, Q in enumerate(L) if j != i), key=lambda x: x[0], default=None)
                if pp and 0.1 < pp[0] <= gap: P[k] = pp[2]
        return L
    def join_drawn(P, lines, reach=30.0, ramp=20.0):
        """an end our polyline has at the edge of ground already drawn goes onto the drawn line that stops there; a
        sideways difference (each sheet shifts a street for its own cables) is taken over the last 20 ft"""
        P = list(P)
        for k in (0, -1):
            if len(P) < 2: break
            Q = P if k == -1 else P[::-1]; e = Q[-1]
            if not any(min(proj(e, p, q)[0] for p, q in zip(c, c[1:] + c[:1])) < 4 for c in COVER): continue
            u = unit(Q[-2], e); best = None
            for L in lines:
                for f, f_in in ((L[0], L[1]), (L[-1], L[-2])):
                    v = unit(f, f_in); d_ = dist(e, f)
                    if d_ <= reach and u[0] * v[0] + u[1] * v[1] > 0.85 and (best is None or d_ < best[0]): best = (d_, f)
            if not best: continue
            f = best[1]; side = abs((f[0] - e[0]) * u[1] - (f[1] - e[1]) * u[0])
            if side > 1.0:                                 # back off along our own line, then slant across
                back = ramp
                while len(Q) > 2 and dist(Q[-2], Q[-1]) < back: back -= dist(Q[-2], Q[-1]); Q.pop()
                u2 = unit(Q[-2], Q[-1]); back = min(back, dist(Q[-2], Q[-1]) * 0.8); Q[-1] = (Q[-1][0] - u2[0] * back, Q[-1][1] - u2[1] * back)
                Q.append(f)
            else: Q[-1] = f
            P = Q if k == -1 else Q[::-1]
        return P
    cables = [[tuple(p) for p in c] for c in R["cables"]]
    cab_segs = [(p, q) for c in cables for p, q in zip(c, c[1:]) if dist(p, q) > 0.5]
    issues, notes = [], []
    # obstacles: drawn blocks (approximate footprints) and texts
    blocks = []
    for pl in R["placements"]:
        if pl["block"] == "SGL_BOX":
            d1, d2 = pl["dyn"].get("Distance1", 5.8), pl["dyn"].get("Distance2", 7.5)
            x0, y0 = pl["pos"][0] - 10, pl["pos"][1] - 7.2; blocks.append((x0, y0, x0 + d2, y0 + d1, pl["dev"]))
        elif pl["block"] not in ("SGL_PO_WD_JO_IN", "SGL_SYM_ARR_DC", "SGL_LBE", "SGL_CAP"):
            x, y = pl["pos"]; fb = (x - 4, y - 4, x + 4, y + 4)
            if pl.get("template"):                         # the block's real outline (a pad is 12 ft deep: LEMON VIA. grazed P5640161)
                f_ = footprint(pl)
                if f_: fb = (min(f_[0], x), min(f_[1], y), max(f_[2], x), max(f_[3], y)) if pl["block"].startswith("SGL_TRAN") else fb
            blocks.append(fb + (pl["dev"],))
    txt_rects = []
    for t in R["texts"]:
        w = CW * len(t["text"]); r_ = math.radians(t.get("rot") or 0)
        P0 = t["pos"]; u = (math.cos(r_), math.sin(r_)); v = (-u[1], u[0])
        txt_rects.append([P0, (P0[0] + u[0] * w, P0[1] + u[1] * w), (P0[0] + u[0] * w + v[0] * H, P0[1] + u[1] * w + v[1] * H), (P0[0] + v[0] * H, P0[1] + v[1] * H)])

    # ---------------------------------------------------------------- R-SHIFT per street
    maps = [[W(q) for q in s["pts"]] for s in SM["streets"]]
    def at_s(P, sp):
        acc = 0
        for p, q in zip(P, P[1:]):
            L = dist(p, q)
            if acc + L >= sp:
                t = (sp - acc) / L if L else 0; return (p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])), unit(p, q)
            acc += L
        return P[-1], unit(P[-2], P[-1])
    def sub(P, s0, s1):
        out = [at_s(P, s0)[0]]; acc = 0
        for p, q in zip(P, P[1:]):
            acc += dist(p, q)
            if s0 < acc < s1: out.append(q)
        out.append(at_s(P, s1)[0]); return out
    streets = []
    for si, s in enumerate(SM["streets"]):
        P = maps[si]; Lp = plen(P)
        # blocks: the street between the places other streets meet or cross it (a road may only step there)
        cuts = []
        for sj, Q in enumerate(maps):
            if sj == si: continue
            for e in (Q[0], Q[-1]):
                pp = poly_proj(e, P)
                if pp and pp[0] <= 6: cuts.append(pp[3])
            for p, q in zip(P, P[1:]):
                for r_, t_ in zip(Q, Q[1:]):
                    uv = seg_x(p, q, r_, t_)
                    if uv and 0 < uv[0] < 1 and 0 < uv[1] < 1: cuts.append(poly_proj((p[0] + uv[0] * (q[0] - p[0]), p[1] + uv[0] * (q[1] - p[1])), P)[3])
        brk = [0.0]
        for c in sorted(cuts):
            if 30 < c < Lp - 30 and c - brk[-1] > 30: brk.append(c)
        brk.append(Lp)
        corridor = max(s.get("width", 0) * FT / 2 + 9, 24)
        blocks_ = []
        for b0, b1 in zip(brk, brk[1:]):
            # sample every 2 ft with the guard's own test (RD2): a parallel cable (|cos| > PAR) beside the street
            n = max(2, int((b1 - b0) / 2)); samp = []
            for k in range(n + 1):
                m, u = at_s(P, b0 + (b1 - b0) * k / n); nrm = (-u[1], u[0]); here = []
                for c, d in cab_segs:
                    v = unit(c, d)
                    if abs(u[0] * v[0] + u[1] * v[1]) < PAR: continue
                    dd, tt, f = proj(m, c, d)
                    if not 0 < tt < 1 and dd > 1: continue
                    o = (f[0] - m[0]) * nrm[0] + (f[1] - m[1]) * nrm[1]
                    if abs(o) <= corridor: here.append(o)
                samp.append(here)
            # a constraint is a cable offset that persists for RUN ft along the block (a real parallel run, not a crossing)
            step = (b1 - b0) / n; need = max(1, min(n + 1, int(math.ceil(RUN / max(step, 1e-6)))))
            cons = []
            for k, here in enumerate(samp):
                for o in here:
                    lo = k; hi = k
                    while lo > 0 and any(abs(o2 - o) < 1.5 for o2 in samp[lo - 1]): lo -= 1
                    while hi < n and any(abs(o2 - o) < 1.5 for o2 in samp[hi + 1]): hi += 1
                    if hi - lo >= need: cons.append(o)
            offs = [o for here in samp for o in here]
            cl = []
            for o in sorted(offs):
                if cl and o - cl[-1][-1] < 1.2: cl[-1].append(o)
                else: cl.append([o])
            lanes = [[min(c), max(c)] for c in cl if len(c) >= max(2, 0.3 * (n + 1))]   # each followed cable's offset span
            near_ = []
            for o in sorted(cons):
                if near_ and o - near_[-1][-1] < 1.2: near_[-1].append(o)
                else: near_.append([o])
            near_ = [[min(c), max(c)] for c in near_]        # every cable running along the block (>= RUN ft), as offset spans
            blocks_.append({"s0": b0, "s1": b1, "lanes": lanes, "followed": bool(lanes), "near": near_, "cons": cons})
        # a followed block sits OFF ft from the nearest cable running beside it (its closest point: a cable skewed to
        # the street is 7 ft off at its closest end) and at least OFF ft from every cable running along the block
        okb = lambda x, b: all(abs(x - c) >= OFF - 0.05 for c in b["cons"])
        at7 = lambda x, b: bool(b["near"]) and abs(lane_d(x, b["near"]) - OFF) <= 0.5
        def cands(bs): return sorted({round(c + sg * OFF, 2) for b in bs for c in b["cons"] for sg in (1, -1)} | {0.0}, key=abs)
        fol = [b for b in blocks_ if b["followed"]]
        # the road stays on the side of each cable the map has the street on (a street within 3 ft of its cable has none)
        def wrong(x, bs): return sum(1 for b in bs for lo, hi in b["near"] if abs((lo + hi) / 2) > 3 and ((lo + hi) / 2) * ((lo + hi) / 2 - x) < 0)
        glob = [x for x in cands(blocks_) if all(okb(x, b) for b in blocks_) and abs(x) <= MAXSHIFT]
        glob = [x for x in glob if not wrong(x, blocks_)]
        best = max(glob, key=lambda x: (sum(1 for b in fol if at7(x, b)), -abs(x)), default=None)
        # a cable skewed to the street cannot be 7 ft off in every block. One shift still serves the whole street when the
        # road is 7 ft off at the closest point and no more than 24 (the corridor) anywhere: a straight street beats steps (S LEMON ST.)
        one = [x for x in glob if fol and min(lane_d(x, b["near"]) for b in fol if b["near"]) <= OFF + 0.5 and max(lane_d(x, b["near"]) for b in fol if b["near"]) <= 24] if fol and any(b["near"] for b in fol) else []
        if best is not None and all(at7(best, b) for b in fol):
            for b in blocks_: b["shift"] = best
        elif one:
            x1 = min(one, key=lambda x: (sum(lane_d(x, b["near"]) for b in fol if b["near"]), abs(x)))
            for b in blocks_: b["shift"] = x1; b["one"] = True
        else:
            for b in fol:
                own = [x for x in cands([b]) if okb(x, b) and at7(x, b)]
                if own: b["shift"] = min(own, key=lambda x: (wrong(x, [b]), abs(x))); b["wrong"] = wrong(b["shift"], [b])
                else: b["shift"] = 0.0; issues.append(f"{s['id']} {s.get('name') or ''}: no place 7 ft clear of the cables at {b['s0']:.0f}-{b['s1']:.0f} ft")
            # stretches no cable follows keep a neighbouring shift when it is clear there (no snap back to the map line)
            for i, b in enumerate(blocks_):
                if "shift" in b: continue
                nb = [blocks_[j]["shift"] for j in (i - 1, i + 1) if 0 <= j < len(blocks_) and "shift" in blocks_[j]]
                ok = [x for x in nb + [0.0] if okb(x, b)]
                b["shift"] = ok[0] if ok else min((x for x in cands([b]) if okb(x, b)), key=abs, default=0.0)
        for b in blocks_:
            if abs(b["shift"]) > MAXSHIFT: issues.append(f"{s['id']} {s.get('name') or ''}: moved {b['shift']:.1f} ft off the map line at {b['s0']:.0f}-{b['s1']:.0f} ft")
        pts = []
        for bk in blocks_:
            seg = offset_poly(sub(P, bk["s0"], bk["s1"]), bk["shift"])
            pts += seg if not pts else seg[(1 if dist(seg[0], pts[-1]) < 0.05 else 0):]
        s["blocks"] = [{k: (round(v, 2) if isinstance(v, float) else v) for k, v in b.items() if k != "cons"} for b in blocks_]
        s["shift_ft"] = round(max((b["shift"] for b in blocks_), key=abs), 2)
        s["lanes_ft"] = sorted({round(c, 2) for b in blocks_ for l in b["lanes"] for c in l})
        s["cover"] = round(sum(b["s1"] - b["s0"] for b in blocks_ if b["followed"]) / max(Lp, 1), 2)
        streets.append({"src": s, "pts": simplify(unloop(pts), 0.2), "map": P})

    # ---------------------------------------------------------------- R-TEE: ends that met another street meet its road
    for i, st in enumerate(streets):
        for k in (0, -1):
            # the map often stops a single-line street at the EDGE of a wider street, or a little short of it: an end
            # tees into the street it touches (6 ft) or the street its own line runs into within that street's
            # half width + 6 ft (at most 30 ft)
            e_map = st["map"][k]; e_in = st["map"][1] if k == 0 else st["map"][-2]; best = None
            for j, o in enumerate(streets):
                if j == i: continue
                pp = poly_proj(e_map, o["map"])
                if pp and pp[0] <= 6.0 and (best is None or pp[0] < best[0]): best = (pp[0], j)
                reach = min(30.0, max(6.0, o["src"].get("width", 0) * FT / 2 + 6))
                L_ = dist(e_in, e_map)
                for p, q in zip(o["map"], o["map"][1:]):
                    uv = seg_x(e_in, e_map, p, q)
                    if uv and 0 <= uv[1] <= 1 and uv[0] >= 1:
                        dd = (uv[0] - 1) * L_
                        if dd <= reach and (best is None or dd < best[0]): best = (dd, j)
            if not best: continue
            o = streets[best[1]]; P = st["pts"]
            a_, b_ = (P[1], P[0]) if k == 0 else (P[-2], P[-1])
            hit = None
            for p, q in zip(o["pts"], o["pts"][1:]):
                uv = seg_x(a_, b_, p, q)
                if uv and -0.2 <= uv[1] <= 1.2 and uv[0] > 0.3 and (hit is None or abs(uv[0] - 1) < abs(hit[0] - 1)): hit = uv
            if hit and abs(hit[0] - 1) * dist(a_, b_) < 30 + best[0]:
                newp = (a_[0] + (b_[0] - a_[0]) * hit[0], a_[1] + (b_[1] - a_[1]) * hit[0])
                if k == 0: P[0] = newp
                else: P[-1] = newp
                st.setdefault("tees", []).append(o["src"]["id"])

    # a road never sticks past the road it meets: a stub of under 12 ft beyond its last crossing is cut back
    for i, st in enumerate(streets):
        P = st["pts"]
        for k in (0, -1):
            if len(P) < 2: break
            Q = P if k == -1 else P[::-1]
            acc = 0.0; cut = None
            for jj in range(len(Q) - 1, 0, -1):
                a_, b_ = Q[jj - 1], Q[jj]; L_ = dist(a_, b_)
                for j, o in enumerate(streets):
                    if j == i: continue
                    for p, q in zip(o["pts"], o["pts"][1:]):
                        uv = seg_x(a_, b_, p, q)
                        if uv and 0 <= uv[0] <= 1 and 0 <= uv[1] <= 1:
                            back = acc + (1 - uv[0]) * L_
                            if 0.5 < back < 12 and (cut is None or back < cut[0]): cut = (back, jj, (a_[0] + uv[0] * (b_[0] - a_[0]), a_[1] + uv[0] * (b_[1] - a_[1])))
                acc += L_
                if acc >= 12: break
            if cut:
                Q = Q[:cut[1]] + [cut[2]]
                P[:] = Q if k == -1 else Q[::-1]; st.setdefault("tees", []).append("trimmed")
    # two pieces of one street that stop facing each other (parallel within 20 deg, the other end up to 30 ft ahead
    # and up to 10 ft to the side: a step where the shift changes at an intersection) are joined
    ends = [(i, k) for i in range(len(streets)) for k in (0, -1) if len(streets[i]["pts"]) >= 2]
    for i, k in ends:
        P = streets[i]["pts"]; e, e_in = (P[0], P[1]) if k == 0 else (P[-1], P[-2]); u = unit(e_in, e)
        best = None
        for j, kk in ends:
            if j == i: continue
            Q = streets[j]["pts"]; f, f_in = (Q[0], Q[1]) if kk == 0 else (Q[-1], Q[-2]); v = unit(f_in, f)
            d_ = dist(e, f)
            if not 0.5 < d_ < 30: continue
            along = (f[0] - e[0]) * u[0] + (f[1] - e[1]) * u[1]; side = abs((f[0] - e[0]) * u[1] - (f[1] - e[1]) * u[0])
            if u[0] * -v[0] + u[1] * -v[1] > math.cos(math.radians(20)) and -2 <= along <= 30 and side <= 10:
                if best is None or d_ < best[0]: best = (d_, f)
        if best:
            if k == 0: P.insert(0, best[1])
            else: P.append(best[1])
            streets[i].setdefault("tees", []).append("joined")

    # drawn ends still short of a road their own line runs into (30 ft) are carried onto it (the same test as RD5)
    for _ in range(2):
        for i, st in enumerate(streets):
            P = st["pts"]
            if len(P) < 2: continue
            for k in (0, -1):
                e, e_in = (P[0], P[1]) if k == 0 else (P[-1], P[-2])
                if any(proj(e, p, q)[0] < 4 for p, q in zip(cloud, cloud[1:] + cloud[:1])): continue
                others = [o["pts"] for j, o in enumerate(streets) if j != i]
                if min((poly_proj(e, Q)[0] for Q in others), default=99) <= 1.0: continue
                hit = tee_ahead(e, e_in, others)
                if hit:
                    if k == 0: P.insert(0, hit[2])
                    else: P.append(hit[2])
                    st.setdefault("tees", []).append("ahead")

    # ---------------------------------------------------------------- R-BOW: round blocks, not through them
    # blocks that touch or nearly touch (3 ft) are one obstacle: a bow round one must not end inside its neighbour
    obst = [list(b_[:4]) + [[b_[4]]] for b_ in blocks]; merged = True
    while merged:
        merged = False
        for i in range(len(obst)):
            for j in range(i + 1, len(obst)):
                A, B = obst[i], obst[j]
                if not (A[2] + 3 < B[0] or B[2] + 3 < A[0] or A[3] + 3 < B[1] or B[3] + 3 < A[1]):
                    obst[i] = [min(A[0], B[0]), min(A[1], B[1]), max(A[2], B[2]), max(A[3], B[3]), A[4] + B[4]]; del obst[j]; merged = True; break
            if merged: break
    def cable_conflicts(path):
        """the guard's tests on a candidate detour: cable crossings and stretches along a cable (RD2)."""
        n = 0
        for p, q in zip(path, path[1:]):
            u = unit(p, q); L = dist(p, q)
            for c, d in cab_segs:
                uv = seg_x(p, q, c, d)
                if uv and 0 < uv[0] < 1 and 0 < uv[1] < 1: n += 1
            k_ = max(1, int(L / 2))
            for k in range(k_ + 1):
                m = (p[0] + (q[0] - p[0]) * k / k_, p[1] + (q[1] - p[1]) * k / k_)
                if any(abs(u[0] * unit(c, d)[0] + u[1] * unit(c, d)[1]) > PAR and proj(m, c, d)[0] < OFF - 1 and 0 < proj(m, c, d)[1] < 1 for c, d in cab_segs): n += 0.5
        return n
    BOWED = set()
    def tidy(P):
        """corners a detour no longer needs go: straight on to the next one when that stays clear of blocks and cables"""
        def hits(p, q):
            return any(not (max(p[0], q[0]) <= b[0] - 1 or min(p[0], q[0]) >= b[2] + 1 or max(p[1], q[1]) <= b[1] - 1 or min(p[1], q[1]) >= b[3] + 1)
                       and (in_poly(p, bx) or any((uv := seg_x(p, q, bx[k], bx[(k + 1) % 4])) and 0 <= uv[0] <= 1 and 0 <= uv[1] <= 1 for k in range(4)))
                       for b in obst for bx in ([(b[0] - 1, b[1] - 1), (b[2] + 1, b[1] - 1), (b[2] + 1, b[3] + 1), (b[0] - 1, b[3] + 1)],))
        P = list(P); go = True
        while go:
            go = False
            for i in range(1, len(P) - 1):
                if P[i] in BOWED and proj(P[i], P[i - 1], P[i + 1])[0] < 10 and not hits(P[i - 1], P[i + 1]) and cable_conflicts([P[i - 1], P[i + 1]]) <= cable_conflicts(P[i - 1:i + 2]):
                    del P[i]; go = True; break
        out = [P[0]]
        for p in P[1:]:
            if dist(p, out[-1]) >= 1.5 or p is P[-1]: out.append(p)
        return out
    def bow(P):
        out = list(P); changed = True; guard = 0
        # a street corner a block stands on: the road cuts the corner past the block when that is clear (P5640161)
        inb = lambda p, g=2.0: any(b[0] - g < p[0] < b[2] + g and b[1] - g < p[1] < b[3] + g for b in obst)
        i = 1
        while i < len(out) - 1:
            if inb(out[i]):
                j = i
                while j + 1 < len(out) - 1 and inb(out[j + 1]): j += 1
                p, q = out[i - 1], out[j + 1]; n_ = max(2, int(dist(p, q) / 0.5))
                if all(proj(v, p, q)[0] < 12 for v in out[i:j + 1]) and not any(inb((p[0] + (q[0] - p[0]) * k / n_, p[1] + (q[1] - p[1]) * k / n_), 1.0) for k in range(n_ + 1)):
                    del out[i:j + 1]; continue
            i += 1
        for i, p in enumerate(out):                        # a corner of the road inside a block first steps out of it
            for b in obst:
                x0, y0, x1, y1 = b[0] - 2.0, b[1] - 2.0, b[2] + 2.0, b[3] + 2.0
                if x0 < p[0] < x1 and y0 < p[1] < y1:
                    p = out[i] = min([(x0, p[1]), (x1, p[1]), (p[0], y0), (p[0], y1)], key=lambda q: dist(p, q))
        while changed and guard < 40:
            changed = False; guard += 1
            for b in obst:
                x0, y0, x1, y1 = b[0] - 1.5, b[1] - 1.5, b[2] + 1.5, b[3] + 1.5
                for i, (p, q) in enumerate(zip(out, out[1:])):
                    if max(p[0], q[0]) < x0 or min(p[0], q[0]) > x1 or max(p[1], q[1]) < y0 or min(p[1], q[1]) > y1: continue
                    ts = []
                    for cx, cy, dx, dy in ((x0, y0, x1 - x0, 0), (x1, y0, 0, y1 - y0), (x1, y1, x0 - x1, 0), (x0, y1, 0, y0 - y1)):
                        uv = seg_x(p, q, (cx, cy), (cx + dx, cy + dy))
                        if uv and 0 <= uv[0] <= 1 and 0 <= uv[1] <= 1: ts.append(uv[0])
                    if len(ts) < 2: continue
                    t0, t1 = min(ts), max(ts); u = unit(p, q); nrm = (-u[1], u[0])
                    e0 = (p[0] + (q[0] - p[0]) * t0, p[1] + (q[1] - p[1]) * t0); e1 = (p[0] + (q[0] - p[0]) * t1, p[1] + (q[1] - p[1]) * t1)
                    cs = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
                    e0b = (e0[0] - u[0] * 1.0, e0[1] - u[1] * 1.0); e1b = (e1[0] + u[0] * 1.0, e1[1] + u[1] * 1.0)
                    opts = []
                    for sg in (1, -1):        # both sides; keep the one clear of cables, then the shallower
                        dp = max(0.0, max(sg * ((c[0] - e0[0]) * nrm[0] + (c[1] - e0[1]) * nrm[1]) for c in cs)) + 0.5
                        a_ = (e0b[0] + nrm[0] * sg * dp, e0b[1] + nrm[1] * sg * dp); b_ = (e1b[0] + nrm[0] * sg * dp, e1b[1] + nrm[1] * sg * dp)
                        # of two equal ways round, the one on the side the road comes from and goes to
                        link = (dist(out[i - 1], a_) if i > 0 else 0) + (dist(b_, out[i + 2]) if i + 2 < len(out) else 0)
                        opts.append((cable_conflicts([a_, b_]) * 30 + dp + 2.0 * link, [e0b, a_, b_, e1b]))
                    det = min(opts)[1]
                    out = out[:i + 1] + det + out[i + 1:]; BOWED.update(det + [out[i], out[i + 5]])
                    notes.append(f"road bowed round {'+'.join(b[4])}"); changed = True; break
                if changed: break
        return out
    for st in streets: st["pts"] = tidy(unloop(bow(st["pts"])))
    # ends left a little off the road beside them (a bow, a step, a trim) go onto it
    for i, st in enumerate(streets):
        P = st["pts"]
        for k in (0, -1):
            e = P[k]
            if len(P) < 2 or any(proj(e, p, q)[0] < 4 for p, q in zip(cloud, cloud[1:] + cloud[:1])): continue
            near = min((poly_proj(e, o["pts"]) for j, o in enumerate(streets) if j != i and len(o["pts"]) > 1), key=lambda x: x[0], default=None)
            if near and 0.05 < near[0] <= 12.5: P[k] = near[2]

    # ---------------------------------------------------------------- R-CLIP + output pieces
    roads = []
    for st in streets:
        for piece in (join_drawn(p_, DROADS) for p_ in clip_to(st["pts"], cloud, COVER)):
            roads.append({"street": st["src"]["id"], "name": st["src"].get("name"), "pts": piece, "shift_ft": st["src"]["shift_ft"], "bows": sum(1 for n_ in notes if n_.startswith("road bowed")),
                          "kind": st["src"]["kind"], "lanes_ft": st["src"].get("lanes_ft")})

    # a scrap of road cut off at the cloud's edge that touches no other road is left out
    roads[:] = [r for r in roads if plen(r["pts"]) >= 45 or any(poly_proj(e, o)[0] < 2 for e in (r["pts"][0], r["pts"][-1]) for o in [q["pts"] for q in roads if q is not r] + DROADS)]

    # ---------------------------------------------------------------- R-NAME
    def rect_of(c, rot, s_):
        w = CW * len(s_); r_ = math.radians(rot); u = (math.cos(r_), math.sin(r_)); v = (-u[1], u[0])
        P0 = (c[0] - u[0] * w / 2 - v[0] * H / 2, c[1] - u[1] * w / 2 - v[1] * H / 2)
        return [P0, (P0[0] + u[0] * w, P0[1] + u[1] * w), (P0[0] + u[0] * w + v[0] * H, P0[1] + u[1] * w + v[1] * H), (P0[0] + v[0] * H, P0[1] + v[1] * H)]
    def rect_hits(rc):
        n = 0
        xs = [p[0] for p in rc]; ys = [p[1] for p in rc]; bb = (min(xs), min(ys), max(xs), max(ys))
        for p, q in cab_segs + [(p, q) for r in roads for p, q in zip(r["pts"], r["pts"][1:]) if r is not cur_road]:
            if max(p[0], q[0]) < bb[0] or min(p[0], q[0]) > bb[2] or max(p[1], q[1]) < bb[1] or min(p[1], q[1]) > bb[3]: continue
            if any(seg_x(p, q, rc[i], rc[(i + 1) % 4]) and 0 <= seg_x(p, q, rc[i], rc[(i + 1) % 4])[0] <= 1 and 0 <= seg_x(p, q, rc[i], rc[(i + 1) % 4])[1] <= 1 for i in range(4)) \
                    or in_poly(p, rc): n += 1
        for b in blocks:
            if not (b[2] < bb[0] or b[0] > bb[2] or b[3] < bb[1] or b[1] > bb[3]): n += 2
        for tr in txt_rects + placed:
            txs = [p[0] for p in tr]; tys = [p[1] for p in tr]
            if not (max(txs) < bb[0] or min(txs) > bb[2] or max(tys) < bb[1] or min(tys) > bb[3]): n += 2
        return n
    names, placed = [], []
    for st in streets:
        for l in st["src"].get("labels", []):
            if l["name"] in NAMES: l["name"] = NAMES[l["name"]]; l["fixed"] = True
    allnames = {l["name"] for st in streets for l in st["src"].get("labels", [])}
    PLACES = [(l["name"], W(l["at"]), st) for st in streets for l in st["src"].get("labels", [])]
    def aligned(a_, st_a, b_, st_b, tol=120.0):
        """two labels on one street line: both streets run the same way there and the second label lies on the first's line"""
        ua, ub = poly_proj(a_, st_a["map"])[4], poly_proj(b_, st_b["map"])[4]
        return abs(ua[0] * ub[0] + ua[1] * ub[1]) > 0.94 and abs((b_[0] - a_[0]) * ua[1] - (b_[1] - a_[1]) * ua[0]) <= tol
    core_ = lambda x: [w_ for w_ in x.split() if w_ not in ("N", "S", "E", "W") and not w_.endswith(".")]
    def complete(nm, street_name, at=None, st=None):
        if at is not None and not any(l.get("fixed") and l["name"] == nm for l in st["src"].get("labels", [])):
            same = [n_ for n_, b_, o in PLACES if core_(n_) == core_(nm) and len(n_.split()) > len(nm.split()) and aligned(at, st, b_, o)]
            if same: return max(same, key=len)                                                # LAWRENCE AVE. -> S LAWRENCE AVE.
            if nm.split()[-1].endswith("."): return nm
            w_ = nm.split()
            if w_[0] in ("N", "S", "E", "W"):                                                 # E ELM -> E ELM AVE. (known from the other sheets)
                from streets import norm_name, known_name
                import streets as _st
                known_name("x" * 8); k_ = [x for x in _st.KNOWN if x.rsplit(" ", 1)[0] == nm and x != nm]
                return norm_name(k_[0]) if len(k_) == 1 else nm
            return nm + " VIA."                                                               # a bare name is a private street (Ash: MAGNOLIA VIA.)
        return nm if at is not None or any(nm == x for x in NAMES.values()) else _complete(nm, street_name)
    def _complete(nm, street_name):
        w = nm.split()
        if street_name and set(w) < set(street_name.split()): return street_name            # LEMON -> N LEMON ST.
        if not w[-1].endswith("."):                                                           # N LAWRENCE -> N LAWRENCE AVE.
            core = [x for x in w if x not in ("N", "S", "E", "W")]
            for o in allnames:
                ow = o.split()
                if o != nm and ow[-1].endswith(".") and [x for x in ow[:-1] if x not in ("N", "S", "E", "W")] == core: return nm + " " + ow[-1]
        return nm
    for st in streets:
        if st["src"].get("name"):
            lb = next((l for l in st["src"]["labels"] if l["name"] == st["src"]["name"]), st["src"]["labels"][0])
            st["src"]["name"] = complete(lb["name"], None, W(lb["at"]), st)
    for r in roads: r["name"] = next(st["src"].get("name") for st in streets if st["src"]["id"] == r["street"])
    for st in streets:
        for lab in st["src"].get("labels", []):
            at = W(lab["at"]); nm = complete(lab["name"], st["src"].get("name"), at, st)
            if any(in_poly(at, c_) for c_ in COVER): st["src"].setdefault("name_here", False); continue                                  # the sheet drawn first prints it
            if not in_poly(at, cloud): notes.append(f"{nm}: label outside the scope"); st["src"].setdefault("name_here", False); continue
            st["src"]["name_here"] = True
            cand_roads = [r for r in roads if r["street"] == st["src"]["id"]]
            if not cand_roads: notes.append(f"{nm}: its street is outside the scope"); continue
            best = None
            for r in cand_roads:
                cur_road = r
                pp = poly_proj(at, r["pts"])
                for ds in [0, 6, -6, 12, -12, 20, -20, 30, -30, 45, -45, 60, -60]:
                    s0 = pp[3] + ds; acc = 0
                    for p, q in zip(r["pts"], r["pts"][1:]):
                        L = dist(p, q)
                        if acc + L >= s0 >= acc and L >= CW * len(nm) * 0.6:
                            t = (s0 - acc) / L; m = (p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1]))
                            ang = math.degrees(math.atan2(q[1] - p[1], q[0] - p[0]))
                            while ang <= -80: ang += 180      # a name on a vertical road reads up, on its left, as the cable text does
                            while ang > 100: ang -= 180
                            for side in (1, -1):              # on top of the line; the other side only if it collides
                                rr = math.radians(ang); nv = (-math.sin(rr) * side, math.cos(rr) * side)
                                c = (m[0] + nv[0] * (2.7 + H / 2), m[1] + nv[1] * (2.7 + H / 2))
                                sc = rect_hits(rect_of(c, ang, nm)) * 100 + abs(ds) + (5 if side < 0 else 0)
                                if best is None or sc < best[0]: best = (sc, c, ang, nm)
                            break
                        acc += L
            if best:
                if any(n_["text"] == nm and dist(n_["c"], best[1]) < 150 for n_ in names + DNAMES): continue   # the map repeats it close by
                names.append({"text": nm, "c": best[1], "rot": best[2], "hits": best[0] // 100, "street": st["src"]["id"]})
                placed.append(rect_of(best[1], best[2], nm))
                if best[0] >= 100: issues.append(f"name {nm}: no clear spot on its road ({best[0] // 100} collisions)")

    # ---------------------------------------------------------------- R-RR
    rr = []
    if a.pdf:
        import pymupdf as fitz
        s_, ax, ay, bx, by = map(float, a.to_ref.split(","))
        RF = lambda q: W((ax + s_ * (q[0] - bx), ay + s_ * (q[1] - by)))
        segs = []
        for g in fitz.open(a.pdf)[a.page].get_drawings():
            c = g.get("color")
            if c and g.get("type") == "s" and abs(c[0] - 0.24) < 0.03 and abs(c[2] - 0.36) < 0.03:
                for it in g["items"]:
                    if it[0] == "l": segs.append((RF(it[1]), RF(it[2])))
        # each track its own line: two rails -> their centreline, a track the map draws with one line -> that line. The
        # street model's pairing and chaining do it, at twice the size (rails stand 1.2-3.7 apart, streets 4-6)
        import streets as _st
        ded = {tuple(sorted([(round(p[0], 1), round(p[1], 1)), (round(q[0], 1), round(q[1], 1))])): (p, q) for p, q in segs if dist(p, q) > 0.1}
        K_ = 2.0 / FT
        tracks = _st.build([((p[0] * K_, p[1] * K_), (q[0] * K_, q[1] * K_)) for p, q in ded.values()], [], 10.0)["streets"] if ded else []
        # a track that runs along the cloud's scalloped edge is not cut at every scallop: the scope reaches 25 ft past it
        def in_scope(q): return (in_poly(q, cloud) or any(proj(q, c, d)[0] <= 25 for c, d in zip(cloud, cloud[1:] + cloud[:1]))) and not any(in_poly(q, o) for o in COVER)
        def scope_parts(P):
            pts = [(p[0] + (q[0] - p[0]) * k / n, p[1] + (q[1] - p[1]) * k / n) for p, q in zip(P, P[1:]) for n in (max(1, int(dist(p, q) / 2)),) for k in range(n)] + [P[-1]]
            out, cur = [], []
            for q in pts:
                if in_scope(q): cur.append(q)
                elif cur: out.append(cur); cur = []
            return [simplify(c, 1.5) for c in out + [cur] if len(c) > 1]
        seen_tr = []
        for t_ in sorted(tracks, key=lambda t_: -plen(t_["pts"])):
            P_ = [(x / K_, y / K_) for x, y in t_["pts"]]
            if plen(P_) < 60: continue
            # rails of two lines side by side pair twice: a second centreline within 12 ft of a longer one goes
            if any(sum(poly_proj(q, o)[0] <= 12 for q in P_) > 0.7 * len(P_) for o in seen_tr): continue
            seen_tr.append(P_)
            for piece in (join_drawn(p_, DRR) for p_ in scope_parts(simplify(P_, 2.0))):
                if plen(piece) < 80: continue
                smp = [(p[0] + (q[0] - p[0]) * k / 10, p[1] + (q[1] - p[1]) * k / 10) for p, q in zip(piece, piece[1:]) for k in range(10)]
                if sum(in_poly(q, cloud) for q in smp) < 0.5 * len(smp): continue      # a siding just outside the cloud
                # bow round vault boxes it passes through (Ash keeps the RR clear of V5770309)
                out = [piece[0]]
                for p, q in zip(piece, piece[1:]):
                    hit = [b for b in blocks if b[4] and N["devices"].get(b[4], {}).get("vault")
                           and proj(((b[0] + b[2]) / 2, (b[1] + b[3]) / 2), p, q)[0] < max(b[2] - b[0], b[3] - b[1]) / 2 + 4]
                    for b in sorted(hit, key=lambda b: dist(p, ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2))):
                        uu = unit(p, q); top = b[3] + 4
                        e0 = (b[0] - 6, p[1] + (b[0] - 6 - p[0]) * uu[1] / (uu[0] or 1e-9)); e1 = (b[2] + 6, p[1] + (b[2] + 6 - p[0]) * uu[1] / (uu[0] or 1e-9))
                        out += [e0, (b[0] - 2, top), (b[2] + 2, top), e1]; notes.append(f"RR bowed over vault box of {b[4]}")
                    out.append(q)
                rr.append(out)

    rr = meet(rr)

    # ---------------------------------------------------------------- job
    TPL = {e["handle"]: e for e in json.load(open(TPL_FILE))["entities"]}; s0 = TPL[TXT_SRC]
    creates, copies, edits = [], [], []
    for r in roads:
        creates.append({"type": "polyline", "layer": SL, "colorIndex": COL, "points": [{"x": round(x, 4), "y": round(y, 4)} for x, y in r["pts"]]})
    for p in rr:
        creates.append({"type": "polyline", "layer": "MISC", "linetype": "RR", "points": [{"x": round(x, 4), "y": round(y, 4)} for x, y in p]})
    def text(sx, c, rot, layer, color):
        w = CW * len(sx); r_ = math.radians(rot); u = (math.cos(r_), math.sin(r_)); v = (-u[1], u[0])
        pos = (c[0] - u[0] * w / 2 - v[0] * H / 2, c[1] - u[1] * w / 2 - v[1] * H / 2)
        cid = f"t{len(copies)}"
        copies.append({"id": cid, "handles": [TXT_SRC], "dx": round(pos[0] + text_turn_fix(rot)[0] - s0["position"]["x"], 4), "dy": round(pos[1] + text_turn_fix(rot)[1] - s0["position"]["y"], 4)})
        e = {"ref": f"{cid}:{TXT_SRC}", "text": sx}
        if rot: e["rotationDeg"] = round(rot % 360, 4)
        if layer != s0["layer"]: e["layer"] = layer
        if color is not None: e["colorIndex"] = color
        edits.append(e)
    for n_ in names: text(n_["text"], n_["c"], n_["rot"], SL, COL)
    for p in rr:
        L = plen(p); acc = 0; mid = L / 2
        if L < 250: continue                               # a short end of a track takes no label of its own
        for q0, q1 in zip(p, p[1:]):
            if acc + dist(q0, q1) >= mid:
                t = (mid - acc) / dist(q0, q1); m = (q0[0] + t * (q1[0] - q0[0]), q0[1] + t * (q1[1] - q0[1]))
                ang = math.degrees(math.atan2(q1[1] - q0[1], q1[0] - q0[0]))
                ang = ang - 180 if ang > 90 else ang + 180 if ang <= -90 else ang
                rr_ = math.radians(ang); text("AT & SF RR", (m[0] - math.sin(rr_) * (6.5 + H / 2), m[1] + math.cos(rr_) * (6.5 + H / 2)), ang, "MISC", None); break
            acc += dist(q0, q1)
    erase = []
    if a.erase:
        q = json.load(open(a.erase)); erase = [e["handle"] for e in (q.get("entities") or q.get("result", {}).get("entities", []))]
    json.dump({"version": 1, "creates": creates, "copies": copies, "edits": edits, "erase": erase}, open(a.out, "w"), indent=1)
    rep = {"roads": roads, "names": names, "rr": rr, "issues": issues, "notes": notes,
           "streets": [{k: s[k] for k in ("id", "name", "name_here", "kind", "shift_ft", "cover", "lanes_ft", "blocks") if k in s} for s in SM["streets"]],
           "blocks": blocks, "cables": cables, "cloud": cloud, "texts": R["texts"], "drawn_roads": DROADS, "cover": COVER}
    json.dump(rep, open(a.out.replace(".json", ".report.json"), "w"), indent=1)
    print(f"{len(roads)} road pieces ({sum(1 for s in SM['streets'] if abs(s.get('shift_ft', 0)) > 0)} streets shifted beside cables), "
          f"{len(names)} names, {len(rr)} railroad lines; issues {len(issues)}")
    for i in issues: print("  ", i)


if __name__ == "__main__":
    main()
