"""Build gate: compare a new drawing state with the previous one before it is kept.

python gate.py <previous query.json> <new query.json> [--out <dir>] [--ash <ash_index.json>]
python gate.py --job <new job.json> <its base query> <previous job.json> <its base query> [--out <dir>]   (before apply)

Both inputs are entity queries ({"entities": [...]}, as civil3d_entity query writes, or a build's .model.json).
It fails (exit 1) when anything that should only go down went up:
  layout_check issues by kind (loose ends, vault exits / re-entries, text overlaps, duplicates, off-line blocks),
  Ash block mismatches (grade_vs_ash), and cable shape faults: fold-backs (a run doubling back on itself), runs of
  different polylines drawn on top of each other, and pieces under 3 ft.
It also renders the known hard spots (HARD_SPOTS) old | new into <out>/gate_<label>.png, so every build is looked at
in the same places (Kevin 2026-12-04: fixes kept breaking things elsewhere; v16 passed the counts but folded runs).
"""
import json, math, os, re, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
HARD_SPOTS = ["BS4066", "GS4801", "GS4800", "J496", "J573", "V5092205", "GS2812", "GS0136", "GS0137", "GS4856",
              "BS3970", "P5303508", "P5311503"]


def load(p):
    q = json.load(open(p))
    return q["entities"] if "entities" in q else q["result"]["entities"]        # an empty base query is valid


def shape_faults(E):
    C = [e for e in E if e["type"] == "LWPOLYLINE" and e.get("layer", "").startswith("CIRCUIT")]
    back, short, segsH = [], [], {}
    for e in C:
        v = e["vertices"]
        S = [((v[i]["x"], v[i]["y"]), (v[i + 1]["x"], v[i + 1]["y"]), v[i].get("bulge") or 0) for i in range(len(v) - 1)]
        for (a, b, bu), (c, d, bu2) in zip(S, S[1:]):
            u, w = (b[0] - a[0], b[1] - a[1]), (d[0] - c[0], d[1] - c[1]); lu, lw = math.hypot(*u), math.hypot(*w)
            if lu > 0.05 and lw > 0.05 and not bu and not bu2 and (u[0] * w[0] + u[1] * w[1]) / lu / lw < -0.95:
                back.append((e["handle"], round(b[0], 1), round(b[1], 1)))
        for a, b, bu in S:
            L = math.dist(a, b)
            if not bu and 0.05 < L < 3: short.append((e["handle"], round(a[0], 1), round(a[1], 1)))
            if bu: continue
            if abs(a[1] - b[1]) < 0.05 and abs(a[0] - b[0]) > 0.5:
                segsH.setdefault(("h", round(a[1], 1)), []).append((min(a[0], b[0]), max(a[0], b[0]), e["handle"]))
            if abs(a[0] - b[0]) < 0.05 and abs(a[1] - b[1]) > 0.5:
                segsH.setdefault(("v", round(a[0], 1)), []).append((min(a[1], b[1]), max(a[1], b[1]), e["handle"]))
    ov = []
    for k, L in segsH.items():
        for i in range(len(L)):
            for j in range(i + 1, len(L)):
                if L[i][2] != L[j][2] and min(L[i][1], L[j][1]) - max(L[i][0], L[j][0]) > 1.0:
                    ov.append((k, round(max(L[i][0], L[j][0]), 1)))
    return {"fold-backs": back, "overlaps": ov, "pieces < 3 ft": short}


def layout_counts(path, clouds=None):
    extra = ["--clouds-dwg", clouds] if clouds and os.path.exists(clouds) else []
    out = subprocess.run([sys.executable, os.path.join(HERE, "layout_check.py"), path] + extra, capture_output=True, text=True).stdout
    m = re.search(r"layout check: (\d+) issues (\{.*\})", out)
    d = eval(m.group(2)) if m else {}
    d["layout total"] = int(m.group(1)) if m else -1
    return d


def block_failures(path, ash):
    out = subprocess.run([sys.executable, os.path.join(HERE, "grade_vs_ash.py"), ash, path], capture_output=True, text=True).stdout
    m = re.search(r"^DEVICES .*in both (\d+);.*failures (\{.*\})", out, re.M)
    if not m: return {}
    f = eval(m.group(2))
    return {"devices matched (higher is better)": -int(m.group(1)), "Ash block mismatches": f.get("block", 0),
            "Ash rotation mismatches": f.get("rotation", 0)}


