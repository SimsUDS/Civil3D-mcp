# Single line (SCE one-line diagrams)

Tools and the reference generator for drafting SCE single line diagrams in Civil 3D from circuit-map PDFs, built on the
Ash job (Royer page 1 + Lawrence page 10). Start with `docs/SKILL.md`.

| File | What it does |
| --- | --- |
| `extract_page.py` | Vector extraction of one PDF page inside the red cloud: conductors, poles, boxes, triangles, label clusters, streets |
| `symbol_census.py` + `symbol_dictionary.json` | Cluster every small vector symbol, group by shape signature, label with the block dictionary |
| `extract_symbols.py` | Fuse zig-zags, ground taps and chevrons with attachment points |
| `auto_inventory.py` | Device inventory of a page from its labels and vector symbols; drives `generator/page_part.py` |
| `glyph_reader.py` + `glyph_dict.json` | Reads the map's text (outlined letters) by matching each letter's shape; learn mode and review sheet |
| `layout_check.py` | Layout gate on a drawing query: overlaps, duplicates, vault walls, loose ends (exit 1 on issues) |
| `tile_check.py` | Tile the cloud, render PDF tiles and the matching drawing windows for review |
| `sweep_ends.py`, `sweep_sheet.py` | Loose cable ends in a drawing query, and a contact sheet of them |
| `road_check.py`, `road_overlay.py` | PDF street coverage vs drawn roads, and an overlay image of both |
| `generator/` | `build_royer_v6.py` (+ `lawrence_part.py`, `rr_center2.py`): writes a `civil3d_entity apply` job |
| `docs/rules.md` | Every rule in force, by topic, with source and guard |
| `docs/open-questions.md` | Contradictions and open points waiting on Kevin |
| `docs/history.md` | Generator-era logs (v1 to v23), not rules |
| `docs/block_conventions.md` | Block terminals, label offsets and layouts measured from the finished Ash drawing |

Job-specific reference data measured from the Ash drawing (`ash_pages.json`, `ash_vaults.json`,
`ash_registration.json`, `layout_accepted_ash.json`) lives with the job (`_analysis/ash_reference/`), not in this repo.

`C:\civ3dmcp\jobs\Singleline\singleline_tools` is a directory junction to this folder (2026-12-17): one copy of the code.

The generator reads job files under `C:\civ3dmcp\jobs\Singleline` (template handles, PDF, extracts) by absolute path.

```
python generator/build_royer_v6.py royer_job_vNN.json <fresh drawing query.json>
python sweep_ends.py <drawing query.json>
python road_check.py <drawing query.json>
```

## Netlist pipeline (2026-12)

`netlist/` drafts a sheet from the circuit map as a netlist (devices, terminals, cables) instead of condensing it, and
draws it only when every guard passes. Run `bash netlist/gate.sh <job config .sh>`: census, netlist, rule checks,
coverage, review sheet, draft job, what was drawn, drawn geometry (`check_geometry.py`, G1–G19) and the job's known
answers (`golden_test.py`). Shared drawing geometry (block footprints, terminals, attach points, arcs) is in
`netlist/geom.py`, used by both the drafter and the guards. See `netlist/README.md`. Paths to the job folder and its
block template are still fixed to `C:/civ3dmcp/jobs/Singleline`, as in `generator/`.
