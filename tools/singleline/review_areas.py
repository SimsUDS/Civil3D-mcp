"""Cut a drawn single line into review areas for the singleline-qc-reviewer agent.

python review_areas.py <our query.json> <pages.json> <registration.json> <out.json>

Each area: name, circuit layers, window (bounding box of those layers' runs + 60 ft), its sheets with their
placement (to_ref) and extract files. Writes a per-area query file next to out.json (only that area's entities) so a
reviewer's tools read a small file.
"""
import json, os, sys, collections
q = json.load(open(sys.argv[1]))["entities"]; pages = json.load(open(sys.argv[2])); reg = json.load(open(sys.argv[3])); out = sys.argv[4]
AREAS = [("ASH 4KV", ["CIRCUIT-1"]), ("PUTTER", ["CIRCUIT-2"]), ("LAWRENCE", ["CIRCUIT-8"]), ("ROMA", ["CIRCUIT-9"]),
         ("RICHMAN / ROYER / BERLIN / HUNT", ["CIRCUIT-5", "CIRCUIT-6", "CIRCUIT-3", "CIRCUIT-4"]),
         ("RAYBESTOS / COMPLEX / HARVARD", ["CIRCUIT-7", "CIRCUIT-10", "CIRCUIT-11"])]
res = []
for name, layers in AREAS:
    xs, ys = [], []
    for e in q:
        if e["type"] == "LWPOLYLINE" and e["layer"] in layers:
            for p in e["vertices"]: xs.append(p["x"]); ys.append(p["y"])
    if not xs: continue
    w = (min(xs) - 60, min(ys) - 60, max(xs) + 60, max(ys) + 60)
    sub = [e for e in q if w[0] <= e["extents"]["min"]["x"] and e["extents"]["max"]["x"] <= w[2] and w[1] <= e["extents"]["min"]["y"] and e["extents"]["max"]["y"] <= w[3]]
    f = os.path.join(os.path.dirname(out), "review_" + "".join(c for c in name if c.isalnum()).lower() + ".json")
    json.dump({"entities": sub}, open(f, "w"))
    sheets = [{"page": c["page"], "name": c["name"], "to_ref": reg[str(c["page"])]["to_ref"], "extract": c["extract"],
               "inventory": c["inventory"], "index_sheet": bool(c.get("covered_by"))} for c in pages if c["layer"] in layers]
    res.append({"name": name, "layers": layers, "window": [round(v) for v in w], "query": f, "entities": len(sub), "sheets": sheets})
    print(f"{name}: layers {layers}, window {[round(v) for v in w]}, {len(sub)} entities, sheets {[s['page'] for s in sheets]}")
json.dump(res, open(out, "w"), indent=1)
