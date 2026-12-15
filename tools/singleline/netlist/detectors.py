"""Small-symbol detectors: shapes the map draws touching other symbols, so the census cannot cut them out alone.

Each detector is a general shape rule measured once on the vector PDF (2026-12-07, Ash p10) and returns symbols in the
reference frame: {"kind", "pos", "attach" (the point that touches the network), ...}.
    cap_ground  ⊥ : a 0.48 stem 3-4.5 long ending at the midpoint of a perpendicular 2-3.2 bar  -> SGL_CAP on the
                    terminal at the stem's other end (open way, junction leg, PME terminal)
    tap         a lone 0.84 slash 4-7 long crossing a cable at 30-75 deg                    -> TAP on that cable
    fuse_s      a cluster of >= 8 short 0.36 segments within 2 x 4.5 (an S-curve fuse)       -> marks a pothead fused
    fi          a red 0.72 pennant (>= 8 segments) + optional red 0.84 leader; tip = leader end, else the pennant
                vertex farthest from its centre                                               -> SGL_OH_FI at the tip
    ferro       a red 0.48 closed rhombus (4 lines, 3-9 across)                               -> SGL_FERRO
Anything a detector cannot explain stays unexplained ink, which check_coverage.py reports.
"""
import math, collections
import pymupdf as fitz


def _col(g):
    c = g.get("color") or g.get("fill")
    return tuple(round(v, 2) for v in c) if c else None


def segments(pdf, page, to_ref):
    s, ax, ay, bx, by = map(float, to_ref.split(","))
    R = lambda p: (ax + s * (p[0] - bx), ay + s * (p[1] - by))
    out = []
    for gi, g in enumerate(fitz.open(pdf)[page].get_drawings()):
        if g.get("type") not in ("s", "fs"): continue
        c, w = _col(g), round(g.get("width") or 0, 2)
        for it in g["items"]:
            if it[0] == "l": a, b = R(it[1]), R(it[2])
            elif it[0] == "c": a, b = R(it[1]), R(it[4])
            else: continue
            out.append({"a": a, "b": b, "w": w, "col": c, "g": gi, "n": len(g["items"])})
    return out


def _len(sg): return math.dist(sg["a"], sg["b"])
def _mid(sg): return ((sg["a"][0] + sg["b"][0]) / 2, (sg["a"][1] + sg["b"][1]) / 2)
def _u(sg):
    L = _len(sg) or 1e-9
    return ((sg["b"][0] - sg["a"][0]) / L, (sg["b"][1] - sg["a"][1]) / L)


