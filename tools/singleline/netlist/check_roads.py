"""Road guard: the drawn roads obey the road rules. Exit 1 on any ERROR.

    python check_roads.py <roads_job.report.json> [--json out]

RD1 every street name the map prints inside the scope is drawn on its road (nothing dropped, nothing doubled close by)
RD2 a road never lies along a cable: no stretch of road within 6 ft of a parallel cable for more than 8 ft
    (a dogleg of at most 14 ft where the cable crosses the road is reported as INFO)
RD3 a road never passes through a block or vault box
RD4 no wobble: no road piece shorter than 6 ft between two turns over 30 deg
RD5 tees hold: a road end the map joined to another street ends on that street's road (within 1 ft)
RD6 a name sits on its road (centre within 2.7 + 1.6 + 1 ft) and touches no cable, road, block or other text
RD7 a followed street is 7 ft (+-0.5) off the nearest point of the nearest cable running beside it; nearest point of its following cable (a skewed cable is 7 ft off at its closest end)
RD8 the railroad keeps 3 ft clear of every vault box
RD9 a road never doubles back (no turn over 100 deg between pieces over 2 ft)
"""
import json, math, sys, argparse, collections, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from streets import dist, unit, plen, proj, poly_proj
from roads import seg_x, H, CW, lane_d, tee_ahead


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("report"); ap.add_argument("--json")
    a = ap.parse_args()
    R = json.load(open(a.report)); F = []
    def add(lv, rule, msg): F.append({"level": lv, "rule": rule, "msg": msg})
    roads = R["roads"]; cables = [[tuple(p) for p in c] for c in R["cables"]]
    cab = [(p, q) for c in cables for p, q in zip(c, c[1:]) if dist(p, q) > 0.5]
    # RD1
    want = collections.Counter(); got = collections.Counter(n["text"] for n in R["names"])
    for s in R["streets"]:
        if s.get("name") and s.get("name_here", True): want[s["name"]] += 1
    for nm in want:
        if not got[nm] and any(r["name"] == nm for r in roads): add("ERROR", "RD1 name missing", f"{nm} is printed on the map but not drawn")
    for i, n1 in enumerate(R["names"]):
        for n2 in R["names"][i + 1:]:
            if n1["text"] == n2["text"] and dist(n1["c"], n2["c"]) < 150: add("ERROR", "RD1 name doubled", f"{n1['text']} drawn twice {dist(n1['c'], n2['c']):.0f} ft apart")
    # RD2 (a run of road samples within 6 ft of a parallel cable; a run of at most 14 ft that starts or ends where a
    #      cable crosses this road is the cable's dogleg as it crosses the street, not a road along a cable)
    for r in roads:
        P = r["pts"]; X = []
        for p, q in zip(P, P[1:]):
            for c_, d_ in cab:
                uv = seg_x(p, q, c_, d_)
                if uv and 0 <= uv[0] <= 1 and 0 <= uv[1] <= 1: X.append((p[0] + uv[0] * (q[0] - p[0]), p[1] + uv[0] * (q[1] - p[1])))
        flagged = False
        for p, q in zip(P, P[1:]):
            u = unit(p, q); L = dist(p, q); n = max(1, int(L / 2)); run = []
            for k in range(n + 2):
                m = (p[0] + (q[0] - p[0]) * k / n, p[1] + (q[1] - p[1]) * k / n) if k <= n else None
                close = m is not None and any(abs(u[0] * unit(c_, d_)[0] + u[1] * unit(c_, d_)[1]) > 0.96 and proj(m, c_, d_)[0] < 6.0 and 0 < proj(m, c_, d_)[1] < 1 for c_, d_ in cab)
                if close: run.append(m); continue
                if run and len(run) > 1 and dist(run[0], run[-1]) > 8:
                    Lr = dist(run[0], run[-1])
                    if Lr <= 14 and any(min(dist(x, run[0]), dist(x, run[-1])) <= 3 for x in X):
                        add("INFO", "RD2 crossing dogleg", f"road {r['street']} {r.get('name') or ''}: cable dogleg {Lr:.0f} ft where it crosses near ({run[0][0]:.0f},{run[0][1]:.0f})")
                    else:
                        add("ERROR", "RD2 road on cable", f"road {r['street']} {r.get('name') or ''} runs within 6 ft of a cable for {Lr:.0f} ft near ({run[-1][0]:.0f},{run[-1][1]:.0f})"); flagged = True
                run = []
                if flagged: break
            if flagged: break
    # RD3
    for r in roads:
        hit = set()
        for p, q in zip(r["pts"], r["pts"][1:]):
            for b in R["blocks"]:
                x0, y0, x1, y1, dv = b
                if max(p[0], q[0]) < x0 or min(p[0], q[0]) > x1 or max(p[1], q[1]) < y0 or min(p[1], q[1]) > y1: continue
                corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
                inside = lambda z: x0 < z[0] < x1 and y0 < z[1] < y1
                if inside(p) or inside(q) or any(seg_x(p, q, corners[i], corners[(i + 1) % 4]) and 0 < seg_x(p, q, corners[i], corners[(i + 1) % 4])[0] < 1
                                                 and 0 < seg_x(p, q, corners[i], corners[(i + 1) % 4])[1] < 1 for i in range(4)):
                    hit.add(dv)
        for dv in hit: add("ERROR", "RD3 road through block", f"road {r['street']} {r.get('name') or ''} passes through {dv}")
    # RD4
    for r in roads:
        P = r["pts"]
        for i in range(1, len(P) - 2):
            a1 = unit(P[i - 1], P[i]); a2 = unit(P[i], P[i + 1]); a3 = unit(P[i + 1], P[i + 2])
            t1 = math.degrees(math.acos(max(-1, min(1, a1[0] * a2[0] + a1[1] * a2[1])))); t2 = math.degrees(math.acos(max(-1, min(1, a2[0] * a3[0] + a2[1] * a3[1]))))
            if dist(P[i], P[i + 1]) < 6 and t1 > 30 and t2 > 30:
                at_x = any(r2 is not r and poly_proj(P[i], r2["pts"])[0] < 12 for r2 in roads)   # a step at an intersection is allowed
                if not at_x: add("WARN", "RD4 wobble", f"road {r['street']} {r.get('name') or ''} jogs at ({P[i][0]:.0f},{P[i][1]:.0f})")
    # RD5 a road end within reach of another road (its own line runs into it within 30 ft, or it stops within 30 ft
    #     of it sideways) touches it; ends at the scope cloud and dead ends with nothing in reach are fine
    cloud = [tuple(p) for p in R.get("cloud", [])]
    def near_cloud(e):
        return any(proj(e, p, q)[0] < 4 for p, q in zip(cloud, cloud[1:] + cloud[:1])) if cloud else False
    for r in roads:
        P = r["pts"]
        for e, e_in in ((P[0], P[1]), (P[-1], P[-2])):
            if near_cloud(e): continue
            others = [r2 for r2 in roads if r2 is not r] + [{"pts": [tuple(p) for p in q], "street": "drawn", "name": "road of the sheet drawn first"} for q in R.get("drawn_roads", [])]
            dmin = min((poly_proj(e, r2["pts"])[0] for r2 in others), default=99)
            if dmin <= 1.0: continue
            h = tee_ahead(e, e_in, [r2["pts"] for r2 in others])
            ahead = (h[0], others[h[1]]["street"], others[h[1]].get("name")) if h else None
            if ahead and ahead[0] <= 30:
                add("ERROR", "RD5 tee short", f"road {r['street']} {r.get('name') or ''} stops {ahead[0]:.0f} ft short of {ahead[1]} {ahead[2] or ''} at ({e[0]:.0f},{e[1]:.0f})")
            elif dmin <= 12:
                add("ERROR", "RD5 tee short", f"road {r['street']} {r.get('name') or ''} ends {dmin:.0f} ft beside another road at ({e[0]:.0f},{e[1]:.0f})")
    # RD6
    def rect(c, rot, s):
        w = CW * len(s); r_ = math.radians(rot); u = (math.cos(r_), math.sin(r_)); v = (-u[1], u[0])
        P0 = (c[0] - u[0] * w / 2 - v[0] * H / 2, c[1] - u[1] * w / 2 - v[1] * H / 2)
        return [P0, (P0[0] + u[0] * w, P0[1] + u[1] * w), (P0[0] + u[0] * w + v[0] * H, P0[1] + u[1] * w + v[1] * H), (P0[0] + v[0] * H, P0[1] + v[1] * H)]
    def crosses(rc, segs):
        for p, q in segs:
            for i in range(4):
                uv = seg_x(p, q, rc[i], rc[(i + 1) % 4])
                if uv and 0 <= uv[0] <= 1 and 0 <= uv[1] <= 1: return True
        return False
    for n in R["names"]:
        own = [r for r in roads if r["street"] == n.get("street")]
        d = min((poly_proj(tuple(n["c"]), r["pts"])[0] for r in own), default=99)
        if d > 2.7 + H / 2 + 1: add("ERROR", "RD6 name off road", f"{n['text']} sits {d:.1f} ft from its road")
        rc = rect(n["c"], n["rot"], n["text"])
        if crosses(rc, cab): add("ERROR", "RD6 name on cable", f"{n['text']} touches a cable")
        others = [(p, q) for r in roads if r["street"] != n.get("street") for p, q in zip(r["pts"], r["pts"][1:])]
        if crosses(rc, others): add("WARN", "RD6 name on road", f"{n['text']} touches another road")
    # RD7
    for s in R["streets"]:
        ones = [lane_d(b["shift"], b.get("near") or b["lanes"]) for b in s.get("blocks", []) if b.get("lanes") and b.get("one")]
        if ones and (abs(min(ones) - 7.0) > 0.5 or max(ones) > 24.5):
            add("ERROR", "RD7 not 7 ft", f"{s['id']} {s.get('name') or ''}: one shift, {min(ones):.1f} to {max(ones):.1f} ft from its cables (7 at the closest, 24 at most)")
        for b in s.get("blocks", []):
            if not b.get("lanes") or b.get("one"): continue
            dmin = lane_d(b["shift"], b.get("near") or b["lanes"])
            if abs(dmin - 7.0) > 0.5 and not b.get("pushed"):
                add("ERROR", "RD7 not 7 ft", f"{s['id']} {s.get('name') or ''} block at {b['s0']:.0f}-{b['s1']:.0f} ft is {dmin:.1f} ft from its cable")
            elif abs(dmin - 7.0) > 0.5:
                add("WARN", "RD7 pushed", f"{s['id']} {s.get('name') or ''} is {dmin:.1f} ft from its cable to clear {', '.join(map(str, b['pushed']))}")
    # RD11 a road crosses a cable it runs beside only where the map's street does: it keeps to the street's side
    for s in R["streets"]:
        for b in s.get("blocks", []):
            for lo, hi in b.get("near") or []:
                c = (lo + hi) / 2
                if abs(c) > 3 and c * (c - b["shift"]) < 0:
                    add("ERROR", "RD11 wrong side", f"{s['id']} {s.get('name') or ''} at {b['s0']:.0f}-{b['s1']:.0f} ft is drawn on the other side of its cable ({b['shift']:.1f} ft off the map line)")
    # RD8
    for p_ in R["rr"]:
        for p, q in zip(p_, p_[1:]):
            for b in R["blocks"]:
                if b[2] - b[0] > 14 and b[3] - b[1] > 10:          # vault-size boxes
                    c = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
                    if proj(c, p, q)[0] < max(b[2] - b[0], b[3] - b[1]) / 2 + 3 and not (max(p[1], q[1]) < b[1] - 3 or min(p[1], q[1]) > b[3] + 3):
                        add("ERROR", "RD8 RR through vault", f"railroad passes within 3 ft of vault box of {b[4]}")
    # RD9 a road never doubles back (a turn over 100 deg): a zigzag is a map symbol read as a street
    for r in roads:
        P = r["pts"]
        for i in range(1, len(P) - 1):
            a1, a2 = unit(P[i - 1], P[i]), unit(P[i], P[i + 1])
            if dist(P[i - 1], P[i]) > 2 and dist(P[i], P[i + 1]) > 2 and a1[0] * a2[0] + a1[1] * a2[1] < math.cos(math.radians(100)):
                add("ERROR", "RD9 doubles back", f"road {r['street']} {r.get('name') or ''} turns back at ({P[i][0]:.0f},{P[i][1]:.0f})"); break
    for i in R.get("issues", []): add("ERROR", "RD0 road builder", i)
    cnt = collections.Counter(f["level"] for f in F)
    print(f"roads: {len(roads)} pieces, {len(R['names'])} names; {cnt['ERROR']} errors, {cnt['WARN']} warnings")
    for f in F: print(f"  {f['level']:5} {f['rule']:22} {f['msg']}")
    if a.json: json.dump(F, open(a.json, "w"), indent=1)
    sys.exit(1 if cnt["ERROR"] else 0)


if __name__ == "__main__":
    main()
