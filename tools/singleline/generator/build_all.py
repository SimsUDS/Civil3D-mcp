"""Draw EVERY circuit-map sheet with the one generic page part (no per-sheet hand code), in one job.

python build_all.py <job.json> <fresh drawing query.json> <pages.json>

pages.json: [{"page", "name", "layer", "extract", "text", "inventory", "ties": {name: layer}, "covered_by": [clouds]}, ..]
in drawing order (detail sheets before the index sheets that overlap them). Shares build_royer_v6.py's helpers and
final passes (end sweep, label relocation and clear pass, text style, job writing), exactly as build_page.py does
for one sheet, so a rule fixed once applies to every sheet.
"""
import ast, json, sys
B = open(r"C:/civ3dmcp/jobs/Singleline/RoyerTest/build_royer_v6.py").read()
head = B.split("# =========================================================== substation and gear switch")[0]
tail = B[B.index("# =========================================================== final sweep"):]
L = open(r"C:/civ3dmcp/jobs/Singleline/RoyerTest/lawrence_part.py", encoding="utf-8").read(); LT = ast.parse(L)
take_defs = {"drop_to", "on_conductor", "ash_street"}; take_assign = {"WAYX", "LINE_TEXT", "ASH_SUFFIX"}
borrowed = "\n\n".join(ast.get_source_segment(L, n) for n in LT.body
                       if (isinstance(n, ast.FunctionDef) and n.name in take_defs)
                       or (isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id in take_assign for t in n.targets)))
glue = '''
import re as _re
CH = []; drop = set(); EXTRA = []; DROPS = []; WAYPTS = []; SHIFTS = []; VAULT_BOXES = []; TIE_SEGS = []; HOPS = []
SUFFIX_SEEN = {}
def in_p1(p): return False
def to10_ref(p): return p
DRAW_LAWRENCE = False
'''
PP = open(r"C:/civ3dmcp/jobs/Singleline/RoyerTest/page_part.py", encoding="utf-8").read()
pages = json.load(open(sys.argv[3]))
for _c in pages: _c["cloud"] = json.load(open(_c["extract"]))["cloud"]     # every sheet's cloud (redundant ties)
body = "\nALL_PAGES = " + repr(pages) + "\n"
for cfg in pages:
    body += f"\nPAGE = {cfg!r}\n" + PP + "\n"
run = head + "\n" + glue + "\n" + borrowed + "\n" + body + "\n" + tail
exec(compile(run, "build_all", "exec"))
