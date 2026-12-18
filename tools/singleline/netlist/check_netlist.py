"""Checks on a netlist: Kevin's connectivity and linetype rules as tests, not prose.

    python check_netlist.py <netlist.json> [--json out.json]

Exit code 1 when any ERROR is found. Each finding names the rule it breaks, so a fix goes to the right stage:
    READ   - the reader / netlist builder got the map wrong (fix the rule, or add a per-job override)
    MAP    - the map itself is ambiguous; a person decides (override)
Layout and drafting have their own checks; nothing here depends on drawing coordinates.
"""
import json, sys, re, collections, argparse

POWERED_KINDS = {"transformer", "pothead", "box", "gear_switch", "pme", "bs_switch"}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("net"); ap.add_argument("--json"); ap.add_argument("--golden")
    a = ap.parse_args()
    N = json.load(open(a.net)); D, E = N["devices"], N["edges"]
    if a.golden:                                           # an answer someone already confirmed needs no new question
        N["golden_edges"] = [sorted(f["edge"]) for f in json.load(open(a.golden))["facts"] if "edge" in f]
    F = []
    def add(level, rule, where, msg): F.append({"level": level, "rule": rule, "where": where, "msg": msg})

    dev_of = lambda n: n.split(".")[0] if "." in n else None
    deg = collections.Counter(); term_use = collections.defaultdict(list)
    for e in E:
        for n in (e["a"], e["b"]):
            if dev_of(n): deg[dev_of(n)] += 1; term_use[n].append(e["id"])

    # R1 every cable end lands on something (a person may accept a map dead-end, with a reason, in the overrides)
    acc = N.get("overrides", {}).get("accept_open", {})
    for e in E:
        for n in (e["a"], e["b"]):
            if "." not in n and n.startswith("D"): add("INFO", "R1 dead end on a ring pole", e["id"], f"{n}: the run stops on a ring pole")
            if "." not in n and n.startswith("O"):
                if n in acc: add("INFO", "R1 open end (accepted)", e["id"], f"{n}: {acc[n]}")
                else: add("ERROR", "R1 open end", e["id"], f"cable {e['id']} ({e['linetype']}, {e['len_ft']} ft) end {n} touches nothing")
    # R11 one map run keeps one overhead linetype where two of its pieces meet and the map's stroke does not change
    # (QC Ash 1: rings counted per piece flipped OH3PH / OH3PHwN along one run)
    at_n = collections.defaultdict(list)
    for e in E:
        for n in (e["a"], e["b"]): at_n[n].append(e)
    for n, es in at_n.items():
        if len(es) != 2: continue
        x, y = es
        if x.get("run") is None or x.get("run") != y.get("run") or "OH" not in x["linetype"] or "OH" not in y["linetype"]: continue
        if x["linetype"] != y["linetype"] and x.get("pattern") == y.get("pattern"):
            add("ERROR", "R11 linetype flips on one run", n, f"{x['id']} {x['linetype']} / {y['id']} {y['linetype']} meet at {n} on one map run")
    # R12 an overhead piece's linetype agrees with its own map stroke (QC Ash 2: solid ringed pieces drawn OH1PHwN, a
    # dashed ringed 2.4KV SL drop drawn OH3PHwN): solid -> a 3-phase type unless a phase label or the 1-phase feed
    # above it says fewer; dashed (or ticked) with rings -> OH1PHwN
    for e in E:
        lt = e["linetype"]
        if "OH" not in lt or e.get("stub") or any(w.startswith("override") for w in e.get("why", [])): continue
        why = " ".join(e.get("why", []))
        if e.get("pattern") == "solid" and "1PH" in lt and "phase label" not in why and "downstream of 1-phase" not in why:
            add("ERROR", "R12 linetype vs stroke", e["id"], f"{e['id']} reads solid on the map but is {lt}")
        if e.get("pattern") in ("dashed", "ug") and (e.get("rings") or 0) >= 2 and lt != "SGL-OH1PHwN" and "phase label" not in why:
            add("ERROR", "R12 linetype vs stroke", e["id"], f"{e['id']} reads dashed with rings on the map but is {lt}")
    # R2 a cable never runs from a terminal back to the same terminal / device
    for e in E:
        if dev_of(e["a"]) and dev_of(e["a"]) == dev_of(e["b"]) and D.get(dev_of(e["a"]), {}).get("kind") not in ("box",):
            add("ERROR", "R2 fold-back", e["id"], f"cable {e['id']} runs from {e['a']} to {e['b']} (same device)")
    # R3 one cable per switch way / junction leg / PME way
    for n, ids in term_use.items():
        if ".way" in n and len(ids) > 1: add("ERROR", "R3 shared way", n, f"{n} carries {len(ids)} cables: {', '.join(ids)}")
    # R4 equipment that should be connected is connected
    for d in D.values():
        if d["kind"] in POWERED_KINDS and deg[d["id"]] == 0 and not d.get("pass_through"):   # a box cables only pass through (Roma X5303504)
            add("ERROR", "R4 unconnected device", d["id"], f"{d['kind']} {d['id']} has no cable")
    # R5 a pothead joins OH on one side and UG on the other
    for d in D.values():
        if d["kind"] != "pothead": continue
        lts = [e["linetype"] for e in E if dev_of(e["a"]) == d["id"] or dev_of(e["b"]) == d["id"]]
        if lts and not (any("UG" in l for l in lts) and any("OH" in l for l in lts)):
            add("WARN", "R5 pothead sides", d["id"], f"pothead {d['id']} cables {lts}: expected one OH and one UG")
    # R6 linetype agrees with the printed labels
    for e in E:
        sizes = [l["text"] for l in e.get("labels", []) if l["kind"] == "size"]
        phases = [l["text"] for l in e.get("labels", []) if l["kind"] == "phase"]
        if any(re.search(r"JCN|CLP", s) for s in sizes) and "UG" not in e["linetype"]:
            add("ERROR", "R6 UG size on OH", e["id"], f"{e['id']} labelled {sizes} but drawn {e['linetype']}")
        if phases and "3PH" in e["linetype"] and max(len(re.sub(r"[ØO0]", "", p)) for p in phases) < 3:
            add("ERROR", "R6 phase label", e["id"], f"{e['id']} labelled {phases} but drawn {e['linetype']}")
        if (".way" in e["a"] or ".way" in e["b"]) and "UG" not in e["linetype"]:
            add("ERROR", "R6 way cable OH", e["id"], f"{e['id']} leaves a switch way but is {e['linetype']}")
    # R7 every piece of network reaches a source: the sub, a tie, or the sheet edge
    adj = collections.defaultdict(set)
    def node(n): return dev_of(n) or n
    for x, y in N.get("bonds", []): adj[x].add(y); adj[y].add(x)
    for e in E:
        x, y = node(e["a"]), node(e["b"]); adj[x].add(y); adj[y].add(x)
    sources = {d["id"] for d in D.values() if d["kind"] in ("sub", "tie")} | {n for n in adj if "." not in n and n.startswith("E")}
    seen, comps = set(), []
    for n in adj:
        if n in seen: continue
        st, comp = [n], set()
        while st:
            x = st.pop()
            if x in comp: continue
            comp.add(x); st.extend(adj[x] - comp)
        seen |= comp; comps.append(comp)
    for comp in comps:
        if not any(node(e["a"]) in comp for e in E): continue
        if not comp & sources:
            eids = [e["id"] for e in E if node(e["a"]) in comp]
            add("ERROR", "R7 island", ",".join(sorted(comp))[:60], f"{len(eids)} cables reach no sub, tie or sheet edge: {', '.join(eids[:12])}")
    # R8 labels: unread glyphs, unnumbered poles, nameless ties
    for d in D.values():
        if d.get("label") and "?" in d["label"]: add("WARN", "R8 unread label", d["id"], f"{d['id']} label has unread letters")
        if d["kind"] == "pole" and not d.get("label") and deg[d["id"]] == 0 and d.get("on_run") is None:
            add("WARN", "R8 stray pole", d["id"], f"pole symbol {d['id']} is on no cable")
        if d["kind"] == "tie" and not d.get("label"): add("WARN", "R8 tie name", d["id"], "tie arrow with no name read")

    # R9 linetype consistency: pothead apex UG / base OH, phase never rises downstream, stroke vs final linetype
    for d in D.values():
        if d["kind"] != "pothead": continue
        for e in E:
            for n in (e["a"], e["b"]):
                if n == f"{d['id']}.apex" and "UG" not in e["linetype"] and not (e["a"].endswith(".base") or e["b"].endswith(".base")):
                    add("ERROR", "R9 pothead apex OH", e["id"], f"{e['id']} on {n} is {e['linetype']}")
                if n == f"{d['id']}.base" and "OH" not in e["linetype"]:
                    add("ERROR", "R9 pothead base UG", e["id"], f"{e['id']} on {n} is {e['linetype']}")
    for e in E:
        pat = e.get("pattern")
        if pat == "dashed" and e["linetype"] in ("SGL-OH3PH", "SGL-OH3PHwN"):
            add("WARN", "R9 dashed drawn 3PH", e["id"], f"{e['id']} reads dashed on the map but is {e['linetype']}")
        if pat == "ug" and "OH" in e["linetype"]:
            add("WARN", "R9 UG stroke drawn OH", e["id"], f"{e['id']} reads UG (ticks) on the map but is {e['linetype']} ({'; '.join(e.get('why', [])[-2:])})")
        if pat == "solid" and "UG" in e["linetype"] and e["len_ft"] > 60 and not any("JCN" in w or "switch" in w or "apex" in w or "PME" in w for w in e.get("why", [])):
            add("WARN", "R9 solid drawn UG", e["id"], f"{e['id']} reads solid on the map but is {e['linetype']}")
    # R10 symbol census: every small map symbol is represented by a device that is attached to something
    for d in D.values():
        if d["kind"] in ("fuse", "tap_tran", "elbow") and not d.get("on"):
            add("WARN", "R10 symbol unattached", d["id"], f"{d['kind']} symbol at {[round(v, 1) for v in d['pos']]} touches nothing")
        if d["kind"] == "capbank" and not d.get("on"):
            add("ERROR", "R10 capbank lead", d["id"], f"capbank {d['id']} lead lands on nothing")
    for n in N.get("unplaced_labels", []):
        add("WARN", "R10 label with no symbol", n, f"{n} printed on the map, no symbol found for it")
    for n in N.get("notes", []):
        if "no pole symbol within reach" in n: add("WARN", "R10 pole number unplaced", n.split()[2].rstrip(":"), n)
        if "tie arrow on nothing" in n: add("ERROR", "R10 tie unattached", n.split()[0], n)

    # R13 the PDF did not decide it: a person checks these in GeoView (the circuit viewer), then a known answer records it
    gp = N.get("golden_edges") or []
    for e in E:
        if e.get("verify"):
            ends = sorted(x.split(".")[0] for x in (e["a"], e["b"]))
            if ends not in gp: add("WARN", "R13 verify in GeoView", e["id"], f"{e['id']} {e['a']} -> {e['b']} ({e['linetype']}): {e['verify']}")
    cnt = collections.Counter(f["level"] for f in F)
    rules = collections.Counter(f["rule"] for f in F)
    print(f"{N['sheet']}: {len(E)} cables, {len(D)} devices, {len(comps)} connected pieces; "
          f"{cnt['ERROR']} errors, {cnt['WARN']} warnings")
    for r, n in sorted(rules.items()): print(f"  {r}: {n}")
    for f in F:
        if f["level"] != "INFO": print(f"  {f['level']:5} {f['rule']:22} {f['msg']}")
    if a.json: json.dump(F, open(a.json, "w"), indent=1)
    sys.exit(1 if cnt["ERROR"] else 0)


if __name__ == "__main__":
    main()
