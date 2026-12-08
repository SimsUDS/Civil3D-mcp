---
name: "sce-single-line-drafting"
description: "Draft SCE schematic single line (one-line) diagrams in Civil 3D from circuit-map PDFs: read the vector PDF inside the red cloud, place SGL_* blocks by copying template samples, route conductors onto exact block terminals, label everything like the finished Ash job, and lay roads 7 ft off the cable. Use when Kevin says single line, one-line, circuit map, SGL blocks, or names a circuit (Royer, Lawrence, Ash) to draw."
---

# SCE single line drafting (singleLineTemplate.dwg, Civil 3D)

Use when Kevin asks for a single line from an SCE circuit-map PDF. The finished `Ash\Ashsingleline.dwg` is the
reference for every look-and-feel question; the PDF is the reference for what exists and where. When the two disagree,
ask, or follow the rule below that settled it.

This file is the core. Read the reference files when their trigger fires:

| Trigger | Read |
| --- | --- |
| Every job, before drafting | `docs/drafting-rules.md` (all of Kevin's rules, with the reasons) |
| Placing or wiring any block (terminals, label offsets, vaults, ways, PMEs, BLF, capbanks) | `docs/block_conventions.md` |
| Changing the generator | `generator/` (reference implementation: Royer page 1 + Lawrence page 10) |

## Workflow

1. **Read the PDF as vectors.** `extract_page.py <pdf> <page> <out.json>` gives conductors, poles, boxes, triangles,
   label glyph clusters, street lines and the red cloud. Draw only what is inside the cloud.
   **Read the text with `glyph_reader.py`**, not by eye. The PDF has no text layer (every letter is an outline), but
   one font is used throughout, so the reader matches each letter's outline against `glyph_dict.json`:
   `glyph_reader.py <pdf> <page> <out.json> --dict glyph_dict.json [--to-ref ...] --review review.png`.
   It gives each line's text, centre, angle and height, and the review sheet shows the least certain lines with what
   was read, for a quick check by eye. Unknown shapes (a new sheet style): `--learn sheet.png [--learn-below 0.8]`,
   read each distinct shape ONCE, then `glyph_reader.py --label learn.json glyph_dict.json "<chars>"` (`~` skips).
   On Lawrence it matches 138 of the 141 labels read by eye; the 3 misses are grouping (two labels merged or split).
2. **Register extra pages** onto page 1 with a similarity transform seeded from two shared symbols (Lawrence p10 → p1:
   scale 0.853, no rotation). Map page points to drawing feet with `T(x, y) = ((x - 150) * 3, -(y - 290) * 3)` + origin.
3. **Identify small symbols.** `symbol_census.py --dict symbol_dictionary.json` labels every vector symbol type and lists
   unlabelled ones; `extract_symbols.py` finds fuse zig-zags, ground taps and chevrons with their attachment points.
4. **Generate the job** (`generator/build_royer_v6.py <job.json> <fresh query.json>`). It copies template samples
   (never inserts by name), places blocks from their measured terminals, routes cables onto them, then runs the final
   passes in order: RR, split at pole switches, equipment snap, end sweep, debris, pothead stubs, label relocation.
5. **Query the drawing immediately before every build** (`civil3d_entity query`, crossing window, limit 3000) and erase
   exactly what that query returned. A failed apply still commits its creates and copies.
6. **Diff conductors against the previous build** after any rule that removes or moves geometry, and explain every
   change. Never delete a cable on a guess.
7. **Apply** with `civil3d_entity apply` (approval bound to the job file hash). Dynamic angles must be exact radians.
8. **Check (gate):** `layout_check.py <query.json> [--window ...] [--png sheet.png]` on a fresh query after every
   apply, before showing Kevin anything. It flags text on text / cables / roads / blocks / vault walls, duplicate
   device labels, way cables leaving a vault anywhere but the floor, cables that leave a vault and come back, and
   loose ends. Fix what it lists (or say why an item is right, e.g. BS0184's T terminal points up). Then:
   **Other checks:**
   - `sweep_ends.py <query.json>`: every cable end on a terminal (Lawrence leaves only the 2 the sheet leaves open);
   - `road_check.py` / `road_overlay.py`: PDF streets drawn, replaced or missing; roads with no PDF street;
   - `tile_check.py`: PDF tiles vs drawing renders, reviewed by parallel agents for anything missing or different;
   - render each spot Kevin raised and compare it with the PDF and with Ash.

## New sheets: map-driven placement (2026-11-30, first tested on Richman, page 4)

`auto_inventory.py <pdf> <page> <extract.json> <text.json> <inventory.json> --to-ref ...` lists every device from
the map's own labels plus the vector symbols next to them: GS/OS -> switch box with way circles (ways = circles,
R beside the way numbers = RAG, red stroke off a way = tie, its red name the tie), V/M/X -> box on the line, P ->
transformer, PD/PS -> the 30-60 sided circle with the X (closed) or bar (open) on the nearest line, ##E -> pole or
the pothead it labels, red arrows -> ties, ring markers -> the "wN" linetypes. `generator/page_part.py` draws a
page from that inventory alone (no hand tables): dash pieces joined into runs, linetype from dashes / ticks / ring
markers, switches with their ways and vault box, boxes, pole switches with the PD/PS circle 15 ft below, potheads (no pole block with a
numbered pothead), ties, cable sizes and streets (skipping what another sheet already drew).
Register a new sheet with its title-block scale and the shared sub circle (Richman: 430/400 = 1.075).

Richman against Ash (blocks): boxes 10/10, PD circles 2/2, open switch 1/1, 2-way RAM 1/1, poles 1/6 (by design: no pole block at a numbered pothead), potheads 7/10,
3-way RAG 1/2, closed pole switches 1/2, tie arrows 3/7; fused taps, TAP, junction bar and cap not found yet.
Cables: 12 runs (Ash 15), linetypes UG3PH 5 / OH3PHwN 3 / OH1PHwN 2 (Ash 6 / 6 / 2 + UG1 1).
Still missing on Richman: the 7 ft road replacement and street-name placement rules (streets are drawn as the map
has them), railroads, fused taps (extract_symbols.py sizes are tuned to page 10), label collision handling for
stacked V#/GS# names, and the vault/line V-box duplicate label.

## Vaults: the shared builder

`generator/vault_builder.py` (`compose_vault`, `lower_way_legs`) is the one place a gear-switch vault is laid out,
from the 41 vaults of the finished Ash drawing (`ash_vaults.json`, kept with the job's reference data, not in the repo): the switch block draws its own way numbers
(no extra "1 2 3"); GS# left-aligned at block top + 1.5; box from 5 ft left of the block to 2.5 ft right, floor 3 ft
under the switch (32 ft with a tie, the arrow inside), roof block top + 6.5; V# 1.7 ft over the roof; tie names under
the floor; the vault's own box on a line above the switch is taken inside the vault; way cables turn under the
floor, nested; a way cable running to the vault's own box stays inside (the floor drops below it). Every page part
uses it; do not lay out a vault by hand.

## Stress test: ASH 4KV overview sheet (page 15), generic path only (2026-12-01)

`generator/build_page.py <job> <query> <page.json>` draws one sheet with the generic page part alone. Small-scale
sheets (page 15: scale bar 600 ft = 30.7 pt, symbols ~0.42x, every line a 0.12 hairline) need `--sym k`
(auto from the pole-circle size) in extract_page.py / auto_inventory.py. Result against Ash's ASH 4KV:
cables 342 runs / 37,100 ft vs 90 / 17,900; UG 297 vs 13; poles 9 vs 111; potheads 13 vs 19; boxes 4 vs 13;
labels 79 vs 232; transformers, taps, LBE, BLF, FI, PME none vs 30; layout check 449 issues (439 loose ends).
After the symbol-stroke filter (rings, PD/PS circles, X arms and box interiors kept out of the cables): 74 runs /
22,100 ft, linetypes UG 20 / OH1PHwN 20 / OH3PHwN 12 / OH1 14 / OH3PH 8, layout check 81 issues (78 loose ends).
Poles: every pole symbol the map draws (blue circled cross) gets SGL_PO_WD_JO_IN, snapped onto its cable within
12 ft, except within 15 ft of a pole switch (the switch stands alone there). Numbers go greedy-nearest within 35 ft,
skipping numbers a pothead or PD/PS owns; an unread number leaves the pole unlabelled. Page 15: 96 poles (Ash 111),
11 numbered, layout check 53 issues (50 loose ends, down from 78: poles now hold run ends).
Devices from the map's symbols (auto_inventory.py): a pad transformer is a box with the fuse zig-zag inside (one
stroke of 8+ short pieces) -> SGL_TRAN_DE, ELBOWS-ON when ">>" chevrons sit at the box, feed (0,6)/(0,4) on its
cable, rotation from the cable's last run; a filled black dot -> SGL_TRAN_BP with SGL_LBE at R(th)(4.2,-4.4), rot th
(37 Ash dots); FI number -> SGL_OH_FI tip at the number, leader to the line; unlabelled boxes / pads / dots are still
drawn. Device numbers accept the reader's "?" and look-alikes (B=8, O=0, S=5, I=1, Z=2). Bug fixed on the way: a
pad's zig-zag circles were read as switch ways (P5380415 and P5704449 had been drawn as 2-way gear switches), and
chevrons are now kept out of the cables. Page 15: 3 pads, 1 dot + elbow, 10 boxes, 1 FI; layout check 43 issues.
Capacitor banks (Kevin): the red kVAR box (equipment # above, structure # below) with a red letter on its leader is
SGL_CAPBANK, "Autometed/Switched/Fixed" from the letter: F = Fixed, A = Automatic, S = Switched (Ash 0036448 Fixed,
0120851 Automatic). Insertion (the "A" tick) 20 ft beside the line point nearest the letter, the map's up/down side
kept (max 16 ft), mirrored when the bank is right of the line; SingleLine leader to the line. Not yet: PMEs, BLFs, taps.
Traced text: page 15's labels are a different, stair-stepped outline of the font, so crisp-font prototypes scored
0.55-0.66 (X5735795's 3 read as "?"). Learn mode on the sheet + labelling each cluster by eye at full resolution (crop
the contact sheet; at its shrunk size the shapes can't be told apart) added 210 traced prototypes: page 15 fully read
120 -> 300 of 360 lines, pages 1 / 4 / 10 unchanged. Do this once per new traced sheet; skip (~) any shape you can't be
sure of rather than guess. Gap bridge: collinear pieces of a run join across up to 45 ft only when a cable-size label,
UG dots or a structure box sits in the gap (X5735795: the line breaks for "1/0 JCN"). Page 15 v8: 40 issues.
Check a learned dictionary against a known answer before trusting it: scoring page 15's numbers against Ash's
showed five traced prototypes (two 8s, two 6s, a 9) turning 0/3/6 into 8/9; dropping them gave 108 right / 5 wrong
/ 12 "?" (was 96 / 20 / 7). A "?" is better than a confident wrong digit. A pole number never ends in F (the
traced E reads as F): F -> E. Pole numbers: reach scales with the sheet (35 ft, up to 100 ft on k < 0.8 overviews)
and one best overall assignment (scipy linear_sum_assignment), not nearest-first; on a vertical run the number
goes beside the pole on the map's side. Page 15 v10: 80 pole numbers placed (86 of 90 numbers on the sheet match
Ash; 4 are one digit off), none crossing a cable.
Loose ends (page 15: 39 -> 6). Look at each one on the map first (crop sheet at full size), then fix the cause:
- Pole switch state on hairline sheets comes from the symbol, not short chains: X (two short strokes crossing near
  their middles) = SGL_SW_CL_POLE, "| |" or a single bar = SGL_SW_PO_OPEN (Ash: PD 0087/0083/PS 6367 closed, PD
  0008/0010/0021/0034 open). The switch sits where its X / bars cross a run, not on the run nearest the PD circle.
- The bars are symbol strokes: kept out of the cables (extract), and a straight piece crossing the switch square
  to its line is dropped.
- A run passing through a pothead is split at tip and tail; an end is never pulled onto a pothead its own run
  already reaches (that made PD 0034's hairpin).
- Dotted UG runs: the dots are zero-length strokes (extract "ugdots"); they and ring markers explain a gap.
- layout_check --clouds also accepts an end where the sheet's own run ends (an extract conductor ends there and
  nothing carries on within 60 ft ahead) and prints how many; confirm on the raw map, since an extract miss would
  look the same.
Primary meters and line fuses (Kevin): green "M" circle = SGL_PRI_MTR (template 70AB; Ash 4320785E: circle at
the block's right, the horizontal run ends at local (-7.95, 1.16), a run rising from below at (-19.45, -2.62),
STRUCTURE_NUM = its pole number, RCOC / FUSED left-aligned at (-10.8, -16.9 / -22.1)). An S-curve (two half-wave
strokes end to end) away from a meter = SGL_BLF on the line, turned with it, the run broken at +-5.4 ft. The wave
strokes are kept out of the cables.
Clean runs (Kevin: "really they must be clean"): Ash's CIRCUIT-1 averages 3.3 vertices a run and 88 ft a segment;
ours copied every wobble of the traced map (22.5 a run, 183 pieces under 3 ft). Each run is simplified as soon as
it is read, before anything snaps to it (Douglas-Peucker 2.5 ft, then pieces under 3 ft folded away), and branch
ends within 6 ft of a run go back onto it. Page 15: 1547 -> 225 run vertices, 3.6 a run, 131 ft a segment.
Hops (Kevin's reference polyline B1F at 28105, 17596 in the template drawing): a semicircle, bulge +-1, 5.33 ft
chord centred on the crossing, consecutive hops 1.33 ft apart, straight between; it bulges to the side the map's
arc does. HOP = 5.3333 in build_royer_v6.py (was 4.0), so the Royer / Lawrence sheets change too. The page part
draws a run through pl_hopped only when an extract hop sits on it (its vertex tidying would move other runs).
Left on page 15 (layout check 7): a few T-junctions, the meter's horizontal run end, the dotted gap at V5476300.
Weak points left: linetype from stroke coverage fails on hairline pieces;
no condensing of the layout.

## Core rules (details and reasons in docs/drafting-rules.md)

- Cables end exactly on block terminals. Under 2.5 ft off, slide the block onto the line; never add a small jog.
- Conduit never leaves a vault and re-enters it. Way cables leave the vault bottom and turn below it, nested.
- Gear-switch way and junction-leg cables are UG. Linetypes: solid OH3PH; dashed OH1 (OH1PHwN with ring markers);
  dash + ticks UG3PH, UG2PH for the 2-phase loop to 1-phase A/B pads. Split a chain where the pattern changes.
- Straight runs are single segments (UG dots must show). Hops are 4 ft bulges on the parallel conductor.
- Labels sit on top of their line, never upside down, clear of lines, blocks and other labels (CW 2.8 ft/char at 3.2).
- Structure boxes sit on their cable; box labels go on the side the PDF shows.
- Roads: whole PDF streets a cable follows become their own shape 7 ft off the cable, on the PDF street's side; the
  far edge line is dropped; cross streets are carried onto the road. Dedupe the PDF's doubled street strokes.
- Draw EXISTING only; Kevin owns sheet panels and circuit numbering beyond CIRCUIT-1.

## Known gaps (2026-11-30)

- Glyph reader: three sheets of the Ash PDF (the 2nd, 5th and 15th pages) draw small text as stair-stepped traced
  outlines, every copy slightly different, so exact shape matching fails there (5th page: 26 of 910 lines). Those need
  a looser second dictionary or image OCR. Elsewhere: an occasional E/F slip on rotated gray street names (NEWELL), and
  tightly kerned words losing their space (E BERKELEYAV). Check the review sheet.
- The generator (Lawrence part) takes label and street-name text from the reader (`_analysis/p10_text.json`):
  LTEXT / SN_GROUPS only say which map clusters become labels; letters, order and spaces come from the reader's
  letters inside each cluster (whole reader lines for street names), written in Ash form (AV -> AVE., a bare name
  takes the suffix the same street carries elsewhere on the sheet). Unread labels keep the by-eye text and are
  printed. Royer's page-1 labels are still hand-placed strings in build_royer_v6.py.

- A few cross streets on the Royer/Lawrence seam at E Orangethorpe still end on the old north edge line (x≈24900,
  x≈25385) and one short PDF stroke pair forms a V at x≈25260.
- Royer's S Lemon road follows Ash (west of the cable) although the PDF street is east.
- The generator has absolute paths to the Ash job; it is a reference implementation, not yet a general CLI.