def detect(pdf, page, to_ref, edges=()):
    S = segments(pdf, page, to_ref)
    BLACK, RED = (0.0, 0.0, 0.0), (1.0, 0.0, 0.0)
    found = []
    # ---- cap ground ⊥
    stems = [x for x in S if x["col"] == BLACK and x["w"] == 0.48 and x["n"] == 1 and 3.0 <= _len(x) <= 4.6]
    bars = [x for x in S if x["col"] == BLACK and x["w"] == 0.48 and x["n"] == 1 and 2.0 <= _len(x) <= 3.3]
    for st in stems:
        for b in bars:
            if b is st: continue
            u, v = _u(st), _u(b)
            if abs(u[0] * v[0] + u[1] * v[1]) > 0.15: continue
            m = _mid(b)
            for foot, top in ((st["a"], st["b"]), (st["b"], st["a"])):
                if math.dist(foot, m) <= 0.35:
                    found.append({"kind": "cap_ground", "pos": [round(m[0], 3), round(m[1], 3)],
                                  "attach": [round(top[0], 3), round(top[1], 3)],
                                  "dir": [round(top[0] - foot[0], 3), round(top[1] - foot[1], 3)]})
    # ---- TAP slash across a cable
    def _x(p, q, r, t):
        d = (q[0] - p[0]) * (t[1] - r[1]) - (q[1] - p[1]) * (t[0] - r[0])
        if abs(d) < 1e-9: return None
        uu = ((r[0] - p[0]) * (t[1] - r[1]) - (r[1] - p[1]) * (t[0] - r[0])) / d
        vv = ((r[0] - p[0]) * (q[1] - p[1]) - (r[1] - p[1]) * (q[0] - p[0])) / d
        return (uu, vv) if 0.15 < uu < 0.85 and 0 <= vv <= 1 else None
    for sl in [x for x in S if x["col"] == BLACK and x["w"] == 0.84 and x["n"] == 1 and 4.0 <= _len(x) <= 7.0]:
        for e in edges:
            P = e["pts"]
            for p, q in zip(P, P[1:]):
                uv = _x(sl["a"], sl["b"], tuple(p), tuple(q))
                if not uv: continue
                L = math.dist(p, q) or 1e-9; u = _u(sl); v = ((q[0] - p[0]) / L, (q[1] - p[1]) / L)
                ang = math.degrees(math.acos(min(1, abs(u[0] * v[0] + u[1] * v[1]))))
                if 30 <= ang <= 75:
                    x = (sl["a"][0] + uv[0] * (sl["b"][0] - sl["a"][0]), sl["a"][1] + uv[0] * (sl["b"][1] - sl["a"][1]))
                    found.append({"kind": "tap", "pos": [round(x[0], 3), round(x[1], 3)], "attach": [round(x[0], 3), round(x[1], 3)],
                                  "edge": e["id"], "angle": round(ang, 1)})
    # ---- S-curve fuse (0.36 segments clustered)
    fs = [x for x in S if x["col"] == BLACK and x["w"] == 0.36]
    groups = collections.defaultdict(list)
    for x in fs: groups[x["g"]].append(x)
    for g, xs in groups.items():
        if len(xs) < 8: continue
        P = [p for x in xs for p in (x["a"], x["b"])]
        w = max(p[0] for p in P) - min(p[0] for p in P); h = max(p[1] for p in P) - min(p[1] for p in P)
        if max(w, h) <= 4.5 and min(w, h) <= 2.2:
            c = (sum(p[0] for p in P) / len(P), sum(p[1] for p in P) / len(P))
            found.append({"kind": "fuse_s", "pos": [round(c[0], 3), round(c[1], 3)], "attach": [round(c[0], 3), round(c[1], 3)]})
    # ---- FI pennants (+ leader) and ferro rhombus
    reds = collections.defaultdict(list)
    for x in S:
        if x["col"] == RED: reds[x["g"]].append(x)
    # a leader is one red 0.84 stroke, or a bent one of up to 3 pieces (Ash 00790 FI07798 / FI07799): its two free ends
    leaders = []
    for xs in reds.values():
        if xs[0]["w"] != 0.84 or len(xs) > 3: continue
        pts_ = [p for x in xs for p in (x["a"], x["b"])]
        free = [p for p in pts_ if sum(1 for q in pts_ if math.dist(p, q) < 0.05) == 1]
        if len(xs) == 1: leaders.append(xs[0])
        elif len(free) == 2: leaders.append({"a": free[0], "b": free[1], "w": 0.84})
    for g, xs in reds.items():
        if xs[0]["w"] == 0.72 and len(xs) >= 8:
            P = [p for x in xs for p in (x["a"], x["b"])]
            c = (sum(p[0] for p in P) / len(P), sum(p[1] for p in P) / len(P))
            tip, lead, ptip = None, None, None
            for ld in leaders:
                for near, far in ((ld["a"], ld["b"]), (ld["b"], ld["a"])):
                    if min(math.dist(near, p) for p in P) < 0.4: tip, lead, ptip = far, True, near
            if tip is None: tip = ptip = max(P, key=lambda p: math.dist(p, c))
            found.append({"kind": "fi", "pos": [round(tip[0], 3), round(tip[1], 3)], "attach": [round(tip[0], 3), round(tip[1], 3)],
                          "pennant_tip": [round(ptip[0], 3), round(ptip[1], 3)],
                          "centre": [round(c[0], 3), round(c[1], 3)], "leader": bool(lead)})
        if xs[0]["w"] == 0.48 and len(xs) == 4:
            P = [p for x in xs for p in (x["a"], x["b"])]
            w = max(p[0] for p in P) - min(p[0] for p in P); h = max(p[1] for p in P) - min(p[1] for p in P)
            closed = all(min(math.dist(x["b"], y["a"]) for y in xs) < 0.05 for x in xs)
            if closed and 3 <= max(w, h) <= 9:
                c = (sum(p[0] for p in P) / len(P), sum(p[1] for p in P) / len(P))
                found.append({"kind": "ferro", "pos": [round(c[0], 3), round(c[1], 3)], "attach": [round(c[0], 3), round(c[1], 3)]})
    return found


if __name__ == "__main__":
    import sys, json
    pdf, page, tr = sys.argv[1], int(sys.argv[2]), sys.argv[3]
    edges = json.load(open(sys.argv[4]))["edges"] if len(sys.argv) > 4 else ()
    res = detect(pdf, page, tr, edges)
    print(collections.Counter(r["kind"] for r in res))
    for r in res: print(r)
