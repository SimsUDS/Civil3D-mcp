"""Guard 2: known answers. Every fact a reviewer (or Kevin) has confirmed becomes a permanent assertion; a rule change
that breaks one fails the build, so a fixed error cannot come back.

    python golden_test.py <netlist.json> <golden.json> [--draft-report <job>.report.json]

Assertion kinds (golden.json "facts", each with "why" = where the fact came from):
  {"device": id, "kind"/"block"/"label"/"fused"/"state": value}       device attributes
  {"exists": {"kind": k, "near": [x, y], "within": r}}                   a device of a kind near a map spot
  {"count": kind, "eq": n}                                               device count
  {"no_device": {"kind": k, "label": s}}                                 no device of that kind carries the label
  {"edge": [a, b], "linetype": lt}                                       a cable piece joins devices a and b (ids)
  {"no_edge": [a, b]}                                                    no cable piece joins a and b
  {"same_net": [a, b]}                                                   a and b are in one connected network
  {"near": id, "to": [x, y] or id, "within": r}                          a device sits near a spot / device
  {"on_near": id, "to": id, "within": r}                                 an annotation (FI, ferro) sits on a cable near a device
  {"drawn_block": id, "is": block}                                       the drafter drew that block (needs --draft-report)
  {"drawn": id, "block": b, "rot"/"attrs"/"dyn"/"layer"/"on_term"/"on_corner"+"nth"/"leader": ...}   how a block was drawn
                                                                         ("rot_tol": deg, default 1, for angles read off the map)
  {"text_count": s, "eq": n} / {"text_above": s, "below": s2}           label counts and stacking order
  {"box_pairs_drawn": box}                                               through-pairs drawn as lines that keep apart
"""
import json, sys, math, argparse, collections


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("net"); ap.add_argument("golden"); ap.add_argument("--draft-report")
    a = ap.parse_args()
    N = json.load(open(a.net)); D, E = N["devices"], N["edges"]
    G = json.load(open(a.golden))["facts"]
    R = json.load(open(a.draft_report)) if a.draft_report else {}
    dv = lambda n: n.split(".")[0] if "." in n else n
    by_label = {d.get("label"): k for k, d in D.items() if d.get("label")}
    rid = lambda x: x if (isinstance(x, list) or x in D) else by_label.get(x, x)     # facts may name a device by its label
    adj = collections.defaultdict(set)
    for e in E: adj[dv(e["a"])].add(dv(e["b"])); adj[dv(e["b"])].add(dv(e["a"]))
    for x, y in N.get("bonds", []): adj[x].add(y); adj[y].add(x)
    def comp(s):
        st, c = [s], set()
        while st:
            x = st.pop()
            if x in c: continue
            c.add(x); st.extend(adj[x] - c)
        return c
    def pos(x): return tuple(x) if isinstance(x, list) else tuple(D[x]["pos"]) if x in D else None
    def edges_between(x, y):
        # direct, or through junctions only (a junction is not equipment)
        out = []
        for e in E:
            ends = {dv(e["a"]), dv(e["b"])}
            if ends == {x, y}: out.append(e)
        if out: return out
        for e in E:
            ea, eb = dv(e["a"]), dv(e["b"])
            for p_, q_ in ((ea, eb), (eb, ea)):
                if p_ == x and q_.startswith("J"):
                    for f in E:
                        if f is not e and q_ in (dv(f["a"]), dv(f["b"])) and y in (dv(f["a"]), dv(f["b"])): out.append(e)
        return out
    fails, ok = [], 0
    for f in G:
        why = f.get("why", ""); res = None
        try:
            if "device" in f:
                d = D.get(f["device"]) or D.get(rid(f["device"]))      # by id, else by the label it carries
                if d is None: res = f"no device {f['device']}"
                else:
                    for k in ("kind", "block", "label", "fused", "state", "pnum", "label2", "vault", "leader"):
                        if k in f and d.get(k) != f[k]: res = f"{f['device']}.{k} = {d.get(k)!r}, want {f[k]!r}"
            elif "exists" in f:
                x = f["exists"]
                hits = [d for d in D.values() if d["kind"] == x["kind"] and math.dist(d["pos"], x["near"]) <= x.get("within", 5)]
                if not hits: res = f"no {x['kind']} within {x.get('within', 5)} of {x['near']}"
                elif "on" in x and not any(d.get("on") == x["on"] for d in hits): res = f"{x['kind']} at {x['near']} is on {[d.get('on') for d in hits]}, want {x['on']}"
            elif "no_device" in f:                              # {"no_device": {"kind": k, "label": s}}: nobody of that kind carries it
                x = f["no_device"]; bad = [d["id"] for d in D.values() if d["kind"] == x["kind"] and d.get("label") == x["label"]]
                if bad: res = f"{x['label']} is on {x['kind']} {bad}, must not be"
            elif "count" in f:
                n = sum(1 for d in D.values() if d["kind"] == f["count"])
                if n != f["eq"]: res = f"{n} {f['count']}, want {f['eq']}"
            elif "edge" in f:
                es = edges_between(*[rid(x) for x in f["edge"]])
                if not es: res = f"no cable joins {f['edge']}"
                elif "linetype" in f and not all(e["linetype"] == f["linetype"] for e in es):
                    res = f"{f['edge']} drawn {[e['linetype'] for e in es]}, want {f['linetype']}"
            elif "no_edge" in f:
                if edges_between(*[rid(x) for x in f["no_edge"]]): res = f"cable joins {f['no_edge']} but must not"
            elif "same_net" in f:
                if rid(f["same_net"][1]) not in comp(rid(f["same_net"][0])): res = f"{f['same_net']} not connected"
            elif "near" in f:
                p, q = pos(rid(f["near"])), pos(rid(f["to"]))
                if p is None or q is None or math.dist(p, q) > f["within"]: res = f"{f['near']} at {p}, want within {f['within']} of {q}"
            elif "on_near" in f:
                d = D.get(rid(f["on_near"])); q = pos(rid(f["to"]))
                pt = d and (d.get("on_point") or (next((e["pts"][len(e["pts"]) // 2] for e in E if e["id"] == d.get("on_edge")), None)))
                if not pt or math.dist(pt, q) > f["within"]: res = f"{f['on_near']} on {d and d.get('on_edge')} at {pt}, want within {f['within']} of {f['to']}"
            elif "drawn" in f:                                  # {"drawn": dev, "block": b, "rot"/"attrs"/"dyn"/"layer": ...}
                pls = [x for x in R.get("placements", []) if x["dev"] == rid(f["drawn"]) and x["block"] == f["block"]]
                if not pls: res = f"{f['drawn']}: no {f['block']} drawn"
                else:
                    x = pls[0]
                    if "rot" in f and abs(((x["rot"] - f["rot"]) + 180) % 360 - 180) > f.get("rot_tol", 1): res = f"{f['drawn']} {f['block']} r{x['rot']}, want r{f['rot']}"
                    for k, v in (f.get("attrs") or {}).items():
                        if x["attrs"].get(k) != v: res = f"{f['drawn']} {f['block']} {k}={x['attrs'].get(k)!r}, want {v!r}"
                    for k, v in (f.get("dyn") or {}).items():
                        if (abs((x["dyn"].get(k) or 0) - v) > 1e-3 if isinstance(v, (int, float)) else x["dyn"].get(k) != v):
                            res = f"{f['drawn']} {f['block']} {k}={x['dyn'].get(k)!r}, want {v!r}"
                    if "layer" in f and x["layer"] != f["layer"]: res = f"{f['drawn']} {f['block']} on {x['layer']}, want {f['layer']}"
                    if f.get("on_term"):                        # sits on its host terminal (the netlist's "on")
                        tp = R.get("terminals", {}).get(D[rid(f["drawn"])].get("on") or "")
                        if not tp or math.dist(tp, x["pos"]) > 0.1: res = f"{f['drawn']} {f['block']} at {x['pos']}, not on terminal {D[rid(f['drawn'])].get('on')} {tp}"
                    if "on_corner" in f:                        # hangs from the nth corner of a drawn cable, counted from its "on" terminal
                        tp = R.get("terminals", {}).get(D[rid(f["drawn"])].get("on") or "")
                        pts = [tuple(q) for q in (R.get("edges", {}).get(f["on_corner"]) or [])]
                        if tp and pts and math.dist(tp, pts[-1]) < math.dist(tp, pts[0]): pts = pts[::-1]
                        cs = [b for a, b, c in zip(pts, pts[1:], pts[2:]) if abs(math.degrees(math.atan2((b[0]-a[0])*(c[1]-b[1]) - (b[1]-a[1])*(c[0]-b[0]), (b[0]-a[0])*(c[0]-b[0]) + (b[1]-a[1])*(c[1]-b[1])))) >= 10]
                        n_ = f.get("nth", 0)
                        if not tp or not pts or math.dist(tp, pts[0]) > 0.1: res = f"{f['on_corner']} does not start at {D[rid(f['drawn'])].get('on')}"
                        elif n_ >= len(cs) or math.dist(cs[n_], x["pos"]) > 0.1: res = f"{f['drawn']} {f['block']} at {x['pos']}, not on corner {n_ + 1} of {f['on_corner']}"
                    if "leader" in f and bool(x.get("leader")) != f["leader"]: res = f"{f['drawn']} leader {bool(x.get('leader'))}, want {f['leader']}"
            elif "not_drawn" in f:                              # {"not_drawn": block, "on": dev}
                bad = [x for x in R.get("placements", []) if x["block"] == f["not_drawn"] and (x["dev"] == rid(f["on"]) or D.get(x["dev"] or "", {}).get("on", "").split(".")[0] == rid(f["on"]))]
                if bad: res = f"{len(bad)} {f['not_drawn']} drawn on {f['on']} but must not be"
            elif "text_count" in f:
                n = sum(1 for t in R.get("texts", []) if t["text"] == f["text_count"])
                if n != f["eq"]: res = f"text {f['text_count']!r} drawn {n} times, want {f['eq']}"
            elif "box_pairs" in f:                              # cables pass THROUGH a box in pairs, not spliced together
                d = D.get(rid(f["box_pairs"])); got = d and d.get("pairs")
                want = sorted(sorted(rid(x) for x in pr) for pr in f["pairs"])
                if not got or sorted(sorted(pr) for pr in got) != want: res = f"{f['box_pairs']} pairs {got}, want {want}"
            elif "text_above" in f:                             # {"text_above": upper, "below": lower}: label stacking order
                tu = [t for t in R.get("texts", []) if t["text"] == f["text_above"]]; tl = [t for t in R.get("texts", []) if t["text"] == f["below"]]
                if not tu or not tl or tu[0]["pos"][1] <= tl[0]["pos"][1]: res = f"{f['text_above']} is not above {f['below']}"
            elif "box_pairs_drawn" in f:                        # each through-pair drawn as one line, the pairs apart
                d = D.get(rid(f["box_pairs_drawn"])); EDG = R.get("edges", {}); ends = collections.defaultdict(list)
                for e in E:
                    for k, n in ((0, e["a"]), (-1, e["b"])):
                        if d and n.startswith(d["id"] + ".t") and e["id"] in EDG: ends[n].append(EDG[e["id"]][k])
                ks = sorted(ends)
                if len(ks) < 2: res = f"{f['box_pairs_drawn']}: pairs not found in the drawing"
                for n in ks:
                    if len(ends[n]) != 2 or math.dist(*ends[n]) > 0.1: res = f"{f['box_pairs_drawn']} {n}: the pair's two cables do not meet"
                for i in range(len(ks)):
                    for j in range(i + 1, len(ks)):
                        if any(math.dist(p, q) < 2 for p in ends[ks[i]] for q in ends[ks[j]]): res = f"{f['box_pairs_drawn']}: {ks[i]} and {ks[j]} share a point"
            elif "drawn_block" in f:
                got = R.get("device_blocks", {}).get(f["drawn_block"], [])
                if f["is"] not in got: res = f"{f['drawn_block']} drawn as {got}, want {f['is']}"
        except Exception as ex:
            res = f"error {ex!r}"
        if res: fails.append((res, why))
        else: ok += 1
    print(f"golden: {ok} pass, {len(fails)} fail")
    for r, w in fails: print(f"  FAIL {r}   [{w}]")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
