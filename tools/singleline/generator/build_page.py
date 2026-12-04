"""Draw ONE circuit-map sheet with the generic, map-driven page part only (no Royer / Lawrence hand code).

python build_page.py <job.json> <fresh drawing query.json> <page config.json>

page config: {"name", "extract", "text", "inventory", "layer", "ties": {tie name: layer}}
Uses build_royer_v6.py's shared helpers (everything before the Royer section) and its final passes (end sweep,
pothead stubs, label relocation and the clear pass, job writing), and the few helpers page_part.py borrows from
lawrence_part.py (way positions, way-cable dropper, cable-size placer, street-name formatter).
"""
import ast, json, sys
B = open(r"C:/civ3dmcp/jobs/Singleline/RoyerTest/build_royer_v6.py").read()
head = B.split("# =========================================================== substation and gear switch")[0]
tail = B[B.index("# =========================================================== final sweep"):]
tail = tail.replace('cr.append({"type": "text", "layer": "MISC", "text": "%%UEXISTING SINGLE LINE"', 'pass  # cr.append({"type": "text", "layer": "MISC", "text": "%%UEXISTING SINGLE LINE"', 1) \
    if False else tail
L = open(r"C:/civ3dmcp/jobs/Singleline/RoyerTest/lawrence_part.py", encoding="utf-8").read(); LT = ast.parse(L)
take_defs = {"drop_to", "on_conductor", "ash_street"}; take_assign = {"WAYX", "LINE_TEXT", "ASH_SUFFIX"}
borrowed = "\n\n".join(ast.get_source_segment(L, n) for n in LT.body
                       if (isinstance(n, ast.FunctionDef) and n.name in take_defs)
                       or (isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id in take_assign for t in n.targets)))
glue = '''
import re as _re
CH = []; drop = set(); EXTRA = []; DROPS = []; WAYPTS = []; SHIFTS = []; VAULT_BOXES = []; TIE_SEGS = []; HOPS = []
SUFFIX_SEEN = {}
def in_p1(p): return False                 # no other sheet has drawn anything here
def to10_ref(p): return p
DRAW_LAWRENCE = False
'''
cfg = json.load(open(sys.argv[3]))
run = head + "\n" + glue + "\n" + borrowed + "\n" + f"PAGE = {cfg!r}\n" + \
      open(r"C:/civ3dmcp/jobs/Singleline/RoyerTest/page_part.py", encoding="utf-8").read() + "\n" + tail
exec(compile(run, "build_page", "exec"))
