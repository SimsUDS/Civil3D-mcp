"""Grade a drawn single line against the Ash answer key (ash_index.py), circuit by circuit and device by device.

python grade_vs_ash.py <ash_index.json> <our drawing query.json> [--window minX,minY,maxX,maxY] [--layers CIRCUIT-1,..]
       [--json out.json]

Ash is condensed, so nothing is compared by coordinates. Instead:
  circuits   runs, vertices a run, ft a segment, hops, linetypes per CIRCUIT layer (ours vs Ash)
  blocks     counts per block name (ours vs Ash, within the layers' devices)
  devices    every label (pole / device / structure number) found in both: the block it belongs to (same name?),
             rotation (to 1 deg), mirror, dynamic visibility, and the label's offset from its block (to 1.5 ft)
Each rule Kevin has taught is a check here, so a regression shows up as a failed line, not as a surprise.

Ash was drafted by hand and has errors (Kevin 2026-12-01): conduits that leave a vault and come back in, and the other
things he has corrected. Our rules win over Ash: layout_check.py enforces them, and this grader only compares style
(block choice, rotation, mirror, visibility, label placement, how clean the runs are, hops). A difference here is a
question to settle against the map and Kevin's rules, not an order to copy Ash.
"""
import json, math, re, sys, collections
ash = json.load(open(sys.argv[1])); q = json.load(open(sys.argv[2]))["entities"]
arg = lambda k: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else None
if arg("--window"):
    x0, y0, x1, y1 = map(float, arg("--window").split(","))
    q = [e for e in q if x0 <= e["extents"]["min"]["x"] and e["extents"]["max"]["x"] <= x1 and y0 <= e["extents"]["min"]["y"] and e["extents"]["max"]["y"] <= y1]
layers = arg("--layers").split(",") if arg("--layers") else None
pos = lambda e: (e["position"]["x"], e["position"]["y"])
texts = [e for e in q if e["type"] in ("TEXT", "MTEXT") and "position" in e]
blocks = [e for e in q if e["type"] == "INSERT"]
runs = [e for e in q if e["type"] == "LWPOLYLINE" and e["layer"].startswith("CIRCUIT-") and (not layers or e["layer"] in layers)]
fails, report = [], []
def check(ok, what): (report if ok else fails).append(what)
# ---- circuits
ours_c = {}
for r in runs:
    v = [(p["x"], p["y"]) for p in r["vertices"]]
    c = ours_c.setdefault(r["layer"], {"runs": 0, "vertices": 0, "length": 0.0, "hops": 0, "short": 0, "linetypes": collections.Counter()})
    c["runs"] += 1; c["vertices"] += len(v); c["length"] += sum(math.dist(a, b) for a, b in zip(v, v[1:]))
    c["hops"] += sum(1 for p in r["vertices"] if p.get("bulge")); c["short"] += sum(1 for a, b in zip(v, v[1:]) if math.dist(a, b) < 3)
    c["linetypes"][r.get("linetype", "BYLAYER")] += 1
print("CIRCUITS            ours: runs  v/run  ft/seg  hops  <3ft  |  Ash: runs  v/run  ft/seg  hops")
for L in sorted(set(ours_c) | (set(ash["circuits"]) if not layers else set(layers)), key=lambda s: int(s.split("-")[1])):
    o, a = ours_c.get(L), ash["circuits"].get(L)
    fo = lambda c: (c["runs"], c["vertices"] / max(1, c["runs"]), c["length"] / max(1, c["vertices"] - c["runs"]), c["hops"]) if c else (0, 0, 0, 0)
    ro, ra = fo(o), fo(a)
    print(f"  {L:11s}  {ro[0]:5d}  {ro[1]:5.1f}  {ro[2]:6.0f}  {ro[3]:4d}  {o['short'] if o else 0:4d}  |  {ra[0]:5d}  {ra[1]:5.1f}  {ra[2]:6.0f}  {ra[3]:4d}")
    if o and a:
        check(ro[1] <= ra[1] * 1.5 + 1, f"{L}: {ro[1]:.1f} vertices a run (Ash {ra[1]:.1f}): runs must be clean")
        check(o["short"] <= max(2, 0.02 * o["vertices"]), f"{L}: {o['short']} segments under 3 ft")
        check(ro[3] >= 0.5 * ra[3], f"{L}: {ro[3]} hops (Ash {ra[3]}): hop wherever runs cross")
