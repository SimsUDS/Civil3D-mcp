"""Guard 1: nothing on the map goes unexplained.

    python check_coverage.py <netlist.json> <text.json> <census.json> --to-ref s,ax,ay,bx,by [--json out] [--pdf p --page n --crops dir]

Every symbol the census sees inside the scope (dictionary-labelled or not) and every text line the reader reads must
be claimed by the netlist: a device of the matching block nearby, a label it used, a cable label, a tie name block,
a street name, or a decoration listed in the dictionary's "decor_text". Anything else is an ERROR with its spot (and
a crop with --crops), so a symbol or label the pipeline does not understand stops the build instead of vanishing.
Fix = teach it once: a detector / dictionary entry / decor pattern (never a hand-drawn patch).
"""
import json, re, sys, math, argparse, os, collections

ALIAS = {"SGL_PH": {"SGL_PH", "SGL_PH_FUSED"}, "SGL_PO_SW": {"SGL_SW_CL_POLE", "SGL_SW_PO_OPEN"}, "SGL_PO_NA_SW": {"SGL_SW_CL_POLE", "SGL_SW_PO_OPEN"}, "tie arrows": {"SGL_SYM_ARR_DC"}, "tie arrow": {"SGL_SYM_ARR_DC"},
         "poles": {"SGL_PO_WD_JO_IN"}, "SGL_JBAR_3W": {"SGL_JBAR_3W"}, "SGL_JBAR_4W": {"SGL_JBAR_4W"}}
SKIP_COMP = {"leader arrow"}                               # map decorations with no block


