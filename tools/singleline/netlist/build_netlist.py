"""Stage 2 of the single line pipeline: reader output -> NETLIST (what is connected to what).

    python build_netlist.py <extract.json> <inventory.json> <text.json> <out netlist.json>
        [--pdf <pdf> --page <index0> --to-ref s,ax,ay,bx,by]   (per-piece line patterns from the map; strongly advised)
        [--overrides <ovr.json>] [--circuit CIRCUIT-8] [--sheet name]

The netlist is the single source of truth for connectivity. Layout and drafting never decide what connects; they only
draw the netlist. Every cable end is resolved here, once, to exactly one of:
    <device>.<terminal>  a device terminal (switch way, PME way, pothead apex/base, transformer, sub, box, pole, BLF side)
    J<n>                 a junction: cable ends meeting, or a tee into another cable's side
    E...                 the sheet's scope boundary: continues on another sheet
    O...                 open: a READ error to fix (reader rule or per-job override), never patched in layout

Three general rules (QC review of the first prototype, 2026-12-07):
 1. Split at every touch. Ends that meet are clustered into one junction, and ANY run passing through a junction point,
    a pole, a box or an in-line device is split there. A traced A->B->A spike is a branch: it becomes a stub to the
    terminal at its tip. A pothead / BLF side with nothing on it takes a stub from the run beside it.
 2. Symbols first, labels attach to them. Poles are the map's pole symbols; pole numbers (and box / transformer
    numbers) are assigned to the nearest unnamed symbol, one to one; a label never makes a device. A P-number printed
    beside a PME is that PME's pad number. Strokes inside a pole switch's footprint are the switch, not cable; the
    switch sits where those strokes are.
 3. Linetype per piece, from the map's stroke under that piece (ink cover, ticks, dashes), then topology constraints:
    pothead apex side UG, base side OH; cables on switch ways, BS switches and structure boxes UG; phase count never
    rises downstream of a 1-phase piece (walked from the sub).
Coordinates are the page's reference frame (registration to_ref units, y down).
"""
import json, math, sys, re, argparse, collections, os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

CAP_WAY = 1.6        # PME way terminal
WAY_DX, WAY_DY = 1.3, 7.5   # switch way / junction leg: a narrow vertical column under the way
CAP_PH = 4.6         # pothead apex or base (map cables stop 3-4.5 short of the triangle)
CAP_TRAN = 8.6       # transformer symbol (pad boxes: the cable stops at the box edge, ~7 from its centre)
CAP_TIE = 3.5        # tie arrow
CAP_JOIN = 1.6       # cable end to cable end / side
CAP_POLE_ON = 2.2    # pole symbol on a cable's interior
CAP_POLE_END = 4.0   # cable end at a pole (a pole symbol breaks a dashed run)
CAP_EDGE = 6.0       # cable end this close to the cloud = leaves the sheet
BOX_PAD = 1.5
BLF_REACH = 7.5      # cable ends on either side of a BLF squiggle
PS_REACH, PS_ARM_LEN = 20.0, 12.0   # short strokes this close to a pole switch (circle or line point) are its arms/bars
SPIKE_TIP = 4.6      # a spike tip this close to a terminal is a branch to it
STUB_REACH = 6.5     # an empty pothead / BLF side takes a stub from a run this close
LABEL_REACH = 14.0   # a printed number attaches to an unnamed symbol this close
FT = 3.0


def dist(a, b): return math.hypot(a[0] - b[0], a[1] - b[1])


def proj(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]; L2 = dx * dx + dy * dy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2))
    f = (a[0] + t * dx, a[1] + t * dy)
    return dist(p, f), t, f


def poly_proj(p, pts):
    """Nearest point on a polyline: (distance, segment index, t, foot, arc-length position)."""
    best = None; s0 = 0.0
    for i, (a, b) in enumerate(zip(pts, pts[1:])):
        d, t, f = proj(p, a, b)
        if best is None or d < best[0]: best = (d, i, t, f, s0 + t * dist(a, b))
        s0 += dist(a, b)
    return best


def plen(pts): return sum(dist(a, b) for a, b in zip(pts, pts[1:]))


