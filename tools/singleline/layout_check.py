"""Layout check for a drafted single line: everything Kevin kept catching by eye, measured from the drawing itself.

python layout_check.py <query.json> [--window x0,y0,x1,y1] [--out issues.json] [--png sheet.png] [--max N]

Run it on a civil3d_entity query (includeGeometry: true) taken right after an apply, or on the job file's creates
(--job job.json, texts and polylines only). Text and block sizes come from the query's real extents.
Checks:
  text-text      two labels overlap
  text-cable     a label sits on a conductor (CIRCUIT-n polyline)
  text-road      a label (not a street name) sits on a road / street line (SingleLine, colour 157)
  text-block     a label sits on a block (switch, transformer, pothead, pole ...); vault boxes excepted
  text-vault     a label crosses a vault wall
  duplicate      the same device label twice within 150 ft
  vault-exit     a cable ending inside a vault leaves it through a side or the top (way cables leave by the floor)
  vault-reenter  a cable crosses one vault's walls 3+ times (a conduit never leaves a vault and comes back)
  loose-end      a cable end touching no other cable and no block (0.5 ft)
  off-line       an in-line block (closed / open pole switch, BLF) whose arm ends are not both on a cable
--clouds a.json,b.json  ends within 15 ft of a sheet's red cloud are not loose (the drawing stops there), nor
                        ends where the sheet's own run ends (extract conductor ends there, nothing ahead in 60 ft)
--accept accepted.json  reviewed items ([{"kind", "at", "why"}]) are listed apart, not counted
Exit status 1 when anything is found (so a build script can stop on it).
"""
import json, math, re, sys, collections

q = json.load(open(sys.argv[1])); E = q.get("entities") or q["result"]["entities"]
arg = lambda k, d=None: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else d
WIN = tuple(map(float, arg("--window").split(","))) if arg("--window") else None
def in_win(p): return WIN is None or (WIN[0] <= p[0] <= WIN[2] and WIN[1] <= p[1] <= WIN[3])
def ext(e): x = e.get("extents"); return (x["min"]["x"], x["min"]["y"], x["max"]["x"], x["max"]["y"]) if x else None
def shrink(r, d): return (r[0] + d, r[1] + d, r[2] - d, r[3] - d)
def rint(a, b): return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]
def seg_hits_rect(p, q_, r):
    """does segment p-q pass through rectangle r (Liang-Barsky)"""
    x0, y0, x1, y1 = r; dx, dy = q_[0] - p[0], q_[1] - p[1]; t0, t1 = 0.0, 1.0
    for pp, qq in ((-dx, p[0] - x0), (dx, x1 - p[0]), (-dy, p[1] - y0), (dy, y1 - p[1])):
        if pp == 0:
            if qq < 0: return False
        else:
            t = qq / pp
            if pp < 0: t0 = max(t0, t)
            else: t1 = min(t1, t)
            if t0 > t1: return False
    return True
def seg_x(p, q_, a, b):
    """proper intersection of segments p-q and a-b"""
    def o(u, v, w): return (v[0] - u[0]) * (w[1] - u[1]) - (v[1] - u[1]) * (w[0] - u[0])
    return (o(p, q_, a) > 0) != (o(p, q_, b) > 0) and (o(a, b, p) > 0) != (o(a, b, q_) > 0)

texts = [e for e in E if e["type"] in ("TEXT", "MTEXT") and ext(e) and in_win(ext(e)[:2])]
polys = [e for e in E if e["type"] == "LWPOLYLINE" and e.get("vertices")]
cables = [[(v["x"], v["y"]) for v in e["vertices"]] for e in polys if e["layer"].startswith("CIRCUIT")]
# the query returns at most 100 vertices per polyline: a longer cable's listed end is not its real end
truncated = {k for k, e in enumerate([e for e in polys if e["layer"].startswith("CIRCUIT")])
             if (e.get("vertexCount") or len(e["vertices"])) > len(e["vertices"])}
roads = [[(v["x"], v["y"]) for v in e["vertices"]] for e in polys if (e["layer"] == "SingleLine" and e.get("colorIndex") == 157) or e["layer"] == "MISC"]   # roads, streets, railroads
blocks = [e for e in E if e["type"] == "INSERT" and ext(e)]
def is_vault(e):
    if e.get("blockName") != "SGL_BOX": return False
    r = ext(e); return max(r[2] - r[0], r[3] - r[1]) > 14
vaults = [ext(e) for e in blocks if is_vault(e)]
others = [e for e in blocks if not is_vault(e) and e.get("blockName") not in ("SGL_BOX",)]
road_names = {e["handle"] for e in texts if e.get("colorIndex") == 157}

