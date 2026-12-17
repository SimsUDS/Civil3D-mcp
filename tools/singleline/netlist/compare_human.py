"""Compare one drafted sheet with a finished human single line, device by device and span by span.

python compare_human.py --ours <drawing query.json> --own <sheet job.result.json>[,<roads job.result.json>...]
                        --human <human drawing query.json> --circuit CIRCUIT-8 --sheet law
                        [--triage _analysis/netlist/law_human_triage.json] [--out _analysis/netlist/law_human]
                        [--cell 40] [--tol 25] [--seed dx,dy] [--png]
                        [--text <sheet page text.json>[,...] --atlas "<every map page's text.json glob>"]

Ours = exactly the entities the sheet's own applies made (created + copied handles), read from the live drawing query,
so the result is what is really drawn. Human = the whole human drawing query (Ash, Various...).

1. Labels: device numbers come from block attributes, and from ID-like TEXT assigned one-to-one to the nearest block
   (within 30 ft) on each side.
2. Registration: devices with the same number give the shift. Each point uses the median shift of its 8 nearest
   matched pairs, so a human drawing that was condensed in places still lines up locally.
3. Matching: by number first, then unlabelled blocks of the same name within 20 ft, then any block within 8 ft (a block
   choice difference), then the same block within 60 ft (laid out elsewhere: reported as position, not missing + extra).
4. Scope on the human side: inside the area our sheet occupies (40 ft cells, one cell of margin), and on our circuit
   (the nearest human cable within 30 ft is on --circuit, or there is no cable that close). With --text/--atlas
   (glyph_reader.py page reads, e.g. _analysis/all/p1_text.json and "_analysis/all/p*_text.json"), a human device whose
   number is printed only on other map pages is another circuit's device on a shared route (it comes with that sheet)
   and leaves the scope. Numbers printed nowhere, and human devices we matched, stay in.
5. Cables: ours sampled every 10 ft against human cables of the same circuit within --tol (25 ft: a human
   often runs the same connection a little to one side) (linetype by length, extra
   spans), and the reverse (missing spans).

Every difference gets a key that survives redraws of our sheet: human-side items use the human drawing's handles,
ours use device numbers or positions rounded to 10 ft (they come from the map). Kevin's verdicts go in the triage file:
  {"missing:FI07808": {"verdict": "human", "note": "draw FIs on ..."}, "block:GS2979": {"verdict": "ours"}}
Keys may be patterns ("lt:*:SGL-UG1PH", "pos:*"); an exact key beats a pattern, a longer pattern beats a shorter one.
verdict "human" = the human drawing is right (a rule or known answer is owed), "ours" = we are right, "neither".
Decided items are counted, not listed again. Exit code 0 always: this is a measurement, not a gate.
"""
import argparse, collections, fnmatch, glob, json, math, os, re, statistics as st

import numpy as np
from scipy.optimize import linear_sum_assignment

ap = argparse.ArgumentParser()
ap.add_argument("--ours", required=True); ap.add_argument("--own", required=True)
ap.add_argument("--human", required=True); ap.add_argument("--circuit", required=True)
ap.add_argument("--sheet", required=True); ap.add_argument("--triage"); ap.add_argument("--out")
ap.add_argument("--cell", type=float, default=40.0); ap.add_argument("--tol", type=float, default=25.0); ap.add_argument("--png", action="store_true"); ap.add_argument("--seed")
ap.add_argument("--text"); ap.add_argument("--atlas")
A = ap.parse_args()

