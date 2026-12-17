---
name: singleline
description: "Draft SCE schematic single line (one-line) diagrams in Civil 3D (singleLineTemplate.dwg): from circuit-map PDFs through the netlist pipeline (read the vector map inside the red cloud, build and check a netlist, draft SGL_* blocks and CIRCUIT-n cables, roads, gate), or from a TD's already-drafted single line PDF with planner redlines. Use whenever Kevin says single line, one-line, SGL, circuit map, netlist, gate, GeoView phasing, redline panels, or names a circuit or sheet to draw or fix (Ash, Lawrence, Royer, Richman, Putter...), even without saying skill."
---

# SCE single line drafting

## Where everything lives (one source each)

| What | Where |
| --- | --- |
| This procedure | this file (`C:\civ3dmcp\Civil3D-mcp\tools\singleline\docs\SKILL.md`) |
| Every rule in force, by topic | `rules.md`: read it in full before drafting or changing a tool |
| Measured block terminals, offsets, vault layout | `block_conventions.md`: read before placing or wiring any block |
| Pipeline stages, guard list (R, D, G, RD), override format | `../netlist/README.md` |
| Unsettled points, waiting on Kevin | `open-questions.md`: check before relying on a rule it names |
| Why things are the way they are; legacy generator | `history.md` (not rules; only for `generator/` work) |
| Job state (what is drawn where, last apply, next step) | session memory, one file per job |
| Job configs, overrides, known answers | `C:\civ3dmcp\jobs\Singleline\_analysis\netlist\<sheet>.cfg.sh`, `_overrides.json`, `_golden.json` |
| Tools | fork `tools/singleline`. `C:\civ3dmcp\jobs\Singleline\singleline_tools` is a link to it (since 2026-12-17), so edit either path: it is one copy. The tools run whatever branch the fork has checked out. |

Fork rules: commits and PRs go only to `SimsUDS/Civil3D-mcp`, base `main`, via `gh pr create --repo SimsUDS/Civil3D-mcp --base main`.
Never KevinLKs, never the `pull/new` link. Never save the drawing; Kevin saves.

## Pick the job type
- **Circuit-map job** (SCE circuit-map pages, red clouds): netlist pipeline below.
- **TD redline-panel job** (an already-drafted single line PDF, EXISTING/PROPOSED panels, red planner markups):
  per-job generator, rules.md §10. Example: `C:\civ3dmcp\jobs\Planning\UDS\TD2564437\singleline\build_td2564437.py`.

## Circuit-map workflow

1. **Set up.** Read `rules.md` and `open-questions.md`. CIRCUIT-1 is the job's named circuit; give the others
   any free number. Ask Kevin which sheets are drawn already (they become `NEIGHBOR`s). Copy the nearest sheet config (`royer.cfg.sh`) for the new sheet.
2. **Read the sheet** (stage 1): `glyph_reader.py` for text (background; check its review sheet, learn new shapes
   once), `extract_page.py` for vectors inside the cloud, `extract_symbols.py`, `auto_inventory.py`. Register an extra
   page onto the reference frame (`register_pages.py`) and record `TOREF` in the config.
3. **Gate** (stages 2–4): `bash singleline_tools/netlist/gate.sh _analysis/netlist/<sheet>.cfg.sh`. It builds the
   netlist, runs rule checks, coverage, the review sheet, the draft job, the draft and geometry guards and the known
   answers, and prints `GATE: PASS` or the findings. A redraw passes `ERASE=<own erase list>` (from `own_erase.py`).
4. **Fix findings by the learn-once loop** (below), never by editing the job or the drawing. Rerun the gate until it passes.
5. **Phasing.** Send Kevin the review sheet's "Check in GeoView" list. His answers go into `<sheet>_golden.json`.
6. **Apply.** `civil3d_request_approval` (civil3d_entity, apply, the job file), then `civil3d_entity apply`. Keep the
   `.result.json`: it is the sheet's erase list for the next redraw.
7. **Roads.** Run the sheet's roads script (`_analysis/roads/<sheet>_roads.sh`), which must show 0 RD errors, and
   apply its job. Then gate again (labels move off roads), then roads again if cables moved.
8. **Check what was drawn.** Re-query the area, render each area and every spot Kevin raised, and compare with the map
   and Ash. Hand the finished area to the `singleline-qc-reviewer` agent. Its findings go through the learn-once loop.
9. **Compare with the human drawing** where one exists (Ash, Various). Re-query the drawing, then
   `python singleline_tools/netlist/compare_human.py --ours <query> --own <sheet>_job.result.json,<sheet>_roads_job.result.json
   --human <human query> --circuit CIRCUIT-n --sheet <sheet> --triage _analysis/netlist/<sheet>_human_triage.json
   --out _analysis/netlist/<sheet>_human --png --text _analysis/all/p<n>_text.json --atlas "_analysis/all/p*_text.json"`
   (p<n> = the sheet's map page, 1-based: Lawrence p10, Ash 4KV p15, Royer p1). It scores the sheet and lists every difference with a key, and the
   PNG overlays ours (blue) on the human's (orange) with numbered items. Kevin marks each key human / ours / neither in
   the triage file. Every "human" verdict goes through the learn-once loop. Rerun after fixes; the score should rise.
10. **Regression.** After ANY tool change: `bash singleline_tools/netlist/regress.sh <scratch dir> law ash royer`.
   Explain every change it prints before applying anything.
11. **PROPOSED copy.** When EXISTING is finished, copy it to empty space east of it (rules.md §1). Adjust the copy
    only if the job has a proposed sketch.
12. **Report** to Kevin: what was drawn and where, gate and QC results, the GeoView list, open questions touched.
    Update the job's memory file.

## Learn once: what to do with every correction

When Kevin (or QC) corrects something, first decide which of these it is. If you can't tell, ask him "rule or one-off?"

| Kind | Goes to | Then |
| --- | --- | --- |
| **Checkable** (distances, terminals, overlaps, what exists) | a known answer in `<sheet>_golden.json` **first**, then the rule/detector/dictionary (`build_netlist.py`, `detectors.py`, `blocks.py`, `symbol_dictionary.json`, `geom.py`) and a guard if none caught it | gate, regress |
| **Judgment** (look and feel, which linetype, Ash vs map) | `rules.md`, in its topic section, **replacing** any rule it supersedes; source + date | if it contradicts an open question, settle and delete the question |
| **Reading error on one sheet** (misread number, stroke that is a symbol) | that sheet's `_overrides.json`, with a reason | gate |
| **Compare-to-human verdict** (a key from `compare_human.py`) | the sheet's `_human_triage.json` (human / ours / neither + note); a "human" verdict then goes through the matching row above | rerun the compare |
| **Job progress** (what is drawn, next step) | the job's memory file | |

Never write a rule in two places. Never leave a superseded rule in place with a newer one below it. A
contradiction you find but can't settle goes in `open-questions.md`. Commit rule and tool changes to the fork
(after Kevin's OK) so the next session has them.

## Core rules (the full set is in rules.md)
- Kevin's rules beat Ash; the map decides what exists and connects; phase counts the PDF can't prove go to GeoView.
- Only the netlist decides connectivity. Never delete a cable on a guess. No symbol without map evidence.
- Map geometry, no condensing until Kevin says (it comes late). Keep the map's headings; arcs where the map rounds; no jogs under 2.5 ft.
- Cables end exactly on block terminals. Vault cables leave the floor straight down, nested, never re-enter.
- Every crossing gets a 5.33 ft hop. Every map text is drawn once, clear of lines, on its own span, never upside down.
- Copy template samples, never insert by name. Exact radians. Erase only your own last apply. Never save.