def cut(pts, s_list):
    out, cur, s0, k = [], [pts[0]], 0.0, 0
    s_list = sorted(s for s in s_list if 1e-6 < s < plen(pts) - 1e-6)
    for a, b in zip(pts, pts[1:]):
        L = dist(a, b)
        while k < len(s_list) and s_list[k] <= s0 + L:
            t = (s_list[k] - s0) / L if L else 0
            f = (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
            cur.append(f); out.append(cur); cur = [f]; k += 1
        cur.append(b); s0 += L
    out.append(cur)
    return [[q for j, q in enumerate(pc) if j == 0 or dist(q, pc[j - 1]) > 1e-6] for pc in out]


def in_poly(p, poly):
    c = False; n = len(poly)
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        if (a[1] > p[1]) != (b[1] > p[1]) and p[0] < (b[0] - a[0]) * (p[1] - a[1]) / (b[1] - a[1]) + a[0]: c = not c
    return c


def edge_dist(p, poly): return min(proj(p, a, b)[0] for a, b in zip(poly, poly[1:] + poly[:1]))


def assign(labels, symbols, reach):
    """One-to-one: (label name, label pos) -> symbol index, closest pairs first, within reach."""
    pairs = sorted((dist(lp, sp), li, si) for li, (_, lp) in enumerate(labels) for si, sp in enumerate(symbols) if dist(lp, sp) <= reach)
    ul, us, out = set(), set(), {}
    for d, li, si in pairs:
        if li in ul or si in us: continue
        ul.add(li); us.add(si); out[si] = labels[li][0]
    # a label left without a symbol takes one whose label can step over to a free symbol within reach (Putter B2:
    # 973381E took 973380E's pole, the nearer to both, leaving its own pole unnamed and 973380E homeless)
    li_of = {si: li for d, li, si in pairs if si in out and labels[li][0] == out[si]}
    for li, (nm, lp) in enumerate(labels):
        if li in ul: continue
        for si in sorted((si for si, sp in enumerate(symbols) if si in out and dist(lp, sp) <= reach), key=lambda si: dist(lp, symbols[si])):
            l2 = li_of.get(si)
            if l2 is None: continue
            free = [s2 for s2, sp in enumerate(symbols) if s2 not in out and dist(labels[l2][1], sp) <= reach]
            if not free: continue
            s2 = min(free, key=lambda s2: dist(labels[l2][1], symbols[s2]))
            out[s2] = labels[l2][0]; li_of[s2] = l2; out[si] = nm; li_of[si] = li; ul.add(li); break
    # last: a label still homeless takes a free symbol a little past reach (a long number centred 15 units off its pole:
    # Putter B2 4761478E); only symbols nothing else claims
    for li, (nm, lp) in enumerate(labels):
        if li in ul: continue
        free = [si for si, sp in enumerate(symbols) if si not in out and dist(lp, sp) <= reach * 1.15]
        if free: si = min(free, key=lambda si: dist(lp, symbols[si])); out[si] = nm; ul.add(li)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("extract"); ap.add_argument("inventory"); ap.add_argument("text"); ap.add_argument("out")
    ap.add_argument("--overrides"); ap.add_argument("--circuit", default="CIRCUIT-8"); ap.add_argument("--sheet", default="")
    ap.add_argument("--pdf"); ap.add_argument("--page", type=int); ap.add_argument("--to-ref"); ap.add_argument("--symbols"); ap.add_argument("--census")
    a = ap.parse_args()
    EX, INV = json.load(open(a.extract)), json.load(open(a.inventory))
    TXT = [l for l in json.load(open(a.text))["lines"] if l.get("c_ref")]
    OVR = json.load(open(a.overrides)) if a.overrides else {}
    for fx in OVR.get("text", []):                         # a half-read label a person read off the map
        for l in TXT:
            if l["text"].strip() == fx["read"] and dist(l["c_ref"], fx["at"]) < 3: l["text"] = fx["text"]
    cloud = [tuple(p) for p in EX["cloud"]]
    STK = None
    if a.pdf:
        from strokes import PageStrokes
        STK = PageStrokes(a.pdf, a.page, a.to_ref)
    # the page's own frame (purple 0.66,0,1 strokes): a run that ends on it leaves the sheet (Complex C1 up Lemon St)
    FRAME = []
    if a.pdf and a.to_ref:
        import pymupdf as _fz0
        s0_, ax0_, ay0_, bx0_, by0_ = map(float, a.to_ref.split(","))
        for g_ in _fz0.open(a.pdf)[a.page].get_drawings():
            if g_.get("color") and tuple(round(v, 2) for v in g_["color"]) == (0.66, 0.0, 1.0) and not g_.get("fill"):
                for it in g_["items"]:
                    if it[0] == "l": FRAME.append(tuple((ax0_ + s0_ * (q.x - bx0_), ay0_ + s0_ * (q.y - by0_)) for q in (it[1], it[2])))
                    elif it[0] == "re":
                        r_ = it[1]; c_ = [(r_.x0, r_.y0), (r_.x1, r_.y0), (r_.x1, r_.y1), (r_.x0, r_.y1)]
                        c_ = [(ax0_ + s0_ * (x - bx0_), ay0_ + s0_ * (y - by0_)) for x, y in c_]
                        FRAME += [(c_[i], c_[(i + 1) % 4]) for i in range(4)]
    text_at = collections.defaultdict(list)
    for l in TXT: text_at[l["text"].strip()].append(tuple(l["c_ref"]))
    notes = []                                             # what the builder decided that a reviewer may want to see

    devices, terminals = {}, []
    DROP_DEV = OVR.get("drop_devices", {})                 # a person: the reader made a device from something that is not one
    def dev(did, kind, pos, **kw):
        d = {"id": did, "kind": kind, "pos": [round(pos[0], 3), round(pos[1], 3)], **kw}
        if did in DROP_DEV: notes.append(f"{did} ({kind}) dropped by override: {DROP_DEV[did]}"); return d
        devices[did] = d; return d
    def term(did, name, pos, cap, col=False, edge=None):
        if did in DROP_DEV: return
        terminals.append({"pos": tuple(pos), "dev": did, "term": name, "cap": cap, "col": col, "edge": edge})

    # ================================================================ devices (symbols first)
    for s in INV.get("subs", []):
        # the sub's name as the map prints it beside the circle ("GILBERT" over "SUB": Putter A1); Fullerton otherwise
        sub_t = min((l for l in TXT if re.fullmatch(r"(\w+ )?SUB", l["text"].strip()) and dist(l["c_ref"], s["c_ref"]) < 40),
                    key=lambda l: dist(l["c_ref"], s["c_ref"]), default=None)
        nm_ = sub_t["text"].strip() if sub_t else "FULLERTON SUB"
        if sub_t and " " not in nm_:
            up_ = min((l for l in TXT if 2 < sub_t["c_ref"][1] - l["c_ref"][1] < 7 and abs(l["c_ref"][0] - sub_t["c_ref"][0]) < 8
                       and re.fullmatch(r"[A-Z]+", l["text"].strip())), key=lambda l: sub_t["c_ref"][1] - l["c_ref"][1], default=None)
            nm_ = f"{up_['text'].strip()} SUB" if up_ else "FULLERTON SUB"
        dev("SUB", "sub", s["c_ref"], label=nm_, r=s["r"]); term("SUB", "bus", s["c_ref"], s["r"] + 2.0)
    for si, sw in enumerate(INV.get("switches", [])):
        did = sw["name"] or f"SW?{si + 1}"
        dev(did, "gear_switch", sw["c_ref"], label=did, ways=sw["ways"], type=sw.get("type"), vault=sw.get("vault"),
            open=[w + 1 for w in sw.get("open", [])], ties={str(int(k) + 1): v for k, v in sw.get("ties", {}).items()},
            w=sw["w"], h=sw["h"])
        for i, wp in enumerate(sw["way_ref"]): term(did, f"way{i + 1}", wp, CAP_WAY, col=True)
    for pm in INV.get("pmes", []):
        did = pm["name"]; dev(did, "pme", pm["c_ref"], label=did, ways=pm["ways"], horiz=pm.get("horiz"), thin=pm.get("thin"))
        if did in DROP_DEV: continue
        # a terminal is named by the digit printed beside it (p1..p4), one to one, closest first; unprinted points
        # (internal bus) keep wayN. Grounds, fuses and cables then refer to the terminal the map numbers.
        digs = [(t["text"], tuple(t["c_ref"])) for t in TXT if re.fullmatch(r"[1-9]", t["text"]) and dist(t["c_ref"], pm["c_ref"]) < max(pm["w"], pm["h"]) + 4]
        named = assign(digs, [tuple(w) for w in pm["way_ref"]], 4.5)
        devices[did]["terms"] = {}
        for i, wp in enumerate(pm["way_ref"]):
            nm = f"p{named[i]}" if i in named else f"way{i + 1}"
            term(did, nm, wp, CAP_WAY); devices[did]["terms"][nm] = [round(wp[0], 3), round(wp[1], 3)]
    for bs in INV.get("bs_switches", []):
        did = bs["name"]; dev(did, "bs_switch", bs["c_ref"], label=did, block=bs["block"], vault=bs.get("vault"))
        term(did, "body", bs["c_ref"], bs["r"] + 2.0, edge=bs["r"])   # cables land on the circle's edge (Complex BS4066)
    for bi, b in enumerate(INV.get("boxes", [])):
        did = b["name"] or f"BOX?{bi + 1}"
        dev(did, "box", b["c_ref"], label=b["name"] or None, w=b["w"], h=b["h"], **({"label_at": b["label_ref"]} if b.get("label_ref") else {}))
        term(did, "box", b["c_ref"], max(b["w"], b["h"]) / 2 + BOX_PAD)
    unplaced = []
    lo = [t for t in INV.get("transformers", []) if t.get("kind") == "label only" and t["name"] not in OVR.get("add_devices", {})]
    pmes_ = [d for d in devices.values() if d["kind"] == "pme"]
    for si, nm in assign([(t["name"], tuple(t["c_ref"])) for t in lo], [tuple(d["pos"]) for d in pmes_], 25).items():
        pmes_[si]["pnum"] = nm; notes.append(f"{nm}: pad number of {pmes_[si]['id']}")   # one-to-one, closest first
    taken_pn = {d.get("pnum") for d in pmes_}
    for t in lo:
        if t["name"] not in taken_pn: unplaced.append(t["name"])
    for ti, t in enumerate(INV.get("transformers", [])):
        if t.get("kind") == "label only": continue      # a number with no symbol never makes a device (rule 2)
        did = t["name"] or f"TRAN?{ti + 1}"
        dev(did, "transformer", t["c_ref"], label=t["name"] or None, tkind=t.get("kind"), elbows=t.get("elbows"),
            **({"ab": t["ab"]} if t.get("ab") else {}))
        term(did, "feed", t["c_ref"], CAP_TRAN)
    for i, t in enumerate(INV.get("ties", [])):
        did = f"TIE{i + 1}"; dev(did, "tie", t["arrow_ref"], label=t.get("name")); term(did, "arrow", t["arrow_ref"], CAP_TIE)
    ph_names = set()
    for i, ph in enumerate(INV.get("potheads", [])):
        P = [tuple(q) for q in ph["pts_ref"]]
        sides = [(dist(P[(k + 1) % 3], P[(k + 2) % 3]), k) for k in range(3)]
        tot = sum(x for x, _ in sides)
        odd = max(sides, key=lambda sk: abs(sk[0] - (tot - sk[0]) / 2))[1]      # apex: opposite the odd side
        apex = P[odd]; base = ((P[(odd + 1) % 3][0] + P[(odd + 2) % 3][0]) / 2, (P[(odd + 1) % 3][1] + P[(odd + 2) % 3][1]) / 2)
        lab = (ph.get("labels") or [None])[0]
        did = f"PH:{lab}" if lab else f"PH{i + 1}"
        if did in devices: did = f"{did}#{i + 1}"
        if lab: ph_names.add(lab)
        dev(did, "pothead", ph["c_ref"], label=lab, fused=ph.get("fused"), fd=ph.get("fd"),
            apex=[round(apex[0], 3), round(apex[1], 3)], base=[round(base[0], 3), round(base[1], 3)])
        term(did, "apex", apex, CAP_PH); term(did, "base", base, CAP_PH)
    # poles = the map's pole symbols; numbers attach to them (inventory guesses + unmatched pole-number labels)
    PNUM = re.compile(r"^(?:(?:X\d{4,8}|\d{5,8})[EH]|\d{3,4}H)$")     # Ash 00790: H-suffix and X-prefix pole numbers; 689H (Putter B2)
    syms = [tuple(p) for p in EX.get("poles", [])]
    syms = [p for p in syms if not any(d["kind"] == "pothead" and d.get("label") and dist(p, d["pos"]) < 3.5 for d in devices.values())]
    ps_circle_labels = {ps.get("pole") for ps in INV.get("pole_switches", []) if ps.get("pole")}
    cand = []
    for p in INV.get("poles", []):
        if p["name"] in ph_names: continue
        cand.append((p["name"], tuple(p.get("label_ref") or p["c_ref"])))
    named = {n for n, _ in cand}
    for txt in INV.get("unmatched_labels", []):
        if PNUM.match(txt) and txt not in named and txt not in ph_names:
            for pos in text_at.get(txt, [])[:1]: cand.append((txt, pos))
    # a number printed right over a BF number heads that BLF's stack, not a pole of its own (Putter B2 1066768E over
    # BF07791; Ash drew 4761478E on the pole beside it)
    bf_heads = {t["text"] for t in TXT for b_ in TXT if re.fullmatch(r"BF\d{5}", b_["text"]) and abs(t["c_ref"][0] - b_["c_ref"][0]) < 5 and 2 < b_["c_ref"][1] - t["c_ref"][1] < 6}
    cand = [(n, p_) for n, p_ in cand if n not in bf_heads]
    for t in TXT:                                         # every printed pole number, also those the inventory left out
        if t["text"] in bf_heads: continue
        if t.get("fill") == [1.0, 0.0, 0.0]: continue     # red text is never a pole number (Ash 1005339E: a capbank's)
        if PNUM.match(t["text"]) and t["text"] not in named and t["text"] not in ph_names and t["text"] not in {n for n, _ in cand}:
            cand.append((t["text"], tuple(t["c_ref"])))
    got = assign(cand, syms, LABEL_REACH)
    used_names = set(got.values())
    for k, p in enumerate(syms):
        nm = got.get(k)
        did = nm if nm and nm not in devices else f"POLE?{k}"
        dev(did, "pole", p, label=nm)
        term(did, "pole", p, CAP_POLE_END)
    left = [(n, pos) for n, pos in cand if n not in used_names]
    # a riser pole and its pothead print two numbers, and the inventory gives the pothead the nearer one. When that
    # leaves the pole beside it unnamed and the other number homeless, the numbers belong the other way round: the
    # pothead's number is the loose one, the pole takes the number it had (Royer 1748173E / 1748175E; Raybestos' sheet
    # and Ash agree)
    for n, pos in list(left):
        if n in ps_circle_labels: continue
        for ph in [d for d in devices.values() if d["kind"] == "pothead" and d.get("label") and dist(d["pos"], pos) <= 20]:
            old = ph["label"]; op = min(text_at.get(old) or [], key=lambda q: dist(q, ph["pos"]), default=None)
            pl_ = min((d for d in devices.values() if d["kind"] == "pole" and not d.get("label") and op and dist(d["pos"], op) <= 20),
                      key=lambda d: dist(d["pos"], op), default=None)
            if not pl_ or dist(pl_["pos"], ph["pos"]) > 15: continue
            for d, new, nid in ((ph, n, f"PH:{n}"), (pl_, old, old)):
                oid = d["id"]; devices.pop(oid); d["id"], d["label"] = nid, new; devices[nid] = d
                for t_ in terminals:
                    if t_["dev"] == oid: t_["dev"] = nid
            ph_names.add(n); left.remove((n, pos)); notes.append(f"{n} is the pothead's number, {old} its pole's"); break
    for n, pos in left:
        if n in ps_circle_labels: notes.append(f"{n}: pole number printed in a pole-switch circle"); continue
        ph = [d for d in devices.values() if d["kind"] == "pothead" and not d.get("label") and dist(d["pos"], pos) <= 20]   # before any ring (Ash 562666E)
        if ph:                                            # a numbered pothead is drawn as the pothead alone (Kevin)
            d = min(ph, key=lambda d: dist(d["pos"], pos)); d["label"] = n; notes.append(f"{n} is pothead {d['id']}'s number"); continue
        # a number beside a ring marker on a run is that pole (Ash 00790: the 2.4KV SL / OH-with-neutral runs draw their
        # poles as small rings; Ash drew SGL_PO_WD_JO_IN at 571916H, 538486H, X4407E ...)
        # only a ring the number is printed at (9), with no pole cross nearer to the number (QC Ash 1)
        rg = [tuple(q) for q in EX.get("dots", []) if dist(q, pos) <= 9 and not any(dist(q, d["pos"]) < 2.0 for d in devices.values())
              and not any(dist(x, pos) < dist(q, pos) for x in syms)]
        if rg:
            q = min(rg, key=lambda q: dist(q, pos)); did = n if n not in devices else f"{n}#"
            dev(did, "pole", q, label=n); term(did, "pole", q, CAP_POLE_END); notes.append(f"{n}: pole drawn as a ring marker on its run"); continue
        notes.append(f"pole number {n}: no pole symbol within reach (not drawn as a pole)")
    # other unnamed symbols adopt unmatched numbers of their kind
    for kind, pat in (("box", r"^[VXM]\d{7}$"), ("transformer", r"^[PB]\d{7}$")):
        unnamed = [d for d in devices.values() if d["kind"] == kind and not d.get("label")]
        labs = [(t, pos) for t in INV.get("unmatched_labels", []) if re.match(pat, t) and t not in devices for pos in text_at.get(t, [])[:1]]
        for si, nm in assign(labs, [tuple(d["pos"]) for d in unnamed], LABEL_REACH * 1.5).items():
            unnamed[si]["label"] = nm; notes.append(f"{unnamed[si]['id']} named {nm} from a nearby label")

    inline = []
    for ps in INV.get("pole_switches", []):
        did = ps["name"]; dev(did, "pole_switch", ps["line_ref"], label=did, state=ps.get("state"), pole=ps.get("pole"),
                              circle=ps["circle_ref"])
        if did in DROP_DEV: continue
        inline.append(did)
        pt_ = min((t for t in TXT if ps.get("pole") and t["text"] == ps["pole"]), key=lambda t: dist(t["c_ref"], ps["circle_ref"]), default=None)
        if pt_ and dist(pt_["c_ref"], ps["circle_ref"]) < 25: devices[did]["pole_at"] = list(pt_["c_ref"])   # where the map prints it
    for i, b in enumerate(INV.get("blfs", [])):
        did = f"BLF{i + 1}"; dev(did, "blf", b["c_ref"], label=None, line_dir=b.get("line_dir", 0.0))
        if did in DROP_DEV: continue
        bf = [t for t in TXT if t["text"].startswith("BF") and dist(t["c_ref"], b["c_ref"]) < 18]
        if bf:
            devices[did]["label"] = min(bf, key=lambda t: dist(t["c_ref"], b["c_ref"]))["text"]
            for x_ in devices.values():                   # a BF number is the fuse's, not an unfused pothead's beside it (Roma 4392837E)
                if x_["kind"] == "pothead" and not x_.get("fused") and x_.get("fd") == devices[did]["label"]:
                    x_["fd"] = None; notes.append(f"{x_['id']}: {devices[did]['label']} is {did}'s number")
        amp = [t for t in TXT if re.fullmatch(r"\d{1,3}A", t["text"]) and dist(t["c_ref"], b["c_ref"]) < 15]
        if amp: devices[did]["amps"] = min(amp, key=lambda t: dist(t["c_ref"], b["c_ref"]))["text"]
        if bf:                                             # the pole number printed right over the BF number heads the stack
            bt_ = min(bf, key=lambda t: dist(t["c_ref"], b["c_ref"]))          # (Putter B1: 1204103E / BF00047 / 25A, no pole symbol)
            pn_ = [t for t in TXT if re.fullmatch(r"\d{6,7}[EH]", t["text"]) and abs(t["c_ref"][0] - bt_["c_ref"][0]) < 5 and 2 < bt_["c_ref"][1] - t["c_ref"][1] < 6]
            # (not a pothead's own number: that pothead heads the stack already, Roma 4392837E / BF06810)
            if pn_ and not any(x_["kind"] == "pothead" and x_.get("label") == pn_[0]["text"] for x_ in devices.values()):
                devices[did]["structure"] = pn_[0]["text"]
    # capacitor banks: red kVAR number + red letter (F/A/S) + equipment / structure numbers (rule 2: from the symbol text)
    red = [t for t in TXT if t.get("fill") == [1.0, 0.0, 0.0] and in_poly(t["c_ref"], cloud)]
    KIND = {"F": "Fixed", "A": "Automatic", "S": "Switched"}
    for kv in [r for r in red if re.fullmatch(r"\d{2,4}", r["text"])]:
        let = min((r for r in red if r["text"] in KIND), key=lambda r: dist(r["c_ref"], kv["c_ref"]), default=None)
        if not let or dist(let["c_ref"], kv["c_ref"]) > 30: continue
        eq = next((r["text"] for r in red if re.fullmatch(r"[\d?]{7}", r["text"]) and abs(r["c_ref"][0] - kv["c_ref"][0]) < 8
                   and 0 < kv["c_ref"][1] - r["c_ref"][1] < 15), "")
        st = next((r["text"] for r in red if re.fullmatch(r"[\d?]{5,8}E", r["text"]) and abs(r["c_ref"][0] - kv["c_ref"][0]) < 8
                   and 0 < r["c_ref"][1] - kv["c_ref"][1] < 15), "")
        did = f"CAP:{eq or len(devices)}"
        dev(did, "capbank", kv["c_ref"], label=eq, kvar=kv["text"], structure=st, mode=KIND[let["text"]], letter_at=let["c_ref"])
    fis = [dict(f) for f in INV.get("fis", [])]
    # symbol census (dictionary-labelled map shapes): symbols it alone sees become devices; its block names win later
    census_hits = []
    if a.census and a.to_ref:
        s_, ax_, ay_, bx_, by_ = map(float, a.to_ref.split(","))
        RF = lambda x, y: (ax_ + s_ * (x - bx_), ay_ + s_ * (y - by_))
        for t in json.load(open(a.census))["types"]:
            lab = t.get("label")
            if not lab or lab["kind"] not in ("block", "composite"): continue
            comps = [c.strip().split(" x")[0] for c in (lab.get("block") or "").split("+")]
            for b in t.get("boxes") or t["samples"]:
                p0, p1 = RF(b[0], b[1]), RF(b[2], b[3])
                census_hits.append((comps, (min(p0[0], p1[0]), min(p0[1], p1[1]), max(p0[0], p1[0]), max(p0[1], p1[1]))))
        for comps, rb in census_hits:
            cen = ((rb[0] + rb[2]) / 2, (rb[1] + rb[3]) / 2)
            if comps == ["SGL_SIG_CRI"] and not any(d["kind"] == "sig_cri" and dist(d["pos"], cen) < 4 for d in devices.values()):
                dev(f"SIGCRI{len(devices)}", "sig_cri", cen, label=None, why="census")
            if comps == ["SGL_LBE"] and not any(d["kind"] == "elbow" and dist(d["pos"], cen) < 4 for d in devices.values()):
                dev(f"LBE{len(devices)}", "elbow", cen, label=None, why="census")
            if comps == ["SGL_SUB_CUST_PP"] and not any(d["kind"] == "cust_sub" and dist(d["pos"], cen) < 10 for d in devices.values()):
                did = f"CUST{len(devices)}"; dev(did, "cust_sub", cen, label=None, why="census"); term(did, "feed", cen, 6.0)
        # a primary meter ('M' circle fed from a pole through a fuse; Ash 00790 4320785E RCOC FUSED): one SGL_PRI_MTR whose
        # lead ends on its pole; the pole number is the block's STRUCTURE_NUM, the notes printed with it go under it
        for comps, rb in census_hits:
            if comps != ["SGL_PRI_MTR"]: continue
            cen = ((rb[0] + rb[2]) / 2, (rb[1] + rb[3]) / 2)
            pole = min((d for d in devices.values() if d["kind"] == "pole"), key=lambda d: dist(d["pos"], cen), default=None)
            if not pole or dist(pole["pos"], cen) > 15: notes.append(f"primary meter at {cen}: no pole within 15"); continue
            num = pole.get("label") or next((t["text"] for t in sorted(TXT, key=lambda t: dist(t["c_ref"], cen))
                                             if PNUM.match(t["text"]) and dist(t["c_ref"], cen) <= 25), None)
            nts = list(dict.fromkeys(t["text"] for t in TXT if t["text"] in ("RCOC", "FUSED") and dist(t["c_ref"], cen) <= 25))
            for x in devices.values():                       # the number and notes are the meter's, drawn once (Ash
                if x["kind"] == "pole" and num and x.get("label") == num:   # drew 4320785E only on its SGL_PRI_MTR)
                    x["label"] = None
                    if x.get("label2") in nts: x.pop("label2")
            mid = f"MTR:{num or len(devices)}"
            dev(mid, "pri_meter", cen, label=num, pole=pole["id"], notes=nts, why="census")
            term(mid, "lead", cen, 6.0)                  # the feed from the pole (through its fuse) ends on the meter
    for did, od in OVR.get("add_devices", {}).items():   # a person added a device the reader cannot see yet
        dev(did, od["kind"], od["pos"], label=od.get("label", did), why=od.get("why", "override"),
            **{k_: od[k_] for k_ in ("w", "h", "on", "block", "block_census", "tkind", "ab", "dir", "pass_through") if k_ in od})   # Roma
        term(did, od.get("terminal", "feed"), od["pos"], od.get("cap", 4.0))

    # ================================================================ cables
    runs = []
    for ci, c in enumerate(EX["conductors"]):
        pts = [tuple(q) for q in c["pts"]]
        if len(pts) < 2 or plen(pts) < 0.5: continue
        runs.append({"pts": pts, "src": ci, "ug": c["ug"], "ticks": c["ticks"], "green": c["green"], "cover": c["cover"]})
    # a person: the map draws two cables as one stroke path; cut it after point k (Harvard run 2: way 4's hop arc, then
    # way 3's drop). The second part gets src "<src>s<k>"
    for sid_, cuts_ in OVR.get("split_runs", {}).items():
        r_ = next((r for r in runs if str(r["src"]) == str(sid_)), None)
        if not r_: continue
        P_ = r_["pts"]; ks_ = sorted(int(k) for k in cuts_) + [len(P_) - 1]; prev_ = 0; first = True
        for k_ in ks_:
            seg_ = P_[prev_:k_ + 1] if first else P_[prev_ + 1:k_ + 1]
            if first: r_["pts"] = seg_; first = False
            elif len(seg_) >= 2: runs.append(dict(r_, pts=seg_, src=f"{sid_}s{prev_ + 1}"))
            prev_ = k_
        notes.append(f"run {sid_} split by override at {cuts_}")
    # two collinear dash ends of one run join across a gap of up to 15 ft when a ring dot sits in the gap or on either dash
    # (Richman p4, 6.6KV SL CONTROL: the dashes carry ring dots and the 3.4-unit gaps are wider than the reader's chaining reach, so every dash came out as its own cable).
    # Before the pole switch arms are taken: a lone dash is as short as an arm (PD 0025 took three SL dashes)
    DOTS = [tuple(q) for q in INV.get("rings_ref", [])] + [tuple(q) for q in EX.get("dots", [])]; DOT_GAP, UG_GAP = 5.0, 4.0   # map units (15 ft, 12 ft)
    def _dot_join():
        for i, r in enumerate(runs):
            for j in range(i + 1, len(runs)):
                q = runs[j]
                if r["green"] != q["green"] or r["ug"] != q["ug"]: continue
                ugp = r["ug"]                                  # two UG pieces: a dash gap (Richman Walnut: 2.9 units at its ticks)
                for ki in (0, -1):
                    for kj in (0, -1):
                        a, b = r["pts"][ki], q["pts"][kj]
                        dab_ = dist(a, b)
                        if dab_ > DOT_GAP: continue
                        free_ = all(sum(1 for r2 in runs for k2 in (0, -1) if dist(r2["pts"][k2], e_) <= 1.5) == 1 for e_ in (a, b))
                        if ugp and dab_ > UG_GAP and not free_: continue   # free ends facing: up to 5 (Putter B2 1005664E, 4.0)
                        if dab_ <= 0.3:                       # two ends touching: one stroke the reader split, if nothing
                            if sum(1 for r2 in runs for k2 in (0, -1) if dist(r2["pts"][k2], a) <= 0.6) != 2: continue   # else ends there
                        elif not ugp and not any(min(poly_proj(d_, L_)[0] for L_ in ([a, b], r["pts"], q["pts"])) < 1.0 for d_ in DOTS):
                            # two dashed black pieces whose free ends face each other across a dash gap, nothing else
                            # ending there (Putter B2: the 1/0 A line past 1005664E, a 4-unit gap at a bend)
                            if not (free_ and not r["green"] and r["cover"] < 0.85 and q["cover"] < 0.85): continue
                        fa = next((x for x in (r["pts"] if ki == 0 else r["pts"][::-1]) if dist(x, a) >= (0.8 if dab_ <= 0.3 else 2.0)), None)   # heading from 2 units back
                        fb = next((x for x in (q["pts"] if kj == 0 else q["pts"][::-1]) if dist(x, b) >= (0.8 if dab_ <= 0.3 else 2.0)), None)
                        if fa is None or fb is None: continue
                        ua = (a[0] - fa[0], a[1] - fa[1]); ub = (fb[0] - b[0], fb[1] - b[1])
                        g = (b[0] - a[0], b[1] - a[1]) if dab_ > 0.3 else ua
                        cs = lambda u, v: (u[0] * v[0] + u[1] * v[1]) / ((math.hypot(*u) * math.hypot(*v)) or 1)
                        if cs(ua, g) < 0.9 or cs(g, ub) < 0.9: continue
                        P = r["pts"] if ki == -1 else r["pts"][::-1]
                        Q = q["pts"] if kj == 0 else q["pts"][::-1]
                        r["pts"] = P + Q; r["cover"] = min(r["cover"], q["cover"]); r["ticks"] += q["ticks"]
                        notes.append(f"run {q['src']}: dash joined to run {r['src']} across a ring dot")
                        del runs[j]; return True
        return False
    # a person: two runs the reader broke at a dash gap are one line (Putter B2: the 1/0 A line bending at 1005664E, its
    # end hooked back so no rule can see the gap)
    for ja_, jb_, *why_ in OVR.get("join_runs", []):
        r_ = next((r for r in runs if str(r["src"]) == str(ja_)), None); q_ = next((r for r in runs if str(r["src"]) == str(jb_)), None)
        if not r_ or not q_: continue
        ki_, kj_ = min(((ki, kj) for ki in (0, -1) for kj in (0, -1)), key=lambda x: dist(r_["pts"][x[0]], q_["pts"][x[1]]))
        P = r_["pts"] if ki_ == -1 else r_["pts"][::-1]; Q = q_["pts"] if kj_ == 0 else q_["pts"][::-1]
        if len(P) >= 3 and dist(P[-3], P[-1]) < 0.6: P = P[:-1]   # its hook's tip is the end
        r_["pts"] = P + Q; r_["cover"] = min(r_["cover"], q_["cover"]); r_["ticks"] += q_["ticks"]; runs.remove(q_)
        notes.append(f"run {jb_}: joined to run {ja_} by override: {why_[0] if why_ else ''}")
    while _dot_join(): pass
    symbol_runs = []
    # pole switch arms / bars: short strokes near the switch circle or its line point; the switch sits where they are
    for did in [d for d in inline if devices[d]["kind"] == "pole_switch" and not str(devices[d].get("label", "")).startswith("RSR")]:
        d = devices[did]; anchors = [tuple(d["pos"]), tuple(d["circle"])]; mids = []
        # an RCS circle is bigger, with its LD box under it: its bars sit further off (Putter A1 RCS 5861, 27 units)
        reach_ = PS_REACH if any(plen(r["pts"]) < PS_ARM_LEN and all(min(dist(e, q) for q in anchors) < PS_REACH for e in (r["pts"][0], r["pts"][-1])) for r in runs) else 32.0
        phx_ = [(tuple(x_["base"]), tuple(x_["apex"])) for x_ in devices.values() if x_["kind"] == "pothead" and x_.get("base") and x_.get("apex")]
        def _ph_drop(r):                                   # a pothead's drop runs on along its own axis from its base
            for b_, a_ in phx_:                            # (PS 0553 / 1204086E: 3.9 under its base)
                ax_ = (b_[0] - a_[0], b_[1] - a_[1])
                for e_, f_ in ((r["pts"][0], r["pts"][-1]), (r["pts"][-1], r["pts"][0])):
                    v_ = (f_[0] - e_[0], f_[1] - e_[1])
                    cs_ = (ax_[0] * v_[0] + ax_[1] * v_[1]) / ((math.hypot(*ax_) * math.hypot(*v_)) or 1)
                    if dist(e_, b_) <= 4.5 and cs_ > 0.9: return True        # on down from its base
                    if dist(e_, a_) <= 1.5 and cs_ < -0.9: return True       # or up out of its tip (to the pad over it)
            return False
        for r in list(runs):
            if _ph_drop(r): continue
            if plen(r["pts"]) < PS_ARM_LEN and all(min(dist(e, q) for q in anchors) < reach_ for e in (r["pts"][0], r["pts"][-1])):
                runs.remove(r); symbol_runs.append({"run": r["src"], "why": f"arms of {did}"})
                mids.append(((r["pts"][0][0] + r["pts"][-1][0]) / 2, (r["pts"][0][1] + r["pts"][-1][1]) / 2))
        cen = (sum(m[0] for m in mids) / len(mids), sum(m[1] for m in mids) / len(mids)) if mids else None
        if mids and dist(cen, d["pos"]) > 1.5:            # the switch is where its own strokes are (QC5: PS 0365 kept a line point
                                                          # 18 ft off its X, so its arm covered the next pole)
            d["pos"] = [round(sum(m[0] for m in mids) / len(mids), 3), round(sum(m[1] for m in mids) / len(mids), 3)]
            notes.append(f"{did} placed at its own symbol strokes ({len(mids)})")
    for rid in OVR.get("drop_runs", []):
        runs = [r for r in runs if r["src"] != rid]
    # a cable ends at a pothead's tip: a short free tail past it is half of another cable's hop arc, traced onto this run
    # (Royer: way 2's drop ran on up the left half of the 1000 CLP's arc)
    for r in runs:
        for rev in (False, True):
            P = r["pts"][::-1] if rev else r["pts"]
            for ph in [d for d in devices.values() if d["kind"] == "pothead"]:
                j = next((j for j in range(1, len(P) - 1) if dist(P[j], ph["apex"]) <= 1.0), None)
                if j is None or plen(P[j:]) > 8 or plen(P[:j + 1]) < 5 or len(P) - j < 4: continue
                if dist(P[-1], ph["apex"]) > 5: continue
                P = P[:j + 1]; symbol_runs.append({"run": r["src"], "why": f"half a hop arc past {ph['id']}'s tip"}); break
            r["pts"] = P[::-1] if rev else P
    # spikes A -> B -> A': the run goes out to a symbol and comes back. Remove the excursion; keep it as a branch.
    spikes = []
    for r in runs:
        P = r["pts"]; changed = True
        while changed and len(P) >= 3:
            changed = False
            for i in range(1, len(P) - 1):
                A, B, A2 = P[i - 1], P[i], P[i + 1]
                if dist(A, A2) < 0.6 and dist(A, B) > 0.6:
                    spikes.append({"run": r["src"], "root": A, "tip": B}); del P[i:i + 2]
                    changed = True; break
        r["pts"] = P
    runs = [r for r in runs if len(r["pts"]) >= 2 and plen(r["pts"]) >= 0.5]

    # a tall map hop arc (up to 12 units, over several lines at once) goes straight BEFORE runs are split at touches:
    # left in, its top would be read as a junction with a line it only crosses (Harvard GS2812: way 4's hop over three
    # drops became J4, joining way 4 to way 3)
    def _crosses_other(p1, q1, own):                     # a tall hop jumps over several runs at once: its chord crosses 3+
        n_ = 0
        for r2 in runs:
            if r2["pts"] is own: continue
            for p2, q2 in zip(r2["pts"], r2["pts"][1:]):
                d_ = (q1[0] - p1[0]) * (q2[1] - p2[1]) - (q1[1] - p1[1]) * (q2[0] - p2[0])
                if abs(d_) < 1e-12: continue
                u = ((p2[0] - p1[0]) * (q2[1] - p2[1]) - (p2[1] - p1[1]) * (q2[0] - p2[0])) / d_
                v = ((p2[0] - p1[0]) * (q1[1] - p1[1]) - (p2[1] - p1[1]) * (q1[0] - p1[0])) / d_
                if 0.02 < u < 0.98 and 0.0 <= v <= 1.0: n_ += 1; break
        return n_ >= 3                                    # Harvard: way 4 over three drops; Ash run 32 (two) is a normal hop
    def _hop_straight(P_, maxch=12.0):
        for rev in (False, True):
            Q = P_[::-1] if rev else list(P_); i = 1; changed = False
            while i < len(Q) - 3:
                a_ = Q[i]; Lh = dist(Q[i - 1], a_)
                if Lh < 0.2: i += 1; continue
                u_ = ((a_[0] - Q[i - 1][0]) / Lh, (a_[1] - Q[i - 1][1]) / Lh); hit = None
                for j in range(i + 4, min(len(Q), i + 24)):
                    v_ = (Q[j][0] - a_[0], Q[j][1] - a_[1]); ch = math.hypot(*v_)
                    if not 8.3 < ch <= maxch or v_[0] * u_[0] + v_[1] * u_[1] < 0.99 * ch: continue
                    off = [(q[0] - a_[0]) * -u_[1] + (q[1] - a_[1]) * u_[0] for q in Q[i + 1:j]]
                    top = max(off, key=abs)
                    if 0.2 * ch <= abs(top) <= 0.6 * ch and all(o * top > -0.05 for o in off) and _crosses_other(a_, Q[j], P_):
                        hit = j; break
                if hit: Q = Q[:i + 1] + Q[hit:]; changed = True
                i += 1
            P_ = Q[::-1] if rev else Q
            if changed: return P_, True
        return P_, False
    for r in runs:
        r["pts"], ch_ = _hop_straight(r["pts"])
        if ch_: notes.append(f"run {r['src']}: tall map hop arc straightened before splitting")
    def resolve_term(p):
        cand = []
        for t in terminals:
            dx, dy = abs(p[0] - t["pos"][0]), abs(p[1] - t["pos"][1])
            if t["col"]:
                if dx <= WAY_DX and dy <= WAY_DY: cand.append((dx + 0.1 * dy, t))
            elif math.hypot(dx, dy) <= t["cap"]: cand.append(((abs(math.hypot(dx, dy) - t["edge"]) if t.get("edge") else math.hypot(dx, dy)) * (1.6 if t["term"] == "pole" else 1.0), t))
        for d in devices.values():                         # BLF: two sides along its line
            if d["kind"] == "blf" and dist(p, d["pos"]) <= BLF_REACH:
                th = math.radians(d.get("line_dir") or 0.0)
                side = "a" if (p[0] - d["pos"][0]) * math.cos(th) + (p[1] - d["pos"][1]) * math.sin(th) < 0 else "b"
                cand.append((dist(p, d["pos"]) * 0.5, {"dev": d["id"], "term": side}))
        if cand: t = min(cand, key=lambda x: x[0])[1]; return ("dev", t["dev"], t["term"])
        return None

    # stubs (rule 1): spike tips that reach a terminal, and empty pothead / BLF sides beside a run
    stubs = []
    for sp in spikes:
        t = resolve_term(sp["tip"])
        # a spike to a pothead side that another cable already ends on is this run's hop arc over that cable, not a tap:
        # one cable per pothead side (Royer: the 1000 CLP hops over way 2's drop to 1748173E)
        hop_ = t and devices[t[1]]["kind"] == "pothead" and any(resolve_term(r_["pts"][k_]) == t for r_ in runs if r_["src"] != sp["run"] for k_ in (0, -1))
        if hop_: symbol_runs.append({"run": sp["run"], "why": f"hop arc over the cable on {t[1]}.{t[2]}"})
        elif t and t[2] != "pole": stubs.append({"from": sp["root"], "to": t, "why": f"spike of run {sp['run']}"})
        else: symbol_runs.append({"run": sp["run"], "why": f"spike at {[round(v, 1) for v in sp['tip']]} (symbol stroke)"})

    # a 1-phase dot the line runs straight through: the line splits there onto its feed (Putter B2 P5743996: chevrons
    # in from both sides, the dot 2.5 units over the line)
    for d in [d for d in devices.values() if d["kind"] == "transformer" and d.get("tkind") == "1p"]:
        trs_ = [x_ for x_ in devices.values() if x_["kind"] == "transformer" and x_ is not d]
        if any(dist(r["pts"][k], d["pos"]) <= CAP_TRAN and all(dist(r["pts"][k], d["pos"]) <= dist(r["pts"][k], x_["pos"]) for x_ in trs_)
               for r in runs for k in (0, -1)): continue  # a cable ends on it (a neighbour pad's end does not count: P5743994)
        best = None
        for r in runs:
            pp = poly_proj(d["pos"], r["pts"])
            if pp[0] <= 4.0 and pp[4] >= 3 and plen(r["pts"]) - pp[4] >= 3 and (best is None or pp[0] < best[0][0]): best = (pp, r)
        if not best: continue
        pp, r = best; i_ = pp[1]; f_ = tuple(pp[3]); orig = dict(r.get("force") or {})
        B_ = [f_] + r["pts"][i_ + 1:]; r["pts"] = r["pts"][:i_ + 1] + [f_]
        r["force"] = {**({0: orig[0]} if 0 in orig else {}), -1: ("dev", d["id"], "feed")}
        runs.append(dict(r, pts=B_, src=f"{r['src']}t", force={0: ("dev", d["id"], "feed"), **({-1: orig[-1]} if -1 in orig else {})}))
        notes.append(f"{d['id']}: the line runs through it; split onto its feed")
    # a pad right over an empty pothead tip, with no cable of its own: the conduit between them is the symbol's (Putter B2
    # P5093105 over 1204086E)
    for d in [d for d in devices.values() if d["kind"] == "transformer" and d.get("tkind") not in ("1p", "1pab")]:
        if any(dist(r["pts"][k], d["pos"]) <= CAP_TRAN and plen(r["pts"]) >= 3.5 for r in runs for k in (0, -1)): continue
        ph_ = min((x_ for x_ in devices.values() if x_["kind"] == "pothead" and x_.get("apex") and dist(x_["apex"], d["pos"]) < 16   # over it, or beside
                   and not any(dist(r["pts"][k], x_["apex"]) <= 1.5 and plen(r["pts"]) >= 3.5 for r in runs for k in (0, -1))),   # it (P5194255)
                  key=lambda x_: dist(x_["apex"], d["pos"]), default=None)
        if ph_:
            tgt_ = (d["pos"][0], d["pos"][1] + 4) if abs(ph_["apex"][0] - d["pos"][0]) < 3 else (d["pos"][0] + (4 if ph_["apex"][0] > d["pos"][0] else -4), d["pos"][1])
            runs.append({"pts": [tuple(ph_["apex"]), tgt_], "src": f"link:{d['id']}", "ug": True, "ticks": 0, "green": False,
                         "cover": 1.0, "force": {0: ("dev", ph_["id"], "apex"), -1: ("dev", d["id"], "feed")}})
            notes.append(f"{d['id']}: fed from {ph_['id']} right under it")
    def end_map(rs):
        out = {}
        for ri, r in enumerate(rs):
            for k in (0, -1):
                forced = OVR.get("end", {}).get(f"{r['src']}:{'a' if k == 0 else 'b'}")
                if r.get("stub") and k == 0: out[(ri, k)] = None; continue      # a stub root always tees into its run
                out[(ri, k)] = (("dev",) + tuple(forced.split(".", 1))) if forced else (r.get("force", {}).get(k) or resolve_term(r["pts"][k]))
        return out
    em0 = end_map(runs)
    attached = {(n[1], n[2]) for n in em0.values() if n}
    own_runs = collections.defaultdict(set)                # runs already on a device: never stub a device to itself
    for (ri, k), n in em0.items():
        if n: own_runs[n[1]].add(ri)
    attached |= {(s["to"][1], s["to"][2]) for s in stubs}
    for d in devices.values():
        need = [("apex", d["apex"]), ("base", d["base"])] if d["kind"] == "pothead" else []
        if d["kind"] == "blf":
            th = math.radians(d.get("line_dir") or 0.0)
            need = [(sd, (d["pos"][0] + sg * 5 * math.cos(th), d["pos"][1] + sg * 5 * math.sin(th))) for sd, sg in (("a", -1), ("b", 1))]
        if not need or not any((d["id"], tn) in attached for tn, _ in need) and d["kind"] == "pothead": continue
        for tn, tp in need:
            if (d["id"], tn) in attached: continue
            if d["kind"] == "blf":                          # an empty pothead side right there is the BLF's other end
                ph_ = min(((dist(tp, x_[s_]), x_["id"], s_) for x_ in devices.values() if x_["kind"] == "pothead"
                           for s_ in ("base", "apex") if (x_["id"], s_) not in attached), default=None)
                if ph_ and ph_[0] <= 12:                    # (Roma: BLF3 beside pothead 1005365E's base)
                    pd_ = devices[ph_[1]][ph_[2]]
                    runs.append({"pts": [tuple(pd_), tuple(tp)], "src": f"link:{d['id']}", "ug": False, "ticks": 0, "green": False,
                                 "cover": 1.0, "force": {0: ("dev", ph_[1], ph_[2]), -1: ("dev", d["id"], tn)}})
                    attached |= {(ph_[1], ph_[2]), (d["id"], tn)}; notes.append(f"{d['id']}.{tn} joined to {ph_[1]}.{ph_[2]} beside it"); continue
            best = min(((poly_proj(tp, r["pts"])[0], poly_proj(tp, r["pts"])[3]) for ri, r in enumerate(runs) if ri not in own_runs[d["id"]]),
                       default=None, key=lambda x: x[0])
            if best and best[0] <= (STUB_REACH if d["kind"] == "pothead" else BLF_REACH + 1):
                stubs.append({"from": best[1], "to": ("dev", d["id"], tn), "why": f"empty {tn} side of {d['id']}"})
    for s in stubs:
        tp = next(t["pos"] for t in terminals if t["dev"] == s["to"][1] and t["term"] == s["to"][2]) if s["to"][2] not in ("a", "b") else s["from"]
        if s["to"][2] in ("a", "b"):                       # BLF side: stub ends at the squiggle side point
            d = devices[s["to"][1]]; th = math.radians(d.get("line_dir") or 0.0); sg = -1 if s["to"][2] == "a" else 1
            tp = (d["pos"][0] + sg * 5 * math.cos(th), d["pos"][1] + sg * 5 * math.sin(th))
        if dist(s["from"], tp) < 0.3: tp = (tp[0] + 0.3, tp[1])
        runs.append({"pts": [tuple(s["from"]), tuple(tp)], "src": f"stub:{s['to'][1]}", "ug": False, "ticks": 0, "green": False,
                     "cover": 1.0, "force": {-1: s["to"]}, "stub": s["why"]})
        notes.append(f"stub {s['why']}")

    # ---- resolve every end
    END = end_map(runs)
    # unresolved ends: cluster into junctions (ends that meet), else tee into a run's side, else edge / open
    free = [(ri, k) for (ri, k), n in END.items() if not n]
    JN, jpos = {}, {}
    for ri, k in free:
        p = runs[ri]["pts"][k]
        key = next((j for j, q in jpos.items() if dist(p, q) <= CAP_JOIN), None)
        if key is None: key = f"J{len(jpos) + 1}"; jpos[key] = p; JN[key] = []
        JN[key].append((ri, k))
    for key, mem in JN.items():
        P = [runs[ri]["pts"][k] for ri, k in mem]; jpos[key] = (sum(p[0] for p in P) / len(P), sum(p[1] for p in P) / len(P))
    # ---- rule 1: split every run where something touches its side
    cuts = collections.defaultdict(list)
    def through(p, cap, skip=()):
        hits = []
        for rj, r in enumerate(runs):
            if rj in skip: continue
            d, i, t, f, s = poly_proj(p, r["pts"])
            if d <= cap and 0.5 < s < plen(r["pts"]) - 0.5: hits.append((rj, s))
        return hits
    for key, mem in JN.items():
        hits = through(jpos[key], CAP_JOIN, skip={ri for ri, k in mem if len(runs[ri]["pts"]) == 2 and False})
        hits = [(rj, s) for rj, s in hits if not any(rj == ri for ri, k in mem) or True]
        if len(mem) == 1 and not hits:
            ri, k = mem[0]; p = runs[ri]["pts"][k]
            END[(ri, k)] = ("edge", f"E{runs[ri]['src']}{'a' if k == 0 else 'b'}") if (edge_dist(p, cloud) <= CAP_EDGE or not in_poly(p, cloud)
                                                                                       or (FRAME and (any(proj(p, f0, f1)[0] <= 3.0 for f0, f1 in FRAME)
                                                                                                      or not (min(q[0] for sg in FRAME for q in sg) < p[0] < max(q[0] for sg in FRAME for q in sg)
                                                                                                              and min(q[1] for sg in FRAME for q in sg) < p[1] < max(q[1] for sg in FRAME for q in sg))))) \
                else ("open", f"O{runs[ri]['src']}{'a' if k == 0 else 'b'}")
            continue
        for ri, k in mem: END[(ri, k)] = ("junction", key)
        for rj, s in hits:
            if any(rj == ri and abs(s - (0 if k == 0 else plen(runs[ri]["pts"]))) < 1.0 for ri, k in mem): continue
            cuts[rj].append((s, ("junction", key)))
    # stub roots tee into their run
    for ri, r in enumerate(runs):
        if r.get("stub"):
            p = r["pts"][0]
            jk = next((j for j, q in jpos.items() if dist(p, q) <= CAP_JOIN), None)
            if jk: END[(ri, 0)] = ("junction", jk); continue  # the root is an existing junction
            hits = through(p, 0.5, skip={ri})
            if not hits:                                   # the root is a run's end on a device terminal
                for (rj, kk), n in END.items():
                    if rj != ri and n and n[0] == "dev" and dist(runs[rj]["pts"][kk], p) <= CAP_JOIN: END[(ri, 0)] = n; break
            if hits:
                key = f"J{len(jpos) + 1}"; jpos[key] = p; END[(ri, 0)] = ("junction", key)
                rj, s = min(hits, key=lambda h: poly_proj(p, runs[h[0]]["pts"])[0]); cuts[rj].append((s, ("junction", key)))
    # poles, boxes and in-line devices split EVERY run that passes through them (rule 1); runs ending there resolve to them
    for d in devices.values():
        if d["kind"] not in ("pole", "box", "pole_switch"): continue
        p = d["pos"]
        cap = CAP_POLE_ON if d["kind"] == "pole" else max(d["w"], d["h"]) / 2 + BOX_PAD if d["kind"] == "box" else 3.0
        d["on_run"] = None
        for ri, r in enumerate(runs):
            dd, i_, t_, f_, s_ = poly_proj(p, r["pts"])
            if dd > cap and d["kind"] == "pole":
                # a run that turns its corner at a pole is on that pole (Ash 00790 4407325E: the corner 2.4 off the circle)
                def turn(j):                              # a real corner (30 deg or more), not a vertex on a straight run
                    a_, b_, c_ = r["pts"][j - 1], r["pts"][j], r["pts"][j + 1]
                    h1 = math.atan2(b_[1] - a_[1], b_[0] - a_[0]); h2 = math.atan2(c_[1] - b_[1], c_[0] - b_[0])
                    return abs((math.degrees(h2 - h1) + 180) % 360 - 180) >= 30
                cv = [(j, q) for j, q in enumerate(r["pts"][1:-1], 1) if dist(q, p) <= CAP_POLE_END and turn(j)]
                if cv:
                    j, q = min(cv, key=lambda x: dist(x[1], p)); dd = 0.0; s_ = plen(r["pts"][:j + 1])
            if dd > cap: continue
            d["on_run"] = d["on_run"] if d["on_run"] is not None else r["src"]
            L = plen(r["pts"])
            if min(s_, L - s_) <= cap:
                k = 0 if s_ < L - s_ else -1
                if not END.get((ri, k)) or END[(ri, k)][0] in ("open", "edge"): END[(ri, k)] = ("dev", d["id"], "on")
                elif END[(ri, k)][1] != d["id"] and 0.5 < s_ < L - 0.5:   # the end is on other equipment: the box is
                    cuts[ri].append((s_, ("dev", d["id"], "on")))             # still in line (box under a pothead tip)
            elif d["kind"] != "box" or dd <= min(d["w"], d["h"]) / 2:   # a box splits only runs crossing its inside,
                cuts[ri].append((s_, ("dev", d["id"], "on")))           # not one grazing its outline

    # a run end caught by the terminal of a pole the same run already passes through, with another run right at the
    # end: the end tees into that run (Ash 00790 4699496E: the black line ends on the green line one span past its pole)
    for (ri, k), n in list(END.items()):
        if not n or n[0] != "dev" or n[2] != "pole": continue
        if not any(c_[1] == ("dev", n[1], "on") for c_ in cuts.get(ri, [])): continue
        p = runs[ri]["pts"][k]; hits = through(p, CAP_JOIN, skip={ri})
        if not hits: continue
        key = f"J{len(jpos) + 1}"; jpos[key] = p; END[(ri, k)] = ("junction", key)
        rj, s = min(hits, key=lambda h: poly_proj(p, runs[h[0]]["pts"])[0]); cuts[rj].append((s, ("junction", key)))
    # ================================================================ pieces
    def node_id(n): return f"{n[1]}.{n[2]}" if n[0] == "dev" else n[1]
    edges, bonds = [], []
    for ri, r in enumerate(runs):
        cs = sorted(set(cuts.get(ri, [])), key=lambda x: x[0]); merged = []
        for s_, n_ in cs:                                  # two nodes at one spot: one node, the second bonded
            if merged and s_ - merged[-1][0] < 1.0:
                x, y = node_id(merged[-1][1]).split(".")[0], node_id(n_).split(".")[0]
                if x != y: bonds.append([x, y])
                continue
            merged.append((s_, n_))
        pieces = cut(r["pts"], [s for s, _ in merged])
        nodes = [END[(ri, 0)]] + [n for _, n in merged] + [END[(ri, -1)]]
        for j, pc in enumerate(pieces):
            if len(pc) < 2 or plen(pc) < 0.3: continue
            na, nb = node_id(nodes[j]), node_id(nodes[j + 1])
            if "." in na and "." in nb and na.split(".")[0] == nb.split(".")[0] and plen(pc) < 3.0 \
                    and devices.get(na.split(".")[0], {}).get("kind") != "box":
                symbol_runs.append({"run": r["src"], "why": f"stroke inside {na.split('.')[0]}"}); continue
            edges.append({"id": f"C{len(edges) + 1}", "run": r["src"], "a": na, "b": nb, "stub": r.get("stub"),
                          "pts": [[round(x, 3), round(y, 3)] for x, y in pc], "len_ft": round(plen(pc) * FT, 1),
                          "_run": {"ug": r["ug"], "ticks": r["ticks"], "green": r["green"], "cover": r["cover"]}})

    jref = collections.Counter(n for e in edges for n in (e["a"], e["b"]) if "." not in n and n.startswith("J"))
    for e in edges:                                        # an end sitting on a junction is that junction (a stub to the
        for key, k in (("a", 0), ("b", -1)):              # device hangs off it), never the device itself
            if "." in e[key] and not e.get("stub"):
                q = e["pts"][k]
                j = next((j for j in jref if dist(jpos[j], q) <= 0.3), None)
                if j: notes.append(f"{e['id']}.{key}: {e[key]} -> {j} (junction on its end)"); e[key] = j
    # ================================================================ rule 3: linetype per piece
    SIZE = re.compile(r"^(\d+/0|\d{1,4})\s?(A|C|JCN|CLP|CU|AL)\b")   # 6 C = #6 copper
    PHASE = re.compile(r"^[ABC]{1,3}[ØO0]$|^[ABC]{2,3}$")
    for t in TXT:
        s = t["text"].strip()
        kind = "size" if SIZE.match(s) else "phase" if PHASE.match(s) else "note" if re.fullmatch(r"\d(\.\d)?KV SL( CONTROL)?|V\d{2}", s) else None   # 2.4KV SL (Ash 00790), 6.6KV SL CONTROL (Richman)
        if not kind or t.get("fill") == [1.0, 0.0, 0.0]: continue
        # a fuse's rating printed in its stack (Roma BLF2 "20A") is not a cable size
        if kind == "size" and any(d_.get("amps") == s and d_["kind"] in ("blf", "fi") and dist(t["c_ref"], d_["pos"]) < 20 for d_ in devices.values()): continue
        best = min(((poly_proj(t["c_ref"], e["pts"])[0], e) for e in edges), key=lambda x: x[0], default=None)
        if best and best[0] <= 8.0: best[1].setdefault("labels", []).append({"text": re.sub(r"^(\d+(?:/0)?)\s*(JCN|CLP|CU|AL|A|C)\b", r"\1 \2", s) if kind == "size" else s, "kind": kind, "at": t["c_ref"]})
    rings = [tuple(q) for q in INV.get("rings_ref", [])] + [tuple(q) for q in EX.get("dots", [])]
    run_stats = {}
    for e in edges:
        st = STK.stats([tuple(p) for p in e["pts"]]) if STK else None
        if (st is None or st["span"] < 4) and STK:        # too short to read: the neighbouring piece of the same run
            nb_ = [f for f in edges if f is not e and f["run"] == e["run"] and ({f["a"], f["b"]} & {e["a"], e["b"]})]
            nbst = [x for x in (STK.stats([tuple(p) for p in f["pts"]]) for f in nb_) if x and x["span"] >= 6]
            if nbst: st = dict(max(nbst, key=lambda x: x["span"]), src="neighbour")
        if st is None or st["span"] < 4:                   # else the whole run's pattern
            if STK and e["run"] not in run_stats:
                rr = next((r for r in runs if r["src"] == e["run"]), None)
                run_stats[e["run"]] = STK.stats(rr["pts"]) if rr else None
            st2 = run_stats.get(e["run"]) if STK else None
            st = dict(st2, src="run") if st2 else None
        e["stroke"] = st
        nring = sum(1 for q in rings if poly_proj(q, e["pts"])[0] < 2.0)
        why = []
        if st:
            dpk = 100 * st["dashes"] / max(st["span"], 1)
            if st["tick_per_100"] >= 6 or (st["ticks"] >= 2 and st["span"] < 25): pat = "ug"
            # short dashes (Lawrence 2.4KV SL), or long ones with clear gaps (Richman 6.6KV SL CONTROL: 6.9 dash + 3.4 gap)
            elif (dpk >= 14 and st["cover"] < 0.95) or (dpk >= 7 and st["cover"] < 0.85): pat = "dashed"
            else: pat = "solid"
            why.append(f"stroke {pat} (cover {st['cover']}, ticks {st['ticks']}, dashes {st['dashes']}/{st['span']})")
        else:
            r_ = e["_run"]; pat = "ug" if r_["ug"] and r_["ticks"] >= 1 else "dashed" if r_["ug"] else "solid"; why.append(f"run pattern {pat}")
        e.update({"pattern": pat, "rings": nring, "why": why})
    # constraints
    kind_of = lambda n: devices.get(n.split(".")[0], {}).get("kind") if "." in n else None
    for e in edges:
        ends = [(e["a"], kind_of(e["a"])), (e["b"], kind_of(e["b"]))]
        ug = e["pattern"] == "ug"
        if any(k_ in ("gear_switch", "bs_switch", "box") for _, k_ in ends): ug = True; e["why"].append("switch/vault/box cable: UG")
        if any(k_ == "pme" for _, k_ in ends): ug = True; e["why"].append("PME cable: UG")
        if all(k_ in ("transformer", "box", "pme", "cust_sub") for _, k_ in ends): ug = True; e["why"].append("pad-to-pad: UG")
        if any(n.endswith(".apex") for n, k_ in ends if k_ == "pothead"): ug = True; e["why"].append("pothead apex side: UG")
        sizes = [l["text"] for l in e.get("labels", []) if l["kind"] == "size"]
        if any(re.search(r"JCN|CLP", s) for s in sizes): ug = True; e["why"].append("JCN/CLP size: UG")
        if any(n.endswith(".base") for n, k_ in ends if k_ == "pothead") and not any(n.endswith(".apex") for n, k_ in ends):
            ug = False; e["why"].append("pothead base side: OH")
        if e["rings"] >= 2 and not any(k_ in ("gear_switch", "box", "pme") for _, k_ in ends): ug = False
        phases = [l["text"] for l in e.get("labels", []) if l["kind"] == "phase"]
        nph = 3
        tg = (e.get("stroke") or {}).get("tick_group", 0)
        if phases: nph = max(len(re.sub(r"[ØO0]", "", p)) for p in phases); e["why"].append("phase label")
        elif ug and tg in (1, 2, 3) and e.get("pattern") == "ug" and (e.get("stroke") or {}).get("tick_groups", 0) >= 2:
            nph = tg; e["ph_ticks"] = True; e["why"].append(f"{tg} tick(s) per group on the map: {tg}-phase UG")
        elif not ug and e["pattern"] == "dashed": nph = 1
        e["ug"], e["phases"] = ug, nph
    # a UG piece with no reliable ticks of its own (a short pad-to-pad jumper, a piece with one tick group) takes the phase
    # count of the ticked UG it continues through pads, boxes and junctions (Lawrence A/B loop, 2026-12-17)
    nodekey = lambda n: n.split(".")[0] if "." in n else n
    # Tick groups are pooled along a UG chain (pieces joined through pads, boxes and junctions): the size most groups
    # show wins when at least 2 groups agree and they are 2/3 of all (C88 read one group of 3 inside a loop of 2s;
    # the two pieces to P5742958 show one group of 1 each).
    PASS = {"transformer", "box", None}
    ug_e = [e for e in edges if e["ug"]]
    par = {id(e): id(e) for e in ug_e}
    def root(x):
        while par[x] != x: par[x] = par[par[x]]; x = par[x]
        return x
    at_node = collections.defaultdict(list)
    for e in ug_e:
        for n_ in (e["a"], e["b"]):
            if kind_of(n_) in PASS: at_node[nodekey(n_)].append(e)
    for es_ in at_node.values():
        for f in es_[1:]: par[root(id(f))] = root(id(es_[0]))
    comp = collections.defaultdict(list)
    for e in ug_e: comp[root(id(e))].append(e)
    for es_ in comp.values():
        votes = collections.Counter()
        for e in es_:
            st_ = e.get("stroke") or {}
            if st_.get("tick_group") in (1, 2, 3) and e.get("pattern") == "ug": votes[st_["tick_group"]] += st_.get("tick_groups", 0)
        if not votes: continue
        tg_, n_ = votes.most_common(1)[0]
        if n_ < 2 or n_ < 2 * sum(votes.values()) / 3: continue
        for e in es_:
            if e.get("ph_ticks") or any(l["kind"] == "phase" for l in e.get("labels", [])): continue
            e["phases"] = tg_; e["ph_ticks"] = True
            e["why"].append(f"{tg_}-phase: {n_} of {sum(votes.values())} tick groups along its UG chain")
    # phase count never rises downstream (walk from the sub); ticks on the map beat the inference
    adj = collections.defaultdict(list)
    for e in edges: adj[nodekey(e["a"])].append(e); adj[nodekey(e["b"])].append(e)
    for x, y in bonds: adj[x]; adj[y]
    bond_adj = collections.defaultdict(set)
    for x, y in bonds: bond_adj[x].add(y); bond_adj[y].add(x)
    cap_at = {"SUB": 3}; seen = set(); queue = ["SUB"]
    while queue:
        n = queue.pop(0)
        for m in bond_adj[n]:
            if m not in cap_at: cap_at[m] = cap_at[n]; queue.append(m)
        for e in adj[n]:
            if e["id"] in seen: continue
            seen.add(e["id"])
            own_solid = e.get("pattern") == "solid" and e.get("stroke") and e["stroke"].get("src") is None and e["stroke"]["span"] >= 6
            if e["phases"] > cap_at[n]:
                if e.get("ph_ticks"): notes.append(f"{e['id']}: {e['phases']}-phase by its ticks, downstream of a {cap_at[n]}-phase piece (ticks kept)")
                elif own_solid and not e["ug"]: notes.append(f"{e['id']}: solid 3-phase on the map downstream of a 1-phase piece (kept 3-phase)")
                else: e["phases"] = cap_at[n]; e["why"].append("downstream of 1-phase")
            other = nodekey(e["b"]) if nodekey(e["a"]) == n else nodekey(e["a"])
            c_ = e["phases"]
            if other not in cap_at or c_ > cap_at[other]: cap_at[other] = c_; queue.append(other)
    # load-side cap: UG that feeds only 1-phase loads is never 3-phase. The PDF often does not say (C106 at 2281297E:
    # PDF reads 1-phase, Ash drew UG3PH, GeoView says 2 phases; Kevin 2026-12-07). Inferred, so it is also listed
    # for a GeoView check.
    ONE_PH = {d["id"] for d in devices.values() if d["kind"] == "transformer" and d.get("tkind") in ("1p", "1pab") and d.get("ab") != "swf"}
    hop = {"SUB": 0}; q_ = ["SUB"]
    while q_:
        n = q_.pop(0)
        for m in [nodekey(e["b"]) if nodekey(e["a"]) == n else nodekey(e["a"]) for e in adj[n]] + list(bond_adj[n]):
            if m not in hop: hop[m] = hop[n] + 1; q_.append(m)
    far = lambda e: max((nodekey(e["a"]), nodekey(e["b"])), key=lambda n: hop.get(n, 10 ** 6))
    STOP = {"gear_switch", "sub", "bs_switch", "pme"}
    changed = True
    while changed:
        changed = False
        for e in edges:
            if not e["ug"] or e["phases"] < 3 or e.get("ph_ticks") or any(l["kind"] == "phase" for l in e.get("labels", [])): continue
            f = far(e); others = [x for x in adj[f] if x is not e]
            if f in ONE_PH or (others and devices.get(f, {}).get("kind") not in STOP
                               and all(x["ug"] and x["phases"] < 3 and far(x) != f for x in others)):
                e["phases"] = 2; e["why"].append("feeds only 1-phase loads: not 3-phase")
                e["verify"] = "phase count inferred (PDF gives none): confirm in GeoView"; changed = True
    for e in edges:
        if any("kept 3-phase" in n_ and n_.startswith(e["id"] + ":") for n_ in notes):
            e["verify"] = "solid 3-phase on the map but downstream of a 1-phase piece: confirm in GeoView"
    RUNPAT = {}                                          # per map run: rings along it, and dashed by length
    for r_ in set(e["run"] for e in edges if e.get("run") is not None):
        es_ = [e for e in edges if e.get("run") == r_ and not e["ug"]]
        if not es_: continue
        Lt = sum(e["len_ft"] for e in es_) or 1
        RUNPAT[r_] = {"rings": sum(e["rings"] for e in es_), "dashed": sum(e["len_ft"] for e in es_ if e["pattern"] == "dashed") > Lt / 2}
    for e in edges:
        ug, nph = e["ug"], e["phases"]
        # rings and dashes are read per map RUN, not per piece between poles: a short piece has too few rings to
        # tell, and its linetype flipped along one run (QC Ash 1: 10 flips at plain joints)
        # dashes are the piece's OWN stroke (QC Ash 2: a whole-run vote drew solid ringed pieces OH1PHwN); a ticked
        # ringed overhead stroke is the dashed 2.4KV SL, not 3-phase
        rr_ = RUNPAT.get(e["run"], {}); rings_ = max(e["rings"], rr_.get("rings", 0))
        dashed_ = e["pattern"] == "dashed" or (e["pattern"] == "ug" and e["rings"] >= 2)
        # UG linetype by phase count (Kevin 2026-12-17): 3 ticks = UG3PH, 2 ticks = UG1PH (SCE's own linetype for 2-phase
        # is mislabelled, so we are stuck with UG1PH, not UG2PH), 1 tick = UG1. Replaces the 12-07 "1-/2-phase = UG2PH".
        has_ph = any(l["kind"] == "phase" for l in e.get("labels", []))   # a printed phase label (CØ, AØ...) proves the
        if ug: lt = {3: "SGL-UG3PH", 2: "SGL-UG1PH", 1: "SGL-UG1"}[max(1, min(3, nph))]   # count even on a solid stroke (Harvard C3)
        elif rings_ >= 2: lt = "SGL-OH1PHwN" if (dashed_ or (nph < 3 and (e["pattern"] != "solid" or has_ph))) else "SGL-OH3PHwN"
        else: lt = "SGL-OH3PH" if nph == 3 else "SGL-OH1"
        e["linetype"], e["circuit"] = lt, a.circuit
    for e in edges:
        if e.get("stub") and "OH" in e["linetype"]:
            par = [f for f in edges if not f.get("stub") and e["a"] in (f["a"], f["b"]) and "OH" in f["linetype"]]
            if par: e["linetype"] = par[0]["linetype"]; e["why"].append(f"stub: linetype of {par[0]['id']}")
    for eid, lt in OVR.get("linetype", {}).items():
        for e in edges:
            if e["id"] == eid or str(e["run"]) == eid: e["linetype"] = lt; e["why"] = ["override"]

    # ================================================================ ties, capbanks, FIs
    def end_points():
        for e in edges:
            yield e, 0, e["a"], tuple(e["pts"][0]); yield e, -1, e["b"], tuple(e["pts"][-1])
    for d in [d for d in devices.values() if d["kind"] == "tie"]:
        p = d["pos"]; best = None
        for t in terminals:                                # under a tie way
            if t["col"] and abs(p[0] - t["pos"][0]) <= 2.5 and 0 <= p[1] - t["pos"][1] <= 30:
                dd = abs(p[0] - t["pos"][0]) + 0.05 * (p[1] - t["pos"][1])
                if best is None or dd < best[0]: best = (dd, f"{t['dev']}.{t['term']}")
        if best is None:                                   # at a cable end
            for e, k, n, q in end_points():
                dd = dist(p, q)
                if dd <= 8.0 and (best is None or dd < best[0]): best = (dd, n)
        if best is None:                                   # a tie way of a switch nearby (the map draws its own red tie stub)
            taken = {dd_.get("on") for dd_ in devices.values() if dd_["kind"] == "tie"}
            for o in devices.values():
                if o["kind"] != "gear_switch" or not o.get("ties") or dist(p, o["pos"]) > 25: continue
                for w in o["ties"]:
                    n = f"{o['id']}.way{w}"
                    if n in taken: continue
                    tp = next(t["pos"] for t in terminals if t["dev"] == o["id"] and t["term"] == f"way{w}")
                    if best is None or dist(p, tp) < best[0]: best = (dist(p, tp), n)
        if best is None:                                   # beyond a pole switch / pothead
            for o in devices.values():
                if o["kind"] in ("pole_switch", "pothead") and dist(p, o["pos"]) <= 22 and (best is None or dist(p, o["pos"]) < best[0]):
                    best = (dist(p, o["pos"]), o["id"])
        if best:
            d["on"] = best[1]; bonds.append([best[1].split(".")[0] if "." in best[1] else best[1], d["id"]])
        else: notes.append(f"{d['id']} ({d.get('label')}): tie arrow on nothing")
    # the bank's red lead, traced on the map: its far free end is where it lands (QC Ash 1: 0036448's lead was put on the
    # nearest junction, the 2.4KV SL's, while the map's lead lands on the green Highland feeder)
    RED_SEGS = []
    if a.pdf and a.to_ref:
        import pymupdf as _fz
        s_, ax_, ay_, bx_, by_ = map(float, a.to_ref.split(","))
        RF_ = lambda q: (ax_ + s_ * (q.x - bx_), ay_ + s_ * (q.y - by_))
        for g_ in _fz.open(a.pdf)[a.page].get_drawings():
            if g_.get("color") and tuple(round(v, 2) for v in g_["color"]) == (1.0, 0.0, 0.0) and not g_.get("fill"):
                for it in g_["items"]:
                    if it[0] == "l": RED_SEGS.append((RF_(it[1]), RF_(it[2])))
    def red_lead_end(start, reach=30.0):
        pts_ = [p for sg in RED_SEGS for p in sg]
        cur = min(pts_, key=lambda p: dist(p, start), default=None)
        if cur is None or dist(cur, start) > 6: return None
        seen_, far_ = set(), cur
        stack_ = [cur]
        while stack_:
            p = stack_.pop()
            if (round(p[0], 2), round(p[1], 2)) in seen_: continue
            seen_.add((round(p[0], 2), round(p[1], 2)))
            if dist(p, start) > dist(far_, start): far_ = p
            for a1, b1 in RED_SEGS:
                for u1, v1 in ((a1, b1), (b1, a1)):
                    if dist(u1, p) < 0.3 and dist(v1, start) <= reach: stack_.append(v1)
        return far_ if dist(far_, start) > 3 else None
    for d in [d for d in devices.values() if d["kind"] == "capbank"]:
        lp = tuple(d["letter_at"]); best = None
        le = red_lead_end(lp)
        if le:
            ne = min(((poly_proj(le, e["pts"]), e) for e in edges), key=lambda x: x[0][0], default=None)
            if ne and ne[0][0] <= 3:
                d["on"] = ne[1]["id"]; d["land"] = [round(v, 3) for v in ne[0][3]]; d["on_edge"] = ne[1]["id"]
                notes.append(f"{d['id']}: lead traced on the map to {ne[1]['id']}"); continue
        for e, k, n, q in end_points():                    # the lead ends a cable: the bank goes on that end
            if "." not in n and n.startswith("O") and dist(lp, q) <= 8 and (best is None or dist(lp, q) < best[0]): best = (dist(lp, q), "end", e, k)
        if best is None:
            for j, q in jpos.items():
                if dist(lp, q) <= 18 and any(j in (e["a"], e["b"]) for e in edges) and (best is None or dist(lp, q) < best[0]): best = (dist(lp, q), "junction", j)
        if best is None:
            for e in edges:
                pr = poly_proj(lp, e["pts"])
                if pr[0] <= 18 and (best is None or pr[0] < best[0]): best = (pr[0], "line", e["id"], pr[3])
        if not best: notes.append(f"{d['id']}: capbank lead lands on nothing"); continue
        if best[1] == "end":
            e, k = best[2], best[3]; e["a" if k == 0 else "b"] = f"{d['id']}.lead"; d["on"] = e["id"]; d["land"] = e["pts"][k]
        elif best[1] == "junction":
            d["on"] = best[2]; d["land"] = list(jpos[best[2]]); bonds.append([best[2], d["id"]])
        else:
            d["on"] = best[2]; d["land"] = [round(v, 3) for v in best[3]]; d["on_edge"] = best[2]
    # ---- small symbols the census cannot cut out alone (detectors.py): grounds, TAP slashes, S-fuses, FIs, ferro
    det = []
    if a.pdf:
        from detectors import detect
        det = detect(a.pdf, a.page, a.to_ref, edges)
    def near_term(p, reach=2.5):
        best = None
        for t in terminals:
            dx, dy = abs(p[0] - t["pos"][0]), abs(p[1] - t["pos"][1])
            ok = (dx <= WAY_DX and dy <= WAY_DY) if t["col"] else math.hypot(dx, dy) <= reach
            if ok and (best is None or math.hypot(dx, dy) < best[0]): best = (math.hypot(dx, dy), f"{t['dev']}.{t['term']}")
        return best[1] if best else None
    def ray_hit(c, tip, maxd=30.0):
        L = dist(c, tip) or 1e-9; u = ((tip[0] - c[0]) / L, (tip[1] - c[1]) / L); k = 0.0
        while k <= maxd:
            q = (tip[0] + u[0] * k, tip[1] + u[1] * k)
            for e in edges:
                pr = poly_proj(q, e["pts"])
                if pr[0] <= 1.2: return e["id"], pr[3]
            k += 0.5
        return None, None
    for d in devices.values():                             # census elbows: on the terminal / cable end they touch
        if d["kind"] == "elbow" and not d.get("on"):
            on = near_term(tuple(d["pos"]), 6.0)
            if not on:
                ends_ = [(dist(d["pos"], e["pts"][k]), n) for e in edges for k, n in ((0, e["a"]), (-1, e["b"]))]
                best_ = min(ends_, default=None)
                on = best_[1] if best_ and best_[0] <= 6 else None
            d["on"] = on
    fi_names = {f["name"]: f for f in fis}
    for i, sy in enumerate(det):
        k = sy["kind"]; p = tuple(sy["attach"])
        if not in_poly(p, cloud) and edge_dist(p, cloud) > CAP_EDGE:      # scope: only what is inside the red cloud (rules 1)
            notes.append(f"{k} symbol at {[round(v, 1) for v in p]} is outside the cloud: not drawn"); continue   # Richman FI07802 at PD 0069
        if k == "fuse_s":
            ph = min((d for d in devices.values() if d["kind"] == "pothead"),
                     key=lambda d: min(dist(p, d[x]) for x in ("pos", "apex", "base")), default=None)
            if ph and min(dist(p, ph[x]) for x in ("pos", "apex", "base")) <= 6:
                if not ph.get("fused"): ph["fused"] = True; notes.append(f"{ph['id']}: fused (S-fuse on its stub)")
            elif not any(d["kind"] == "pme" and dist(p, d["pos"]) < 8 for d in devices.values()):
                dev(f"FUSE_S{i}", "fuse", p, label=None, on=near_term(p, 4.0))
            continue
        if k == "cap_ground":
            dev(f"CAPG{i}", "cap_ground", sy["pos"], label=None, on=near_term(p, 2.5), dir=sy.get("dir")); continue
        if k == "tap":
            dev(f"TAP{i}", "tap", sy["pos"], label=None, on_edge=sy["edge"], angle=sy.get("angle")); continue
        if k == "ferro":
            ne = min(((poly_proj(p, e["pts"])[0], e["id"]) for e in edges), default=(99, None))
            dev(f"FERRO{i}", "ferro", sy["pos"], label=None, on_edge=ne[1] if ne[0] <= 10 else None); continue
        if k == "fi":
            c = tuple(sy["centre"]); nm = min(fi_names, key=lambda n: dist(fi_names[n]["label_ref"], c), default=None)
            if not nm or dist(fi_names[nm]["label_ref"], c) > 25: nm = f"FI?{i}"
            if nm.startswith("FI?") and any(x["kind"] == "tie" and dist(x["pos"], c) <= 10 for x in devices.values()):
                notes.append(f"{nm}: red shape at tie arrow {c} is the tie's arrow, not an FI (no FI number)"); continue   # Ash 00790 WEALTH
            if sy["leader"]:
                ne = min(((poly_proj(p, e["pts"]), e["id"]) for e in edges), key=lambda x: x[0][0], default=None)
                eid, pt = (ne[1], ne[0][3]) if ne and ne[0][0] <= 3 else (None, None)
            else:
                L_ = dist(c, p) or 1e-9; u_ = ((p[0] - c[0]) / L_, (p[1] - c[1]) / L_); eid = pt = None
                for kk in range(0, 61):                        # the pennant points at a PS circle before any cable
                    q = (p[0] + u_[0] * kk * 0.5, p[1] + u_[1] * kk * 0.5)
                    ps_ = next((x for x in devices.values() if x["kind"] == "pole_switch" and dist(q, x["circle"]) <= 9.5), None)
                    if ps_:
                        ne_ = min(((poly_proj(tuple(ps_["pos"]), e["pts"]), e["id"]) for e in edges), key=lambda x: x[0][0])
                        eid, pt = ne_[1], ne_[0][3]; notes.append(f"{nm}: pennant points at {ps_['id']}"); break
                    if any(poly_proj(q, e["pts"])[0] <= 1.2 for e in edges): break
                if eid is None: eid, pt = ray_hit(c, p)
            devices[nm] = {"id": nm, "kind": "fi", "pos": list(sy["pennant_tip"]), "label": nm if not nm.startswith("FI?") else None,
                           "label_at": fi_names.get(nm, {}).get("label_ref", list(c)), "on_edge": eid,
                           "on_point": [round(pt[0], 3), round(pt[1], 3)] if pt else None, "leader": sy["leader"]}
            fi_names.pop(nm, None)
    for nm, f in fi_names.items():                           # an FI whose pennant was not found: flag, do not guess
        devices[nm] = {"id": nm, "kind": "fi", "pos": f["line_ref"], "label": nm, "label_at": f["label_ref"], "on_edge": None}
    # an RCS circle's top box letter is its operating mode (N, A), its bottom box the load drop (LD) (Ash RCS 5861 / 0560)
    for d in [d for d in devices.values() if d["kind"] == "pole_switch" and str(d.get("label", "")).startswith("RCS") and d.get("circle")]:
        cx_, cy_ = d["circle"]
        top_ = min((t for t in TXT if re.fullmatch(r"[A-Z]", t["text"]) and abs(t["c_ref"][0] - cx_) < 4 and 5 < cy_ - t["c_ref"][1] < 14), key=lambda t: cy_ - t["c_ref"][1], default=None)
        if top_: d["rcs_mode"] = top_["text"]; notes.append(f"{d['id']}: operating mode {top_['text']}")
    # an RCS switch's boxed note carries its position: "POS 5" under "RCS1244" (Roma V5093275)
    for d in [d for d in devices.values() if d["kind"] == "gear_switch" and str(d.get("label", "")).startswith("RCS")]:
        lr_ = next((tuple(t["c_ref"]) for t in TXT if t["text"].replace(" ", "") == d["label"]), None)
        pt_ = next((t for t in TXT if lr_ and re.fullmatch(r"POS\.?\s?\d", t["text"]) and abs(t["c_ref"][0] - lr_[0]) < 5 and 0 < t["c_ref"][1] - lr_[1] < 8), None)
        if pt_: d["pos_note"] = pt_["text"]; notes.append(f"{d['id']}: RCS note {pt_['text']}")
    # an FI with "POS.n" printed under its number (Hunt FI06009 "600A POS.1") sits on way n of the gear switch beside it
    for d in [d for d in devices.values() if d["kind"] == "fi" and d.get("label_at")]:
        pt_ = next((t for t in TXT if re.fullmatch(r"POS\.?\s?\d", t["text"]) and dist(t["c_ref"], d["label_at"]) < 10), None)
        if not pt_: continue
        d["pos_note"] = pt_["text"]; n_ = int(re.search(r"\d", pt_["text"]).group())
        if d.get("on_edge"): continue
        gs_ = min((x for x in devices.values() if x["kind"] == "gear_switch"), key=lambda x: dist(x["pos"], d["pos"]), default=None)
        if not gs_ or dist(gs_["pos"], d["pos"]) > 25: continue
        e_ = next((e for e in edges if f"{gs_['id']}.way{n_}" in (e["a"], e["b"])), None)
        if e_:
            k_ = 0 if e_["a"] == f"{gs_['id']}.way{n_}" else -1
            d["on_edge"] = e_["id"]; d["on_point"] = [round(v, 3) for v in e_["pts"][k_]]
            notes.append(f"{d['id']}: {pt_['text']} = way {n_} of {gs_['id']}")
        notes.append(f"{nm}: no pennant found")

    if a.symbols:
        SY = json.load(open(a.symbols)).get("symbols", [])
        for i, sy in enumerate(SY):
            p = tuple(sy.get("attach") or sy["c"]); best = None
            for t in terminals:
                if t["col"] and abs(p[0] - t["pos"][0]) <= 2.0 and -2 <= p[1] - t["pos"][1] <= 14:
                    n_ = f"{t['dev']}.{t['term']}"; busy = any(n_ in (e["a"], e["b"]) for e in edges)
                    dd = abs(p[0] - t["pos"][0]) + (5 if busy else 0); best = min(best or (9e9, ""), (dd, n_))
            if best is None:
                for e, k, n, q in end_points():
                    # (6.5 at a transformer's feed or a box: chevrons beside a dot the line runs through, Putter B2 P5743996)
                    rch_ = 6.5 if devices.get(n.split(".")[0], {}).get("kind") in ("transformer", "box") else 4
                    if dist(p, q) <= rch_ and (best is None or dist(p, q) < best[0]): best = (dist(p, q), n)
            if best is None:
                for e in edges:
                    pr = poly_proj(p, e["pts"])
                    if pr[0] <= 3 and (best is None or pr[0] < best[0]): best = (pr[0], e["id"])
            kind = {"fuse": "fuse", "tap": "tap_tran", "chevron": "elbow"}.get(sy["kind"], sy["kind"])
            did = f"{kind.upper()}{i + 1}"
            dev(did, kind, p, label=None, on=best[1] if best else None, vertical=sy.get("vertical"), dir=sy.get("dir"))
            if best and not best[1].startswith("C"): bonds.append([best[1].split(".")[0] if "." in best[1] else best[1], did])
    # ---- every printed device number attaches to an unnamed symbol of its kind (rule 2, all labels, not a hand list)
    used = set()
    for d in devices.values():
        for f_ in ("label", "pnum", "vault", "structure"):
            if d.get(f_): used.add(d[f_])
    pats = [(r"^\d{5,8}E$", ("pothead",), 18), (r"^[PB]\d{7}$", ("transformer", "cust_sub"), 20), (r"^[VXMS]\d{7}$", ("box", "fuse", "tap_tran"), 20)]
    for pat, kinds, reach in pats:
        labs = [(t["text"], tuple(t["c_ref"])) for t in TXT if re.match(pat, t["text"]) and t["text"] not in used and in_poly(t["c_ref"], cloud)]
        cands = [d for d in devices.values() if d["kind"] in kinds and not d.get("label")]
        pts_ = [tuple(min((d.get(x) for x in ("pos", "apex", "base") if d.get(x)), key=lambda q: 0)) for d in cands]
        pairs = sorted((min(dist(lp, d[x]) for x in ("pos", "apex", "base") if d.get(x)), li, ci)
                       for li, (n, lp) in enumerate(labs) for ci, d in enumerate(cands))
        ul, uc = set(), set()
        for dd, li, ci in pairs:
            if dd > reach or li in ul or ci in uc: continue
            ul.add(li); uc.add(ci); cands[ci]["label"] = labs[li][0]; used.add(labs[li][0])
            notes[:] = [n_ for n_ in notes if not n_.startswith(f"pole number {labs[li][0]}:")]
            unplaced[:] = [u_ for u_ in unplaced if u_ != labs[li][0]]
            notes.append(f"{cands[ci]['id']} labelled {labs[li][0]} (printed number)")
    # ---- pole numbers still loose (Ash 00790): one beside a TAP slash is the TAP's (Ash drew 1245970E / 515834H on the
    # TAP); else the nearest unnumbered pole within 20 (the dense east grid prints numbers 14-16 from their poles)
    taken = {d.get("label") for d in devices.values()}
    for n_ in [x.split()[2].rstrip(":") for x in notes if x.startswith("pole number ") and "no pole symbol" in x]:
        if n_ in taken: continue
        pos = next((tuple(t["c_ref"]) for t in TXT if t["text"] == n_), None)
        if not pos: continue
        tp = min((d for d in devices.values() if d["kind"] == "tap" and not d.get("label")), key=lambda d: dist(d["pos"], pos), default=None)
        pl = min((d for d in devices.values() if d["kind"] == "pole" and not d.get("label")), key=lambda d: dist(d["pos"], pos), default=None)
        if tp and dist(tp["pos"], pos) <= LABEL_REACH: tgt = tp
        elif pl and dist(pl["pos"], pos) <= 20: tgt = pl
        else: continue
        tgt["label"] = n_; taken.add(n_); used.add(n_)
        notes[:] = [x for x in notes if not x.startswith(f"pole number {n_}:")]; notes.append(f"{tgt['id']} labelled {n_} (loose pole number)")
    # ---- a short line printed directly under a device's label is that device's second label line (P5380189 / LF;
    # Ash 00790: RO, ISOLATOR, LOAD BREAK)
    NOTE_WORDS = {"RO", "ISOLATOR", "LOAD BREAK", "LF", "JBARS"}   # JBARS under each box number (Putter B2; Ash X5600261)
    # a two-word note the reader split on one baseline (Berlin PS 0177: LOAD | BREAK) is one line
    for t1 in [t for t in TXT if t["text"] == "LOAD"]:
        t2 = next((t for t in TXT if t["text"] == "BREAK" and abs(t["c_ref"][1] - t1["c_ref"][1]) < 1.2 and 0 < t["c_ref"][0] - t1["c_ref"][0] < 16), None)
        if t2:
            TXT.append(dict(t1, text="LOAD BREAK", c_ref=[(t1["c_ref"][0] + t2["c_ref"][0]) / 2, t1["c_ref"][1]])); used.update({"LOAD", "BREAK"})
    # a pole number printed right over an FI's own number is its structure (Berlin 1204066E over RFI01347; rules §6)
    for d in [d for d in devices.values() if d["kind"] == "fi" and d.get("label_at") and not d.get("structure")]:
        lx, ly = d["label_at"]
        t_ = next((t for t in TXT if re.fullmatch(r"\d{5,8}[EH]", t["text"]) and abs(t["c_ref"][0] - lx) < 6 and 2 < ly - t["c_ref"][1] < 9), None)
        if t_: d["structure"] = t_["text"]; used.add(t_["text"]); notes.append(f"{d['id']}: structure {t_['text']} printed over it")
    # a fuse's number printed under it (Berlin S5457167 under its fuse and ground)
    for d in [d for d in devices.values() if d["kind"] == "fuse" and not d.get("label")]:
        t_ = min((t for t in TXT if re.fullmatch(r"S\d{7}", t["text"]) and in_poly(t["c_ref"], cloud)), key=lambda t: dist(t["c_ref"], d["pos"]), default=None)
        if t_ and dist(t_["c_ref"], d["pos"]) <= 10: d["label"] = t_["text"]; used.add(t_["text"]); notes.append(f"{d['id']}: number {t_['text']}")
    claimed = {str(v) for d in devices.values() for k_, v in d.items() if k_ in ("fd", "pnum", "kva", "amps", "kvar", "structure", "vault") and v}
    for t in TXT:
        # a note printed under several numbers ("RO" under 622311H, 1043734E, 172185E) belongs to each: claimed per
        # printed instance, not per string (QC Ash 1)
        if (t["text"] in used and t["text"] not in NOTE_WORDS) or t["text"] in claimed or not in_poly(t["c_ref"], cloud) or len(t["text"]) > 10 or t.get("fill") != [0.0, 0.0, 0.0]: continue
        if re.fullmatch(r"[\d ]+|[A-Z]( [A-Z])*|\?+", t["text"]): continue      # "A B": a pad's letters (Roma)
        for d in devices.values():
            lp = None
            for lab in (d.get("label"), d.get("pole") if d["kind"] == "pole_switch" else None):   # PS 6367: 464100E / LOAD BREAK
                lp = lp or next((tuple(x["c_ref"]) for x in TXT if lab and x["text"] == lab and dist(x["c_ref"], d.get("circle") or d["pos"]) < 20), None)
            # a note word printed under a PS circle (Putter B2 PS 0181 / LOAD BREAK, 10 units under its centre)
            if d["kind"] == "pole_switch" and t["text"] in NOTE_WORDS and d.get("circle") and abs(t["c_ref"][0] - d["circle"][0]) < 6 and 6 < t["c_ref"][1] - d["circle"][1] < 14:
                d["label2"] = t["text"]; used.add(t["text"]); notes.append(f"{d['id']}: note {t['text']} under its circle"); break
            # a note word may also sit right over the number (Harvard "RO" over 864037E)
            if lp and abs(t["c_ref"][0] - lp[0]) < 4 and (2 < t["c_ref"][1] - lp[1] < 6 or (t["text"] in NOTE_WORDS and 2 < lp[1] - t["c_ref"][1] < 6)):
                d["label2"] = t["text"]; used.add(t["text"]); notes.append(f"{d['id']}: second label line {t['text']}"); break
    # ---- tie names: the red name block beside the arrow; its first line is the tie circuit (MATLOCK / FULLERTON)
    redl = sorted([t for t in TXT if t.get("fill") == [1.0, 0.0, 0.0] and in_poly(t["c_ref"], cloud) and re.fullmatch(r"[A-Z?]+", t["text"])
                   and t["text"] != "UNKNOWN"],            # "UNKNOWN UNKNOWN" is the tie cable's size, never its name
                  key=lambda t: (round(t["c_ref"][1]), t["c_ref"][0]))
    lines = []
    for t in redl:                                         # join fragments on one baseline (FU + LLERTON, COMPL + EX)
        lx = [l_[3][0] for l_ in t.get("letters", [])] or [t["c_ref"][0]]
        pitch = (max(lx) - min(lx)) / max(1, len(lx) - 1) if len(lx) > 1 else 2.5
        x, y = t["c_ref"]; x0, x1 = min(lx) - pitch, max(lx) + pitch   # the reader's own letter positions
        ln = next((l for l in lines if abs(l["y"] - y) < 1.2 and x0 - l["x1"] < 1.5 * pitch and l["x0"] - x1 < 1.5 * pitch), None)
        if ln is None: lines.append({"y": y, "x0": x0, "x1": x1, "parts": [(x, t["text"])]})
        else: ln["parts"].append((x, t["text"])); ln["x0"] = min(ln["x0"], x0); ln["x1"] = max(ln["x1"], x1)
    for l in lines: l["text"] = "".join(tx for _, tx in sorted(l["parts"])); l["c"] = ((l["x0"] + l["x1"]) / 2, l["y"])
    blocks_ = []
    for l in sorted(lines, key=lambda l: l["y"]):          # stack lines into name blocks
        b = next((b for b in blocks_ if 0 < l["y"] - b[-1]["y"] < 8.5 and abs(l["c"][0] - b[-1]["c"][0]) < 18), None)
        (b.append(l) if b else blocks_.append([l]))
    for d in devices.values():
        if d["kind"] != "tie": continue
        b = min(blocks_, key=lambda b: min(dist(d["pos"], l["c"]) for l in b), default=None)
        if b and 30 < min(dist(d["pos"], l["c"]) for l in b) <= 40 and any(x_.get("name_block") == [l["text"] for l in b] and (x_.get("on") or "").split(".")[0] != (d.get("on") or "").split(".")[0] for x_ in devices.values()):   # ties on one switch share it
            b = None                                       # a farther block another tie already took
        if b and min(dist(d["pos"], l["c"]) for l in b) <= 40:   # 40: Putter A1's SHANK GILBERT sits 32 off GS5700's arrows
            nm = b[0]["text"]
            if nm != d.get("label"): notes.append(f"{d['id']}: tie name {nm} (read {d.get('label')})")
            d["label"] = nm; d["name_block"] = [l["text"] for l in b]
    # a red cable size on a tie's own stub is the tie cable's size (like "UNKNOWN"): read, not drawn (Richman 2/0 C at
    # the WEALTH tie on PD 0025; Ash drew none)
    SZ_ = re.compile(r"^(\d+/0|\d{1,4})\s?(A|C|JCN|CLP|CU|AL)$")
    for d in [d for d in devices.values() if d["kind"] == "tie"]:
        t_ = min((t for t in TXT if t.get("fill") == [1.0, 0.0, 0.0] and SZ_.match(t["text"]) and in_poly(t["c_ref"], cloud)),
                 key=lambda t: dist(t["c_ref"], d["pos"]), default=None)
        if t_ and dist(t_["c_ref"], d["pos"]) <= 15:
            d["tie_size"] = t_["text"]; notes.append(f"{d['id']}: tie cable size {t_['text']} (not drawn)")
    for d in [d for d in devices.values() if d["kind"] == "tie" and (not d.get("name_block") or all(set(x_) <= {"?"} for x_ in d["name_block"]))]:   # ties on one switch share
        host_ = (d.get("on") or "").split(".")[0]                                                  # one name (Putter GS5700)
        mate_ = next((x_ for x_ in devices.values() if x_["kind"] == "tie" and x_.get("name_block") and not all(set(y_) <= {"?"} for y_ in x_["name_block"]) and host_ and (x_.get("on") or "").split(".")[0] == host_), None)
        if mate_: d["label"], d["name_block"] = mate_["label"], list(mate_["name_block"]); notes.append(f"{d['id']}: tie name {mate_['label']} shared on {host_}")
    net_text_claims = sorted({l["text"] for b in blocks_ for l in b})
    # ---- census block names win for the device inside their symbol
    for comps, rb in census_hits:
        for comp in comps:
            kind = "pme" if comp.startswith("SGL_PMH_PME") else "transformer" if comp in ("SGL_TRAN_PM", "SGL_TRAN_PM_1PH_DEDF_NFUSED", "SGL_TRAN_PM_SW_FUSED") else None
            if not kind: continue
            inside = [d for d in devices.values() if d["kind"] == kind and rb[0] - 2 <= d["pos"][0] <= rb[2] + 2 and rb[1] - 2 <= d["pos"][1] <= rb[3] + 2]
            for d in inside:
                if d.get("block_census") != comp: d["block_census"] = comp; notes.append(f"{d['id']}: block {comp} (symbol census)")
                if comp != "SGL_TRAN_PM":                     # an A/B pad: its cable runs through, in at A, out at B (Roma)
                    d["tkind"] = "1pab"; d["ab"] = "swf" if comp == "SGL_TRAN_PM_SW_FUSED" else d.get("ab")
    for comps, rb in census_hits:                           # a pad fed through chevrons: its elbows (QC5, P5711986)
        if "SGL_TRAN_DE" in comps and "SGL_LBE" in comps:
            for d in devices.values():
                if d["kind"] == "transformer" and rb[0] - 3 <= d["pos"][0] <= rb[2] + 3 and rb[1] - 3 <= d["pos"][1] <= rb[3] + 3:
                    if not d.get("elbows"): d["elbows"] = 1; notes.append(f"{d['id']}: elbows on (chevrons in its symbol)")
    for comps, rb in census_hits:                           # an elbow drawn on a pothead (composite PH + LBE)
        if "SGL_PH" in comps and "SGL_LBE" in comps:
            for d in devices.values():
                if d["kind"] == "pothead" and rb[0] - 3 <= d["pos"][0] <= rb[2] + 3 and rb[1] - 3 <= d["pos"][1] <= rb[3] + 3:
                    d["elbow"] = True
    # printed values that belong to a device: FI / BLF amps, BS transformer kVA
    for d in devices.values():
        ref = d.get("label_at") if d["kind"] == "fi" else d["pos"]
        if d["kind"] in ("fi", "blf"):
            am = [t for t in TXT if re.fullmatch(r"\d{1,4}A|ADAPTABLE" if d["kind"] == "fi" else r"\d{1,4}A", t["text"]) and dist(t["c_ref"], ref) < 20]
            if am: d["amps"] = min(am, key=lambda t: dist(t["c_ref"], ref))["text"]
        if d["kind"] == "bs_switch":
            kv = [t for t in TXT if re.search(r"KVA$", t["text"]) and dist(t["c_ref"], d["pos"]) < 20]
            if kv:
                kt = min(kv, key=lambda t: dist(t["c_ref"], d["pos"]))
                pre = [t for t in TXT if abs(t["c_ref"][1] - kt["c_ref"][1]) < 1 and 0 < kt["c_ref"][0] - t["c_ref"][0] < 10 and re.fullmatch(r"[\d/]+", t["text"])]
                d["kva"] = ((pre[0]["text"] + " ") if pre else "") + kt["text"]
    for comps, rb in census_hits:                           # equipment drawn in one symbol shares one vault
        inside = [d for d in devices.values() if d["kind"] in ("gear_switch", "bs_switch") and rb[0] - 6 <= d["pos"][0] <= rb[2] + 6 and rb[1] - 6 <= d["pos"][1] <= rb[3] + 6]
        vs = {d.get("vault") for d in inside if d.get("vault")}
        if len(inside) >= 2 and len(vs) == 1:
            v = vs.pop()
            for d in inside:
                if not d.get("vault"): d["vault"] = v; notes.append(f"{d['id']}: in vault {v} (shares its symbol)")
    # a junction bar with no vault of its own, cabled straight to a nearby switch's way, shares that switch's vault
    # (Kevin: blocks sharing a vault stay together; J495 with GS2818 in V5091495)
    for d in devices.values():
        if d["kind"] != "gear_switch" or d.get("type") != "JBAR" or d.get("vault"): continue
        for e in edges:
            ends_ = [n.split(".")[0] for n in (e["a"], e["b"]) if "." in n]
            if d["id"] in ends_:
                o = devices.get(next((x for x in ends_ if x != d["id"]), ""), {})
                if o.get("kind") == "gear_switch" and o.get("vault") and dist(o["pos"], d["pos"]) <= 25:
                    d["vault"] = o["vault"]; notes.append(f"{d['id']}: in vault {o['vault']} (cabled to {o['id']} beside it)"); break
    # a box with 4+ cables: they pass THROUGH it in pairs (straightest continuation), not one splice (QC3 F, M5091494)
    for d in devices.values():
        if d["kind"] != "box": continue
        ends = [(e, k) for e in edges for k, n in ((0, e["a"]), (-1, e["b"])) if n.split(".")[0] == d["id"]]
        if len(ends) < 4: continue
        def heading(e, k):
            P_ = e["pts"] if k == 0 else e["pts"][::-1]; o = P_[0]
            q = next((x for x in P_[1:] if dist(x, o) > 1.5), P_[-1]); L_ = dist(q, o) or 1
            return ((q[0] - o[0]) / L_, (q[1] - o[1]) / L_)
        hd = [heading(e, k) for e, k in ends]
        cand = sorted((hd[i][0] * hd[j][0] + hd[i][1] * hd[j][1], i, j) for i in range(len(ends)) for j in range(i + 1, len(ends)))
        used_, pairs = set(), []
        for cs, i, j in cand:
            if cs > -0.3 or i in used_ or j in used_: continue
            used_ |= {i, j}; pairs.append((i, j))
        # pairs that cross each other (one along, one across) are one junction in the box, not lines passing through
        # (Kevin 2026-12-09: Highland at V5476301 / V5476300, as Ash draws it); parallel pairs pass through (M5091494)
        if any(abs(hd[p1[0]][0] * hd[p2[0]][0] + hd[p1[0]][1] * hd[p2[0]][1]) < 0.5 for a_, p1 in enumerate(pairs) for p2 in pairs[a_ + 1:]):
            notes.append(f"{d['id']}: crossing pairs: one junction in the box"); continue
        d["pairs"] = []
        for t_, (i, j) in enumerate(pairs, 1):
            far = []
            for e, k in (ends[i], ends[j]):
                e["a" if k == 0 else "b"] = f"{d['id']}.t{t_}"
                fn = e["b"] if k == 0 else e["a"]; far.append(fn.split(".")[0] if "." in fn else fn)
            d["pairs"].append(far)
        notes.append(f"{d['id']}: cables pass through in pairs {d['pairs']}")
    # equipment outside the cloud that no cable of this sheet reaches is another job's (Royer: P5380585, P5319825)
    wired_ = {n.split(".")[0] for e in edges for n in (e["a"], e["b"])}
    for d in [d for d in devices.values() if d["kind"] in ("transformer", "box", "pothead", "pole", "gear_switch") and d["id"] not in wired_ and not in_poly(d["pos"], cloud)]:
        del devices[d["id"]]; notes.append(f"{d['id']}: outside the cloud and on none of its cables (not drawn)")
    # a run that leaves the sheet ends in an arrow on its own layer with "TO <next device>" / "& LOAD" (block_conventions
    # 6); the next device is on another sheet, so a person names it
    for n, lines_ in OVR.get("continue", {}).items():
        e = next((e for e in edges if n in (e["a"], e["b"])), None)
        if not e: notes.append(f"continue {n}: no such cable end"); continue
        k = 0 if e["a"] == n else -1
        dev(f"CONT:{n}", "cont", e["pts"][k], label=lines_[0], label2=lines_[1] if len(lines_) > 1 else None, on_edge=e["id"], end=k)
    from blocks import block_of
    for d in devices.values(): d["block"] = block_of(d)
    for e in edges: e.pop("_run", None)
    # a map hop arc is read as a short bump in the run: where a bump (chord under 8.3 units = 25 ft, 0.33 off it)
    # straddles another run, the run goes straight across; the drafter's own hop marks the crossing (QC Ash 1)
    def _segx(p1, q1, p2, q2):
        d_ = (q1[0] - p1[0]) * (q2[1] - p2[1]) - (q1[1] - p1[1]) * (q2[0] - p2[0])
        if abs(d_) < 1e-12: return False
        u = ((p2[0] - p1[0]) * (q2[1] - p2[1]) - (p2[1] - p1[1]) * (q2[0] - p2[0])) / d_
        v = ((p2[0] - p1[0]) * (q1[1] - p1[1]) - (p2[1] - p1[1]) * (q1[0] - p1[0])) / d_
        return 0.02 < u < 0.98 and 0.02 < v < 0.98
    # first the plain shape: a semicircle of small pieces that leaves a straight run and lands back on its line is a
    # hop, whatever it hops over (a cable ending right there is not "crossed" by the chord)
    for e in edges:
        i = 1
        while i < len(e["pts"]) - 3:
            P_ = e["pts"]; a_ = P_[i]; Lh = dist(P_[i - 1], a_)
            if Lh < 0.2: i += 1; continue
            u_ = ((a_[0] - P_[i - 1][0]) / Lh, (a_[1] - P_[i - 1][1]) / Lh); hit = None
            for j in range(i + 4, min(len(P_), i + 16)):
                v_ = (P_[j][0] - a_[0], P_[j][1] - a_[1]); ch = math.hypot(*v_)
                if not 2.0 <= ch <= 8.3 or v_[0] * u_[0] + v_[1] * u_[1] < 0.99 * ch: continue
                off = [(q[0] - a_[0]) * -u_[1] + (q[1] - a_[1]) * u_[0] for q in P_[i + 1:j]]
                top = max(off, key=abs)
                if 0.3 * ch <= abs(top) <= 0.9 * ch and all(o * top > -0.05 for o in off): hit = j; break
            if hit:
                e["pts"] = P_[:i + 1] + P_[hit:]; notes.append(f"{e['id']}: map hop arc straightened (semicircle)")
            i += 1
        P_ = e["pts"]                                      # the trace steps past the hop and back: A -> B -> A
        for i in range(len(P_) - 2, 0, -1):
            if i + 1 < len(P_) and dist(P_[i - 1], P_[i + 1]) < 0.05: del P_[i:i + 2]   # (a delete can shorten past i)
    for e in edges:
        changed = True
        while changed:
            changed = False; P_ = e["pts"]
            for i in range(len(P_) - 2):
                for j in range(min(len(P_) - 1, i + 30), i + 1, -1):
                    a_, d_ = P_[i], P_[j]; ch = dist(a_, d_)
                    if ch > 8.3 or ch < 0.33: continue
                    if max(proj(P_[k], a_, d_)[0] for k in range(i + 1, j)) < 0.33: continue
                    if any(_segx(a_, d_, p2, q2) for f_ in edges if f_ is not e for p2, q2 in zip(f_["pts"], f_["pts"][1:])):
                        e["pts"] = P_[:i + 1] + P_[j:]; changed = True; notes.append(f"{e['id']}: map hop arc straightened"); break
                if changed: break
    # a primary meter (Ash 00790 4320785E): pole -> fuse -> 'M' circle, and the 2.4KV SL network leaves from the circle's
    # edge. The fuse beside it is part of the meter (Ash drew one SGL_PRI_MTR), cable ends at the fuse or at a junction on
    # the circle are the meter's, and the pole feeds it through the block's lead (edge "meter_lead", drawn by the block).
    for m in [d for d in devices.values() if d["kind"] == "pri_meter"]:
        mid = m["id"]; ren = {}
        for b_ in [d for d in devices.values() if d["kind"] == "blf" and dist(d["pos"], m["pos"]) <= 12]:
            ren.update({f"{b_['id']}.a": f"{mid}.lead", f"{b_['id']}.b": f"{mid}.lead", b_["id"]: f"{mid}.lead"})
            del devices[b_["id"]]; m["fused"] = True; notes.append(f"{b_['id']} is {mid}'s fuse")
        for e in edges:
            for key, k in (("a", 0), ("b", -1)):
                if e[key].startswith("J") and dist(e["pts"][k], m["pos"]) <= 4.5: ren[e[key]] = f"{mid}.lead"
        for e in edges:
            e["a"], e["b"] = ren.get(e["a"], e["a"]), ren.get(e["b"], e["b"])
        edges[:] = [e for e in edges if e["a"] != e["b"]]
        pole = devices.get(m["pole"])
        if pole:
            edges.append({"id": f"C{len(edges) + 1}M", "run": None, "a": f"{pole['id']}.pole", "b": f"{mid}.lead", "stub": None,
                          "pts": [list(pole["pos"]), list(m["pos"])], "len_ft": round(dist(pole["pos"], m["pos"]) * FT, 1),
                          "pattern": "solid", "rings": 0, "why": ["primary meter feed: drawn by the SGL_PRI_MTR lead"],
                          "ug": False, "phases": 1, "linetype": "SGL-OH1", "circuit": a.circuit, "meter_lead": True})
    # a small box on the substation's circle is part of the sub symbol, not a structure (Ash 00790: the purple square
    # on Fullerton Sub's edge took the 1000 CLP's end): its cable ends are the sub's bus
    for sb in [d for d in devices.values() if d["kind"] == "sub"]:
        for bx in [d for d in devices.values() if d["kind"] == "box" and not d.get("label") and dist(d["pos"], sb["pos"]) <= (sb.get("r") or 10) + 3]:
            for e in edges:
                for key in ("a", "b"):
                    if e[key].split(".")[0] == bx["id"]: e[key] = f"{sb['id']}.bus"
            del devices[bx["id"]]; notes.append(f"{bx['id']}: the square on {sb['id']}'s circle is part of the sub")
    # a TAP slash where two runs cross joins them there (Ash 00790 464050E: the black line taps the green one at the
    # slash): both runs are split at the crossing into one junction
    def split_at(e, p, jk):
        d_, i_, t_, f_, s_ = poly_proj(p, e["pts"]); L = plen(e["pts"])
        if s_ < 0.5 or s_ > L - 0.5: return [e]
        A, B = cut(e["pts"], [s_])
        e1 = dict(e, pts=A, b=jk, len_ft=round(plen(A) * FT, 1)); e2 = dict(e, id=e["id"] + "t", pts=B, a=jk, len_ft=round(plen(B) * FT, 1))
        return [e1, e2]
    for tp in [d for d in devices.values() if d["kind"] == "tap"]:
        near = sorted((poly_proj(tp["pos"], e["pts"])[0], e["id"]) for e in edges)
        near = [x for x in near if x[0] <= 2.0]
        if len(near) < 2: continue
        ea, eb = (next(e for e in edges if e["id"] == near[0][1]), next(e for e in edges if e["id"] == near[1][1]))
        x = None
        for p1, q1 in zip(ea["pts"], ea["pts"][1:]):
            for p2, q2 in zip(eb["pts"], eb["pts"][1:]):
                d_ = (q1[0] - p1[0]) * (q2[1] - p2[1]) - (q1[1] - p1[1]) * (q2[0] - p2[0])
                if abs(d_) < 1e-9: continue
                u = ((p2[0] - p1[0]) * (q2[1] - p2[1]) - (p2[1] - p1[1]) * (q2[0] - p2[0])) / d_
                v = ((p2[0] - p1[0]) * (q1[1] - p1[1]) - (p2[1] - p1[1]) * (q1[0] - p1[0])) / d_
                if 0 <= u <= 1 and 0 <= v <= 1: x = (p1[0] + u * (q1[0] - p1[0]), p1[1] + u * (q1[1] - p1[1]))
        if not x or dist(x, tp["pos"]) > 2.5: continue
        jk = f"JT{tp['id']}"
        new = split_at(ea, x, jk) + split_at(eb, x, jk)
        if len(new) < 3: continue
        edges[:] = [e for e in edges if e["id"] not in (ea["id"], eb["id"])] + new
        tp["joins"] = [ea["id"], eb["id"]]; notes.append(f"{tp['id']}: TAP joins {ea['id']} and {eb['id']} at their crossing")
    # an island line crossing a powered line where the map draws no hop arc joins it there: an unhopped crossing on the
    # map is a junction (Putter B2: the 1/0 A line 973378E - 1226099E crosses the drop 667772H - 1148810E)
    def _comps():
        adj_ = collections.defaultdict(set); nd = lambda n: n.split(".")[0]
        for e in edges: adj_[nd(e["a"])].add(nd(e["b"])); adj_[nd(e["b"])].add(nd(e["a"]))
        src_ = {k for k, d in devices.items() if d["kind"] in ("sub", "tie")} | {n for n in adj_ if n.startswith("E") and n[1:2].isdigit()}
        comp_of = {}
        for n in adj_:
            if n in comp_of: continue
            st_, c_ = [n], set()
            while st_:
                x_ = st_.pop()
                if x_ in c_: continue
                c_.add(x_); st_.extend(adj_[x_] - c_)
            for x_ in c_: comp_of[x_] = bool(c_ & src_)
        return comp_of, nd
    def _cross(ea, eb):
        for p1, q1 in zip(ea["pts"], ea["pts"][1:]):
            for p2, q2 in zip(eb["pts"], eb["pts"][1:]):
                d_ = (q1[0] - p1[0]) * (q2[1] - p2[1]) - (q1[1] - p1[1]) * (q2[0] - p2[0])
                if abs(d_) < 1e-9: continue
                u = ((p2[0] - p1[0]) * (q2[1] - p2[1]) - (p2[1] - p1[1]) * (q2[0] - p2[0])) / d_
                v = ((p2[0] - p1[0]) * (q1[1] - p1[1]) - (p2[1] - p1[1]) * (q1[0] - p1[0])) / d_
                if 0 <= u <= 1 and 0 <= v <= 1: return (p1[0] + u * (q1[0] - p1[0]), p1[1] + u * (q1[1] - p1[1]))
        return None
    HOPS_ = [tuple(h["apex"]) for h in EX.get("hops", []) if isinstance(h, dict) and h.get("apex")]
    for _ in range(20):
        comp_of, nd = _comps(); done_ = False
        for ea in [e for e in edges if not comp_of.get(nd(e["a"]), True)]:
            for eb in [e for e in edges if comp_of.get(nd(e["a"]), False)]:
                x_ = _cross(ea, eb)
                if not x_ or any(dist(x_, h_) < 4 for h_ in HOPS_): continue
                jk = f"JX{len(edges)}"; new = split_at(ea, x_, jk) + split_at(eb, x_, jk)
                if len(new) < 4: continue
                edges[:] = [e for e in edges if e["id"] not in (ea["id"], eb["id"])] + new
                notes.append(f"{jk}: island {ea['id']} crosses {eb['id']} with no hop on the map: joined"); done_ = True; break
            if done_: break
        if not done_: break
    # a pothead whose overhead side touches nothing, with a pole switch right beside it on its line: the short span
    # between them is that switch's other side (QC Ash 1: PD 0010 | | 4346516E, PD 0034 | | 4346517E)
    used_n = collections.Counter(n for e in edges for n in (e["a"], e["b"]))
    for ph in [d for d in devices.values() if d["kind"] == "pothead" and d.get("base")]:
        bn = f"{ph['id']}.base"
        if used_n[bn]: continue
        sw = min((d for d in devices.values() if d["kind"] == "pole_switch"), key=lambda d: dist(d["pos"], ph["base"]), default=None)
        if not sw or dist(sw["pos"], ph["base"]) > 12: continue
        lt = next((e["linetype"] for e in edges if f"{sw['id']}.on" in (e["a"], e["b"])), "SGL-OH3PH")
        edges.append({"id": f"C{len(edges) + 1}S", "run": None, "a": bn, "b": f"{sw['id']}.on", "stub": None,
                      "pts": [list(ph["base"]), list(sw["pos"])], "len_ft": round(dist(ph["base"], sw["pos"]) * FT, 1),
                      "pattern": "solid", "rings": 0, "why": ["pothead beside a pole switch: the span between them"],
                      "ug": False, "phases": 3, "linetype": lt, "circuit": a.circuit})
        notes.append(f"{ph['id']}: overhead side joined to {sw['id']} beside it")
    # a cable piece under 1.5 ft from a device terminal to a junction: the junction IS that terminal (QC Ash 2: a 0.3 ft
    # piece between PD 0083's arm and the junction of the 1/0 A run)
    for e in [e for e in edges if e["len_ft"] < 1.5]:
        ends_ = [(e["a"], e["b"]), (e["b"], e["a"])]
        for jn, tn in ends_:
            if jn.startswith("J") and "." in tn:
                for f_ in edges:
                    if f_ is e: continue
                    if f_["a"] == jn: f_["a"] = tn
                    if f_["b"] == jn: f_["b"] = tn
                edges.remove(e); notes.append(f"{e['id']}: {e['len_ft']} ft piece, {jn} is {tn}"); break
    # a run that stops on a ring marker ends at that (unnumbered) pole: a real dead end, not a missed connection
    # (Ash 00790: the 2.4KV SL / OH-with-neutral runs end on a ring pole; named D.. instead of O..)
    RINGS = [tuple(q) for q in EX.get("dots", [])]
    for e in edges:
        for key, k in (("a", 0), ("b", -1)):
            n = e[key]
            # one span past the last ring pole on the run (Ash 00790 draws the end span beyond the last ring: 4.5-9 units)
            on_run = [q for q in RINGS if poly_proj(q, e["pts"])[0] < 1.5]
            if "." not in n and n.startswith("O") and "OH" in e.get("linetype", "") and any(dist(e["pts"][k], q) <= 10.0 for q in on_run):
                e[key] = "D" + n[1:]; notes.append(f"{e['id']}: end {n} is a dead end on a ring pole")
    # tidy: a stub under 0.5 units at a cable's end is no piece of route (Roma X5557942: two cables leaving the box on one
    # 0.3-unit stub overlapped, so the drafter slid one along the box's edge); and two tiny cables between the same
    # junction and the same device are one connection (Roma X5557939: J10 to its run and to its box)
    for e in edges:
        P_ = e["pts"]
        if len(P_) > 2 and dist(P_[0], P_[1]) < 0.5: del P_[1]
        if len(P_) > 2 and dist(P_[-1], P_[-2]) < 0.5: del P_[-2]
    seen_ = {}
    for e in list(edges):
        if e.get("len_ft", 99) > 8: continue              # (8: Putter B2 J38 - J39, two 6.9 ft strokes of one step)
        key_ = frozenset((e["a"].split(".")[0], e["b"].split(".")[0]))
        if len(key_) == 2 and key_ in seen_:
            edges.remove(e); notes.append(f"{e['id']}: drops beside {seen_[key_]} (same two ends, one connection)")
        else: seen_[key_] = e["id"]
    # a 2-way PME (census PME_05) whose printed position digits were not read: its two end points are p1 (the lower on the
    # page) and p2 (Putter B2 PME7774: digits printed at 45 deg read as '?'; PME4599 has 1 under 2)
    for d in [d for d in devices.values() if d["kind"] == "pme" and d.get("block_census") == "SGL_PMH_PME_05" and d.get("terms")
              and not any(k_.startswith("p") for k_ in d["terms"]) and len(d["terms"]) > 2]:
        ks_ = sorted(d["terms"], key=lambda k_: int(k_[3:]))
        lo_, hi_ = ks_[0], ks_[-1]
        p1_, p2_ = (lo_, hi_) if (d["terms"][lo_][1], -d["terms"][lo_][0]) >= (d["terms"][hi_][1], -d["terms"][hi_][0]) else (hi_, lo_)
        ren_ = {f"{d['id']}.{p1_}": f"{d['id']}.p1", f"{d['id']}.{p2_}": f"{d['id']}.p2"}
        for e in edges:
            for key in ("a", "b"): e[key] = ren_.get(e[key], e[key])
        for x_ in devices.values():
            if x_.get("on") in ren_: x_["on"] = ren_[x_["on"]]
        d["terms"] = {"p1": d["terms"][p1_], "p2": d["terms"][p2_]}; d["ways"] = 2
        notes.append(f"{d['id']}: 2-way PME, ends {p1_}/{p2_} are p1/p2 (digits not read)")
    for e in list(edges):                                 # a short cable from a device back to itself is the symbol's own
        da_, db_ = e["a"].split(".")[0], e["b"].split(".")[0]   # stroke (Putter B2 P5743991: the dot between its two chevrons)
        if da_ == db_ and da_ in devices and plen(e["pts"]) < 8 and max(dist(q, devices[da_]["pos"]) for q in e["pts"]) < 5.0:   # (P5743991: 4.8)
            edges.remove(e); notes.append(f"{e['id']}: {da_}'s own stroke, not a cable")
        elif da_ == db_ and da_ in devices:              # its far end belongs to the next device's terminal (Putter B3 run 56:
            kf_ = 0 if dist(e["pts"][0], devices[da_]["pos"]) > dist(e["pts"][-1], devices[da_]["pos"]) else -1   # pothead tip to pad)
            q_ = e["pts"][kf_]
            t_ = min((t for t in terminals if t["dev"] != da_ and dist(t["pos"], q_) <= t["cap"]), key=lambda t: dist(t["pos"], q_), default=None)
            if t_: e["a" if kf_ == 0 else "b"] = f"{t_['dev']}.{t_['term']}"; notes.append(f"{e['id']}: its far end is {t_['dev']}.{t_['term']}")
    for e in edges:                                       # an open end at elbow chevrons pointing into a box just past them
        for key, k in (("a", 0), ("b", -1)):              # lands on that box (Putter B2 X5649209: the run stops at the chevrons)
            if not e[key].startswith("O"): continue
            p_ = e["pts"][k]; q_ = e["pts"][1 if k == 0 else -2]; u_ = (p_[0] - q_[0], p_[1] - q_[1]); Lu = math.hypot(*u_) or 1
            if not any(x_["kind"] == "elbow" and dist(x_["pos"], p_) <= 1.5 for x_ in devices.values()): continue
            bx_ = min((x_ for x_ in devices.values() if x_["kind"] == "box" and dist(x_["pos"], p_) <= 8
                       and ((x_["pos"][0] - p_[0]) * u_[0] + (x_["pos"][1] - p_[1]) * u_[1]) / Lu > 1.0), key=lambda x_: dist(x_["pos"], p_), default=None)
            if not bx_: continue
            tn_ = next((t["term"] for t in terminals if t["dev"] == bx_["id"] and t["term"] == "box"), None) or next((t["term"] for t in terminals if t["dev"] == bx_["id"]), "on")
            notes.append(f"{e['id']}: end {e[key]} at elbows into {bx_['id']}")
            for x_ in devices.values():                   # the chevrons there now sit on the cable into the box
                if x_.get("on") in (e[key], e["id"]): x_["on"] = f"{bx_['id']}.{tn_}"
            e[key] = f"{bx_['id']}.{tn_}"
    # a cable that ends on a terminal from a point another cable passes through on its way to that same terminal meets
    # that cable there, not at the terminal (Putter B3 4925993E: the OH line runs under the pothead, C21 turns up into its
    # base and C48 left the corner; Ash drew the junction under the pothead and a stub up to it)
    tpos_ = {f"{t['dev']}.{t['term']}": t["pos"] for t in terminals}
    for f_ in list(edges):
        for key, k in (("a", 0), ("b", -1)):
            n_ = f_[key]
            if n_ not in tpos_ or devices.get(n_.split(".")[0], {}).get("kind") != "pothead": continue
            Q_ = f_["pts"][k]
            if dist(Q_, tpos_[n_]) < 2.0: continue
            ph_ = devices[n_.split(".")[0]]; ax_ = (ph_["apex"][0] - ph_["base"][0], ph_["apex"][1] - ph_["base"][1]); La_ = math.hypot(*ax_) or 1
            if abs((Q_[0] - ph_["base"][0]) * ax_[1] - (Q_[1] - ph_["base"][1]) * ax_[0]) / La_ < 2.0: continue   # off its axis only (Ash 4392873E stays)
            e_ = next((e for e in edges if e is not f_ and n_ in (e["a"], e["b"]) and any(dist(q, Q_) < 0.3 for q in e["pts"][1:-1])), None)
            if not e_: continue
            jk_ = f"JU{len(edges)}"; new_ = split_at(e_, tuple(Q_), jk_)
            if len(new_) < 2: continue
            edges[:] = [x_ for x_ in edges if x_ is not e_] + new_
            f_[key] = jk_; notes.append(f"{f_['id']}: meets {e_['id']} at the corner under {n_}, not at it")
            break
    REN_O = {}
    # an open end facing another cable's end or a BLF's side across a dash gap (up to 6 units, heading at it) ends there
    # (Putter B3: each dashed branch's east half starts 5 units past its BLF beside the main; 935913E's west dash)
    blf_sides = [(f"{d['id']}.{sd}", (d["pos"][0] + sg * 5 * math.cos(math.radians(d.get("line_dir") or 0.0)),
                                      d["pos"][1] + sg * 5 * math.sin(math.radians(d.get("line_dir") or 0.0))))
                 for d in devices.values() if d["kind"] == "blf" for sd, sg in (("a", -1), ("b", 1))]
    for e in list(edges):
        for key, k in (("a", 0), ("b", -1)):
            if not e[key].startswith("O"): continue
            p_ = e["pts"][k]; q_ = e["pts"][1 if k == 0 else -2]; u_ = (p_[0] - q_[0], p_[1] - q_[1]); Lu = math.hypot(*u_) or 1
            cands_ = [(f_[key2], f_["pts"][k2_]) for f_ in edges if f_ is not e for k2_, key2 in ((0, "a"), (-1, "b")) if not f_[key2].startswith("O")] + blf_sides \
                + [(f"{d['id']}.{tn}", tuple(tp)) for d in devices.values() if d["kind"] == "pme" for tn, tp in (d.get("terms") or {}).items()]   # PME5749: chevrons between
            best_ = None
            for n_, q2 in cands_:
                dd_ = dist(p_, q2)
                if dd_ > 6.0 or dd_ < 0.3: continue
                elb_ = any(x_["kind"] == "elbow" and dist(x_["pos"], p_) <= 1.5 for x_ in devices.values())   # turning in at an elbow (PME5749)
                if not elb_ and ((q2[0] - p_[0]) * u_[0] + (q2[1] - p_[1]) * u_[1]) / (Lu * dd_) < 0.85: continue
                if best_ is None or dd_ < best_[0]: best_ = (dd_, n_)
            if best_ and devices.get(best_[1].split(".")[0], {}).get("kind") == "blf":
                own_ = next((f_ for f_ in edges if f_ is not e and best_[1] in (f_["a"], f_["b"])), None)
                if own_:                                       # that side has its cable already: tee into that cable (B3 BLF6)
                    pr_ = poly_proj(p_, own_["pts"])
                    if pr_[0] <= 6.0 and 0.5 < pr_[4] < plen(own_["pts"]) - 0.5:
                        jk_ = f"JB{len(edges)}"; new_ = split_at(own_, tuple(pr_[3]), jk_)
                        if len(new_) == 2:
                            edges[:] = [x_ for x_ in edges if x_ is not own_] + new_
                            notes.append(f"{e['id']}: end {e[key]} tees into {own_['id']} beside {best_[1]}"); REN_O[e[key]] = jk_; e[key] = jk_; continue
            if best_:
                notes.append(f"{e['id']}: end {e[key]} faces {best_[1]} across a dash gap"); REN_O[e[key]] = best_[1]; e[key] = best_[1]
                if devices.get(best_[1].split(".")[0], {}).get("kind") == "pme" and "OH" in e["linetype"]:   # a PME cable is UG
                    e["linetype"] = e["linetype"].replace("OH", "UG").replace("wN", ""); e.setdefault("why", []).append("PME cable: UG")
                continue
            # or the side of another run right ahead (a T the reader left 2 units open: Putter B3 C107 at 1023432E's line)
            for f_ in [f_ for f_ in edges if f_ is not e]:
                pr_ = poly_proj(p_, f_["pts"])
                if pr_[0] > 3.0 or pr_[4] < 1.0 or pr_[4] > plen(f_["pts"]) - 1.0: continue
                v_ = (pr_[3][0] - p_[0], pr_[3][1] - p_[1])
                if pr_[0] > 0.3 and (v_[0] * u_[0] + v_[1] * u_[1]) / (Lu * pr_[0]) < 0.85: continue
                jk_ = f"JG{len(edges)}"; new_ = split_at(f_, tuple(pr_[3]), jk_)
                if len(new_) < 2: continue
                edges[:] = [x_ for x_ in edges if x_ is not f_] + new_
                notes.append(f"{e['id']}: end {e[key]} tees into {f_['id']} across a gap"); REN_O[e[key]] = jk_; e[key] = jk_; break
    # an overhead span from a pole to an end that touches nothing, nothing near its tip: the map line stops there (Putter
    # B3: the dashed branches run 20 - 30 units past their last pole to the street end)
    for e in edges:
        for key, k, ok in (("a", 0, "b"), ("b", -1, "a")):
            if not e[key].startswith("O") or plen(e["pts"]) > 30: continue
            if devices.get(e[ok].split(".")[0], {}).get("kind") != "pole": continue
            tip_ = e["pts"][k]
            if any(dist(tip_, f_["pts"][k2_]) < 8 for f_ in edges if f_ is not e for k2_ in (0, -1)) or \
               any(dist(tip_, d_["pos"]) < 8 for d_ in devices.values() if d_["kind"] not in ("elbow",)): continue
            notes.append(f"{e['id']}: end {e[key]} is where the map line stops past {e[ok].split('.')[0]}"); REN_O[e[key]] = "D" + e[key][1:]; e[key] = "D" + e[key][1:]
    for e in edges:                                       # a person: the map line just stops here (Roma C23 east of 1005369E)
        for key in ("a", "b"):
            if e[key] in OVR.get("dead_end", {}): notes.append(f"{e['id']}: {e[key]} is a dead end by override: {OVR['dead_end'][e[key]]}"); e[key] = "D" + e[key][1:]
    for did_, on_ in OVR.get("device_on", {}).items():  # a person: the symbol hangs on this terminal (map read wrongly)
        if did_ in devices: devices[did_]["on"] = on_["on"]; notes.append(f"{did_} on {on_['on']} by override: {on_['why']}")
    # a recloser's ratings and notes printed beside its RSR circle (Putter B3 RSR 6430: 720A/180A, LOAD BREAK, LVA N NR)
    for d in [d for d in devices.values() if d["kind"] == "pole_switch" and str(d.get("label", "")).startswith("RSR") and d.get("circle")]:
        cx_, cy_ = d["circle"]
        near_ = [t for t in TXT if t.get("fill") == [0.0, 0.0, 0.0] and 4 < t["c_ref"][0] - cx_ < 30 and -10 < t["c_ref"][1] - cy_ < 12 and t["text"] != d.get("pole")]
        amps_ = next((t["text"] for t in near_ if re.fullmatch(r"\d+A/\d+A", t["text"])), None)
        pn_ = min((t for t in near_ if re.fullmatch(r"\d{6,7}[A-Z]", t["text"])), key=lambda t: dist(t["c_ref"], d["circle"]), default=None)
        if pn_ and not d.get("pole"): d["pole"] = pn_["text"][:-1] + "E" if pn_["text"][-1] in "EF" else pn_["text"]   # (953013E, once read 953013F)
        near_ = [t for t in near_ if not re.fullmatch(r"\d{6,7}[A-Z]", t["text"])]
        # its line ends on its box beside the circle: the open end nearest the circle lands on it, the box's own strokes go,
        # and a tie arrow with no host hangs off its other side (Ash RSR 6430: the ROMA tie)
        oe_ = min(((dist(e["pts"][k], d["circle"]), e, key, k) for e in edges for key, k in (("a", 0), ("b", -1)) if e[key].startswith("O")
                   and dist(e["pts"][k], d["circle"]) < 25), key=lambda x: x[0], default=None)
        if oe_:
            _, e_, key_, k_ = oe_; e_[key_] = f"{d['id']}.on"; d["pos"] = list(e_["pts"][k_])
            for f_ in [f_ for f_ in edges if f_["a"].startswith("O") and f_["b"].startswith("O") and max(dist(q, d["pos"]) for q in f_["pts"]) < 15]:
                edges.remove(f_); symbol_runs.append({"run": f_.get("run"), "why": f"strokes of {d['id']}'s box"})
            for t_ in [t_ for t_ in devices.values() if t_["kind"] == "tie" and not t_.get("on") and dist(t_["pos"], d["pos"]) < 30]:
                t_["on"] = d["id"]; notes[:] = [n for n in notes if not (n.startswith(f"{t_['id']} ") and "tie arrow on nothing" in n)]
                notes.append(f"{t_['id']}: tie off {d['id']}")
        if amps_: d["rsr_amps"] = amps_
        d["block"] = "SGL_RSR_RAR"
        joined_ = any(t["text"] == "LOAD BREAK" for t in near_)
        rest_ = sorted([t for t in near_ if t["text"] != amps_ and not (joined_ and t["text"] in ("LOAD", "BREAK")) and not re.fullmatch(r"\d{5,8}[EH]", t["text"])],
                       key=lambda t: (round(t["c_ref"][1]), t["c_ref"][0]))
        lines_ = []
        for t in rest_:
            if lines_ and abs(t["c_ref"][1] - lines_[-1][0]) < 1.2: lines_[-1][1].append(t["text"])
            else: lines_.append([t["c_ref"][1], [t["text"]]])
        d["notes"] = [" ".join(l[1]) for l in lines_]
        notes.append(f"{d['id']}: recloser {amps_} {d['notes']}")
    # a piece up to 5 units from a junction on a through line to a BLF side that already has its cable is a leg of the
    # line's hop arc over the main, not a second feed (Putter B3 BLF6: J43 down to BLF6.a beside the main's own cable)
    deg_ = collections.Counter(n for e in edges for n in (e["a"], e["b"]))
    for e in list(edges):
        for jn, bn in ((e["a"], e["b"]), (e["b"], e["a"])):
            bd_ = devices.get(bn.split(".")[0], {}); th_ = math.radians(bd_.get("line_dir") or 0.0)
            v_ = (e["pts"][-1][0] - e["pts"][0][0], e["pts"][-1][1] - e["pts"][0][1]); Lv = math.hypot(*v_) or 1
            across_ = abs(v_[0] * math.cos(th_) + v_[1] * math.sin(th_)) / Lv < 0.5   # across the fuse's axis, not along it
            if jn.startswith("J") and bd_.get("kind") == "blf" and across_ and deg_[bn] >= 2 and deg_[jn] >= 3 and plen(e["pts"]) <= 5:
                edges.remove(e); deg_[jn] -= 1; deg_[bn] -= 1; notes.append(f"{e['id']}: a hop arc's leg to {bn}, not a cable"); break
    for x_ in devices.values():                           # symbols on an open end that now lands somewhere follow it
        if x_.get("on") in REN_O: x_["on"] = REN_O[x_["on"]]
    for g_ in [g_ for g_ in devices.values() if g_["kind"] == "cap_ground" and not g_.get("on")]:   # a ground inside an A/B pad
        pad_ = next((x_ for x_ in devices.values() if x_["kind"] == "transformer" and (x_.get("tkind") == "1pab" or str(x_.get("block") or x_.get("block_census") or "").startswith(("SGL_TRAN_PM_SW_FUSED", "SGL_TRAN_PM_1PH_DEDF")))
                     and dist(x_["pos"], g_["pos"]) < 9), None)
        if pad_: del devices[g_["id"]]; notes.append(f"{g_['id']}: the ground drawn inside {pad_['id']} (its block shows it)")
    E_ = {e["id"]: e for e in edges}
    for d in [d for d in devices.values() if d["kind"] == "elbow" and d.get("on")]:   # chevrons on a cable right at its pad or
        hk_ = devices.get(d["on"].split(".")[0], {}).get("kind")   # box end sit on that end (Putter B2 ELBOW25 at P5744004; B3
        if hk_ in ("transformer", "box") or (d["on"] not in E_ and hk_ != "pothead"): continue   # ELBOW25 on 1204079E's tip, into P5194255;
                                                                    # one on a way stays there, Hunt ELBOW4)
        cand_e = [E_[d["on"]]] if d["on"] in E_ else [e for e in edges if d["on"] in (e["a"], e["b"])]
        hit_ = None
        for e in cand_e:
            for key, k in (("a", 0), ("b", -1)):
                if devices.get(e[key].split(".")[0], {}).get("kind") in ("transformer", "box") and dist(d["pos"], e["pts"][k]) <= CAP_TRAN:
                    hit_ = e[key]; break
            if hit_: break
        if hit_: d["on"] = hit_
    for d in devices.values():                            # a second label that is its own rating, read again (Putter BF00047 25A)
        if d.get("label2") and d["label2"] in (d.get("amps"), d.get("structure")): d.pop("label2")
    net = {"sheet": a.sheet, "circuit": a.circuit, "frame": "ref", "ft_per_unit": FT, "cloud": [list(p) for p in cloud],
           "devices": devices, "edges": edges,
           "junctions": {k: list(v) for k, v in jpos.items() if any(k in (e["a"], e["b"]) for e in edges) or any(k in b for b in bonds)},
           "symbol_runs": symbol_runs, "bonds": bonds, "unplaced_labels": unplaced, "notes": notes, "red_name_lines": net_text_claims, "overrides": OVR}
    json.dump(net, open(a.out, "w"), indent=1)
    c = collections.Counter(d["kind"] for d in devices.values())
    print(len(edges), "edges;", dict(c))
    print("open ends:", sum(1 for e in edges for n in (e["a"], e["b"]) if "." not in n and n.startswith("O")),
          " edge ends:", sum(1 for e in edges for n in (e["a"], e["b"]) if "." not in n and n.startswith("E")),
          " stubs:", sum(1 for e in edges if e.get("stub")), " linetypes:", dict(collections.Counter(e["linetype"] for e in edges)))


if __name__ == "__main__":
    main()