def in_poly(p, poly):
    c = False; n = len(poly)
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        if (a[1] > p[1]) != (b[1] > p[1]) and p[0] < (b[0] - a[0]) * (p[1] - a[1]) / (b[1] - a[1]) + a[0]: c = not c
    return c


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("net"); ap.add_argument("text"); ap.add_argument("census")
    ap.add_argument("--to-ref", required=True); ap.add_argument("--json"); ap.add_argument("--dict", default=os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "..", "symbol_dictionary.json"))
    ap.add_argument("--pdf"); ap.add_argument("--page", type=int); ap.add_argument("--crops")
    a = ap.parse_args()
    N = json.load(open(a.net)); D = N["devices"]; cloud = [tuple(p) for p in N["cloud"]]
    s, ax, ay, bx, by = map(float, a.to_ref.split(","))
    RF = lambda x, y: (ax + s * (x - bx), ay + s * (y - by))
    PG = lambda x, y: (bx + (x - ax) / s, by + (y - ay) / s)
    DICT = json.load(open(a.dict)); decor = [re.compile(p) for p in DICT.get("decor_text", [])]
    F = []

    # ---- symbols
    blocks_near = []
    for d in D.values():
        b = {d.get("block")} | ({"SGL_BOX"} if d.get("vault") else set()) | ({"SGL_LBE"} if d.get("elbow") or d.get("elbows") else set())   # a pad's own elbows (QC5)
        P = [tuple(d[k]) for k in ("pos", "apex", "base", "land", "letter_at", "on_point", "circle") if d.get(k)]   # a pole switch's circle is drawn with it
        blocks_near.append((b, P))
    for t in json.load(open(a.census))["types"]:
        lab = t.get("label")
        for box in t.get("boxes") or t["samples"]:
            p0, p1 = RF(box[0], box[1]), RF(box[2], box[3])
            pad = 12 if lab and lab["kind"] == "composite" else 4    # composites: hand-labelled clusters, approximate
            rb = (min(p0[0], p1[0]) - pad, min(p0[1], p1[1]) - pad, max(p0[0], p1[0]) + pad, max(p0[1], p1[1]) + pad)
            cen = ((rb[0] + rb[2]) / 2, (rb[1] + rb[3]) / 2)
            if not in_poly(cen, cloud): continue
            if not lab:
                F.append({"level": "ERROR", "rule": "G1 unknown symbol", "where": [round(v, 1) for v in cen], "box_page": box,
                          "msg": f"shape {t['signature']} is in no dictionary: label it once (symbol_dictionary.json)"}); continue
            if lab["kind"] in ("text", "ignore", "linetype"): continue
            if lab["block"] == "SGL_BOX" and any(d["kind"] == "sub" and math.dist(cen, d["pos"]) <= (d.get("r") or 10) + 7 for d in D.values()): continue   # the square on the sub's circle (Ash 00790)
            for comp in [c.strip() for c in lab["block"].split("+")]:
                base = comp.split(" x")[0].strip()
                if base in SKIP_COMP: continue
                want = ALIAS.get(base, {base})
                ok = any(bs & want and any(rb[0] <= q[0] <= rb[2] and rb[1] <= q[1] <= rb[3] for q in P) for bs, P in blocks_near)
                if not ok:
                    F.append({"level": "ERROR", "rule": "G1 symbol not in netlist", "where": [round(v, 1) for v in cen], "box_page": box,
                              "msg": f"the map shows {base} here ({t['id']}: {lab['block']}) but the netlist has no such device"})
    # ---- text
    claims = set()
    for d in D.values():
        for k in ("label", "pnum", "vault", "structure", "kvar", "amps", "fd", "pole", "kva", "label2", "tie_size", "pos_note", "rsr_amps"):
            if d.get(k): claims.add(str(d[k])); claims.update(str(d[k]).split())
        for l in d.get("name_block", []) + d.get("notes", []): claims.add(l)
    for e in N["edges"]:
        for l in e.get("labels", []): claims.update((l["text"], l["text"].replace(" ", "")))   # "336A" is read as 336 A
    names = set(N.get("red_name_lines", []))
    IGN = [(o["text"], tuple(o["at"])) for o in (N.get("overrides") or {}).get("ignore_text", [])]   # a person: out of scope
    fixed = {(f["read"], tuple(f["at"])) for f in (N.get("overrides") or {}).get("text", [])}   # read by a person
    for t in json.load(open(a.text))["lines"]:
        c = t.get("c_ref")
        if not c or not in_poly(c, cloud): continue
        x = t["text"].strip()
        if any(x == r_ and math.dist(c, at_) < 3 for r_, at_ in fixed): continue
        if any(x == r_ and math.dist(c, at_) < 3 for r_, at_ in IGN): continue
        if re.fullmatch(r"\d{5,8}F", x): x = x[:-1] + "E"     # a pole number never ends in F (a misread E)
        if t.get("fill") == [0.18, 0.18, 0.18]: continue    # street names (gray) belong to the base map
        if x in claims or any(m.match(x) for m in decor): continue
        if all(w in claims or any(m.match(w) for m in decor) for w in x.split()): continue        # "BS0184 J496"
        if len(x) >= 2 and t.get("fill") != [1.0, 0.0, 0.0] and any(x in c_ and len(c_) > len(x) for c_ in claims if " " in c_): continue   # FULLE / RT of FULLERTON SUB
        if (set(x) <= {"?"} or re.fullmatch(r"[A-Z]", x)) and any(math.dist(c, q) < 5 for _, P in blocks_near for q in P): continue  # symbol strokes read as glyphs
        if t.get("fill") == [1.0, 0.0, 0.0] and any(x in n for n in names): continue
        if re.fullmatch(r"[A-Z]", x) and any(d["kind"] == "sub" and math.dist(c, d["pos"]) < 18 for d in D.values()): continue   # breaker marks on the sub circle (Ash 00790)
        F.append({"level": "ERROR", "rule": "G1 text not used", "where": [round(v, 1) for v in c], "text": x,
                  "msg": f"'{x}' is printed on the map but nothing in the netlist uses it"})

    if a.crops and a.pdf and F:
        import pymupdf as fitz
        os.makedirs(a.crops, exist_ok=True); pg = fitz.open(a.pdf)[a.page]
        for i, f in enumerate(F):
            q = PG(*f["where"]); r = fitz.Rect(q[0] - 18, q[1] - 18, q[0] + 18, q[1] + 18)
            f["crop"] = os.path.join(a.crops, f"g1_{i:03d}.png"); pg.get_pixmap(dpi=600, clip=r).save(f["crop"])
    cnt = collections.Counter(f["rule"] for f in F)
    print(f"{N['sheet']}: coverage {len(F)} unexplained ({dict(cnt)})")
    for f in F: print(f"  {f['level']:5} {f['rule']:26} {f['where']} {f['msg']}")
    if a.json: json.dump(F, open(a.json, "w"), indent=1)
    sys.exit(1 if F else 0)


if __name__ == "__main__":
    main()
