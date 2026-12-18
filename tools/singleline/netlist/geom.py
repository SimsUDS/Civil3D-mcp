"""Shared drawn-geometry helpers: block footprints, text boxes, segment crossings. One definition for the drafter
(it places things so they are clear) and the geometry guard (it checks they are clear)."""
import json, math, os

TPL_FILE = r"C:/civ3dmcp/jobs/Singleline/_analysis/template_v2.json"
_TPL = None
H, CW = 3.2, 2.412           # text height, width per character (Ash's Standard)
TEXT_GAP = 0.5               # air between two labels (QC4: 0.3 ft shrunk boxes still let labels touch on screen)


def text_box(pos, rot_deg, s, grow=0.0):
    b = poly_box(text_poly(pos, rot_deg, s)); return (b[0] - grow, b[1] - grow, b[2] + grow, b[3] + grow)


def tpl():
    global _TPL
    if _TPL is None: _TPL = {e["handle"]: e for e in json.load(open(TPL_FILE))["entities"]}
    return _TPL


def rot(v, deg):
    a = math.radians(deg); return (v[0] * math.cos(a) - v[1] * math.sin(a), v[0] * math.sin(a) + v[1] * math.cos(a))


# terminals in each block's own frame (measured in Ash; block_conventions.md)
TERM = {
    "SGL_SW_3W_RAG": [(3.7, 0), (7.48, 0), (11.26, 0)], "SGL_SW_4W_RAG": [(3.7, 0), (7.48, 0), (11.26, 0), (15.04, 0)],
    "SGL_SW_5W_RAG": [(3.7, 0), (7.48, 0), (11.26, 0), (15.04, 0), (18.82, 0)],
    "SGL_SW_2W_RAM": [(3.54, 0), (7.14, 0)], "SGL_SW_3W_RAM": [(0, 0), (3.6, 0), (7.2, 0)],
    "SGL_SW_4W_RAM": [(0, 0), (3.47, 0), (7.13, 0), (10.6, 0)], "SGL_SW_5W_RAM": [(0, 0), (3.81, 0), (7.41, 0), (11.01, 0), (14.61, 0)],
    # 6W from the template sample (6E90): one 3.6 ft way wider than the 5W sample, same margins (Roma V5093275)
    "SGL_SW_6W_RAM": [(0, 0), (3.6, 0), (7.2, 0), (10.8, 0), (14.4, 0), (18.0, 0)],
    "SGL_JBAR_3W": [(-0.09, -5.29), (3.91, -5.29), (7.91, -5.29)], "SGL_JBAR_4W": [(-0.07, -5.29), (3.33, -5.29), (7.17, -5.29), (10.59, -5.29)],
    # PMEs (block_conventions): every printed position, in the block's frame. PME_09: 3 = (0,0) top-left, 4 = (8,0),
    # 2 = (0,-12), 1 = (8,-12) (Ash PME0223); PME_06: 3 = (0,0), 2 = (0,-12), 1 = (8,-12) (PME4619)
    "SGL_PMH_PME_05": [(0, 0), (0, -16.31)], "SGL_PMH_PME_01": [(0, 0), (12, 0)],
    "SGL_PMH_PME_06": [(0, 0), (0, -12), (8, -12)], "SGL_PMH_PME_09": [(0, 0), (8, 0), (0, -12), (8, -12)],
    "SGL_SW_3W": [(0, 4.8), (-4.8, 0), (4.8, 0)], "SGL_BURD_SW_FUSED": [(-10, 0)],
    "SGL_TRAN_PM_1PH_DEDF_NFUSED": [(-5.72, 0.02), (6.28, 0.02)],
    "SGL_TRAN_PM_SW_FUSED": [(-3.97, 0), (3.83, 0)],        # measured in Ash: P5445377 and three Roma / Putter pads
}