def render_pair(E0, E1, label, out):
    try:
        import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    except ImportError:
        return False
    def at(E):
        t = [e for e in E if e["type"] == "TEXT" and e.get("text") == label]
        return (t[0]["position"]["x"], t[0]["position"]["y"]) if t else None
    p = at(E1) or at(E0)
    if not p: return False
    win = (p[0] - 55, p[1] - 60, p[0] + 55, p[1] + 20)
    fig, axs = plt.subplots(1, 2, figsize=(16, 6))
    for ax, E, ttl in ((axs[0], E0, "previous"), (axs[1], E1, "new")):
        for e in E:
            ex = e.get("extents")
            if e["type"] == "LWPOLYLINE":
                v = e["vertices"]; xs = [q["x"] for q in v]; ys = [q["y"] for q in v]
                if max(xs) < win[0] or min(xs) > win[2] or max(ys) < win[1] or min(ys) > win[3]: continue
                lt = e.get("linetype", "")
                ax.plot(xs, ys, ls="--" if "UG" in lt else "-", color="red" if "UG" in lt else ("blue" if "OH" in lt else "0.6"), lw=0.8)
                for i, q in enumerate(v[:-1]):
                    if q.get("bulge"): ax.plot([q["x"]], [q["y"]], "o", color="orange", ms=3)
            elif e["type"] == "INSERT":
                q = e["position"]
                if not (win[0] < q["x"] < win[2] and win[1] < q["y"] < win[3]): continue
                if ex: ax.add_patch(plt.Rectangle((ex["min"]["x"], ex["min"]["y"]), ex["max"]["x"] - ex["min"]["x"], ex["max"]["y"] - ex["min"]["y"], fill=False, ec="green", lw=0.5))
                ax.plot(q["x"], q["y"], "g+", ms=4); ax.text(q["x"], q["y"] - 1.2, e["blockName"].replace("SGL_", ""), fontsize=4.5, color="green", va="top")
            elif e["type"] == "TEXT":
                q = e["position"]
                if win[0] < q["x"] < win[2] and win[1] < q["y"] < win[3]:
                    ax.text(q["x"], q["y"], e["text"], fontsize=5.5, rotation=e.get("rotationDeg", 0))
        ax.set_xlim(win[0], win[2]); ax.set_ylim(win[1], win[3]); ax.set_aspect("equal"); ax.set_title(f"{label} {ttl}")
    plt.tight_layout(); plt.savefig(os.path.join(out, f"gate_{label}.png"), dpi=130); plt.close()
    return True


TEMPLATE = os.path.join(HERE, "..", "_analysis", "template_v2.json")


def _rot_ext(ex, o, dth, s=1.0):
    """extents box of a block / text after turning it by dth degrees about o and scaling its x size by s"""
    c, sn = math.cos(math.radians(dth)), math.sin(math.radians(dth))
    pts = [(ex["min"]["x"], ex["min"]["y"]), (ex["max"]["x"], ex["min"]["y"]), (ex["min"]["x"], ex["max"]["y"]), (ex["max"]["x"], ex["max"]["y"])]
    pts = [(o[0] + (x - o[0]) * s, y) for x, y in pts]
    pts = [(o[0] + (x - o[0]) * c - (y - o[1]) * sn, o[1] + (x - o[0]) * sn + (y - o[1]) * c) for x, y in pts]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return {"min": {"x": min(xs), "y": min(ys)}, "max": {"x": max(xs), "y": max(ys)}}


def model_from_job(job_path, base_path, out_path):
    """the drawing a job WOULD make, as an entity query, so the gate runs before the job is applied: the base query
    minus the erased handles, plus the creates, plus each copy (its template entity moved, then its edits: text,
    rotation, dynamic values; extents turned / stretched to match)"""
    job = json.load(open(job_path)); base = load(base_path)
    tpl = {e["handle"]: e for e in load(TEMPLATE)}
    er = {x for x in job.get("erase", []) if isinstance(x, str)}
    E = [e for e in base if e["handle"] not in er]
    n = 0
    for c in job.get("creates", []):
        n += 1; h = f"new{n}"
        if c["type"] == "polyline":
            v = c["points"]; xs = [q["x"] for q in v]; ys = [q["y"] for q in v]
            E.append({"handle": h, "type": "LWPOLYLINE", "layer": c.get("layer", ""), "linetype": c.get("linetype", ""),
                      "vertices": v, "extents": {"min": {"x": min(xs), "y": min(ys)}, "max": {"x": max(xs), "y": max(ys)}}})
        elif c["type"] in ("insert", "block"):
            p = c["position"]
            E.append({"handle": h, "type": "INSERT", "layer": c.get("layer", ""), "blockName": c["blockName"], "position": p,
                      "rotationDeg": c.get("rotationDeg", 0), "dynamicProperties": c.get("dynamicProperties", {}),
                      "extents": {"min": {"x": p["x"] - 2, "y": p["y"] - 2}, "max": {"x": p["x"] + 2, "y": p["y"] + 2}}})
        elif c["type"] == "text":
            p = c["position"]; w = 2.412 * len(c.get("text", "")) * c.get("height", 3.2) / 3.2
            E.append({"handle": h, "type": "TEXT", "layer": c.get("layer", ""), "text": c.get("text", ""), "position": p,
                      "rotationDeg": c.get("rotationDeg", 0), "height": c.get("height", 3.2),
                      "extents": _rot_ext({"min": {"x": p["x"], "y": p["y"]}, "max": {"x": p["x"] + w, "y": p["y"] + c.get("height", 3.2)}},
                                          (p["x"], p["y"]), c.get("rotationDeg", 0))})
    edits = {}
    for ed in job.get("edits", []):
        if "ref" in ed: edits.setdefault(ed["ref"], {}).update(ed)
    for cp in job.get("copies", []):
        for hs in cp["handles"]:
            s = tpl.get(hs)
            if not s: continue
            e = json.loads(json.dumps(s)); e["handle"] = f"{cp['id']}:{hs}"
            dx, dy = cp["dx"], cp["dy"]
            e["position"] = {"x": s["position"]["x"] + dx, "y": s["position"]["y"] + dy}
            ex = s.get("extents")
            if ex: e["extents"] = {"min": {"x": ex["min"]["x"] + dx, "y": ex["min"]["y"] + dy}, "max": {"x": ex["max"]["x"] + dx, "y": ex["max"]["y"] + dy}}
            if "mirrorX" in cp and e.get("type") == "INSERT": e["scale"] = {"x": -1, "y": 1, "z": 1}
            ed = edits.get(e["handle"], {})
            o = (e["position"]["x"], e["position"]["y"])
            sx = 1.0
            if "text" in ed and e.get("text"): sx = max(1, len(ed["text"])) / max(1, len(e["text"])); e["text"] = ed["text"]
            dth = (ed["rotationDeg"] - (s.get("rotationDeg") or 0)) if "rotationDeg" in ed else 0
            if "rotationDeg" in ed: e["rotationDeg"] = ed["rotationDeg"]
            if "dynamicProperties" in ed: e["dynamicProperties"] = {**(e.get("dynamicProperties") or {}), **ed["dynamicProperties"]}
            for k in ("layer", "colorIndex"):
                if k in ed: e[k] = ed[k]
            if e.get("extents") and (dth or sx != 1.0): e["extents"] = _rot_ext(e["extents"], o, dth, sx)
            if e.get("blockName") == "SGL_BOX":           # stretched by its distances: corner at (-10, -7.2)
                d1 = (e.get("dynamicProperties") or {}).get("Distance1", 5.8); d2 = (e.get("dynamicProperties") or {}).get("Distance2", 7.5)
                e["extents"] = _rot_ext({"min": {"x": o[0] - 10, "y": o[1] - 7.2}, "max": {"x": o[0] - 10 + d2, "y": o[1] - 7.2 + d1}}, o, e.get("rotationDeg") or 0)
            E.append(e)
    json.dump({"entities": E}, open(out_path, "w"))
    return out_path


