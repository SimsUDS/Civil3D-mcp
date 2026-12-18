"""Guard 4: what the drafter DREW agrees with the netlist (the netlist guards cannot see drafting faults).

    python check_draft.py <netlist.json> <job.report.json> <census.json> --to-ref s,ax,ay,bx,by [--tie-layers JSON] [--json out]

D1 every drafter issue is a failure (it used to scroll past)
D2 no block keeps a template default attribute (FI12456 / 100A / 4455667E on an FI is a template value, not a read)
D3 pads face their cable: a TRAN_DE / TRAN_PM's +y (feed side) points into the cable it is fed by
D4 open switch ways are drawn open: each way the netlist marks open has its blade angle set
D5 every block the map's symbols call for is drawn: census block list (composites included) is a subset of the blocks
   drawn in that spot (a pole-switch circle, a vault box, an elbow...)
D6 tie arrows and every tie-name line are on the tie circuit's layer; one name block per arrow group
D7 every dynamic angle is an exact radian value (0.3491 for 20 deg made the apply fail mid-job, 2026-12-07)
"""
import json, math, sys, argparse, os, collections

ALIAS = {"SGL_PH": {"SGL_PH", "SGL_PH_FUSED"}, "tie arrows": {"SGL_SYM_ARR_DC"}, "tie arrow": {"SGL_SYM_ARR_DC"},
         "poles": {"SGL_PO_WD_JO_IN"},
         "SGL_LBE": {"SGL_LBE", "SGL_TRAN_PM_SW_FUSED"}}      # the fused A/B pad draws its own elbows (LB-ELBOWS-ALL; Putter P5439154)