ID = re.compile(r"^(?:[A-Z]{1,3}\d{3,7}[A-Z]?|\d{4,7}[A-Z]?)$")          # GS2979, P5319466, FI07808, 1659859E, 0365
NOT_DEVICE = {"SGL_LEGEND", "SGL_DECAL"}
# which blocks a number's prefix may label (a V# never labels the switch inside its vault, a GS# never the vault box)
PREFIX_BLOCKS = [
    (re.compile(r"^(GS|OS|RS)\d"), re.compile(r"^SGL_SW_\dW_RA[MG]|^SGL_SW_")),
    (re.compile(r"^BS\d"), re.compile(r"^SGL_SW_3W|^SGL_BURD")),
    (re.compile(r"^[VMX]\d"), re.compile(r"^SGL_BOX")),
    (re.compile(r"^J\d"), re.compile(r"^SGL_JBAR|^SGL_J")),
    (re.compile(r"^PM[EH]\d"), re.compile(r"^SGL_PMH|^SGL_PME")),
    (re.compile(r"^P\d"), re.compile(r"^SGL_TRAN|^SGL_1PH|^SGL_PMH|^SGL_PME")),
    (re.compile(r"^FI\d"), re.compile(r"^SGL_OH_FI|^SGL_FI")),
    (re.compile(r"^(FD|BF)\d"), re.compile(r"^SGL_PH_FUSED|^SGL_BLF|^SGL_TRAN_FUSED")),
    (re.compile(r"^\d{4,7}[EHX]$"), re.compile(r"^SGL_PO_|^SGL_PH|^SGL_SW_|^SGL_PRI_MTR")),
]
NO_TEXT_LABEL = re.compile(r"^SGL_(LBE|CAP|SYM_|TRAN_FUSED$|FERRO|T_JU|TAP|CROSS)")


def label_fits(text, block):
    if NO_TEXT_LABEL.match(block or ""): return False
    for pre, blk in PREFIX_BLOCKS:
        if pre.match(text): return bool(blk.match(block or ""))
    return True


ROT_ANY = re.compile(r"^SGL_(FERRO|PO_WD_JO_IN|TRAN_BP|PO_SW|SUB_|CAP$)")          # round symbols: rotation means nothing
ROT_180 = re.compile(r"^SGL_(SW_CL_POLE|SW_PO_OPEN|BLF|BOX)$")                     # symmetric end to end


def ents(path):
    q = json.load(open(path)); return q.get("entities") or q["result"]["entities"]


def own_handles(paths):
    hs = set()
    for p in paths.split(","):
        r = json.load(open(p))
        hs.update(r.get("createdHandles", []))
        hs.update(h for m in r.get("handles", {}).values() for h in m.values())
    return hs


def ctr(e):
    x = e["extents"]; return ((x["min"]["x"] + x["max"]["x"]) / 2, (x["min"]["y"] + x["max"]["y"]) / 2)


def side(E):
    """Blocks with their numbers, label texts and cables of one drawing."""
    blocks, texts, cables = [], [], []
    for e in E:
        t = e.get("type")
        if t == "INSERT" and e.get("blockName") not in NOT_DEVICE:
            p = e.get("position") or {}
            ids = [str(v).strip() for v in (e.get("attributes") or {}).values() if ID.match(str(v).strip())]
            blocks.append({"h": e["handle"], "block": e.get("blockName"), "layer": e.get("layer", ""),
                           "pos": (p.get("x", ctr(e)[0]), p.get("y", ctr(e)[1])), "c": ctr(e),
                           "rot": round(e.get("rotationDeg", 0) or 0, 1) % 360, "ids": ids, "label": None,
                           "dyn": {k: v for k, v in (e.get("dynamicProperties") or {}).items() if isinstance(v, str)},
                           "attrs": {k: str(v).strip() for k, v in (e.get("attributes") or {}).items() if str(v).strip()}})
        elif t == "TEXT" and ID.match((e.get("text") or "").strip()):
            texts.append({"h": e["handle"], "text": e["text"].strip(), "c": ctr(e)})
        elif t == "LWPOLYLINE" and e.get("layer", "").startswith("CIRCUIT"):
            v = [(p["x"], p["y"]) for p in e.get("vertices") or []]
            if len(v) > 1: cables.append({"h": e["handle"], "layer": e["layer"], "lt": e.get("linetype", ""), "pts": v})
    # number texts -> nearest block, one to one, within 30 ft
    if blocks and texts:
        C = np.array([[math.dist(t["c"], b["c"]) if label_fits(t["text"], b["block"]) else 1e6 for b in blocks]
                      for t in texts])
        C[C > 30] = 1e6
        for i, j in zip(*linear_sum_assignment(C)):
            if C[i, j] < 1e6:
                blocks[j]["label"] = texts[i]["text"]; blocks[j]["label_c"] = texts[i]["c"]
    for b in blocks:
        b["keys"] = set(b["ids"]) | ({b["label"]} if b["label"] else set())
    return blocks, texts, cables