def block_terminals(pl):
    """a placed block's terminals in drawing feet, from the block definition (TERM), its rotation and mirror."""
    out = []
    for t in TERM.get(pl["block"], []):
        v = (-t[0], t[1]) if pl.get("mirror") else t
        v = rot(v, pl.get("rot") or 0); out.append((pl["pos"][0] + v[0], pl["pos"][1] + v[1]))
    return out


# where a hosted block attaches to its host terminal, in the block's own frame (insertion is elsewhere)
ATTACH = {"TAP": (2.666, 0.0)}      # TAP: the X's crossing point (measured in CAD). SGL_TRAN attaches at its insertion:
# its template extents start there (Kevin 2026-12-08: a -3.25 offset left the J496 transformer hanging 3 ft below its conduit)


# SGL_SYM_ARR_DC: a 31.2 ft line from the insertion; the filled head is its last 13.1 ft (measured in CAD)
ARR_LEN, ARR_HEAD_FROM, HOP_HALF = 31.2, 18.1, 2.665
# a cable crosses a tie arrow on its line, a hop plus 2 ft clear of the head (Kevin 2026-12-08, OS2899 ways 1 and 3)
ARR_CROSS_MAX = ARR_HEAD_FROM - HOP_HALF - 2.0


def attach_point(pl):
    v = ATTACH.get(pl["block"], (0.0, 0.0)); v = rot(v, pl.get("rot") or 0)
    return (pl["pos"][0] + v[0], pl["pos"][1] + v[1])


def footprint(pl):
    """axis-aligned box (x0, y0, x1, y1) of a placed template block: the template sample's extents relative to its
    insertion, turned to the placement's rotation (and mirrored). SGL_BOX takes its Distance1/2."""
    x, y = pl["pos"]
    if pl["block"] == "SGL_BOX":
        w = pl["dyn"].get("Distance2", 7.5); h = pl["dyn"].get("Distance1", 5.8)
        return (x - 10, y - 7.2, x - 10 + w, y - 7.2 + h)
    s = tpl().get(pl.get("template"))
    if not s or not s.get("extents"): return (x - 2, y - 2, x + 2, y + 2)
    p0, e = s["position"], s["extents"]; r0 = s.get("rotationDeg") or 0
    cs = [(e["min"]["x"], e["min"]["y"]), (e["max"]["x"], e["min"]["y"]), (e["max"]["x"], e["max"]["y"]), (e["min"]["x"], e["max"]["y"])]
    out = []
    for cx, cy in cs:
        v = rot((cx - p0["x"], cy - p0["y"]), -r0)
        if pl.get("mirror"): v = (-v[0], v[1])
        v = rot(v, pl.get("rot") or 0); out.append((x + v[0], y + v[1]))
    return (min(p[0] for p in out), min(p[1] for p in out), max(p[0] for p in out), max(p[1] for p in out))


def text_turn_fix(rot_deg):
    """the template text (6C79) turns about a point H/3 below its baseline start, so a copy rotated after placing lands
    up to 1.5 ft off (measured on every sheet, 2026-12-15). Add this to the copy's dx, dy to land where it was meant."""
    c = 3.2 / 3; r = math.radians(rot_deg or 0)
    return (c * math.sin(r), c - c * math.cos(r))


def text_poly(pos, rot_deg, s):
    """the 4 corners of a TEXT (left-bottom insertion pos)."""
    w = CW * len(s); u = rot((1, 0), rot_deg or 0); v = rot((0, 1), rot_deg or 0); P0 = pos
    return [P0, (P0[0] + u[0] * w, P0[1] + u[1] * w), (P0[0] + u[0] * w + v[0] * H, P0[1] + u[1] * w + v[1] * H), (P0[0] + v[0] * H, P0[1] + v[1] * H)]