def text_frame(t):
    """(centre, unit along, half length, half height) of a label's true rectangle. The query's extents are the
    axis-aligned box, which for a diagonal label is far bigger than the text."""
    r = ext(t); c = ((r[0] + r[2]) / 2, (r[1] + r[3]) / 2)
    th = math.radians(t.get("rotationDeg") or 0); h = t.get("height") or 3.2
    cs, sn = abs(math.cos(th)), abs(math.sin(th))
    W, H = r[2] - r[0], r[3] - r[1]
    w = (W - h * sn) / cs if cs > 0.3 else (H - h * cs) / sn
    return c, (math.cos(th), math.sin(th)), max(0.1, w / 2 - 0.35), max(0.1, h / 2 - 0.35)
def to_local(p, fr):
    c, u, hw, hh = fr; dx, dy = p[0] - c[0], p[1] - c[1]
    return (dx * u[0] + dy * u[1], -dx * u[1] + dy * u[0])
def seg_hits_text(a, b, fr):
    c, u, hw, hh = fr
    return seg_hits_rect(to_local(a, fr), to_local(b, fr), (-hw, -hh, hw, hh))
def texts_overlap(f1, f2):
    # separating-axis test on the two rotated rectangles
    def corners(f):
        c, u, hw, hh = f; v = (-u[1], u[0])
        return [(c[0] + sx * hw * u[0] + sy * hh * v[0], c[1] + sx * hw * u[1] + sy * hh * v[1]) for sx, sy in ((1, 1), (1, -1), (-1, -1), (-1, 1))]
    A, B = corners(f1), corners(f2)
    for f in (f1, f2):
        c, u, hw, hh = f
        for ax in (u, (-u[1], u[0])):
            pa = [p[0] * ax[0] + p[1] * ax[1] for p in A]; pb = [p[0] * ax[0] + p[1] * ax[1] for p in B]
            if max(pa) < min(pb) or max(pb) < min(pa): return False
    return True
