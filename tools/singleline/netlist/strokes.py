"""Per-piece stroke reading: the map's own line pattern under one cable piece (not the whole traced run).

Conductor strokes (width 1.2, black or green) are read from the PDF page and moved into the reference frame. For a
piece of cable it returns how much of it is inked (cover), how many short ticks / long dashes lie along it, and the
ink colour. A solid stroke = OH, dashes without ticks = 1-phase OH, dashes with short ticks between = UG.
"""
import math, collections
import pymupdf as fitz


class PageStrokes:
    def __init__(self, pdf, page, to_ref):
        s, ax, ay, bx, by = map(float, to_ref.split(","))
        self.s = s
        R = lambda p: (ax + s * (p[0] - bx), ay + s * (p[1] - by))
        self.segs = []                                    # (a, b, green)
        for g in fitz.open(pdf)[page].get_drawings():
            if g.get("type") not in ("s", "fs") or not g.get("color"): continue
            c = tuple(round(v, 2) for v in g["color"])
            if c not in ((0.0, 0.0, 0.0), (0.0, 1.0, 0.0)) or abs((g.get("width") or 0) - 1.2) > 0.05: continue
            for it in g["items"]:
                if it[0] == "l": pts = [it[1], it[2]]
                elif it[0] == "c": pts = [it[1], it[4]]
                elif it[0] == "re": r = it[1]; pts = [(r.x0, r.y0), (r.x1, r.y0), (r.x1, r.y1), (r.x0, r.y1), (r.x0, r.y0)]
                else: continue
                P = [R((p[0], p[1])) for p in pts]
                for a, b in zip(P, P[1:]):
                    if math.dist(a, b) > 1e-3: self.segs.append((a, b, c == (0.0, 1.0, 0.0)))
        self.grid = collections.defaultdict(list)
        for i, (a, b, _) in enumerate(self.segs):
            for t in (0, 0.5, 1):
                p = (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
                self.grid[(int(p[0] // 4), int(p[1] // 4))].append(i)

    def touches(self, i, eps=0.05):
        """a short piece joined end to end with another stroke: a corner joint of a bent dash, not a tick in a gap"""
        a, b, _ = self.segs[i]
        for p in (a, b):
            for j in self.near(p):
                if j == i: continue
                q, r, _ = self.segs[j]
                if math.dist(p, q) <= eps or math.dist(p, r) <= eps: return True
        return False

    def near(self, p):
        out = set()
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1): out.update(self.grid.get((int(p[0] // 4) + dx, int(p[1] // 4) + dy), ()))
        return out

    def stats(self, pts, trim=1.5, tol=0.6):
        """cover (0-1), ticks, dashes, green share along the piece, ignoring `trim` units at each end (symbols)."""
        L = sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))
        if L <= 2 * trim + 1: return None
        inked, seen, ticks, dashes, green, total = 0.0, set(), 0, 0, 0.0, 0.0
        order = []                                       # newly met pieces in order along the cable: "T" tick, "D" dash
        step = 0.06; s0 = 0.0                            # finer than a tick (0.24 pt): 0.25 stepped over ticks and split groups
        for a, b in zip(pts, pts[1:]):
            Lab = math.dist(a, b)
            if Lab == 0: continue
            u = ((b[0] - a[0]) / Lab, (b[1] - a[1]) / Lab)
            n = max(1, int(Lab / step))
            for k in range(n):
                sp = s0 + (k + 0.5) * Lab / n
                if sp < trim or sp > L - trim: continue
                p = (a[0] + u[0] * (k + 0.5) * Lab / n, a[1] + u[1] * (k + 0.5) * Lab / n)
                total += 1; hit = None
                for i in self.near(p):
                    q, r, gr = self.segs[i]; Lq = math.dist(q, r)
                    v = ((r[0] - q[0]) / Lq, (r[1] - q[1]) / Lq)
                    if abs(u[0] * v[0] + u[1] * v[1]) < 0.85: continue
                    t = max(0, min(Lq, (p[0] - q[0]) * v[0] + (p[1] - q[1]) * v[1]))
                    if math.dist(p, (q[0] + v[0] * t, q[1] + v[1] * t)) <= tol: hit = i; break
                if hit is not None:
                    inked += 1; green += self.segs[hit][2]
                    if hit not in seen:
                        seen.add(hit); Lq = math.dist(self.segs[hit][0], self.segs[hit][1])
                        if Lq < 1.0 * self.s:
                            ticks += 1                   # the pattern count stays as it was (tiny joined pieces of a dash too)
                            if not self.touches(hit): order.append("T")   # group size: only free-standing ticks (C103 corner)
                        elif Lq > 2.0 * self.s: dashes += 1; order.append("D")
            s0 += Lab
        if total == 0: return None
        span = L - 2 * trim
        # ticks come in groups between dashes; the group size is the UG phase count (Kevin 2026-12-17: the 1/0 JCN to
        # P5742958 has 1 tick, 350 CLP has 3). Only groups closed by a dash on both sides are counted.
        groups, cur, opened = [], 0, False
        for k in order:
            if k == "T": cur += 1
            else:
                if opened and cur: groups.append(cur)
                cur, opened = 0, True
        tg = max(set(groups), key=groups.count) if groups else 0
        return {"cover": round(inked / total, 3), "ticks": ticks, "dashes": dashes, "green": green / max(1, inked) > 0.5,
                "tick_per_100": round(100 * ticks / span, 1), "span": round(span, 1), "tick_group": tg,
                "tick_groups": len(groups)}