def seg_x(p, q, r, s):
    d = (q[0] - p[0]) * (s[1] - r[1]) - (q[1] - p[1]) * (s[0] - r[0])
    if abs(d) < 1e-12: return None
    u = ((r[0] - p[0]) * (s[1] - r[1]) - (r[1] - p[1]) * (s[0] - r[0])) / d
    v = ((r[0] - p[0]) * (q[1] - p[1]) - (r[1] - p[1]) * (q[0] - p[0])) / d
    return u, v


def crosses_interior(p, q, r, s, margin=0.3):
    """p-q and r-s cross away from all four end points (a true crossing, not a tee or a shared corner)."""
    uv = seg_x(p, q, r, s)
    if not uv: return None
    Lpq = math.dist(p, q); Lrs = math.dist(r, s)
    if Lpq < 1e-9 or Lrs < 1e-9: return None
    mu, mv = margin / Lpq, margin / Lrs
    if mu < uv[0] < 1 - mu and mv < uv[1] < 1 - mv:
        return (p[0] + uv[0] * (q[0] - p[0]), p[1] + uv[0] * (q[1] - p[1]))
    return None


def poly_hits_box(P, b, shrink=0.0):
    """a polyline (straight pieces) enters box b = (x0, y0, x1, y1)."""
    x0, y0, x1, y1 = b[0] + shrink, b[1] + shrink, b[2] - shrink, b[3] - shrink
    if x1 <= x0 or y1 <= y0: return False
    inside = lambda z: x0 < z[0] < x1 and y0 < z[1] < y1
    cs = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    for p, q in zip(P, P[1:]):
        if inside(p) or inside(q): return True
        for i in range(4):
            uv = seg_x(p, q, cs[i], cs[(i + 1) % 4])
            if uv and 0 < uv[0] < 1 and 0 < uv[1] < 1: return True
    return False


def box_overlap(a, b, gap=0.0):
    return not (a[2] + gap <= b[0] or b[2] + gap <= a[0] or a[3] + gap <= b[1] or b[3] + gap <= a[1])


def poly_box(P):
    return (min(p[0] for p in P), min(p[1] for p in P), max(p[0] for p in P), max(p[1] for p in P))


def _turn(a, b, c):
    u = (b[0] - a[0], b[1] - a[1]); v = (c[0] - b[0], c[1] - b[1]); Lu, Lv = math.hypot(*u), math.hypot(*v)
    if Lu < 1e-9 or Lv < 1e-9: return 0.0
    return math.degrees(math.acos(max(-1.0, min(1.0, (u[0] * v[0] + u[1] * v[1]) / Lu / Lv))))


def _line_x(a, b, c, d):
    """intersection of the infinite lines a-b and c-d (None if parallel)."""
    den = (b[0] - a[0]) * (d[1] - c[1]) - (b[1] - a[1]) * (d[0] - c[0])
    if abs(den) < 1e-9: return None
    t = ((c[0] - a[0]) * (d[1] - c[1]) - (c[1] - a[1]) * (d[0] - c[0])) / den
    return (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))


