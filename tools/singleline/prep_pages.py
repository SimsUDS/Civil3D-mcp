"""Prepare every placed sheet for build_all.py: text in the shared frame, extract, inventory, pages.json.

python prep_pages.py <pdf> <registration.json> <work dir> <pages.json> [--only 3,4]

Sheet facts (circuit, Ash layer, index or detail) are in SHEETS below: the layer is the CIRCUIT-n Ash uses for that
circuit (found by looking each sheet's device numbers up in the pasted Ash). Index sheets are drawn after their
detail sheets and skip everything inside the detail sheets' clouds.
"""
import json, os, subprocess, sys, concurrent.futures as cf
pdf, regf, wd, outp = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
arg = lambda k: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else None
TOOLS = os.path.dirname(os.path.abspath(__file__))
SHEETS = {  # page: (name, circuit layer, index sheet?)
    1: ("ROYER", "CIRCUIT-6", False), 2: ("ROMA (index)", "CIRCUIT-9", True), 3: ("ROMA", "CIRCUIT-9", False),
    4: ("RICHMAN", "CIRCUIT-5", False), 5: ("PUTTER (index)", "CIRCUIT-2", True), 6: ("PUTTER A1", "CIRCUIT-2", False),
    7: ("PUTTER B1", "CIRCUIT-2", False), 8: ("PUTTER B2", "CIRCUIT-2", False), 9: ("PUTTER B3", "CIRCUIT-2", False),
    10: ("LAWRENCE", "CIRCUIT-8", False), 11: ("HUNT", "CIRCUIT-4", False), 12: ("HARVARD", "CIRCUIT-11", False),
    13: ("COMPLEX", "CIRCUIT-10", False), 14: ("BERLIN", "CIRCUIT-3", False), 15: ("ASH 4KV", "CIRCUIT-1", True),
    16: ("RAYBESTOS", "CIRCUIT-7", False)}
TIES = {"ASH": "CIRCUIT-1", "PUTTER": "CIRCUIT-2", "BERLIN": "CIRCUIT-3", "HUNT": "CIRCUIT-4", "RICHMAN": "CIRCUIT-5",
        "ROYER": "CIRCUIT-6", "RAYBESTOS": "CIRCUIT-7", "LAWRENCE": "CIRCUIT-8", "ROMA": "CIRCUIT-9", "COMPLEX": "CIRCUIT-10",
        "HARVARD": "CIRCUIT-11", "WEALTH": "CIRCUIT-12", "MASHIE": "CIRCUIT-13", "HOOK": "CIRCUIT-14", "SHANK": "CIRCUIT-15",
        "ROUGH": "CIRCUIT-16", "SHADOW": "CIRCUIT-17", "MATLOCK": "CIRCUIT-18"}
reg = json.load(open(regf))
only = [int(x) for x in arg("--only").split(",")] if arg("--only") else None
def to_ref(T, p): s, ax, ay, bx, by = T; return [round(ax + s * (p[0] - bx), 3), round(ay + s * (p[1] - by), 3)]
def prep(pg):
    T = tuple(map(float, reg[str(pg)]["to_ref"].split(",")))
    src = json.load(open(os.path.join(wd, f"p{pg}_text_page.json")))
    for r in src["lines"]:
        r["c_ref"] = to_ref(T, r["c"])
        for l in r.get("letters", []): l[3] = to_ref(T, (l[1], l[2]))
    tf = os.path.join(wd, f"p{pg}_text.json"); json.dump(src, open(tf, "w"))
    ef, inf = os.path.join(wd, f"p{pg}_extract.json"), os.path.join(wd, f"p{pg}_inventory.json")
    tr = reg[str(pg)]["to_ref"]
    a = subprocess.run([sys.executable, os.path.join(TOOLS, "extract_page.py"), pdf, str(pg - 1), ef, "--to-ref", tr], capture_output=True, text=True)
    b = subprocess.run([sys.executable, os.path.join(TOOLS, "auto_inventory.py"), pdf, str(pg - 1), ef, tf, inf, "--to-ref", tr], capture_output=True, text=True)
    sf = os.path.join(wd, f"p{pg}_symbols.json")              # fuse zig-zags, ground taps, chevrons (extract_symbols)
    subprocess.run([sys.executable, os.path.join(TOOLS, "extract_symbols.py"), pdf, str(pg - 1), sf, "--to-ref", tr, "--cloud", ef], capture_output=True, text=True)
    last = lambda o: (o.stdout.strip().splitlines() or [o.stderr.strip()[-300:]])[-1]
    return pg, last(a), last(b)
pgs = [p for p in sorted(map(int, reg)) if p in SHEETS and (not only or p in only)]
with cf.ThreadPoolExecutor(max_workers=16) as ex:
    for pg, a, b in ex.map(prep, pgs): print(f"page {pg} {SHEETS[pg][0]}:\n   {a}\n   {b}")
pages = []
for pg in sorted(map(int, reg), key=lambda p: (SHEETS[p][2], p)):
    if pg not in SHEETS: continue
    name, layer, idx = SHEETS[pg]
    wd = os.path.abspath(wd); cfg = {"page": pg, "name": f"{name} (page {pg})", "layer": layer, "extract": os.path.join(wd, f"p{pg}_extract.json"),
           "text": os.path.join(wd, f"p{pg}_text.json"), "inventory": os.path.join(wd, f"p{pg}_inventory.json"),
           "symbols": os.path.join(wd, f"p{pg}_symbols.json"),
           "ties": {k: v for k, v in TIES.items() if v != layer}}
    # every sheet skips what earlier sheets of its circuit cover (detail sheets first, then the index sheets)
    cfg["covered_by"] = [json.load(open(c_["extract"]))["cloud"] for c_ in pages if c_["layer"] == layer]
    # an index sheet of a circuit that has detail sheets adds only its own green network and runs joined to it
    # (Putter's index otherwise brought in the Gilbert-side circuits around it)
    # an overview index (coarser than 1" = 1200 ft) of a circuit that has detail sheets adds nothing: Ash drew Putter
    # from its detail sheets only (page 5 brought 105 extra poles and 33 extra potheads, and Ash's Putter is 162 runs)
    if idx and any(c_["layer"] == layer for c_ in pages) and float(reg[str(pg)].get("scale") or 0) > 1200: continue
    pages.append(cfg)
json.dump(pages, open(outp, "w"), indent=1)
print(f"{len(pages)} sheets in {outp}")
