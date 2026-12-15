"""Erase list for redrawing ONE sheet: exactly the entities its last apply made, from that apply's result file.

python own_erase.py <job.result.json> <out erase.json>

Kevin 2026-12-09 (Ash beside Lawrence): sheets now share ground, so a window query would also erase the neighbour's
drawing. A sheet erases only what it created (createdHandles) and copied (handles: copy id -> {source: new}).
The output is in the query format draft_netlist.py --erase reads ({"entities": [{"handle": ...}]}).
"""
import json, sys

r = json.load(open(sys.argv[1]))
assert r.get("status") == "completed", f"last apply did not complete ({r.get('status')}): query the drawing instead"
hs = list(r.get("createdHandles", [])) + [h for m in r.get("handles", {}).values() for h in m.values()]
json.dump({"entities": [{"handle": h} for h in hs], "source": sys.argv[1]}, open(sys.argv[2], "w"))
print(f"{len(hs)} handles from {sys.argv[1]}")