def clean_run(g, short=3.0):
    """a drawn cable run without the leftovers of squaring it onto its terminals (QC4 2): no spike back (turn over
    150 deg), no straight-on vertex, no piece under `short` ft. The two end points (the terminals) never move.
      - a spike: its tip vertex goes
      - a short piece between two others: both its ends become the one corner where the pieces either side meet
        (a small Z-jog: the run beyond it is slid across onto the line before it, when that run is not a terminal)
      - a short piece at a terminal: the next corner slides onto the terminal's line, so the run leaves the
        terminal straight"""
    g = [tuple(p) for p in g]
    for _ in range(60):
        changed = False
        # duplicates and straight-on vertices
        out = [g[0]]
        for p in g[1:]:
            if math.dist(p, out[-1]) > 0.05: out.append(p)
        if len(out) < 2: out = [g[0], g[-1]]
        g = out; i = 1
        while i < len(g) - 1:
            if _turn(g[i - 1], g[i], g[i + 1]) < 1.0 or _turn(g[i - 1], g[i], g[i + 1]) > 150: del g[i]; changed = True
            else: i += 1
        # a hook: two turns the same way round a piece under 6 ft, together over 150 deg (a run that overshoots its
        # corner and comes back, QC5): the two corners become one, where the run comes back to
        for i in range(1, len(g) - 2):
            if math.dist(g[i], g[i + 1]) >= 6: continue
            # a short stub straight out of a terminal (up to 4 ft) and back round is the way into a side terminal
            if (i == 1 and math.dist(g[0], g[1]) <= 4) or (i + 2 == len(g) - 1 and math.dist(g[-1], g[-2]) <= 4): continue
            t1 = math.atan2(g[i][1] - g[i - 1][1], g[i][0] - g[i - 1][0]); t2 = math.atan2(g[i + 1][1] - g[i][1], g[i + 1][0] - g[i][0])
            t3 = math.atan2(g[i + 2][1] - g[i + 1][1], g[i + 2][0] - g[i + 1][0])
            d1 = (t2 - t1 + math.pi) % (2 * math.pi) - math.pi; d2 = (t3 - t2 + math.pi) % (2 * math.pi) - math.pi
            if (d1 > 0) == (d2 > 0) and abs(math.degrees(d1 + d2)) > 150:
                a, d = g[i - 1], g[i + 2]; L = math.dist(a, g[i]) or 1; u = ((g[i][0] - a[0]) / L, (g[i][1] - a[1]) / L)
                k = (d[0] - a[0]) * u[0] + (d[1] - a[1]) * u[1]
                g[i:i + 2] = [(a[0] + u[0] * k, a[1] + u[1] * k)]; changed = True; break
        if changed: continue
        # a detour: the run steps more than 3 ft off its line and comes back within 3 ft before carrying on along it
        # (Putter B2 C140: a map curve into PME7774 squared into a 25 ft tent over the cable beside it)
        for i in range(2, len(g) - 2):
            a0, a, b, c, d = g[i - 2], g[i - 1], g[i], g[i + 1], g[i + 2]
            L = math.dist(a0, a)
            if L < 1e-6: continue
            u = ((a[0] - a0[0]) / L, (a[1] - a0[1]) / L); n_ = (-u[1], u[0])
            lat = lambda q: (q[0] - a[0]) * n_[0] + (q[1] - a[1]) * n_[1]
            Lcd = math.dist(c, d)
            zig = lat(b) * lat(c) < 0 and abs(lat(c)) < 6          # out one side, back past the line to the other
            if Lcd < 1e-6 or abs(lat(b)) <= 3 or (abs(lat(c)) >= 3 and not zig) or math.dist(a, c) > 15: continue
            if ((d[0] - c[0]) * u[0] + (d[1] - c[1]) * u[1]) / Lcd < 0.9: continue
            if abs(lat(c)) < 3:
                k = (c[0] - a[0]) * u[0] + (c[1] - a[1]) * u[1]
                g[i:i + 2] = [(a[0] + u[0] * k, a[1] + u[1] * k)]
            else: del g[i]                                          # a zigzag: the outward corner goes
            changed = True; break
        if changed: continue
        # short pieces
        for i in range(len(g) - 1):
            b, c = g[i], g[i + 1]
            if math.dist(b, c) >= short or len(g) < 3: continue
            if 0 < i and i + 1 < len(g) - 1:                                   # interior piece
                a, d = g[i - 1], g[i + 2]
                x = _line_x(a, b, c, d)
                if x and math.dist(x, b) < 2 * short and math.dist(x, c) < 2 * short:
                    g[i:i + 2] = [x]; changed = True; break
                if x is None and i + 2 < len(g) - 1:                          # Z-jog: slide c-d onto a-b's line
                    dv = (b[0] - c[0], b[1] - c[1]); g[i + 2] = (d[0] + dv[0], d[1] + dv[1]); del g[i:i + 2]; g.insert(i, b); changed = True; break
                if x is None and i - 1 > 0:                                    # or slide a-b onto c-d's line
                    dv = (c[0] - b[0], c[1] - b[1]); g[i - 1] = (a[0] + dv[0], a[1] + dv[1]); del g[i]; changed = True; break
            elif i == 0 and len(g) > 3:                                        # at the first terminal
                p, b2, c2 = g[0], g[1], g[2]
                dv = (p[0] - b2[0], p[1] - b2[1]); u = (c2[0] - b2[0], c2[1] - b2[1]); Lu = math.hypot(*u) or 1
                n_ = (-u[1] / Lu, u[0] / Lu); k = dv[0] * n_[0] + dv[1] * n_[1]
                g[2] = (c2[0] + n_[0] * k, c2[1] + n_[1] * k); del g[1]; changed = True; break
            elif i + 1 == len(g) - 1 and len(g) > 3:                           # at the last terminal
                p, b2, c2 = g[-1], g[-2], g[-3]
                dv = (p[0] - b2[0], p[1] - b2[1]); u = (c2[0] - b2[0], c2[1] - b2[1]); Lu = math.hypot(*u) or 1
                n_ = (-u[1] / Lu, u[0] / Lu); k = dv[0] * n_[0] + dv[1] * n_[1]
                g[-3] = (c2[0] + n_[0] * k, c2[1] + n_[1] * k); del g[-2]; changed = True; break
        if not changed:
            # last resort for a jog between two fixed ends: the piece and its corners go when the run that is left
            # keeps within 6 deg of the line it had (a 2 ft step over 50 ft reads straight; a step reads as a fault)
            for i in range(len(g) - 1):
                if math.dist(g[i], g[i + 1]) >= short or len(g) < 3: continue
                lo, hi = max(0, i - 1), min(len(g) - 1, i + 2)
                a, d = g[lo], g[hi]
                ref = (g[lo + 1] if lo + 1 <= i else g[i + 1], a) if math.dist(a, g[lo + 1]) > short else (d, g[hi - 1])
                u = (d[0] - a[0], d[1] - a[1]); v = (ref[1][0] - ref[0][0], ref[1][1] - ref[0][1])
                Lu, Lv = math.hypot(*u), math.hypot(*v)
                if Lu < 1e-9 or Lv < 1e-9: continue
                dev = math.degrees(math.acos(min(1.0, abs(u[0] * v[0] + u[1] * v[1]) / Lu / Lv)))
                if dev <= 6.0: g = g[:lo + 1] + g[hi:]; changed = True; break
            if not changed: break
    return g