CLOUDS = {}
def main():
    a = sys.argv[1:]
    if a and a[0] == "--job":
        # gate.py --job <new job> <its base query> <previous job> <its base query>: check BEFORE applying. Both sides
        # are modelled from their jobs the same way, so the model's estimates (text widths, block extents) cancel out
        nj, nb, pj, pb = a[1:5]
        if os.path.exists(pj + ".clouds.json") and os.path.exists(nj + ".clouds.json"):   # sheet edges are not loose
            CLOUDS["prev"], CLOUDS["new"] = pj + ".clouds.json", nj + ".clouds.json"     # ends (both sides or neither)
        a = [model_from_job(pj, pb, os.path.splitext(pj)[0] + ".model.json"),
             model_from_job(nj, nb, os.path.splitext(nj)[0] + ".model.json")] + a[5:]
    prev, new = a[0], a[1]
    opt = lambda k, d: a[a.index(k) + 1] if k in a else d
    out = opt("--out", os.path.join(os.path.dirname(os.path.abspath(new)), "gate"))
    ash = opt("--ash", os.path.join(HERE, "..", "_analysis", "all", "ash_index.json"))
    os.makedirs(out, exist_ok=True)
    E0, E1 = load(prev), load(new)
    rows = {}
    for name, f in (("prev", prev), ("new", new)):
        d = layout_counts(f, CLOUDS.get(name) or opt("--clouds-" + name, None)); d.update(block_failures(f, ash))
        for k, v in d.items(): rows.setdefault(k, {})[name] = v
    s0, s1 = shape_faults(E0), shape_faults(E1)
    for k in s0: rows[k] = {"prev": len(s0[k]), "new": len(s1[k])}
    worse = []
    print(f"{'check':42s} {'prev':>6s} {'new':>6s}")
    for k, r in rows.items():
        p_, n_ = r.get("prev", 0), r.get("new", 0)
        flag = ""
        if n_ > p_: flag = "  WORSE"; worse.append(k)
        elif n_ < p_: flag = "  better"
        print(f"{k:42s} {abs(p_) if 'higher' in k else p_:>6} {abs(n_) if 'higher' in k else n_:>6}{flag}")
    for k in ("fold-backs", "overlaps"):
        old = set(x[1:] if k == "fold-backs" else x for x in s0[k])
        fresh = [x for x in s1[k] if (x[1:] if k == "fold-backs" else x) not in old]
        if fresh: print(f"  new {k}: {fresh[:12]}")
    n = sum(render_pair(E0, E1, lbl, out) for lbl in HARD_SPOTS)
    print(f"hard spots rendered: {n} -> {out}")
    print("GATE " + ("FAIL: " + ", ".join(worse) if worse else "PASS"))
    sys.exit(1 if worse else 0)


if __name__ == "__main__":
    main()