SKIP = {"leader arrow"}
FEED = {"SGL_TRAN_PM": 12.0}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("net"); ap.add_argument("report"); ap.add_argument("census")
    ap.add_argument("--to-ref", required=True); ap.add_argument("--tie-layers", default="{}"); ap.add_argument("--json")
    a = ap.parse_args()
    N = json.load(open(a.net)); D = N["devices"]; R = json.load(open(a.report)); P = R["placements"]
    TPL = {e["handle"]: e for e in json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_analysis", "template_v2.json")))["entities"]}
    OX, OY = R["origin"]; W = lambda q: (OX + q[0] * 3.0, OY - q[1] * 3.0)
    TIEL = json.loads(a.tie_layers)
    F = []
    def err(rule, where, msg): F.append({"level": "ERROR", "rule": rule, "where": where, "msg": msg})
    for i in R.get("issues", []): err("D1 drafter issue", "", i)
    for i in R.get("warnings", []): F.append({"level": "WARN", "rule": "D1 drafter warning", "where": "", "msg": i})
    for pl in P:                                                       # D2
        tv = (TPL.get(pl["template"]) or {}).get("attributes") or {}
        for k, v in tv.items():
            if v and k not in pl["attrs"]: err("D2 template default", pl["dev"], f"{pl['block']} of {pl['dev']} keeps template {k}={v!r}")
    for pl in P:                                                       # D3
        if pl["block"] not in ("SGL_TRAN_DE", "SGL_TRAN_PM") or not pl["dev"]: continue
        d = D[pl["dev"]]
        es = [e for e in N["edges"] if e["a"].split(".")[0] == d["id"] or e["b"].split(".")[0] == d["id"]]
        if not es: continue
        e = es[0]; k = 0 if e["a"].split(".")[0] == d["id"] else -1
        p0 = W(e["pts"][k]); p1 = W(e["pts"][1] if k == 0 else e["pts"][-2])
        into = math.atan2(p1[1] - p0[1], p1[0] - p0[0]); up = math.radians(pl["rot"] + 90)
        if math.cos(into - up) < 0.5:
            err("D3 pad faces away", d["id"], f"{pl['block']} {d['id']} r{pl['rot']:.0f}: its feed side points away from cable {e['id']}")
    for d in D.values():                                               # D4
        if d["kind"] != "gear_switch" or d.get("type") == "JBAR": continue
        if d["id"] in R.get("by_neighbor", []): continue                # drawn (and D4-checked) by the sheet that drew it first
        pl = next((x for x in P if x["dev"] == d["id"] and x["block"].startswith("SGL_SW_")), None)
        for w in d.get("open") or []:
            key = "Angle" if w == 1 else f"Angle{w}"
            if not pl or not pl["dyn"].get(key): err("D4 open way drawn closed", d["id"], f"{d['id']} way {w} is open on the map but drawn closed")
    for pl in P:                                                       # D7: dynamic angles must be exact radians
        for k, v in pl["dyn"].items():                                 # (the apply refuses 0.3491 for 20 deg and stops
            if "angle" in k.lower() and isinstance(v, (int, float)):   #  mid-job, leaving half a job in the drawing)
                deg = math.degrees(v)
                if abs(v - math.radians(round(deg))) > 1e-12:
                    err("D7 inexact angle", pl["dev"], f"{pl['block']} of {pl['dev']} {k}={v!r} is not an exact radian value (use math.radians({round(deg)}))")
    s, ax, ay, bx, by = map(float, a.to_ref.split(","))                # D5
    RF = lambda x, y: (ax + s * (x - bx), ay + s * (y - by))
    DB = {k: list(v) for k, v in R.get("device_blocks", {}).items()}
    for pl in P:                                   # a pad drawn LB-ELBOWS-ON shows its elbow: counts as the LBE symbol
        if pl["dev"] and "ELBOWS-ON" in str(pl["dyn"].get("Visibility1", "")).upper(): DB.setdefault(pl["dev"], []).append("SGL_LBE")
    shown = {pl["dev"] for pl in P if pl["dev"] and "ELBOWS-ON" in str(pl["dyn"].get("Visibility1", "")).upper()}
    for d in D.values():                           # an elbow symbol on such a pad is shown by the pad
        if d["kind"] == "elbow" and (d.get("on") or "").split(".")[0] in shown: DB.setdefault(d["id"], []).append("SGL_LBE")
    for t in json.load(open(a.census))["types"]:
        lab = t.get("label")
        if not lab or lab["kind"] not in ("block", "composite"): continue
        pad = 12 if lab["kind"] == "composite" else 4
        for box in t.get("boxes") or t["samples"]:
            q0, q1 = RF(box[0], box[1]), RF(box[2], box[3])
            rb = (min(q0[0], q1[0]) - pad, min(q0[1], q1[1]) - pad, max(q0[0], q1[0]) + pad, max(q0[1], q1[1]) + pad)
            cq = ((q0[0] + q1[0]) / 2, (q0[1] + q1[1]) / 2)
            if lab["block"] == "SGL_BOX" and any(d["kind"] == "sub" and math.dist(cq, d["pos"]) <= (d.get("r") or 10) + 3 for d in D.values()): continue   # part of the sub
            nbr = set(R.get("by_neighbor", []))                # drawn by the sheet beside this one (checked by G20)
            if any(d["id"] in nbr and any(rb[0] <= q[0] <= rb[2] and rb[1] <= q[1] <= rb[3] for q in [d[k] for k in ("pos", "circle") if d.get(k)]) for d in D.values()): continue
            # the devices the netlist read from this symbol, and what the drafter drew for them (wherever it put them)
            devs = [x for x in D.values() if any(rb[0] <= q[0] <= rb[2] and rb[1] <= q[1] <= rb[3]
                                                 for q in [x[k] for k in ("pos", "apex", "base", "land", "circle") if x.get(k)])]
            drawn = {b for x in devs for b in DB.get(x["id"], []) + DB.get((x.get("on") or "").split(".")[0], [])}   # an elbow its host pad draws
            for comp in [c.strip().split(" x")[0].strip() for c in lab["block"].split("+")]:
                if comp in SKIP: continue
                if not (ALIAS.get(comp, {comp}) & drawn):
                    err("D5 symbol not drawn", [round(v, 1) for v in ((rb[0] + rb[2]) / 2, (rb[1] + rb[3]) / 2)],
                        f"map shows {comp} ({t['id']} {lab['block']}) at ref {[round(v) for v in ((rb[0] + rb[2]) / 2, (rb[1] + rb[3]) / 2)]} but no device there was drawn with it")
    for d in D.values():                                               # D6
        if d["kind"] != "tie" or d["id"] in R.get("by_neighbor", []): continue
        want = TIEL.get(d.get("label") or "")
        if not want: err("D6 tie layer", d["id"], f"tie {d.get('label')}: no CIRCUIT layer known for it (sheet config)"); continue
        for pl in P:
            if pl["dev"] == d["id"] and pl["layer"] != want: err("D6 tie layer", d["id"], f"{d['id']} arrow on {pl['layer']}, want {want}")
        # one name block per arrow group: ties on one host with the same names share it (QC4 7)
        nb = d.get("name_block") or [d.get("label")]
        grp = [x["id"] for x in D.values() if x["kind"] == "tie" and (x.get("on") or "").split(".")[0] == (d.get("on") or "").split(".")[0]
               and (x.get("name_block") or [x.get("label")]) == nb]
        got = [t for t in R.get("texts", []) if t.get("dev") in grp]
        if [t["text"] for t in got] != nb:
            err("D6 tie name", d["id"], f"{d['id']} group {grp} name drawn {[t['text'] for t in got]}, want {nb} once")
        for t in got:
            if t["layer"] != want: err("D6 tie layer", d["id"], f"{d['id']} name '{t['text']}' on {t['layer']}, want {want}")
    cnt = collections.Counter(f["rule"] for f in F)
    print(f"draft check: {sum(f['level'] == 'ERROR' for f in F)} errors, {sum(f['level'] == 'WARN' for f in F)} warnings {dict(cnt)}")
    for f in F: print(f"  {f['level']:5} {f['rule']:24} {f['msg']}")
    if a.json: json.dump(F, open(a.json, "w"), indent=1)
    sys.exit(1 if any(f["level"] == "ERROR" for f in F) else 0)


if __name__ == "__main__":
    main()