def map_bends(g, max_seg=8.0, max_step=60.0, min_turn=30.0, max_turn=150.0, max_len=45.0):
    """rounded corners the map draws on a run (drawing feet): maximal stretches of short pieces that each turn a
    little and together turn 30-150 deg within 45 ft. Returns [(i0, i1, V, r, turn_deg)]: the stretch g[i0..i1], the
    corner V where the straight legs either side would meet, and the bend radius from where the curve meets them."""
    out = []; n = len(g); i = 1
    def head(a, b): return math.atan2(b[1] - a[1], b[0] - a[0])
    def dturn(a, b, c):
        d = head(b, c) - head(a, b)
        while d > math.pi: d -= 2 * math.pi
        while d < -math.pi: d += 2 * math.pi
        return d
    while i < n - 1:
        if math.dist(g[i - 1], g[i]) > 1e-6 and math.dist(g[i], g[i + 1]) <= max_seg and abs(math.degrees(dturn(g[i - 1], g[i], g[i + 1]))) <= max_step:
            j = i; tot = 0.0; L = 0.0
            while j < n - 1 and math.dist(g[j], g[j + 1]) <= max_seg and abs(math.degrees(dturn(g[j - 1], g[j], g[j + 1]))) <= max_step:
                d_ = dturn(g[j - 1], g[j], g[j + 1])
                if tot and (d_ > 0) != (tot > 0) and abs(math.degrees(d_)) > 8: break      # a wobble of the map line is no bend back
                tot += d_; L += math.dist(g[j], g[j + 1]); j += 1
            # a bend leaves on a new heading: 10 ft out either side the run must turn at least half the bend's minimum. A
            # slanted UG tick chained into a straight run (Complex C1 on Lemon St) leaves it on the same heading
            if j + 1 <= n - 1:
                pb_ = next((g[k] for k in range(i - 1, -1, -1) if math.dist(g[k], g[i]) >= 10.0), g[0])
                pa_ = next((g[k] for k in range(j + 1, n) if math.dist(g[k], g[j]) >= 10.0), g[-1])
                hd_ = head(g[j], pa_) - head(pb_, g[i])
                while hd_ > math.pi: hd_ -= 2 * math.pi
                while hd_ < -math.pi: hd_ += 2 * math.pi
                if abs(math.degrees(hd_)) < min_turn / 2: i += 1; continue
            if min_turn <= abs(math.degrees(tot)) <= max_turn and L <= max_len and i - 1 >= 0 and j + 1 <= n - 1:
                V = _line_x(g[i - 1], g[i], g[j], g[j + 1] if j + 1 < n else g[j])
                if V and math.dist(V, g[i]) < max_len and math.dist(V, g[j]) < max_len:
                    t_ = (math.dist(V, g[i]) + math.dist(V, g[j])) / 2           # where the map's curve meets the legs
                    out.append((i, j, V, t_ / math.tan(abs(tot) / 2), math.degrees(tot)))
                    i = j + 1; continue
        i += 1
    return out


