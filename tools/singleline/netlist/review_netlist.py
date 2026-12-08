"""Netlist review sheet: the map page with the netlist drawn over it, for a person (or a QC agent) to check.

    python review_netlist.py <netlist.json> <pdf> <page index0> <to_ref "s,ax,ay,bx,by"> <out dir> [--dpi 200] [--tiles 3x4]

Writes <out>/overview.png, zoomed tiles <out>/tile_r<i>c<j>.png and <out>/netlist.md (devices, connections, problems).
Colours: cable pieces by linetype (UG orange, OH3 green, OH1 cyan, wN magenta); end dots: device terminal = green,
junction = blue, sheet edge = grey, OPEN = big red with its id. Device ids are printed next to devices in purple.
"""
import json, sys, argparse, collections, math
import pymupdf as fitz
from PIL import Image, ImageDraw, ImageFont

LT_COL = {"SGL-UG3PH": (255, 120, 0), "SGL-UG2PH": (255, 170, 0), "SGL-UG1PH": (255, 200, 0), "SGL-OH3PH": (0, 170, 0),
          "SGL-OH1": (0, 170, 220), "SGL-OH3PHwN": (200, 0, 200), "SGL-OH1PHwN": (140, 80, 255)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("net"); ap.add_argument("pdf"); ap.add_argument("page", type=int); ap.add_argument("to_ref"); ap.add_argument("out")
    ap.add_argument("--dpi", type=int, default=200); ap.add_argument("--tiles", default="3x4")
    ap.add_argument("--golden")
    a = ap.parse_args()
    import os; os.makedirs(a.out, exist_ok=True)
    N = json.load(open(a.net))
    s, ax, ay, bx, by = map(float, a.to_ref.split(","))
    k = a.dpi / 72.0
    def px(p): return ((bx + (p[0] - ax) / s) * k, (by + (p[1] - ay) / s) * k)
    pg = fitz.open(a.pdf)[a.page]
    pix = pg.get_pixmap(dpi=a.dpi)
    im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    im = Image.blend(im, Image.new("RGB", im.size, (255, 255, 255)), 0.55)   # fade the map so the overlay reads
    dr = ImageDraw.Draw(im)
    try: font = ImageFont.truetype("arial.ttf", max(10, int(a.dpi / 18)))
    except Exception: font = ImageFont.load_default()
    w = max(2, int(a.dpi / 60))
    for e in N["edges"]:
        P = [px(q) for q in e["pts"]]
        dr.line(P, fill=LT_COL.get(e["linetype"], (0, 0, 0)), width=w)
        m = P[len(P) // 2]
        dr.text((m[0] + 3, m[1] + 3), e["id"], fill=(90, 90, 90), font=font)
    for d in N["devices"].values():
        p = px(d["pos"]); dr.text((p[0] + 6, p[1] - 14), d["id"], fill=(110, 0, 160), font=font)
    for e in N["edges"]:
        for end, q in ((e["a"], e["pts"][0]), (e["b"], e["pts"][-1])):
            p = px(q); r = w * 2
            if "." not in end and end.startswith("O"):
                dr.ellipse([p[0] - 3 * r, p[1] - 3 * r, p[0] + 3 * r, p[1] + 3 * r], outline=(230, 0, 0), width=w)
                dr.text((p[0] + 3 * r, p[1]), end, fill=(230, 0, 0), font=font)
            else:
                col = (0, 150, 0) if "." in end else (130, 130, 130) if end.startswith("E") else (0, 0, 230)
                dr.ellipse([p[0] - r, p[1] - r, p[0] + r, p[1] + r], fill=col)
    # crop to the cloud
    C = [px(q) for q in N["cloud"]]
    x0, y0 = max(0, min(p[0] for p in C) - 20), max(0, min(p[1] for p in C) - 20)
    x1, y1 = min(im.width, max(p[0] for p in C) + 20), min(im.height, max(p[1] for p in C) + 20)
    im = im.crop((int(x0), int(y0), int(x1), int(y1)))
    ov = im.copy(); ov.thumbnail((1800, 1800)); ov.save(f"{a.out}/overview.png")
    R, Cn = map(int, a.tiles.split("x"))
    tw, th = im.width / Cn, im.height / R
    for i in range(R):
        for j in range(Cn):
            im.crop((int(j * tw - 40), int(i * th - 40), int((j + 1) * tw + 40), int((i + 1) * th + 40))).save(f"{a.out}/tile_r{i + 1}c{j + 1}.png")

    # ---- the table
    con = collections.defaultdict(list)
    for e in N["edges"]:
        for x, y in ((e["a"], e["b"]), (e["b"], e["a"])):
            con[x.split(".")[0]].append(f"{e['id']}({e['linetype'].replace('SGL-', '')})->{y}")
    L = [f"# Netlist review: {N['sheet']} ({N['circuit']})", "",
         f"{len(N['edges'])} cable pieces, {len(N['devices'])} devices. Picture: overview.png and tile_*.png.", ""]
    L += ["## Devices", "", "| id | kind | label | connections |", "|---|---|---|---|"]
    for d in sorted(N["devices"].values(), key=lambda d: (d["kind"], d["id"])):
        L.append(f"| {d['id']} | {d['kind']} | {d.get('label') or ''} | {'; '.join(con.get(d['id'], [])) or '**none**'} |")
    # questions a person already answered in GeoView (a known answer on the same two devices) are not asked again
    gp = [sorted(f["edge"]) for f in json.load(open(a.golden))["facts"] if "edge" in f] if a.golden else []
    ends = lambda e: sorted(x.split(".")[0] for x in (e["a"], e["b"]))
    ask = [e for e in N["edges"] if e.get("verify") and ends(e) not in gp]
    done = [e for e in N["edges"] if e.get("verify") and ends(e) in gp]
    if ask:
        L += ["", "## Check in GeoView (the PDF does not decide these)", "", "| cable | from | to | drawn | question |", "|---|---|---|---|---|"]
        L += [f"| {e['id']} | {e['a']} | {e['b']} | {e['linetype']} | {e['verify']} |" for e in ask]
    if done:
        L += ["", "## Answered in GeoView (known answers)", "", "| cable | from | to | drawn |", "|---|---|---|---|"]
        L += [f"| {e['id']} | {e['a']} | {e['b']} | {e['linetype']} |" for e in done]
    L += ["", "## Cable pieces", "", "| id | from | to | linetype | why | labels | ft |", "|---|---|---|---|---|---|---|"]
    for e in N["edges"]:
        L.append(f"| {e['id']} | {e['a']} | {e['b']} | {e['linetype']} | {', '.join(e['why'])} | "
                 f"{', '.join(l['text'] for l in e.get('labels', []))} | {e['len_ft']} |")
    open(f"{a.out}/netlist.md", "w", encoding="utf-8").write("\n".join(L) + "\n")
    print("wrote", a.out)


if __name__ == "__main__":
    main()