# ---- hop shape (Kevin's reference B1F: bulge +-1, chord 5.33 ft)
for r in runs:
    V = r["vertices"]
    for i, p in enumerate(V[:-1]):
        if p.get("bulge"):
            ch = math.dist((p["x"], p["y"]), (V[i + 1]["x"], V[i + 1]["y"]))
            check(abs(abs(p["bulge"]) - 1) < 0.02 and abs(ch - 5.333) < 0.1, f"hop at {p['x']:.0f},{p['y']:.0f}: bulge {p['bulge']}, chord {ch:.2f} (want 1, 5.33)")
# ---- devices matched by label
def our_label_blocks():
    out = collections.defaultdict(list)
    for b in blocks:
        p = pos(b)
        labs = [v for v in (b.get("attributes") or {}).values() if isinstance(v, str) and v.strip()]
        labs += [t.get("text", "") for t in texts if math.dist(pos(t), p) < 25]
        for lab in labs:
            lab = lab.strip()
            if re.fullmatch(r"[A-Z]{0,3}\s?\d{3,8}[A-Z]?", lab): out[lab].append(b)
    return out
OL = our_label_blocks()
matched = 0; dev_fail = collections.Counter()
for lab, idxs in ash["labels"].items():
    if lab not in OL: continue
    A = [ash["blocks"][i] for i in idxs]; O = OL[lab]
    for a in A:
        o = min(O, key=lambda b: 0 if b["blockName"] == a["name"] else 1)
        matched += 1
        if o["blockName"] != a["name"]:
            # the label may sit by several blocks; only a miss when no block of Ash's kind carries it
            if not any(b["blockName"] == a["name"] for b in O): dev_fail["block"] += 1; fails.append(f"{lab}: Ash {a['name']}, ours {sorted({b['blockName'] for b in O})}")
            continue
        dr = abs(((o.get("rotationDeg", 0) - a["rot"]) + 180) % 360 - 180)
        if dr > 1.5 and not (a["name"].startswith("SGL_SW_") and abs(dr - 180) < 1.5):
            dev_fail["rotation"] += 1; fails.append(f"{lab} {a['name']}: rotation {o.get('rotationDeg', 0):.0f} (Ash {a['rot']:.0f})")
        om = o.get("scale", {}).get("x", 1) < 0
        if om != a["mirror"]: dev_fail["mirror"] += 1; fails.append(f"{lab} {a['name']}: mirrored {om} (Ash {a['mirror']})")
        va, vo = (a["dyn"] or {}).get("Visibility1"), (o.get("dynamicProperties") or {}).get("Visibility1")
        if va and vo and va != vo: dev_fail["visibility"] += 1; fails.append(f"{lab} {a['name']}: {vo} (Ash {va})")
        ta = next(((dx, dy) for t, dx, dy in a["texts"] if t.strip() == lab), None)
        tt = next((t for t in texts if t.get("text", "").strip() == lab and math.dist(pos(t), pos(o)) < 25), None)
        if ta and tt:
            d = (pos(tt)[0] - pos(o)[0] - ta[0], pos(tt)[1] - pos(o)[1] - ta[1])
            if math.hypot(*d) > 1.5: dev_fail["label offset"] += 1; fails.append(f"{lab} {a['name']}: label off by ({d[0]:+.1f}, {d[1]:+.1f}) ft")
ash_labels = set(ash["labels"]); our_labels = set(OL)
print(f"\nDEVICES  Ash labels {len(ash_labels)}, ours {len(our_labels)}, in both {len(ash_labels & our_labels)}; checked {matched}; "
      f"failures {dict(dev_fail)}")
# ---- block counts
oc = collections.Counter(b["blockName"] for b in blocks)
ac = collections.Counter(ash["block_counts"])
print("\nBLOCKS (ours / Ash):  " + ", ".join(f"{n} {oc.get(n, 0)}/{ac.get(n, 0)}" for n in sorted(set(oc) | set(ac), key=lambda n: -ac.get(n, 0))))
print(f"\n{len(fails)} failed checks, {len(report)} passed")
for f_ in fails[:60]: print("  FAIL", f_)
if arg("--json"): json.dump({"fails": fails, "passed": report}, open(arg("--json"), "w"), indent=1)
sys.exit(1 if fails else 0)