def fillet(pts, k, r):
    """polyline points (dicts x/y[/bulge]) with corner k replaced by a tangent arc of radius r (shortened so the
    tangent points stay inside the neighbouring pieces). Returns the new list."""
    a, v, b = [(pts[x]["x"], pts[x]["y"]) for x in (k - 1, k, k + 1)]
    u1 = ((v[0] - a[0]) / math.dist(a, v), (v[1] - a[1]) / math.dist(a, v)); u2 = ((b[0] - v[0]) / math.dist(v, b), (b[1] - v[1]) / math.dist(v, b))
    cr = u1[0] * u2[1] - u1[1] * u2[0]; dot = max(-1.0, min(1.0, u1[0] * u2[0] + u1[1] * u2[1])); phi = math.acos(dot)
    if phi < math.radians(5): return pts
    t = r * math.tan(phi / 2); t = min(t, 0.45 * math.dist(a, v), 0.45 * math.dist(v, b))
    t1 = {"x": round(v[0] - u1[0] * t, 4), "y": round(v[1] - u1[1] * t, 4), "bulge": round(math.tan(phi / 4) * (1 if cr > 0 else -1), 6)}
    t2 = {"x": round(v[0] + u2[0] * t, 4), "y": round(v[1] + u2[1] * t, 4)}
    if pts[k].get("bulge"): t2["bulge"] = pts[k]["bulge"]
    return pts[:k] + [t1, t2] + pts[k + 1:]


def slide_end(g, at_end):
    """drop a run's end piece (it lies on another cable) by sliding the piece before it across so the run arrives at
    the end point along its own line; when that piece starts at the run's other (fixed) end, a corner is added there.
    g: list of (x, y); at_end: True for the last point, False for the first."""
    G = list(g) if at_end else list(g)[::-1]
    if len(G) < 3: return g
    p, c1, c2 = G[-1], G[-2], G[-3]
    v = (p[0] - c1[0], p[1] - c1[1])
    if len(G) == 3: G = [c2, (c2[0] + v[0], c2[1] + v[1]), p]
    else: G = G[:-3] + [(c2[0] + v[0], c2[1] + v[1]), p]
    return G if at_end else G[::-1]
