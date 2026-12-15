"""Rewrite a full-size circuit map at a normal sheet's size, so every reader tuned on the normal sheets works unchanged.

python normalize_page.py <pdf> <page 0-based> <to_ref s,ax,ay,bx,by> <out.pdf> <out_text.json> [--ref-s 0.8602]

Ash 00790 (2026-12-09) is the Ash 4KV map on a 14173 x 12472 pt page: the same drawing as a normal sheet (Lawrence p10)
at ~7.7x the size, with its own line weights and real text instead of glyph outlines. Measured at a normal sheet's
size its shapes match exactly (pole circle 4.1, cable dash 4.0, symbol strokes 1.9-7.8), so:
  - geometry is scaled by f = s / ref_s (a normal sheet's reference units per point), about the page origin;
  - line weights map to the normal sheet's, matched by role (WIDTHS below, measured: 1.73 cables -> 1.2,
    0.99 poles / symbol strokes -> 0.72, 1.15 -> 0.84, 0.58 streets / boxes -> 0.48, 0.14 hairlines -> 0.12);
  - text is not drawn; it is written as <out_text.json> in the glyph reader's format (text, c, c_ref, ang, h, fill,
    n, bbox, letters), one entry per PDF text line, so no letter is ever guessed.
The new page's to_ref is ref_s, ax, ay, 0, 0 (printed).
"""
import sys, json, math
import pymupdf

pdf, pi, tr, outp, outt = sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4], sys.argv[5]
REF_S = float(sys.argv[sys.argv.index("--ref-s") + 1]) if "--ref-s" in sys.argv else 0.8602
s, ax, ay, bx, by = map(float, tr.split(","))
assert bx == 0 and by == 0, "to_ref with a zero page origin expected"
f = s / REF_S
WIDTHS = [(0.14, 0.12), (0.51, 0.36), (0.58, 0.48), (0.71, 0.6), (0.99, 0.72), (1.15, 0.84), (1.73, 1.2)]
def wmap(w):
    if not w: return w
    return min(WIDTHS, key=lambda p: abs(p[0] - w))[1] if min(abs(p[0] - w) for p in WIDTHS) < 0.08 else round(w * 1.2 / 1.73, 3)

src = pymupdf.open(pdf)[pi]
doc = pymupdf.open(); R = src.rect
pg = doc.new_page(width=R.width * f, height=R.height * f)
P = lambda p: pymupdf.Point(p.x * f, p.y * f)
unknown = {}
for g in src.get_drawings():
    sh = pg.new_shape()
    for it in g["items"]:
        k = it[0]
        if k == "l": sh.draw_line(P(it[1]), P(it[2]))
        elif k == "c": sh.draw_bezier(P(it[1]), P(it[2]), P(it[3]), P(it[4]))
        elif k == "re": sh.draw_rect(pymupdf.Rect(it[1].x0 * f, it[1].y0 * f, it[1].x1 * f, it[1].y1 * f))
        elif k == "qu": q = it[1]; sh.draw_quad(pymupdf.Quad(P(q.ul), P(q.ur), P(q.ll), P(q.lr)))
    w = g.get("width")
    if w and min(abs(p[0] - w) for p in WIDTHS) >= 0.08: unknown[round(w, 2)] = unknown.get(round(w, 2), 0) + 1
    sh.finish(color=g.get("color"), fill=g.get("fill"), width=wmap(w) or 0, closePath=g.get("closePath", False),
              even_odd=g.get("even_odd", False), fill_opacity=g.get("fill_opacity") or 1, stroke_opacity=g.get("stroke_opacity") or 1,
              lineCap=max(g.get("lineCap") or [0]) if isinstance(g.get("lineCap"), (list, tuple)) else (g.get("lineCap") or 0))
    sh.commit()
doc.save(outp)

lines = []
TR = lambda x, y: [round(ax + REF_S * x, 3), round(ay + REF_S * y, 3)]
for b in src.get_text("rawdict")["blocks"]:
    for ln in b.get("lines", []):
        chars = [c for sp in ln["spans"] for c in sp["chars"]]
        txt = "".join(c["c"] for c in chars).strip()
        if not txt: continue
        sp0 = ln["spans"][0]; col = sp0["color"]; fill = [((col >> 16) & 255) / 255, ((col >> 8) & 255) / 255, (col & 255) / 255]
        fill = [round(v, 2) for v in fill]
        x0, y0, x1, y1 = (v * f for v in ln["bbox"]); c = ((x0 + x1) / 2, (y0 + y1) / 2)
        dx, dy = ln["dir"]; ang = round(math.degrees(math.atan2(-dy, dx)), 1)
        letters = [[ch["c"], round((ch["bbox"][0] + ch["bbox"][2]) / 2 * f, 3), round((ch["bbox"][1] + ch["bbox"][3]) / 2 * f, 3),
                    TR((ch["bbox"][0] + ch["bbox"][2]) / 2 * f, (ch["bbox"][1] + ch["bbox"][3]) / 2 * f), False] for ch in chars if ch["c"].strip()]
        lines.append({"text": " ".join(txt.split()), "score": 1.0, "mean": 1.0, "c": [round(c[0], 3), round(c[1], 3)], "letters": letters,
                      "c_ref": TR(*c), "ang": ang, "h": round(sp0["size"] * f * 0.72, 2), "fill": fill, "n": len(letters),
                      "bbox": [round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2)], "source": "pdf text"})
json.dump({"page": 0, "lines": lines}, open(outt, "w"))
print(f"scale f = {f:.6f}; page {pg.rect.width:.0f} x {pg.rect.height:.0f}; {len(lines)} text lines; to_ref {REF_S},{ax},{ay},0,0")
if unknown: print("line weights with no mapping (scaled):", unknown)