ours_all = ents(A.ours); mine = own_handles(A.own)
ours = [e for e in ours_all if e.get("handle") in mine]
OB, OT, OC = side(ours)
HB, HT, HC = side(ents(A.human))

# ---- 1. pair by number (unique on both sides)
def index(B):
    m = collections.defaultdict(list)
    for i, b in enumerate(B):
        for k in b["keys"]: m[k].append(i)
    return m
oi, hi = index(OB), index(HB)
pairs, used_o, used_h = [], set(), set()
for k in sorted(oi):
    if len(oi[k]) == 1 and len(hi.get(k, [])) == 1:
        o, h = oi[k][0], hi[k][0]
        if o in used_o or h in used_h: continue
        pairs.append((o, h, "number", k)); used_o.add(o); used_h.add(h)

# ---- 2. registration: local median shift of the nearest numbered pairs
anchors = [(OB[o]["pos"], (HB[h]["pos"][0] - OB[o]["pos"][0], HB[h]["pos"][1] - OB[o]["pos"][1])) for o, h, _, _ in pairs]
if A.seed and not anchors:
    sx, sy = map(float, A.seed.split(",")); anchors = [((0, 0), (sx, sy))]
assert anchors, "no device numbers shared with the human drawing: give --seed dx,dy"
gx = st.median(a[1][0] for a in anchors); gy = st.median(a[1][1] for a in anchors)
# drop anchors far off the global shift (a number reused elsewhere in the human drawing)
anchors = [a for a in anchors if math.dist(a[1], (gx, gy)) < 400] or anchors
# drop anchors that disagree with their neighbours (a number matched to the wrong block on one side)
AP = np.array([a[0] for a in anchors]); AS = np.array([a[1] for a in anchors])
if len(anchors) > 10:
    keep = []
    for i, (p, s) in enumerate(anchors):
        d = np.hypot(AP[:, 0] - p[0], AP[:, 1] - p[1]); idx = [j for j in np.argsort(d)[:9] if j != i][:8]
        m = (np.median(AS[idx, 0]), np.median(AS[idx, 1]))
        if math.dist(s, m) <= 30: keep.append(i)
    if len(keep) >= 5:
        anchors = [anchors[i] for i in keep]; AP = AP[keep]; AS = AS[keep]


def shift_at(p, k=8):
    d = np.hypot(AP[:, 0] - p[0], AP[:, 1] - p[1]); idx = np.argsort(d)[:k]
    return float(np.median(AS[idx, 0])), float(np.median(AS[idx, 1]))


def to_h(p):
    s = shift_at(p); return (p[0] + s[0], p[1] + s[1])


def to_o(p):                                 # human -> ours: iterate the local shift from the global one
    q = (p[0] - gx, p[1] - gy)
    for _ in range(3):
        s = shift_at(q); q = (p[0] - s[0], p[1] - s[1])
    return q


# ---- 3. unlabelled blocks of the same name within 20 ft, then any block within 8 ft
def assign(cands_o, cands_h, limit, same_block, how):
    if not cands_o or not cands_h: return
    C = np.full((len(cands_o), len(cands_h)), 1e6)
    for a, o in enumerate(cands_o):
        po = to_h(OB[o]["pos"])
        for b, h in enumerate(cands_h):
            if same_block and OB[o]["block"] != HB[h]["block"]: continue
            d = math.dist(po, HB[h]["pos"])
            if d <= limit: C[a, b] = d
    for a, b in zip(*linear_sum_assignment(C)):
        if C[a, b] < 1e6:
            o, h = cands_o[a], cands_h[b]; pairs.append((o, h, how, None)); used_o.add(o); used_h.add(h)


assign([i for i in range(len(OB)) if i not in used_o], [j for j in range(len(HB)) if j not in used_h], 20, True, "near")
assign([i for i in range(len(OB)) if i not in used_o], [j for j in range(len(HB)) if j not in used_h], 8, False, "near-any")
# the same kind of block laid out somewhere else nearby (a vault drawn wider, an arrow slid along its line)
assign([i for i in range(len(OB)) if i not in used_o], [j for j in range(len(HB)) if j not in used_h], 60, True, "moved")