issues = []
def add(kind, where, what): issues.append({"kind": kind, "at": [round(where[0], 1), round(where[1], 1)], "what": what})
# grid of segments for speed
def grid_of(lines, g=25):
    G = collections.defaultdict(list)
    for li, pts in enumerate(lines):
        for a, b in zip(pts, pts[1:]):
            for gx in range(int(min(a[0], b[0]) // g), int(max(a[0], b[0]) // g) + 1):
                for gy in range(int(min(a[1], b[1]) // g), int(max(a[1], b[1]) // g) + 1): G[(gx, gy)].append((a, b, li))
    return G
def segs_near(G, r, g=25):
    out = set()
    for gx in range(int(r[0] // g), int(r[2] // g) + 1):
        for gy in range(int(r[1] // g), int(r[3] // g) + 1): out.update(G.get((gx, gy), []))
    return out
CG, RG = grid_of(cables), grid_of(roads)

FR = [text_frame(t) for t in texts]
for i, t in enumerate(texts):
    r = shrink(ext(t), 0.35)
    if r[2] <= r[0] or r[3] <= r[1]: continue
    fr = FR[i]; c = fr[0]
    for j in range(i + 1, len(texts)):
        if rint(r, shrink(ext(texts[j]), 0.35)) and texts_overlap(fr, FR[j]): add("text-text", c, f"{t['text']} / {texts[j]['text']}")
    if any(seg_hits_text(a, b, fr) for a, b, _l in segs_near(CG, r)): add("text-cable", c, t["text"])
    if t["handle"] not in road_names and any(seg_hits_text(a, b, fr) for a, b, _l in segs_near(RG, r)): add("text-road", c, t["text"])
    for b in others:
        if rint(r, shrink(ext(b), 0.5)): add("text-block", c, f"{t['text']} on {b['blockName']}"); break
    for v in vaults:
        if rint(r, v) and not (v[0] <= r[0] and r[2] <= v[2] and v[1] <= r[1] and r[3] <= v[3]):
            add("text-vault", c, t["text"]); break
# duplicate device labels
DEV = re.compile(r"([VMXJP]\d{7}|PME\d{4}|PMH\d{4}|GS\d{4}|OS\d{4}|BS\d{4}|\d{5,8}E)")
seen = collections.defaultdict(list)
for t in texts:
    if DEV.fullmatch(t["text"]): seen[t["text"]].append(ext(t)[:2])
for name, ps in seen.items():
    for a in range(len(ps)):
        for b in range(a + 1, len(ps)):
            if math.dist(ps[a], ps[b]) < 150: add("duplicate", ps[a], name)
# vault walls
for v in vaults:
    if not in_win(v[:2]): continue
    x0, y0, x1, y1 = v
    edges = {"bottom": ((x0, y0), (x1, y0)), "top": ((x0, y1), (x1, y1)), "left": ((x0, y0), (x0, y1)), "right": ((x1, y0), (x1, y1))}
    inside = lambda p: x0 < p[0] < x1 and y0 < p[1] < y1
    for pts in cables:
        hits = [(k, a, b) for a, b in zip(pts, pts[1:]) for k, (u, w) in edges.items() if seg_x(a, b, u, w)]
        if len(hits) >= 3: add("vault-reenter", hits[0][1], f"cable crosses a vault wall {len(hits)} times")
        # a BS circle switch (SW_3W, BURD_SW_FUSED) in the vault takes its cables through the sides and top by design
        _bs = [b for b in blocks if b.get("blockName") in ("SGL_SW_3W", "SGL_BURD_SW_FUSED") and inside(((ext(b)[0] + ext(b)[2]) / 2, (ext(b)[1] + ext(b)[3]) / 2))]
        for end in (pts[0], pts[-1]):
            if inside(end) and hits and hits[0][0] != "bottom" and len(hits) == 1 and not _bs:
                add("vault-exit", end, f"way cable leaves its vault by the {hits[0][0]}")
# in-line blocks sit ON their cable and turn with it: both arm ends must land on a cable (Kevin, PD 6397 skewed)
ARMS = {"SGL_SW_CL_POLE": 13.5, "SGL_SW_PO_OPEN": 8.0, "SGL_BLF": 5.0}
def on_cable(p, tol=1.0):
    r = (p[0] - tol, p[1] - tol, p[0] + tol, p[1] + tol)
    for a, b, _l in segs_near(CG, r):
        dx, dy = b[0] - a[0], b[1] - a[1]; L2 = dx * dx + dy * dy
        t = 0 if L2 == 0 else max(0, min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2))
        if math.dist(p, (a[0] + t * dx, a[1] + t * dy)) < tol: return True
    return False
for b in blocks:
    L = ARMS.get(b.get("blockName"))
    if not L or not in_win((b["position"]["x"], b["position"]["y"])): continue
    th = math.radians(b.get("rotationDeg") or 0); sx = 1 if (b.get("scale") or {}).get("x", 1) >= 0 else -1
    o = (b["position"]["x"], b["position"]["y"])
    arms = [(o[0] + k * L * math.cos(th), o[1] + k * L * math.sin(th)) for k in (-1, 1)]
    tie_at = lambda p: any(e.get("blockName") == "SGL_SYM_ARR_DC" and math.dist(p, (e["position"]["x"], e["position"]["y"])) < 1.0
                           for e in blocks)                    # a tie arrow at the arm end (PD 0025 / WEALTH, as Ash)
    if not all(on_cable(p) or tie_at(p) for p in arms):
        add("off-line", o, f"{b['blockName']} not on / not turned with its cable")
# loose ends
ends = [(pts[0], k) for k, pts in enumerate(cables)] + [(pts[-1], k) for k, pts in enumerate(cables) if k not in truncated]
for p, k in ends:
    if not in_win(p): continue
    r = (p[0] - 0.5, p[1] - 0.5, p[0] + 0.5, p[1] + 0.5)
    touch = any(li != k and seg_hits_rect(a, b, r) for a, b, li in segs_near(CG, r))
    touch = touch or any(rint(r, ext(b)) for b in blocks if not is_vault(b))
    if not touch: add("loose-end", p, "cable end touches nothing")

# cable ends at a sheet's red cloud are where the drawing stops, not loose (--clouds: extract_page.py outputs)
# --clouds-dwg <job>.clouds.json: the same, already in drawing feet through the build's condense (build_all writes it)
if arg("--clouds") or arg("--clouds-dwg"):
    _ox, _oy = map(float, (arg("--origin") or "24600,14900").split(","))
    T = lambda p: (_ox + (p[0] - 150) * 3, _oy - (p[1] - 290) * 3)
    if arg("--clouds-dwg"):
        _sd = json.load(open(arg("--clouds-dwg"))); T = lambda p: tuple(p)
        _CL = _sd["clouds"]; _XC = _sd["conductors"]
    else:
        _CL = [json.load(open(f_))["cloud"] for f_ in arg("--clouds").split(",")]
        _XC = [c["pts"] for f_ in arg("--clouds").split(",") for c in json.load(open(f_)).get("conductors", [])]
    edges = []
    for cl_ in _CL:
        poly = [T(p) for p in cl_]
        edges += list(zip(poly, poly[1:] + poly[:1]))
    def near_cloud(p):
        for a, b in edges:
            dx, dy = b[0] - a[0], b[1] - a[1]; L2 = dx * dx + dy * dy
            t = 0 if L2 == 0 else max(0, min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2))
            if math.dist(p, (a[0] + t * dx, a[1] + t * dy)) < 15: return True
        return False
    issues = [i for i in issues if not (i["kind"] == "loose-end" and near_cloud(i["at"]))]
    # ... and an end where the map's own run ends: the extract has a conductor ending there and nothing of the
    # cable carries on ahead of it within 60 ft (+-25 deg). Page 15: dead ends past the last pole or at a ring marker
    XC = [[T(p) for p in c] for c in _XC]
    end_dir = {}
    for k_, pts in enumerate(cables):
        for e_, nb in ((pts[0], pts[1:3]), (pts[-1], pts[-2:-4:-1])):
            q_ = next((x for x in nb if math.dist(x, e_) > 0.5), None)
            if q_: L_ = math.dist(e_, q_); end_dir[(round(e_[0], 1), round(e_[1], 1))] = ((e_[0] - q_[0]) / L_, (e_[1] - q_[1]) / L_)
    def map_run_ends(p):
        if not any(min(math.dist(p, c[0]), math.dist(p, c[-1])) < 6 for c in XC): return False
        u = end_dir.get((round(p[0], 1), round(p[1], 1)))
        if not u: return False
        for c in XC:
            for a, b in zip(c, c[1:]):
                for t in (0, 0.25, 0.5, 0.75, 1):
                    x = (a[0] + t * (b[0] - a[0]) - p[0], a[1] + t * (b[1] - a[1]) - p[1]); d = math.hypot(*x)
                    if 3 < d < 60 and (x[0] * u[0] + x[1] * u[1]) > d * math.cos(math.radians(25)): return False
        return True
    n_dead = sum(1 for i in issues if i["kind"] == "loose-end" and map_run_ends(i["at"]))
    issues = [i for i in issues if not (i["kind"] == "loose-end" and map_run_ends(i["at"]))]
    print(f"cable ends where the map's run ends (not loose): {n_dead}")
# items reviewed and accepted, each with its reason (--accept accepted.json: [{"kind", "at", "why"}])
accepted = []
if arg("--accept"):
    ACC = json.load(open(arg("--accept")))
    keep = []
    for i in issues:
        a = next((a for a in ACC if a["kind"] == i["kind"] and math.dist(a["at"], i["at"]) < 3), None)
        (accepted if a else keep).append(dict(i, why=a["why"]) if a else i)
    issues = keep
S = collections.Counter(i["kind"] for i in issues)
print(f"layout check: {len(issues)} issues", dict(S))
for i in issues[:int(arg("--max", "40"))]: print(f"  {i['kind']:14s} {i['at']}  {i['what']}")
if accepted: print(f"accepted (reviewed, with reasons): {len(accepted)}")
if arg("--out"): json.dump({"summary": S, "issues": issues}, open(arg("--out"), "w"), indent=1)
if arg("--png"):
    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    w = WIN or (min(i["at"][0] for i in issues) - 50, min(i["at"][1] for i in issues) - 50,
                max(i["at"][0] for i in issues) + 50, max(i["at"][1] for i in issues) + 50)
    fig, ax = plt.subplots(figsize=(22, 22 * (w[3] - w[1]) / max(1, w[2] - w[0])))
    for pts in cables: ax.plot(*zip(*pts), color="#3a7bd5", lw=0.8)
    for pts in roads: ax.plot(*zip(*pts), color="#bbbbbb", lw=0.5)
    for t in texts:
        r = ext(t); ax.add_patch(plt.Rectangle(r[:2], r[2] - r[0], r[3] - r[1], fill=False, ec="#999900", lw=0.4))
    for v in vaults: ax.add_patch(plt.Rectangle(v[:2], v[2] - v[0], v[3] - v[1], fill=False, ec="#aa8800", lw=0.8))
    colors = {"text-text": "red", "text-cable": "orange", "text-road": "gold", "text-block": "magenta", "text-vault": "purple",
              "duplicate": "black", "off-line": "blue", "vault-exit": "green", "vault-reenter": "darkgreen", "loose-end": "cyan"}
    for i in issues:
        ax.plot(*i["at"], "o", ms=9, mfc="none", mec=colors.get(i["kind"], "red"), mew=1.5)
    ax.set_xlim(w[0], w[2]); ax.set_ylim(w[1], w[3]); ax.set_aspect("equal")
    plt.tight_layout(); plt.savefig(arg("--png"), dpi=70)
sys.exit(1 if issues else 0)
