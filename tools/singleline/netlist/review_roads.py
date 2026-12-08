"""Render a roads report (drawing feet): cables green, roads orange, RR dark, blocks gray boxes, names purple, guard
findings red. python review_roads.py <roads report> <out.png> [x0 y0 x1 y1]"""
import json, sys
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
R = json.load(open(sys.argv[1])); win = list(map(float, sys.argv[3:7])) if len(sys.argv) > 6 else None
fig, ax = plt.subplots(figsize=(14, 14 if not win else 14 * (win[3] - win[1]) / (win[2] - win[0])))
for c in R["cables"]: ax.plot([p[0] for p in c], [p[1] for p in c], color="green", lw=1.0)
for r in R["roads"]: ax.plot([p[0] for p in r["pts"]], [p[1] for p in r["pts"]], color="#d08000", lw=1.4)
for p in R["rr"]: ax.plot([q[0] for q in p], [q[1] for q in p], color="#303050", lw=1.4, ls="--")
for b in R["blocks"]: ax.add_patch(Rectangle((b[0], b[1]), b[2] - b[0], b[3] - b[1], fill=False, ec="gray", lw=0.6))
for n in R["names"]: ax.text(n["c"][0], n["c"][1], n["text"], fontsize=6, color="purple", rotation=n["rot"], ha="center", va="center", rotation_mode="anchor")
for t in R["texts"]: ax.text(t["pos"][0], t["pos"][1], t["text"], fontsize=4, color="black", rotation=t.get("rot") or 0)
cl = R["cloud"]; ax.plot([p[0] for p in cl + cl[:1]], [p[1] for p in cl + cl[:1]], color="#f0a0a0", lw=0.6)
if win: ax.set_xlim(win[0], win[2]); ax.set_ylim(win[1], win[3])
ax.set_aspect("equal"); ax.axis("off"); plt.tight_layout(); plt.savefig(sys.argv[2], dpi=90)