# ---- 4. scope on the human side
cell = A.cell
occ = set()
for e in ours:
    x = e.get("extents")
    if not x: continue
    for cx in range(int(x["min"]["x"] // cell), int(x["max"]["x"] // cell) + 1):
        for cy in range(int(x["min"]["y"] // cell), int(x["max"]["y"] // cell) + 1):
            occ.add((cx, cy))
area = {(cx + i, cy + j) for cx, cy in occ for i in (-1, 0, 1) for j in (-1, 0, 1)}


def in_area(p_ours): return (int(p_ours[0] // cell), int(p_ours[1] // cell)) in area


def seg_d(p, a, b):
    vx, vy = b[0] - a[0], b[1] - a[1]; L = vx * vx + vy * vy
    t = 0 if L == 0 else max(0, min(1, ((p[0] - a[0]) * vx + (p[1] - a[1]) * vy) / L))
    return math.dist(p, (a[0] + t * vx, a[1] + t * vy))


def grid(cables, g=50):
    G = collections.defaultdict(list)
    for c in cables:
        for a, b in zip(c["pts"], c["pts"][1:]):
            for gx_ in range(int(min(a[0], b[0]) // g), int(max(a[0], b[0]) // g) + 1):
                for gy_ in range(int(min(a[1], b[1]) // g), int(max(a[1], b[1]) // g) + 1):
                    G[(gx_, gy_)].append((c, a, b))
    return G


def nearest(G, p, g=50):
    best = (1e9, None)
    for i in (-1, 0, 1):
        for j in (-1, 0, 1):
            for c, a, b in G.get((int(p[0] // g) + i, int(p[1] // g) + j), []):
                d = seg_d(p, a, b)
                if d < best[0]: best = (d, c)
    return best


HG = grid(HC); HGc = grid([c for c in HC if c["layer"] == A.circuit])
OGc = grid([c for c in OC if c["layer"] == A.circuit])


def on_circuit(h):
    d, c = nearest(HG, HB[h]["pos"])
    return d > 30 or c["layer"] == A.circuit


def page_numbers(paths):
    """Device numbers printed on the given glyph-read pages (glyph_reader.py output: {"lines": [{"text": ...}]}),
    each with the page files it is printed on."""
    S = collections.defaultdict(set)
    for p in paths:
        for ln in json.load(open(p)).get("lines", []):
            for w in re.split(r"[\s,/()]+", ln.get("text") or ""):
                if ID.match(w): S[w].add(os.path.basename(p).split("_")[0])
    return S


# sheet text: a human device whose number is printed only on OTHER map pages belongs to another circuit's sheet
# (e.g. Raybestos's pole switches on the route it shares with Royer). Unread or unprinted numbers stay in scope, and so
# does any human device we matched (a misread on our own page must not hide a real pair).
own_text = page_numbers(A.text.split(",")) if A.text else None
atlas_text = page_numbers(sorted(glob.glob(A.atlas))) if A.atlas else {}
used_h_now = set(used_h)
# a pole-switch tag (SGL_PO_SW, which carries the numbers) lends them to the bare switch symbol it labels: the nearest
# unnumbered SGL_SW_* within 30 ft, one to one (Ash draws the tag 13-27 ft off the switch)
lent = collections.defaultdict(set)
tags = [j for j, b in enumerate(HB) if b["block"] == "SGL_PO_SW" and b["keys"]]
bare = [j for j, b in enumerate(HB) if (b["block"] or "").startswith("SGL_SW_") and not b["keys"]]
if tags and bare:
    C = np.array([[math.dist(HB[t]["pos"], HB[s]["pos"]) for s in bare] for t in tags]); C[C > 30] = 1e6
    for a, b in zip(*linear_sum_assignment(C)):
        if C[a, b] < 1e6: lent[bare[b]] |= HB[tags[a]]["keys"]


def on_sheet_text(h):
    if own_text is None or h in used_h_now: return True
    printed = [k for k in HB[h]["keys"] | lent[h] if k in atlas_text or k in own_text]
    return not printed or any(k in own_text for k in printed)


scope_geo = [j for j in range(len(HB)) if in_area(to_o(HB[j]["pos"])) and on_circuit(j)]
scope_h = [j for j in scope_geo if on_sheet_text(j)]
other_sheet = [j for j in scope_geo if j not in set(scope_h)]
scope_set = set(scope_h)

# ---- 5. differences
tri = json.load(open(A.triage)) if A.triage and os.path.exists(A.triage) else {}
items = []


def verdict_for(key):
    """Exact key first, then patterns (fnmatch, e.g. "pos:*"): the longest matching pattern wins."""
    if key in tri: return (tri[key] or {}).get("verdict")
    pats = sorted((k for k in tri if any(ch in k for ch in "*?[") and fnmatch.fnmatchcase(key, k)), key=len, reverse=True)
    return (tri[pats[0]] or {}).get("verdict") if pats else None


def add(kind, key, at, what):
    items.append({"kind": kind, "key": key, "at": [round(at[0], 1), round(at[1], 1)], "what": what,
                  "verdict": verdict_for(key)})


def name(b): return b["label"] or (b["ids"][0] if b["ids"] else None)


def quad(b):
    if not b.get("label_c"): return None
    dx, dy = b["label_c"][0] - b["c"][0], b["label_c"][1] - b["c"][1]
    if max(abs(dx), abs(dy)) < 2: return "on"
    return ("above" if dy > 0 else "below") if abs(dy) >= abs(dx) else ("right" if dx > 0 else "left")


DIFF_ATTR_SKIP = {"STRUCTURE_NUM", "STRUCTURE_NUMBER", "POLE_NUMBER"}       # numbers are the match key, not a property
for o, h, how, k in pairs:
    ob, hb = OB[o], HB[h]; nm = name(ob) or name(hb) or ob["block"]; at = ob["pos"]
    if ob["block"] != hb["block"]:
        add("block", f"block:{nm}", at, f"{nm}: ours {ob['block']}, human {hb['block']}")
        continue
    dr = abs((ob["rot"] - hb["rot"] + 180) % 360 - 180)
    if ROT_ANY.match(ob["block"]): dr = 0
    elif ROT_180.match(ob["block"]): dr = min(dr, 180 - dr)
    if dr > 5: add("rotation", f"rot:{nm}", at, f"{nm} {ob['block']}: ours {ob['rot']:g}°, human {hb['rot']:g}°")
    for kk in sorted(set(ob["dyn"]) | set(hb["dyn"])):
        if ob["dyn"].get(kk) != hb["dyn"].get(kk) and hb["dyn"].get(kk) is not None:
            add("visibility", f"dyn:{nm}:{kk}", at, f"{nm} {ob['block']} {kk}: ours {ob['dyn'].get(kk)!r}, human {hb['dyn'].get(kk)!r}")
    for kk in sorted(set(ob["attrs"]) | set(hb["attrs"])):
        if kk in DIFF_ATTR_SKIP: continue
        if ob["attrs"].get(kk, "") != hb["attrs"].get(kk, ""):
            add("attribute", f"attr:{nm}:{kk}", at, f"{nm} {ob['block']} {kk}: ours {ob['attrs'].get(kk, '')!r}, human {hb['attrs'].get(kk, '')!r}")
    qo, qh = quad(ob), quad(hb)
    if qo and qh and qo != qh:
        add("label side", f"side:{nm}", at, f"{nm} {ob['block']}: number {qo} in ours, {qh} in human")
    d = math.dist(to_h(ob["pos"]), hb["pos"])
    if how in ("number", "moved") and d > 25:
        add("position", f"pos:{nm}", at, f"{nm} {ob['block']}: {d:.0f} ft from where the human drew it (after local registration)")
for j in scope_h:
    if j in used_h: continue
    hb = HB[j]; nm = name(hb) or hb["block"]
    add("missing", f"missing:{nm}" if name(hb) else f"missing:{hb['block']}@h{hb['h']}",
        to_o(hb["pos"]), f"human has {hb['block']}{' ' + name(hb) if name(hb) else ''}; we have nothing there")
for i in range(len(OB)):
    if i in used_o: continue
    ob = OB[i]; nm = name(ob) or ob["block"]
    add("extra", f"extra:{nm}" if name(ob) else f"extra:{ob['block']}@{round(ob['pos'][0] / 10) * 10},{round(ob['pos'][1] / 10) * 10}",
        ob["pos"], f"ours has {ob['block']}{' ' + name(ob) if name(ob) else ''}; the human drew none there")


# cables: sample both ways, merge consecutive samples into spans
def sample(pts, step=10.0):
    out = []
    for a, b in zip(pts, pts[1:]):
        L = math.dist(a, b); n = max(1, int(L // step))
        for s in range(n): out.append((a[0] + (b[0] - a[0]) * s / n, a[1] + (b[1] - a[1]) * s / n, L / n))
    return out


TOL = A.tol
lt_len = collections.Counter(); ours_len = 0.0; matched_len = 0.0
spans = []                                                  # (kind, cable handle, start, end, length, detail)
for c in OC:
    if c["layer"] != A.circuit: continue
    run = None
    for x, y, w in sample(c["pts"]):
        ours_len += w
        d, hc = nearest(HGc, to_h((x, y)))
        if d <= TOL:
            matched_len += w; lt_len[(c["lt"], hc["lt"])] += w
            state = ("linetype", hc["lt"], hc["h"]) if hc["lt"] != c["lt"] else None
        else:
            state = ("extra cable", None)
        if run and run[0] == state: run[3] = (x, y); run[4] += w
        else:
            if run and run[0]: spans.append(run)
            run = [state, c, (x, y), (x, y), w]
    if run and run[0]: spans.append(run)
for st_, c, a, b, L in spans:
    if L < 20: continue
    mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    if st_[0] == "linetype":
        add("linetype", f"lt:h{st_[2]}:{c['lt']}>{st_[1]}", mid, f"{L:.0f} ft of {c['lt']} here; human drew {st_[1]}")
    else:
        add("extra cable", f"xcab:{round(mid[0] / 10) * 10},{round(mid[1] / 10) * 10}", mid, f"{L:.0f} ft of {c['lt']} with no human cable within {TOL:g} ft")
human_len = 0.0; human_cov = 0.0
for c in HC:
    if c["layer"] != A.circuit: continue
    run = None
    for x, y, w in sample(c["pts"]):
        po = to_o((x, y))
        if not in_area(po): run = None; continue
        human_len += w
        d, _ = nearest(OGc, po)
        miss = d > TOL
        human_cov += 0 if miss else w
        if miss:
            if run: run[1] = po; run[2] += w
            else: run = [po, po, w, c["lt"], c["h"]]; spans.append(("missing cable", run))
        else: run = None
for s in spans:
    if isinstance(s, tuple) and s[0] == "missing cable":
        a, b, L, lt, hh = s[1]
        if L >= 30:
            mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            add("missing cable", f"mcab:h{hh}:{round(mid[0] / 50) * 50},{round(mid[1] / 50) * 50}", mid,
                f"human drew {L:.0f} ft of {lt} here; we have no cable within {TOL:g} ft")

# ---- 6. score and report
human_dev = len(scope_h); matched_scope = sum(1 for _, h, _, _ in pairs if h in scope_set)
same_block = sum(1 for o, h, _, _ in pairs if OB[o]["block"] == HB[h]["block"])
lt_same = sum(v for (a, b), v in lt_len.items() if a == b)
score = {
    "sheet": A.sheet, "circuit": A.circuit,
    "devices: ours / human in scope / matched": [len(OB), human_dev, matched_scope],
    "device recall (human devices we drew)": round(matched_scope / human_dev, 3) if human_dev else None,
    "block agreement (matched pairs)": round(same_block / len(pairs), 3) if pairs else None,
    "cable: ours ft / human ft in scope": [round(ours_len), round(human_len)],
    "cable coverage (human ft we drew)": round(human_cov / human_len, 3) if human_len else None,
    "linetype agreement (by length)": round(lt_same / matched_len, 3) if matched_len else None,
    "registration anchors": len(anchors),
}
if own_text is not None: score["human devices left to other sheets (printed only on other pages)"] = len(other_sheet)
order = ["missing", "extra", "block", "linetype", "missing cable", "extra cable", "visibility", "rotation", "attribute",
         "label side", "position"]
open_items = sorted((i for i in items if not i["verdict"]), key=lambda i: order.index(i["kind"]))
for n_, it in enumerate(open_items, 1): it["n"] = n_
by_kind = collections.Counter(i["kind"] for i in open_items)
decided = collections.Counter(i["verdict"] for i in items if i["verdict"])
lines = [f"# {A.sheet} vs the human drawing ({A.circuit})", ""]
lines += [f"- {k}: {v}" for k, v in score.items()]
lines += [f"- open differences: {len(open_items)} ({', '.join(f'{k} {by_kind[k]}' for k in order if by_kind[k])})",
          f"- decided in the triage file: {sum(decided.values())} ({dict(decided)})", "",
          "Coordinates are in OUR drawing. Verdict per key in the triage file: human / ours / neither.", ""]
for k in order:
    sel = [i for i in open_items if i["kind"] == k]
    if not sel: continue
    lines += [f"## {k} ({len(sel)})", "", "| # | key | at (ours) | what |", "| --- | --- | --- | --- |"]
    lines += [f"| {i['n']} | `{i['key']}` | {i['at'][0]:.0f}, {i['at'][1]:.0f} | {i['what']} |" for i in sel] + [""]
if other_sheet:
    lines += ["## left to other sheets (number printed only on other map pages)", "",
              "| human block | number | printed on | at (ours) |", "| --- | --- | --- | --- |"]
    for j in other_sheet:
        ks = sorted(HB[j]["keys"] | lent[j]); at_ = to_o(HB[j]["pos"])
        lines.append(f"| {HB[j]['block']} | {'/'.join(ks)}{' (from its tag)' if lent[j] else ''} | "
                     f"{', '.join(sorted(set().union(*(atlas_text.get(k, set()) for k in ks))))} | {at_[0]:.0f}, {at_[1]:.0f} |")
    lines.append("")
out = A.out or f"{A.sheet}_human"
open(out + ".md", "w", encoding="utf-8").write("\n".join(lines))
json.dump({"score": score, "items": items}, open(out + ".json", "w"), indent=1)
if A.png:                                    # overlay for triage: ours blue, human (moved onto ours) orange, items numbered
    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    xs = [p_[0] for c in OC for p_ in c["pts"]]; ys = [p_[1] for c in OC for p_ in c["pts"]]
    x0, x1, y0, y1 = min(xs) - 60, max(xs) + 60, min(ys) - 60, max(ys) + 60
    fig = plt.figure(figsize=((x1 - x0) / 25, (y1 - y0) / 25)); ax = fig.add_axes([0, 0, 1, 1]); ax.axis("off")
    ax.set_xlim(x0, x1); ax.set_ylim(y0, y1); ax.set_aspect("equal")
    for c in HC:
        if c["layer"] != A.circuit: continue
        q_ = [to_o(p_) for p_ in c["pts"]]
        if not any(in_area(p_) for p_ in q_): continue
        ax.plot([p_[0] for p_ in q_], [p_[1] for p_ in q_], color="#ff9900", lw=3, alpha=.55, ls="--" if "OH1" in c["lt"] else "-")
    for c in OC:
        if c["layer"] == A.circuit:
            ax.plot([p_[0] for p_ in c["pts"]], [p_[1] for p_ in c["pts"]], color="#1f4fd1", lw=1, ls="--" if "OH1" in c["lt"] else "-")
    for b in OB: ax.plot(*b["pos"], marker="s", ms=3, mfc="none", mec="#1f4fd1", mew=.6)
    for j in scope_h:
        q_ = to_o(HB[j]["pos"]); ax.plot(*q_, marker="o", ms=4, mfc="none", mec="#ff9900", mew=.8)
    for it in open_items:
        ax.annotate(str(it["n"]), it["at"], fontsize=5, color="#c00000", ha="center", va="center",
                    bbox=dict(boxstyle="circle,pad=0.15", fc="white", ec="#c00000", lw=.5))
    fig.savefig(out + ".png", dpi=60)
    open(out + ".md", "a", encoding="utf-8").write(
        "\nOverlay: " + os.path.basename(out) + ".png (ours blue, human orange moved onto ours; red numbers = the # column)\n")
print("\n".join(lines[:12 + len(score)]))
print(f"report: {out}.md")
