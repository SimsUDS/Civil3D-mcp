"""Index a finished single line (the pasted Ash drawing) as an answer key, by circuit layer.

python ash_index.py <drawing query.json> <out.json> [--window minX,minY,maxX,maxY]

For every CIRCUIT-n layer: its runs (vertices, length, linetype), and for every block: name, position, rotation,
attributes, dynamic values, the layer it sits on, and the label texts within 25 ft (with offsets). Also a lookup
from every label text (pole / device numbers) to the blocks around it, which the grader uses to match our drawing
to Ash device by device: Ash is condensed, so the two never line up by coordinates.
"""
import json, math, re, sys, collections
q = json.load(open(sys.argv[1]))["entities"]; out = sys.argv[2]
arg = lambda k: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else None
if arg("--window"):
    x0, y0, x1, y1 = map(float, arg("--window").split(","))
    q = [e for e in q if x0 <= e["extents"]["min"]["x"] and e["extents"]["max"]["x"] <= x1 and y0 <= e["extents"]["min"]["y"] and e["extents"]["max"]["y"] <= y1]
pos = lambda e: (e["position"]["x"], e["position"]["y"]) if "position" in e else None
texts = [e for e in q if e["type"] in ("TEXT", "MTEXT")]
blocks = [e for e in q if e["type"] == "INSERT"]
runs = [e for e in q if e["type"] == "LWPOLYLINE" and e["layer"].startswith("CIRCUIT-")]
idx = {"circuits": {}, "blocks": [], "labels": collections.defaultdict(list)}
for r in runs:
    v = [(p["x"], p["y"]) for p in r.get("vertices", [])]
    c = idx["circuits"].setdefault(r["layer"], {"runs": 0, "vertices": 0, "length": 0.0, "linetypes": collections.Counter(), "hops": 0})
    c["runs"] += 1; c["vertices"] += len(v); c["length"] += sum(math.dist(a, b) for a, b in zip(v, v[1:]))
    c["linetypes"][r.get("linetype", "BYLAYER")] += 1; c["hops"] += sum(1 for p in r.get("vertices", []) if p.get("bulge"))
for b in blocks:
    p = pos(b)
    near = sorted(((math.dist(pos(t), p), t) for t in texts if pos(t) and math.dist(pos(t), p) < 25), key=lambda z: z[0])
    rec = {"name": b["blockName"], "at": p, "rot": b.get("rotationDeg", 0), "layer": b["layer"], "mirror": b.get("scale", {}).get("x", 1) < 0,
           "attrs": b.get("attributes", {}), "dyn": b.get("dynamicProperties", {}),
           "texts": [(t.get("text", ""), round(pos(t)[0] - p[0], 2), round(pos(t)[1] - p[1], 2)) for d, t in near]}
    idx["blocks"].append(rec)
    for lab in [v for v in rec["attrs"].values() if isinstance(v, str) and v.strip()] + [t[0] for t in rec["texts"]]:
        if re.fullmatch(r"[A-Z]{0,3}\s?\d{3,8}[A-Z]?", lab.strip()): idx["labels"][lab.strip()].append(len(idx["blocks"]) - 1)
for c in idx["circuits"].values(): c["linetypes"] = dict(c["linetypes"]); c["length"] = round(c["length"])
idx["block_counts"] = dict(collections.Counter(b["name"] for b in idx["blocks"]))
json.dump(idx, open(out, "w"), indent=0)
print(f"{len(idx['blocks'])} blocks, {len(runs)} runs on {len(idx['circuits'])} circuit layers, {len(idx['labels'])} labels")
for k in sorted(idx["circuits"], key=lambda s: int(s.split("-")[1])):
    c = idx["circuits"][k]; print(f"  {k}: {c['runs']} runs, {c['vertices']} vertices ({c['vertices'] / max(1, c['runs']):.1f} a run), {c['length']} ft, hops {c['hops']}")
