# Single line history (not rules)

Read this only when you're changing the legacy generator (`generator/`), or you need to know why something was done.
Current rules are in `rules.md`; nothing here overrides them. Collected on 2026-12-17 from the old SKILL.md, the old
drafting-rules.md, the session memory and HANDOFF.md, unedited.

Timeline:
- 2026-11-24/25: first rules, Royer p1 + Lawrence p10 generator (`build_royer_v6.py`, `lawrence_part.py`).
- 2026-11-30 to 12-04: map-driven page part, all 16 Ash sheets, builds v1 to v23, fresh redraw benchmark (57 min).
- 2026-12-07: progress plateaued. Restructured to the netlist pipeline (`netlist/`), no condensing, guards.
- 2026-12-09: Ash 4KV drawn beside Lawrence (shared ground). 2026-12-14: TD2564437 redline panels. 2026-12-15: Royer.

## A. Old SKILL.md sections (generator era)

### New sheets: map-driven placement (2026-11-30, first tested on Richman, page 4)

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

### Vaults: the shared builder

`generator/vault_builder.py` (`compose_vault`, `lower_way_legs`) is the one place a gear-switch vault is laid out,
from the 41 vaults of the finished Ash drawing (`ash_vaults.json`, kept with the job's reference data, not in the repo): the switch block draws its own way numbers
(no extra "1 2 3"); GS# left-aligned at block top + 1.5; box from 5 ft left of the block to 2.5 ft right, floor 3 ft
under the switch (32 ft with a tie, the arrow inside), roof block top + 6.5; V# 1.7 ft over the roof; tie names under
the floor; the vault's own box on a line above the switch is taken inside the vault; way cables turn under the
floor, nested; a way cable running to the vault's own box stays inside (the floor drops below it). Every page part
uses it; do not lay out a vault by hand.

### Stress test: ASH 4KV overview sheet (page 15), generic path only (2026-12-01)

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


## B. All-sheets redraw log (v1 to v23, fresh redraw)

Kevin asked (2026-12-01) to redraw EVERY sheet of the Ash PDF in singleLineTemplate.dwg, comparing to the pasted
human single line (Ash, at x 33442-40114, y 13374-16631; not gospel, Kevin's rules win) and to review every finished
area with the singleline-qc-reviewer agent (~/.claude/agents, Opus). Paused by Kevin at the step below.

**Why:** fixes kept regressing because sheets went through different code; now one generic path + a grader.

**How to apply (resume):**
- Pipeline (all in C:\civ3dmcp\jobs\Singleline): glyph reads `_analysis/all/p{n}_text_page.json` (done) ->
  `singleline_tools/register_pages.py` placement `_analysis/all/registration.json` (done; page 2 fitted to page 3 by
  shared numbers, page 15 by shared numbers at bar scale 1407, page 5 index unreadable text) ->
  `prep_pages.py` (extract/inventory/pages.json, done) -> `RoyerTest/build_all.py` with env SL_ORIGIN=4600,14900.
- Drawing state: all_job_v1 (every sheet, before "own green circuit only") is APPLIED; query in RoyerTest/all_v1.json.
  all_job_v2 (own circuit only) was building in the background when Kevin paused; always rebuild it on resume (a
  killed run may leave a partial file), re-query the drawing first: `SL_ORIGIN=4600,14900 python build_all.py all_job_v2.json all_v1.json ../_analysis/all/pages.json`.
- Then grade: `python singleline_tools/grade_vs_ash.py _analysis/all/ash_index.json <query>`; launch 6 reviewers in
  parallel (ASH 4KV; Putter 5-9; Lawrence 10; Roma 2-3; Richman/Royer/Berlin/Hunt 4,1,14,11; Raybestos/Complex/
  Harvard 16,13,12) and fix what they find in the shared code only.
- Open items from the first review: condense layout; cable sizes with "/" not read on traced sheets; pothead label
  placement; some pole-number/pothead assignments; FI mirror; v1 had duplicate switches/poles (fixed by own-circuit rule).
- Drawing is unsaved; never save without Kevin's OK. Fork branch singleline-skill, PR SimsUDS/Civil3D-mcp#15.

- 2026-12-02: v3 applied (RoyerTest/all_v3.json query). Lessons: colour does NOT tell a sheet's own circuit (Roma's
  sheet draws Roma black); draw every run in the cloud like Ash, clip each sheet to earlier same-circuit clouds,
  de-dup devices by number; only the Putter index (page 5) uses green + joined-black. Six reviewers run on v3;
  their findings go into the shared code next.
- 2026-12-02 later: v4 applied (query RoyerTest/all_v4.json; drawing now spans x -7980..6468). Six reviewer reports
  folded in. Still open: condensing; TAP / TRAN_FUSED / CAP / LBE / 1-phase A/B pads / TRAN_PM / RSR symbol pass;
  phase labels (AO/BO/CO glyphs); tie arrows on the tie circuit's layer everywhere; continuation arrows "TO ... & LOAD";
  Putter still 250 runs vs Ash 162; ASH 4KV hops 59 vs 24 (geographic overlap with other circuits).
- v5 applied (query RoyerTest/all_v5.json): +118 phase labels, TRAN_FUSED 12/14, LBE 34/61. Next by Ash block deficit:
  TAP 0/12, CAP 0/12, 1-phase A/B pads (1PH_2SW_NF_LPM 0/7, DEDF 0/6, TRAN_PM_SW_FUSED 0/4), SW_5W_RAM 0/5, arrows
  7/41 (continuation "TO ... & LOAD"), too many potheads (105/74) and poles (448/349, mostly Putter), then condensing.
- v7 applied (query RoyerTest/all_v7.json; drawing x -1057..6468): poles 343/349, PH 72/74, TRAN_DE 46/48, TRAN_BP
  36/37, BLF 16/15, capbanks 9/9, A/B pads 12. Putter index (page 5) is left out (overview of a circuit with detail
  sheets). Next: TAP 0/12, CAP 0/12 (ground marks at ways), LBE 32/61, arrows 19/41, then condensing.
- v8 applied (query RoyerTest/all_v8.json): TAP 5/12 (slash across a branch; TAP block came with the Ash paste, inserted
  by name, scale 40), SGL_CAP 3/12 (ground bar under a way; JBAR legs added after v8). Remaining big item: condensing.
- v10 applied (query RoyerTest/all_v10.json): whole-picture condense (Kevin 2026-12-02: circuits stay together, they
  share vaults; shrink the whole drawing). Per-axis squeeze of bands with no block/box/hop, default keep 6 ft + 15 %,
  margin 2 ft (SL_CONDENSE_ARGS). Drawing 7061x2969 -> 5212x2609; CIRCUIT-1 4520x1305 -> 4196x1232 (Ash 3445x915).
  Joins unchanged (loose ends 162). Global squeeze is limited by poles of overlapping circuits filling the bands.
- 2026-12-02/03: two Opus reviewers on v10 (devices vs Ash; condense side effects). Kevin chose reader fixes first.
  Done in the reader/generator (not yet applied to the drawing; v11 job RoyerTest/all_job_v11.json, rebuild if partial):
  wide 4/5-way gear switch boxes (<45K) kept; box-less junction bars (J496/J573/J500...); side labels name their box;
  boxes drawn as 4-5 lines; label-only P# retried with any free box; BS = circle switches (SW_3W LTR/RTL-UP,
  BURD_SW_FUSED with fuse curve, V# stacked = SGL_BOX vault); A/B pads typed (fuse curl = TRAN_PM_SW_FUSED, W without
  drop dot = 1PH_2SW_NF_LPM, else DEDF); PME_01 (deep 2-way box) vs PME_05 (thin); ties snapped to known names +
  substation line, dropped ties drawn at nearest run end; LBEs at map chevrons after the sweep; taps window 6.5K;
  FD# = fused pothead; traced reads fixed only from a crisp sheet at the same spot. Backup of v10 inputs in
  _analysis/all_v10bak. Still open: condense fixes (diagonal wobble, label owners, real block extents, lost hop),
  redundant ties between drawn circuits, p15 misreads with no crisp sheet, SIG_CRI/PO_NA_SW/RSR/FERRO readers.
- 2026-12-03: v11, v12, v13 applied (query RoyerTest/all_v13.json; fork commits 735afbd, 245dc45, 4640eb6). v13: 625
  devices matched to Ash, layout 162 issues (loose ends 102, vault-exit 2). Blade states from the map (slanted = open)
  match Ash on every gear switch; redundant ties dropped where the tie circuit's sheet covers the spot; junction bars
  in their switch's vault carry their cables. Apply lesson: dynamic values must be exact (math.pi, not 3.1416), a
  failed apply leaves creates/copies -> re-query whole drawing, rebuild with full erase list.
  Open (reviewer v12): GS0136/0137 one V5770309 box; BS4066 over GS4801 vault; cable through GS4800 vault; GS4588
  way ends 0.5 ft off; GS4856 way-1 zigzag / GS2812 hop slants / BS3970 R bump (traced arcs -> hops); GS2819 / GS2979
  fuses on ways; A/B FUSED2 + mirrored LPM; TRAN_PM for horizontal 3-phase pads; BS6094 SGL_TRAN + kVA text;
  FD07534 text; PME_05 r270; then the condense clean-up list.
- 2026-12-03 later: v14, v15 applied (query RoyerTest/all_v15.json; commits 7fd5b2f, a later v15 commit). Layout 162
  issues (loose ends 102, vault-exit 4), 623 devices matched, block mismatches 92 (was 103). Added TRAN_PM, FUSED2 /
  mirrored LPM, fuses on ways, shared V# vaults, cross-sheet switch cable matching (SW_TERMS). Still open: V5092205
  vault-exit + GS2898 fuse on way 1 corner, BS4066 over GS4801, cable through GS4800 vault, J573 0.6 ft off its legs,
  J496 leg-3 LBE/TRAN stub, P5303508 LPM, traced-arc hops (GS4856, GS2812, BS3970), condense clean-up list.
- 2026-12-03 v16 applied (query RoyerTest/all_v16.json; fork commit 10675fa). Vault-exit 4 -> 1, block mismatches
  92 -> 88, loose ends 102, layout 160. Fixed: BS4066 off GS4801 vault, BS T/L/R terminals (circle edge), snapped ends
  kept with a dogleg, J496 legs + leg-3 tap, V5092205 partner legs under shared floor, J573 fuse on leg 2, cables
  routed round vaults they pass (8), short UG zig-zags squared (63), A/B drop dot off the A-B line. v15 analysis
  backup _analysis/all_v15bak. Open: J573 bar 0.6 ft off its legs and GS0136 3.5 ft only in the FULL build (exact in
  one-page builds, with or without condense: find this shared cause); squaring left 16 more <3 ft pieces (skip tiny
  offsets?); GS2812 tangle (map hops not read); remaining vault-exit at (2232, 14773); condense clean-up list.
- 2026-12-03 end of day: v17 APPLIED (query RoyerTest/all_v17.json; not committed yet). v17 = v16 minus the UG
  squaring pass (rolled back: fold-backs/overlaps), detours only round gear vaults over the roof (+12 ft), BS cables
  only via T/L/R edge snap (BURD feed side only), fuse-follows-way by way column (WAY_COLS), shared-vault links kept
  inside. v17: blocks differing 86, vault-exit 1, loose 102, backtracks 42 / overlaps 3 (reviewer scan:
  scratchpad rev16/scan.py, may be wiped). Built but NOT applied: RoyerTest/all_job_v17b.json (BS ground SGL_TRAN not a
  terminal in _terms; TRAN_FUSED under a way column not snapped). Resume: check v17b log, apply only on top of
  all_v17 state (re-query first if the drawing was reopened), verify BS4066/C7 run + GS4801 way-1 fuse, commit v17.
  Drawing still unsaved (Kevin decides). Kevin was told the recurring causes: proximity-guessed connections (fix:
  carry end->device/way links from the reader), loose ends flat at 102, full-build-only shifts (GS0136, J573),
  overlapping-sheet registration, unread hops. Proposed next: a build gate (scan + layout_check vs previous + fixed
  hard-spot renders), then explicit connectivity. Awaiting his OK.
- 2026-12-04: v18 APPLIED (query RoyerTest/all_v18.json; fork commit 92a945d). New build gate
  singleline_tools/gate.py: `gate.py --job <new job> <its base query> <prev job> <its base query>` models both jobs
  (model-vs-model so estimate errors cancel) and fails if any count rises; renders hard spots old|new. Run it before
  every apply. v18 vs v15: block mismatches 92 -> 85, vault exits 4 -> 2, loose 102. Open: C7 OH end loose in GS4801
  vault (pothead 1748173E missing), 1748173E/1748175E label overlap, V5092205 350 CLP fold-back, then the agreed
  bigger fix: carry cable-end -> device/way links from the reader instead of proximity guesses in later passes.
- 2026-12-04: v19 APPLIED (query RoyerTest/all_v19.json; fork commit 444aa2d). Fixed the three v18 items: pothead
  direction from its triangle + follows its way column (GS4801/1748173E correct, rot 90 under way 2), loose OH end ->
  free pothead tail or another OH run's corner pole (page 16's C7 spur), SAT label overlap (1748173E/175E), fold-back
  trim. Gate vs v18 (drawing): layout 162 -> 155, text-text 7 -> 3, vault-exit 2 -> 1, loose 102 -> 100, fold-backs
  42 -> 31; block mismatches 85 -> 86 overridden (1226160E label moved off a street name; matched by distance to a box).
  Open: pages 1 and 16 both draw the S Lemon St OH trunk ~3 ft apart (duplicate, gate doesn't count it); P5303508
  tangle at (2724, 14647); then the agreed connectivity fix (reader carries cable-end -> device/way links).
  Debug harness: scratchpad dbg/build_trace.py + trace_hook.py (prints state after each final pass, subset pages).
- 2026-12-04: v20 APPLIED (query RoyerTest/all_v20.json; fork commit b2721ed). Cable-end links: page_part records
  META[ci]["lk"] right after cleaning (way/tip/tail/box/tran/pole/sub/run/free), kept through splits, carried as
  polyline "_lk" (stripped before the job is written); blocks record their device in DEV_OF via CUR_DEV set at the
  top of each device loop (reset to None in non-device loops - a leak tagged BLFs as SUB once). sweep_ends: strict
  only for way/switch/tran/pole/sub/run links; free ends strict cost +19 loose (tried, reverted). Effect so far small
  (9 moves refused; P5557947 feeders now on the sub). 175 of 248 sweep-time loose ends are "free" on the map. Next
  for links: use them upstream (switch way assignment `prs`, BS T/L/R, fuse leads), and in oh_ends_to_potheads.
- 2026-12-04: switch ways paired from links (fork f4bf35c): way link only when the end is within 0.3 x way spacing of
  a way column, else kind "switch" (GS2812 tangle end sat between ways 1 and 2 and stole way 2). Build v21 identical
  to v20 (not applied; drawing = v20, query all_v20.json). Links now agree with every way; the remaining open items
  are geometry (S Lemon trunk drawn twice by p1/p16 ~3 ft apart; GS2812 / P5303508 tangles from unread hops).
- 2026-12-04: v22 APPLIED (query RoyerTest/all_v22.json; fork commit after f4bf35c). Shared routes: Ash draws two
  circuits on one route exactly 7.0 ft apart (measured: 16,000 ft at 7.0). page_part _dedup_runs: later sheet's run
  within 6.5 ft / 15 deg for >= 30 ft of an earlier sheet's run -> other circuit: offset to 7 ft (one side per run,
  square steps); same circuit: dropped and joined. NOT deletion across circuits (Hunt/Richman, Royer/Raybestos are
  both in Ash). trim_foldbacks now also drops B when A lies on B-C. Pole numbers pair with map pole positions
  (POLES_MAP). Open: 1000 JCN / 2286252E label overlap at (2679, 13694); GS2812 / P5303508 hop tangles.
- 2026-12-04: v23 APPLIED (query RoyerTest/all_v23.json; fork 0d7c73d). Hop tangles: page_part before cleaning drops
  jitter (<1 unit), joins arcs split between two runs (GS2812) and straightens multi-cable arcs (>=140 deg, chord >= 6
  map units; small single hops left alone - GS4801's sub hop sits on the pothead tip), cuts symbol loops (area, nothing
  attached). _global_hops strips and re-derives all hops; adjacent crossings -> one wide hop, bulge 4/chord (Ash);
  hops absorb < 3 ft corner slivers. Gate vs v22: pieces < 3 ft 43 -> 20. P5303508's issues are reader ones (run read
  OH1 not UG2PH; P5303505/P5303510/X5303504 not read), not hops. Still open: 1000 JCN / 2286252E label overlap.
- 2026-12-04 HALT (Kevin: next he wants a fresh redraw of the whole project from the established rules, to measure
  accuracy and time as if new). Drawing = v23 (query RoyerTest/all_v23.json, unsaved unless Kevin saved). Generator in
  the fork = v23 rules + cloud sidecar (fork 6001db0). v23 baseline for comparison: layout 148 (loose-end 99 raw,
  ~43 real with --clouds-dwg), devices matched 625 (drawing) / 550 (model), Ash block mismatches 81, rotation 79,
  fold-backs 23, overlaps 3, pieces < 3 ft 20. Reviewer pass on v23: _analysis/review_v23/summary.md (10 themes).
  Set aside, NOT in the fork: RoyerTest/wip_v24_same_circuit/ (same-circuit joins/snaps via DEV_LY; per-circuit
  potheads made 5 duplicates; +7 loose ends incl. sheet seams - needs a seam-aware rule before use).
  Fresh-redraw recipe: (1) python singleline_tools/prep_pages.py "<PDF>" _analysis/all/registration.json <work dir>
  <pages.json> (~47 s; a truly new project also needs register_pages.py for the registration); (2) query the open
  drawing (two windows, merge by handle) as the base; (3) cd RoyerTest; SL_ORIGIN=4600,14900 python -u build_all.py
  <job.json> <base query> <pages.json> (~12 min, background); (4) civil3d_request_approval + civil3d_entity apply;
  (5) re-query, then layout_check.py <query> --clouds-dwg <job>.clouds.json and grade_vs_ash.py ash_index.json <query>.
- 2026-12-04 FRESH REDRAW (Kevin's benchmark; no Ash comparison): 14:18:10 -> 15:15:47 (57 min 37 s). Drawn at
  SL_ORIGIN=4600,20900 (y 19287-22192), beside v23 (untouched). Work dir _analysis/fresh, job RoyerTest/fresh/.
  Steps: glyph_reader 16 pages 15.5 min; register_pages 2 runs ~7 min (needs --tiles 6=A1,7=B1,8=B2,9=B3 --index
  2,5,15 --circuits ...; pages 6 and 15 still NOT placed automatically -> took the earlier registration by hand);
  prep 25 s; build crashed at 13.8 min (TAP INSERTS/copies misalignment, fixed with INS_COPY) then 17.7 min; apply +
  query ~1 min. Self-check: layout 120 issues (loose 41 real, text-block 37, text-cable 12, text-road 12, duplicate 8,
  off-line 4, vault 3), fold-backs 23, overlaps 3, pieces < 3 ft 22; 423 cables, 343 poles, 109 boxes, 71 potheads.
  Next for a faster/fuller fresh run: auto-place Putter A1 (tile grid with no street overlap) and the overview sheet.

## C. HANDOFF.md (2026-12-07), run recipe and open items of the generator era

### How to run

Fresh run (new area, empty base):
1. `python singleline_tools/glyph_reader.py "<pdf>" <page0> _analysis/<dir>/p<pg>_text_page.json --dict singleline_tools/glyph_dict.json` for each page (run in background; ~15 min for 16 pages in parallel).
2. `python singleline_tools/register_pages.py "<pdf>" _analysis/<dir> _analysis/<dir>/registration.json --scale 15=1407,2=721.6,5=1949 --tiles 6=A1,7=B1,8=B2,9=B3 --index 2,5,15 --circuits 1=CIRCUIT-6,2=CIRCUIT-9,3=CIRCUIT-9,4=CIRCUIT-5,5=CIRCUIT-2,6=CIRCUIT-2,7=CIRCUIT-2,8=CIRCUIT-2,9=CIRCUIT-2,10=CIRCUIT-8,11=CIRCUIT-4,12=CIRCUIT-11,13=CIRCUIT-10,14=CIRCUIT-3,15=CIRCUIT-1,16=CIRCUIT-7` (pages 6 and 15 still need a hand placement).
3. `python singleline_tools/prep_pages.py "<pdf>" <registration.json> _analysis/<dir> _analysis/<dir>/pages.json`
4. `cd RoyerTest; SL_ORIGIN=<x>,<y> python -u build_all.py <job.json> <base query.json> <pages.json>` in the
   background (~15-18 min). The build also writes `<job.json>.clouds.json` (sheet edges after condensing).
5. `civil3d_request_approval` (toolName civil3d_entity, action apply, parameters {"action":"apply","jobFile":...}),
   then `civil3d_entity apply` with the token.
6. Re-query in two windows (x -2000..1500 and 1500..7000 for the area's y range; crossing, limit 5000,
   includeGeometry, outFile), merge by handle.

Iterating on the tuned build: build against the current query, then gate BEFORE applying:
`python singleline_tools/gate.py --job <new job> <its base query> <previous job> <its base query> --out <dir>`.
It models both jobs, fails if any count rises (layout kinds, Ash block/rotation mismatches, fold-backs, overlaps,
pieces < 3 ft), and renders 13 hard spots old | new. Override only with a written reason. Real loose ends:
`layout_check.py <query> --clouds-dwg <job>.clouds.json`.

Debugging: `scratchpad/dbg/build_trace.py <job> <base> <pages subset json> <hook dir>` with `trace_hook.py` prints
state after each final pass on a subset of pages (subset coordinates differ from the full build). Page-subset files
(p1only, p3only, p12only, p1_13_16, p3_12) are in the session scratchpad and may be gone; make one by filtering
pages.json.

### Rules established this stretch (all in the generator)

- Pothead direction comes from its triangle (apex opposite the odd side); it sits on a cable along that axis; a run
  past the apex is cut there; a pothead under a way follows the way's column when the switch moves.
- Cable-end links: right after cleaning, each run end records what it touches on the map (way k / switch / tip /
  tail / box / tran / pole / sub / run / free), kept through splits, carried on the polylines (`_lk`, stripped before
  writing). The end sweep obeys device and run links; switch ways pair from links (way only when the end is in that
  way's column, else "switch").
- Circuits that share a route are drawn exactly 7 ft apart (Ash: 16,000 ft at 7.0). A later sheet's run within 6.5
  ft / 15 deg for 30+ ft of an earlier one: other circuit -> offset to 7 ft, one side per run, square steps; same
  circuit -> dropped and joined.
- Hops: map arcs over several cables (split between runs or not) are joined and straightened (>=140 deg, chord >= 6
  map units); traced symbol loops (area, nothing attached) cut; jitter < 1 unit dropped. The final pass lays all hops
  flat and re-derives them on the finished geometry: adjacent crossings share one wide hop (bulge 4/chord), a hop
  near a corner runs into it.
- Fold-backs with nothing on the tip are trimmed (both directions); label overlap uses a separating-axis test; pole
  numbers pair with the map's pole position; loose overhead ends join a free pothead tail or a corner pole.

### Open items (from the v23 review, `_analysis/review_v23/summary.md`)

1. Cross-circuit joins: Raybestos (C-7) is wired into Royer (C-6) at pole 1748175E; taps land on other circuits.
   The same-circuit trial (`wip_v24_same_circuit/`, block circuit `DEV_LY`, own-sheet devices `SHOWN_BY_LY`) failed
   the gate: +7 loose ends, some at sheet seams where a cross-circuit join may be right; per-circuit potheads drew
   4346517E-19E, 85570E, 1204069E twice. Needs a seam-aware rule and a better "same physical pothead" test.
2. Map symbols drawn as cable: recloser RSR 6430, open switch at 4693051E, closed-switch X arms (Putter); the 2.4KV
   SL loop at 1043688E / 1043734E (Ash 4KV).
3. Devices not read: gear switch V5093275 (6W, labelled only by red RCS1244 / POS 5), customer sub P5435982,
   LOAD BREAK texts, a false FULLERTON SUB at PS0906, P5303508's neighbours (P5303505, P5303510, X5303504).
4. Linetypes: runs carry a 3-phase main plus 1-phase branches as one polyline (split at tees); 1/2-phase labels
   never 3-phase; JCN/CLP-labelled or pothead-tip runs are UG.
5. Routing after condense: FULLERTON SUB feeders leave on crossing diagonals (Ash: square, nested); condense squeezes
   vault clearances (BS4066 vs GS4801, GS5700); GS4613 way 2 re-enters its vault (Kevin 2026-12-01: exits the roof).
6. In-line devices: BLFs, pole switches and FIs not joined into their runs (BF07957, Richman laterals, PD 0034).
7. Labels: text-on-block worse in the fresh run (37); duplicates; "?" unread glyphs; vertical line text reads down;
   street names split/doubled; misread poles 935540E (935590E), 4517708E (4617708E); "1000 JCN" on 2286252E.
8. Registration: auto-place Putter A1 (tile with no street overlap) and the overview sheet.
9. Blocks: PME4804 type + stray BLF, P5311502 A/B pad, PME4619/PME0223/PME4737, capbank 0006533 mirror, GS4380 fuse.

### Decisions waiting on Kevin

- Capbank 0221838: on the cable end (drafting-rules line 86) or on a leader (block_conventions, V5092568)?
- Wide hop over adjacent crossings: flat (~2 ft, like Ash's bulge 0.43) or a full semicircle?
- Which base to continue from: the tuned v23 area or the fresh-redraw area.

## D. Ash 4KV sheet log (2026-12-09)

Started 2026-12-09 after Lawrence was accepted ("looking pretty good").

- **Page 15 registration was wrong** (old score 0.32, scale 3.517): positions spread ~1.56x too wide, Fullerton Sub 127 ref off
  Lawrence's. Refit by streets against pages 1,3,4,9,10,11,14,16 with the sub as anchor: to_ref `2.2801,29.6106,419.7589,391.195,280.419`
  (84% of streets within 2 units, sub within 0.8, p4 shared devices within 0.5). Saved in _analysis/all/registration.json
  (old value kept in "start"); p15 reads regenerated (old ones in _analysis/all_p15_oldreg/).
- Job: _analysis/netlist/ash.cfg.sh (same frame/origin 0,27000 as Lawrence), ash_overrides.json, ash_golden.json (empty),
  JOB RoyerTest/netlist/ash_job.json. Area below Lawrence (drawing y < 25964) was empty on 2026-12-09.
- Overlap: clouds share ref x 82..334, y 268..348 (~6% of Ash). Shared device: FULLERTON SUB (Lawrence drew it).
  Ash's own lines inside Lawrence's cloud (poles 447043E, 1748186E, 4860797E) are NOT on Lawrence's sheet.
- Scope: Ash's human drawing includes the black dashed "2.4KV SL"/OH-with-neutral lines, so the whole cloud is drawn.
- Baseline gate (not applied): 184 edges, 96 poles, open ends 40, coverage 550 unexplained (mostly tiny dash/dot pieces
  of the black dashed-dot lines and green line dots: census signatures 0x1/0x2/1x1/1x2 at this sheet's print size),
  geometry 44 errors.
- Erase lists must come from each job's own apply result handles from now on: a window query would erase Lawrence.

- **2026-12-09 later: Kevin supplied Ash/00790.pdf** (the full-size Ash 4KV map, one 14173x12472 pt page, real text, real
  line weights, no red cloud). It replaces page 15 as Ash's source. Placed by 107 shared labels on page 15 (median 0.1 ref, no
  rotation). `singleline_tools/normalize_page.py` rewrites it at a normal sheet's size (f 0.1302; widths 1.73->1.2,
  0.99->0.72, 1.15->0.84, 0.58->0.48, 0.14->0.12) as _analysis/ash790/ash790_norm.pdf and writes its text from the PDF
  (a_text.json, glyph-reader format). Scope = page 15's cloud via extract_page `--cloud-ref`. ash.cfg.sh now reads it
  (to_ref 0.8602,-752.5326,-219.3604,0,0).
- Ash's human drawing names: GS4613 = SGL_SW_2W_RAM in SGL_BOX; 4320785E 'RCOC FUSED' = SGL_PRI_MTR; PD/PS circles =
  SGL_PO_SW Visibility1 PD / PS; P5704449 = SGL_TRAN_DE LB-ELBOWS-ON. 18 dictionary entries added (seen 'Ash 00790').
- Gate on 00790: open ends 14, rule errors 17, coverage 54 (from 411), geometry 7. Netlist still lacks the 2-way switch,
  primary meter and PD/PS kinds beyond what detectors find; overlap rules not built yet (pending Kevin's answer on
  Lawrence owning shared devices).

- **2026-12-09 end: Ash APPLIED** (unsaved) beside Lawrence; both gates pass (Ash coverage 0, rule errors 0, geometry 0,
  one connected network; Lawrence 128/128). Ash has NO known answers yet (ash_golden.json empty): review findings go there.
- Kevin 2026-12-09: Lawrence owns Fullerton Sub; Ash's 1000 CLP feeds from Lawrence's SGL_SUB_SOURCE. Ash's human drawing
  confirms one sub block with every circuit's feeder leaving it.
- Shared ground machinery: draft_netlist/check_geometry `--neighbor netlist,job` (ash.cfg.sh NEIGHBOR=law): owned devices
  (same kind+label) not redrawn, cables end on the neighbour's block, neighbour cables are hop lines and label obstacles;
  guard G20 (drawn twice, not on the neighbour's block, crossing without hop, through/over neighbour blocks, labels).
- Redraw = erase only your own: `python singleline_tools/netlist/own_erase.py RoyerTest/netlist/<sheet>_job.result.json
  RoyerTest/netlist/<sheet>_erase_own.json`, then `ERASE=... gate.sh`. Never a window query now.
- Ash rules added (general): ring-marker poles + H/X pole numbers; end span past the last ring pole = dead end (D..);
  primary meter = pole->fuse->M chain (SGL_PRI_MTR, lead tip on the pole, SL network off the circle); TAP at a crossing
  joins both runs; a run cornering at a pole is on it; end caught by its own pole tees into the run beside; PD/PS circle
  visibility; pole/PS notes (RO, ISOLATOR, LOAD BREAK) as label2; 2.4KV SL as a run note; sub label beside the circle;
  square on the sub circle is the sub's; jog inside a structure box moves out; potheads in 90 deg steps; G5 also flags
  text drawn more often than the map.

- **2026-12-09 QC Ash 1 (11 findings) fixed, guards first, re-applied (unsaved):** ash_golden.json 13 facts (PD states,
  pole-number ownership, FI leaders/STRUCTURE_NUMBER, RO x3). New rules: "| |" bar pairs = open on every sheet; a pole switch
  sits at its X / bars, not the nearest run; red text never a pole number; potheads (20) before rings, rings only at 9 with
  no nearer cross; long slight-slope OH pieces stay sloped (no square jog at the terminal); a pothead's free OH side joins
  the pole switch beside it; map hop arcs straightened in the netlist; rings/dashes read per map run (linetype); runs of one
  linetype joined end to end; small boxes 8x6; PD/PS circle slides clear of lines (to 24 ft); bent FI leaders; FI
  STRUCTURE_NUMBER from a pothead's pole; notes like RO per printed instance; capbank lead traced on the map's red line;
  steep-run labels read up. Guards: G2 cables too close, G2 tent, G11 counts PD/PS circles, G22 switch on its line,
  G23 run split, G24 box size, G25 text reads down, R11 one run one linetype; G5 flags text drawn twice; G18 now 24 ft.
  Lawrence still 128/128 (its polylines merged 131 -> 90; p10 inventory regenerated, old copy in all_p15_oldreg/).
- 1005340E fixed (2026-12-09): a pothead whose overhead side carries a through line (two cables starting at one map point
  at the pole) sits with its base ON that point; guard G26 (a short piece straight back from a pothead's base = detour;
  a T at the base, like 4392873E, is fine). Re-applied, both gates pass.

- **2026-12-09 QC Ash 2 (10 findings), partly fixed, re-applied (unsaved).** Ash golden 20 facts. Fixed: linetype from each
  piece's own stroke (my per-run dashed vote was wrong; ticked+ringed = dashed SL = OH1PHwN), R12 guard; FI STRUCTURE_NUMBER
  empty when that pole number is on a PD/PS circle (Ash FI07799/FI07781); arm-swallowed spans fold into the arm end; PD/PS
  circle stays on the map's side, clears lines incl. its POLE_NUMBER (Position1 Y +11.521 when the map prints it above),
  G18 side + 36 ft past a line, G27; notes under the number (text_above facts).
  (4) DONE, Kevin 2026-12-09 "Junction, like Ash": through-pairs that CROSS in a box are one junction; parallel pairs
  still pass through (M5091494); guard G28 (cables crossing inside a box must meet). OPEN: (5) jogs: 4925990E fused-pothead chain (box+pad should slide with the run), Highland wobble +
  M5476299 hook, 1066443E/1044346E pole jogs, 4392873E 6 C slant, E Valencia tilts; (7) 2.4KV SL diagonal crossings;
  (8) FUSED / P5704449 labels tight; (9) pole at the 4 C dead end (4925990E is also that pole); (10) tie "1/0 A" optional.

See [[singleline-netlist-pipeline]], [[singleline-error-prevention]].

## E. Royer sheet log (2026-12-15)

Kevin picked Royer as the third netlist circuit (2026-12-15). Config _analysis/netlist/royer.cfg.sh (page data in
_analysis/royer, page 1 = reference frame, origin 0,27000, two NEIGHBORs law + ash), royer_golden.json (37 facts),
royer_overrides.json. APPLIED to C:\civ3dmcp\jobs\Singleline\singleLineTemplate.dwg, unsaved. Roads drawn 2026-12-15.

- Redraw: own_erase.py on royer_job.result.json -> `ERASE=... gate.sh` (never a window query).
- After ANY tool change run `bash singleline_tools/netlist/regress.sh <scratch> law ash royer`: re-drafts finished sheets in a
  scratch folder and prints what would change. It caught three of my rules being too broad on 2026-12-15.
- Tie between two drawn circuits: no arrow either side, the line continues. Royer's first apply erased Lawrence's ROYER
  arrow + name at PS 0906. A Lawrence redraw would bring that arrow back: erase it again, and its own_erase list names 3
  handles that no longer exist.
- Rules added: hop arcs by shape; half arc past a pothead tip dropped; pothead / riser pole number swap (1748173E pothead,
  1748175E pole); "UNKNOWN" is a tie cable's size; ADAPTABLE = FI CURRENT_RATING; A/B pad with fuse curl =
  SGL_TRAN_PM_SW_FUSED (3-phase); sheet-edge arrow via overrides "continue"; "text" overrides for half-read labels; the
  map's diagonals stay diagonal; boxes slide off a neighbour's cable; leaning text never past 100 deg.
- Guards added: G20 box on a neighbour cable, G29 label longer than its span ([[singleline-stretch-to-fit-text]]), G30 shape.
- "TO 1367345E & LOAD" at the E Orangethorpe sheet edge comes from Kevin's Ash drawing; sheet A2 is not in the PDF.
- Ash is complete (473 items): query with minX -2000, a -1500 window cuts off its west end and looks like missing items.
- QC 1 (2026-12-15) fixed and re-applied (37 facts): X5640163 box 14 ft (two legs), 336 A, 1 ft label air, diagonals at boxes (G31, G24 exception). Rejected: P5640161 jog (G17). Left as Ash-side items: Ash "6 C" at (837,25898) tight to Royer, Ash N-S line 2.3 ft from the PS 0906 drop, Ash FI07799 leader through PD 0083.
- Roads: `bash _analysis/roads/royer_roads.sh` (ERASE=royer_roads_erase_own.json for a redraw); job royer_roads_job.json, guard
  clean. Lawrence's roads own its cloud, Royer's join them at the edge. Order when cables change: roads, then gate
  (ROADS= in the cfg keeps labels off roads), then roads again. Three Ash labels (4517379E, 667804H, 4617708E) were slid off roads.
- Text pivot: template text turns about a point 1.07 ft below its baseline; geom.text_turn_fix corrects it. Royer is
  right; Lawrence's and Ash's turned labels are still about 1.5 ft off their computed spot until they are redrawn.
- Tools are in SimsUDS main (PR #24, merged 2026-12-15, with the Dec 9 Ash tools); job configs and known answers stay in the job folder.

See [[singleline-ash-sheet]], [[singleline-netlist-pipeline]].

## F. The raw rules log as it stood on 2026-12-17 (dated, unsorted; superseded by rules.md)


Rules Kevin gave on 2026-11-24 while we built a single line skill. Example job: C:\civ3dmcp\jobs\Singleline\Ash. Analysis notes: C:\civ3dmcp\jobs\Singleline\_analysis.

- **Input:** SCE circuit-map PDF pages. The circuit is set by the sheet's title block. Green and black on one sheet are the same circuit; the color difference means nothing for layering.
- **Scope:** draw only what is inside the red clouded boundary.
- **Layout:** it doesn't have to match real-world coordinates or scale. Condense as much as possible and cut long empty runs. Humans often trace geographically to save time, but that isn't the rule. The single line is usually done long before the base map.
- **Where to draw:** the template file is supplied. Copy or insert from its template area and draw below it. Copy-paste or insert, whichever is faster.
- **Blocks:**
  - Never burst blocks unless necessary.
  - Symbols go on layer SingleLine.
  - Conductor crossover (SGL_SYM_CROSSOVER) and arrow (SGL_SYM_ARR_DC) go on the CIRCUIT-n layer of the circuit they belong to.
  - Conductors are polylines on CIRCUIT-n, numbered to match the SGL_LEGEND order.
  - CIRCUIT-1 is the project's named circuit (Ash 4KV on the Ash job), even when another circuit's sheet comes first in the PDF. The order of the rest isn't settled. In Ash it was not PDF page order (Putter was 2, Berlin 3, Hunt 4, Richman 5, Royer 6, and so on), so ask before numbering them.
- **Linetypes:**
  - Single-phase OH uses SGL-OH1, not SGL-OH1PH.
  - Two-phase UG is SGL-UG2PH (Ash: 38 UG2PH runs, 2 UG1PH). Earlier jobs used UG1PH; that was wrong.
- **Poles:** SGL_PO_WD_JO_IN ("OH Trans" in the template) is the general pole block.
- **Existing vs proposed:** draw EXISTING only, then copy it and place the copy above as PROPOSED. Real proposed data is rare. Any difference between the two copies is an error.
- **Sheet panels:** NO-PLOT rectangles with match letters are how Kevin splits the sheets. The skill may attempt them, but Kevin owns them.
- **Ignore** `AI Single Line.dwg`: its blocks are burst.
- **Copy, don't insert by name.** In singleLineTemplate.dwg, civil3d_entity `create` inserts by block name come out invisible (only the attributes show). Copying the template sample instead (copy + edit rotation, attributes and dynamic properties) draws correctly. Found 2026-11-24.
- **SGL_BOX geometry:** the box grows from its lower-left corner at local (-10, -7.2). Distance2 is the width and Distance1 the height. To center it on point p, insert at p + (10 - D2/2, 7.2 - D1/2).
- **Pothead (SGL_PH):** the OH side attaches at the insertion point; the tip, 10.5 ft along the rotation, faces the UG cable.
- **Labels sit on top of the line** (Kevin, 2026-11-24, measured in Ash):
  - Cable sizes and street names: TEXT 3.2, centered on the segment, text center 2.7 ft off the line, rotated with it.
  - Horizontal lines: the label goes above.
  - Vertical lines: either left reading up (90°) or right reading down (270°), so the line is always under the text.
  - Pole, structure and device numbers are centered about 7 ft above the symbol.
  - Reduce overlap.
- **Roads:**
  - Draw roads as a single centerline polyline on SingleLine, color 157, about 7 ft (at 40 scale) off the conductor, on the side the PDF street is (move labels off the road side if they collide; E Orangethorpe, 2026-11-25).
  - Street names are also color 157 and sit on top of the road line.
  - Name format: abbreviated with a trailing period, e.g. "S LEMON ST.", "MAGNOLIA VIA.".
- **Match the PDF's shape** (Kevin, 2026-11-24): keep the angles, bends and orientation of the circuit map, as Ash does, and spread things out rather than squeezing them into a box diagram.
  - The SCE circuit-map PDFs are vector drawings, so pymupdf `page.get_drawings()` gives exact geometry. Map it to the drawing at about 3 ft per PDF point (the same overall size as Ash).
  - Conductors: stroke width 1.2, green or black. Poles: blue (0, 0.58, 1) circles. Structure boxes: black 0.48 rectangles. Potheads: small filled triangles. Cloud: color (0.86, 0.2, 0.15), width 2. Streets: gray 0.75.
  - Text in the PDF is outlined glyphs, so labels have to be read by eye.
- **Streets** (Kevin, 2026-11-24): draw all streets inside the red cloud from the PDF.
  - Source: gray (0.75) strokes, clipped to the cloud polygon and drawn on SingleLine, color 157.
  - Street names are gray (0.18) filled glyph clusters. Cluster them to get each label's position, read the names by eye, snap each name onto its street line, and format them like Ash ("S LEMON ST.", "E ELM AVE.", bare private streets become "<NAME> VIA.").
  - Where the conductor follows a street, keep the 7 ft offset road and drop the PDF street lines that duplicate it. Major streets are drawn in the PDF as two edge lines, so on those runs drop within 9 pt; elsewhere drop within 5 pt.
  - Where the conductor runs between two streets (Royer on Valencia, between Patterson and Valencia), skip the offset road and keep both PDF streets.
  - Railroads are dark (0.24, 0.26, 0.36) strokes; draw them on MISC.
  - **Railroad lines** (Kevin, 2026-11-24):
    - When the PDF shows two rails very close together, draw ONE continuous centerline polyline with linetype RR. The template already has the RR linetype.
    - Labels like AMTRAK go on MISC, about 6.5 ft off the line so they clear the RR ticks.
    - Method: RoyerTest/rr_center2.py. Each rail sample moves to the midpoint with the facing rail (1.2–4.2 pt away), then the samples are thinned, walked across dash gaps, cleaned of spikes, and simplified.
  - The 7 ft road goes on the side where the replaced PDF street actually is. Work the side out from the dropped segments, don't assume it.
  - Roads follow the street, not the cable's jogs (skip transformer detours and U-turns at boxes).
  - Name each road for the street the PDF labels there (the Magnolia diagonal is MAGNOLIA, not PINE).
  - Snap the ends of cross streets that ended on a replaced street onto the new road.
- **More than one circuit** (Ash test, 2026-11-24):
  - Register each circuit page onto the first page with a similarity transform. Seed it with two shared symbols (the sub circle and the shared PS circle), then check that the streets line up. Lawrence page 10 to page 1: scale 0.853 (340/400), no rotation, 0.06 pt street error.
  - Tool: singleline_tools/extract_page.py (conductors, poles, boxes, triangles, label glyph clusters, streets, all clipped to the cloud).
  - Label text is read by eye per cluster id. Each label's position and angle come from the PDF cluster.
  - Once both circuits are drawn, remove the tie arrow between them so the line continues.
- **Pothead direction:** take the axis from the conductor segment under the triangle. The vertex whose projection on that axis stands apart from the other two is the tip.
- **Symbols, confirmed against the finished Ash drawing (2026-11-25):**
  - "S" in a triangle = SGL_SIG_CRI.
  - Quartered red/white circle = SGL_FERRO.
  - "C" in a circle = SGL_SUB_CUST_PP (Customer Substation), not SGL_CG.
  - Black dot = SGL_TRAN_BP.
  - "T/L/R" circle = SGL_SW_3W (vis LTR-UP).
  - Circle with a fuse curve = SGL_BURD_SW_FUSED.
  - A fuse squiggle on the line with a "BF" number = SGL_BLF.
  - A pothead with a fuse (FD/80A) = SGL_PH_FUSED.
  - PME type follows the terminal layout. Lawrence examples: PME4619 = PME_06, PME0223 = PME_09, PME4737 = PME_01 with LB-ELBOWS-RIGHT, PMH5981 = PME_05 rotated 270.
  - Horizontal 3-phase transformer = SGL_TRAN_PM (r90). A/B 1-phase = SGL_TRAN_PM_1PH_DEDF_NFUSED.
- **Gear switches:**
  - Put an SGL_BOX vault around the switch(es). The V-number goes above the vault; the GS number and ways go inside.
  - Tie ways get an SGL_SYM_ARR_DC pointing down out of the way, on the tie circuit's layer, with the tie name ("MATLOCK / FULLERTON") in that layer beside it.
  - Cables snap to the way terminals at the exact Ash x values listed in block_conventions.md (RAM pitch is not uniform). Terminals sit on the bottom edge of the switch body.
  - Every cable off a gear-switch way or junction leg is underground (Ash: 73 of 75 UG3PH, 2 UG1PH), even where the PDF draws it solid.
  - Vaults stay clear of railroads: Ash keeps the RR well away from V5770309. The generator bows the RR over the vault (clear of the V#) or under it (clear of tie names), whichever is nearer (build_royer_v6.py rr_detour).
  - Every cable must end exactly on a block terminal: switch way, junction leg, PME terminal, transformer feed or pothead (Kevin, P5435981, 2026-11-25).
    - Place blocks from their measured terminals, not from the PDF symbol centre, and square the last cable run onto the terminal (lawrence_part.py snap_end).
    - Transformers and PMEs are placed before the conductors are drawn.
    - **Final end sweep** (2026-11-25, `build_royer_v6.py` `sweep_ends`; check tool `singleline_tools/sweep_ends.py` + `sweep_sheet.py`):
      - Every block placed is recorded (INSERTS) with its Ash-measured terminals (TERM_LOCAL): potheads, BLF, PS switches, BURD, PMEs, 1-phase A/B pad, TRAN_PM (0, 12), TRAN_DE feed, poles. 1-phase dots and the substation are circles (4.8 / 5 ft).
      - A cable end touching nothing goes to the nearest FREE terminal within 25 ft (sub 40), closest pair first.
      - Never onto a terminal the same cable already reaches; that once folded the PME4737 → P5528419 cable back on itself.
      - If the far end of a 2-point run is attached and the terminal is under 2.5 ft off the line, slide a block (pulled end first, else far end) onto the line; a square jog is the last resort (P5711986).
      - Still loose: extend the end straight ahead onto a run within 13 ft (runs the extractor split at a fuse squiggle).
      - Lawrence went from 35 loose ends to the 2 the sheet itself leaves open.
    - Pole-switch strokes on the PDF (closed X arms, open bars) are symbol lines, not cable. Drop short chains around a PS.
    - A run that another cable tees into is pinned: slide the transformer onto it instead of moving the run.
    - A cable that runs into a capbank's "A" on the map: the bank's insertion goes on that cable end, mirrored if the bank lies right. No leader in that case (0221838).
    - Every block type needs its own terminal snap. A block type with no snap leaves its cables wherever the PDF symbol ended. P5091471, a 1-phase A/B pad, was skipped and left both cables 12 ft short; its A/B terminals are (−5.72, 0) / (+6.28, 0).
    - If a straight run is already pinned to a way or leg at its far end, slide the block onto the run instead of bending the cable (J495 leg 4 to P5319466).
  - Way cables leave the vault through its bottom edge and turn below it, nested (Kevin, V5091495, 2026-11-25).
    - With a tie, the turns go about 16 ft or more below the vault, leaving room for the tie name.
    - Match each cable only to the vault its terminal is in: check x AND y. An x-only match dragged GS2979's cables up into GS2819's vault.
    - A conduit never leaves a vault box and re-enters it. A way-to-leg cable in the same vault stays inside the box (Kevin, 2026-11-25; Ash's GS2818 way 5 → J495 leg 1 is wrong).
    - A TRAN_DE P# never crosses the elbows. Top-fed (r0): beside them at (±12.5, +9). Otherwise centred above.
    - Blocks sharing a vault stay together: a junction bar is top-aligned with the switch, about 20.6 ft beside it, with its label right above it (Kevin, V5091495).
    - 3-way BS switch (SGL_SW_3W): cables end on T/L/R (±4.8 ft); side cables run 9.5 ft out before turning. A junction bar sits 13.3 ft beside it. A map chevron on a junction leg is an SGL_LBE; a squiggle with a ground mark is an SGL_TRAN on a short stub (V5091496).
    - Vault text must not touch cables or block lettering (Kevin, V5091496). Widen the box to fit side labels. Centre a junction label over its legs. Slide the V# along the top edge off the cables. Size text at about 2.8 ft per character at 3.2 high.
    - Device labels (GS#, J#) are centred over the block's ways (midpoint of the first and last way terminals), about 3.6 ft above the way numbers. Way cables use the exact measured way x values (RAG 3.7 / 7.48 / 11.26), never an even pitch; a 0.04 ft offset shows (Kevin, GS4801, 2026-11-25).
    - Tie ways are drawn open. Ground marks under junction legs are SGL_CAP r90.
  - Line text (cable sizes, phases) must not sit on another line or label. on_conductor tries spots every 1.5 ft along nearby runs and scores them by distance from the PDF spot plus a heavy penalty per overlap. It runs after all other labels.
  - Every way's cable leaves straight down from its terminal, in map order (Kevin flagged V5092570, 2026-11-25). A way the map shows with a fuse squiggle gets SGL_TRAN_FUSED r270 at the terminal (GS2979 way 5).
  - Junction bars: legs at pitch 3.7 (4W) / 4.1 (3W), y = −5.3.
- **Lawrence linetypes, matched to Ash:**
  - Solid = OH3PH.
  - Dashed with no ticks = OH1, or OH1PHwN when small circle markers sit along it.
  - Dash plus ticks = UG3PH, except the loop feeding the 1-phase A/B pads = UG2PH.
- **Per-block reference:** C:\civ3dmcp\jobs\Singleline\_analysis\block_conventions.md, measured from Ash on 2026-11-25 (block_study.py / block_study.json). It covers each block's terminals, label offsets, vault layout, RAM vs RAG, phase labels (AØ/BØ/CØ on 1-phase and 2-phase runs), BLF label stacks, capacitor bank leaders, and continuation ("TO … & LOAD") arrows. Read it before drafting.
- **Phase labels and cable sizes** (Kevin, 2026-11-25: "utilize the text found throughout, such as the text used for pole names"):
  - Phase labels (AØ, BCØ, ABØ, BCA, ACB …) are printed on the circuit-map sheet along the run, in the same glyph text as pole numbers. Read them from the label clusters by eye, like everything else. Never infer them.
  - Seen on Putter B2 (page 8). Royer (p1), Lawrence (p10) and Richman (p4) print none, and Ash has none on Lawrence, so a circuit with no phase text gets no phase labels.
  - Placement (lawrence_part.py `on_conductor`): snap to the nearest conductor segment (≥ 8 ft, within 40 ft of the PDF label), centred at the projected point, 2.7 ft off, rotated with the run. Horizontal runs: above. Vertical runs: on whichever side the PDF shows (left reading up / right reading down). Cable sizes ("4 A", "1/0 JCN", "1000 CLP") use the same rule.
- **Text and pole-switch fixes** (Kevin's 15-item list, 2026-11-25; final passes in `build_royer_v6.py`):
  - Text width is about 2.8 ft per character at 3.2 high (CW). 2.42 left every label off-centre.
  - Line text is never upside down: flipping only changes the side. Vertical runs always take the label on the LEFT, reading up.
  - Label pass (`relocate_labels`): a pole / X / M / P number that touches a conduit, another label (0.9 ft air) or a block outline moves to the first clear spot around its block. Order: above, below, right, left, then the corners.
    - Box anchors use the box's real centre: SGL_BOX grows from its corner.
    - An orphaned pole number adopts the nearest unlabelled pothead within 60 ft.
    - Neighbouring pole labels alternate above / below when they crowd (4079422E / 4576852E).
  - **Never delete a cable on a guess** (2026-11-25: the leftover-stub rule deleted GS4801 way 2 → pothead 1748173E). A 2-point stub is a leftover only if it is under 30 ft and its far end touches nothing: no conductor, no terminal (switch ways and junction legs are terminals too), no dot edge. After any rule that removes geometry, diff the job's conductors against the previous build and explain every one that disappeared. Zero-length debris is removed before the stub pass.
  - Pothead stubs (`stub_potheads`, run AFTER the end sweep): a pothead tail or tip touching nothing gets a straight stub back or ahead to the first line within 30 ft. A 2-point leftover stub whose far end hangs in the air doesn't count as a connection; it is removed.
  - A closed pole switch (SGL_SW_CL_POLE) sits ON the line, rotated with it, and the line breaks at its ±13.5 ft arm ends. The PS circle sits 13.2 ft below it.
    - The FI on that pole has its tip at X + (9.3, −14.6), pointing back at the circle (Ash PS 0365 / FI07781).
    - PS circles sit about 13 ft beside their switch, not where the PDF text cluster was (PS 0906).
  - The extractor can chain two cables through a fuse squiggle (P5380189 / PME4619). Check the topology against the PDF and split such chains.
  - Draw a conductor if its FINAL route is long enough, not its original PDF stroke.
- **Reading small details from the vector PDF** (Kevin 2026-11-25: "associate vector shapes to the blocks"). Tools in `singleline_tools/`:
  - `symbol_census.py`: clusters every small vector symbol on a page and groups the clusters by shape signature (size, stroke widths, colours, line/curve/rect counts, fill). It drops conductors, streets, the cloud and text glyphs.
    - With `--dict symbol_dictionary.json --to-ref ... --cloud <extract.json>` it labels each type, counts the blocks inside the cloud, and lists unlabelled types (details still to identify).
  - `symbol_dictionary.json`: signature → block. Labelled from Ash page 10. Each entry's kind is block, composite (a vault or pole+device merged into one cluster), linetype, text or ignore.
    - The small ring markers along a 1-phase run belong to the SGL-OH1PHwN linetype, not SGL_TRAN_BP. I misread them at first; check composite and ambiguous types against Ash before trusting a count.
  - `extract_symbols.py`: fuse zig-zags (0.12 pt, about 0.8 × 2.1), ground taps (W only), chevrons (0.48 pt V, in pairs), each with its attachment point.
    - The generator's symbol pass places a missing SGL_TRAN_FUSED or SGL_TRAN. "Already there" means the same block within 30 ft: condensed vaults move blocks.
  - `tile_check.py`: overlapping cloud tiles rendered at 12×. Capture the drawing side at 2300 px wide (about 0.29 ft/px), then send the pairs to 3 parallel reviewer agents. Page 10: 43 tiles, about 27 findings.
  - The page-10 census counts match the drawing for potheads, transformers, ties, fuse taps, PMEs, BLF, FI and switches.
- **Fault indicators** (Kevin, FI07808, 2026-11-25): draw the SGL_OH_FI as the map shows it. Its tip (the insertion) sits at the PDF tip, and a SingleLine polyline runs from the tip to the conduit where the red leader lands. Mirror the pennant so it points away from the conduit. Copy with mirrorX; since the plugin fix (SimsUDS/Civil3D-mcp #13/#14) that gives x-scale −40 with readable attributes, exactly like Ash.
- **Crossings:** where one conductor crosses another, draw the hop as a polyline bulge (semicircle, about 4 ft), the way Ash does.
  - In the PDF, a hop is its own width-1.2 stroke of about 12 short segments in a semicircle (chord about 4–5 pt). extract_page.py swaps each one for a straight chord and records it.
  - The generator (pl_hopped) puts a 4 ft bulge only on the conductor parallel to the hop's chord, centered on the crossing line. The crossed line stays straight.
  - Skip any hop whose crossing line no longer exists, for example when a way line inside a switch body was dropped.
  - Kevin flagged hops as needing care.
- **Royer test:** the trial job and its generator are in C:\civ3dmcp\jobs\Singleline\RoyerTest (build_royer_v6.py + lawrence_part.py). The packaged skill is in the SimsUDS fork at tools/singleline (docs/SKILL.md).

### Tile-review rules (2026-11-25)
- Structure boxes sit ON their cable. They follow a lowered vault-floor leg, are widened to hold two parallel runs
  through them, and a cable end inside one is finished (never pulled to other equipment). A run that passes level
  with a box over a pothead tip ends at the box centre (Ash X5177783).
- PME dyn angles and open-way angles must be exact radians (math.pi / 2, not 1.5708) or the apply fails mid-job.
- A failed apply leaves its creates and copies in the drawing: always re-query before rebuilding.
- Check any new linetype rule against Ash before keeping it (the "cable on a pothead tip = UG" idea was wrong 4 of 7 times).
- The 2-phase UG loop to the 1-phase A/B pads is SGL-UG2PH (Ash), not UG1PH. Keep straight runs to a single segment
  (drop kinks under 0.6 ft) so UG dots show. Box labels go on the side the PDF shows (beside or above).
- No small jog lines (Kevin 2026-11-25, P5711986): under 2.5 ft off, slide the transformer / pothead / switch onto
  the run's line instead of bending the cable.
- Road pass 2 (2026-11-25): replace whole PDF streets (chained, deduped: the PDF strokes each street twice) by their own
  shape moved 7 ft off the cable; drop the parallel far edge. Check with singleline_tools/road_check.py and road_overlay.py.
- **Text: use singleline_tools/glyph_reader.py, not eyes** (built 2026-11-30). The PDF has no text layer; every letter
  is an outline in one font, so letters are matched by shape against glyph_dict.json (202 prototypes, black + gray).
  Lawrence: 138 of 141 by-eye labels matched exactly (misses are grouping). Check its --review sheet by eye; learn new
  shapes with --learn / --label. Three Ash pages (2, 5, 15) use traced, stair-stepped text it can't read yet.
- Generator text now comes from the reader (2026-11-30): lawrence_part.py read_cluster() takes the reader's letters
  inside each LTEXT / SN_GROUPS cluster; street names in Ash form (AV -> AVE.; a bare "N LAWRENCE" gets the suffix the
  street carries elsewhere on the sheet). Same output as the by-eye build. Royer page-1 labels are still hand strings.
- **Map-driven placement** (2026-11-30): singleline_tools/auto_inventory.py + RoyerTest/page_part.py draw a new sheet
  from labels + vectors, no hand tables. Richman (page 4, CIRCUIT-5, scale 430/400) drawn west of Royer at x 22350-24650.
  Query/erase window is now x 21800-26100. Richman specifics learned from Ash: solid runs with ring markers = OH3PHwN;
  black dashed SL control = OH1PHwN; tie ways open (2W RAM terminals 3.54 / 7.14); vault box round each switch plus
  the small V/M boxes on the line; PD circle 15 ft below its switch; a numbered pothead is the SGL_PH alone (no pole block);
  ties HARVARD -> CIRCUIT-11, WEALTH -> CIRCUIT-12. Gaps: roads, railroads, fused taps, label collisions.
- **Layout gate + vault builder** (2026-12-01): run singleline_tools/layout_check.py on a fresh query after every
  apply and fix what it lists before showing Kevin. Vaults only via RoyerTest/vault_builder.py (Ash's 41 vaults):
  block draws its own way numbers, GS# at block top + 1.5, V# over the roof, tie names under the floor, the vault's own
  line box taken inside, internal way cables stay inside. Job polylines store colour as "colorIndex" (not "color").
- Gate command (2026-12-01): layout_check.py <query> --clouds p1,p10,p4 extracts --accept _analysis/layout_accepted.json.
  Whole drawing v101: 4 open (E WALNUT WAY. on V5524638's wall, 1/0 JCN in BS0184's vault, GS4613 way 2 out the top,
  one west end ~1 ft apart) + 5 accepted with reasons. A PS/PD circle's pole number is never labelled again.
- A way cable may leave its vault through the top when it runs up to a line above the vault (GS4613 way 2 to the run
  going north): Kevin confirmed correct, 2026-12-01. The "floor only" rule is for cables that turn away sideways.
- v104 (2026-12-01): layout check clean on Royer + Lawrence + Richman (0 issues, 6 accepted). Railroads (MISC) are label
  obstacles; vault walls from every placed vault box; BS0184's J496 sits 18 ft beside it (Kevin: widen so 1/0 JCN fits).
  The drawing query returns at most 100 vertices per polyline: never read a long cable's end from a query.
- In-line blocks (SGL_SW_CL_POLE, SGL_SW_PO_OPEN, SGL_BLF) are placed on the DRAWN cable with that segment's angle,
  never from the map's X strokes (they read as tiny cables; PD 6397 came out skewed, Kevin 2026-12-01). layout_check
  "off-line" fails any whose arm ends are not both on a cable.
- A numbered pothead is drawn as the SGL_PH alone: never add an SGL_PO_WD_JO_IN with it (Kevin, 4346518E,
  2026-12-01; my earlier "riser pole" rule was wrong). Poles only where the map draws the blue circled cross. Every such symbol gets a pole (snapped onto its cable, none within 15 ft of a pole switch), numbered
  greedy-nearest within 35 ft from unclaimed reader numbers; a pole whose number won't read is still drawn (page 15: 96 vs Ash 111).
- Pole-switch ties (Ash PD 0025 / WEALTH BASTA, Kevin 2026-12-01): SGL_SYM_ARR_DC at the switch's arm end on the tie
  side (open 8 ft, closed 13.5 ft), rotation = the direction it points (along the line, away from the switch), on the
  tie's layer; no extra tie cable; the tie name lines (map's red text, not its red cable size) stack at the tip.
- Page 15 = ASH 4KV overview (index 14; Kevin counts pages from 1). Drawn 2026-12-01 with build_page.py (generic only):
  scale 3.517 vs page 1 (bar 600 ft = 30.7 pt), sub at (450.0, 232.02), symbols k = 0.422, all lines 0.12 hairlines.
  Weak points found: symbol outlines (PD circles, X arms, rings) chained as cables; UG flag wrong on hairlines; poles only
  when labelled (9 vs 111); 1/3 of text read; no transformer/PME/BLF/LBE/tap/FI in the generic part; no condensing.
- Hairline sheets: extract_page.py keeps symbol strokes out of the cables (ring polygons, PD/PS circle polygons, crossing
  X-arm pairs, strokes inside small boxes). Page 15: 342 -> 74 runs (Ash 90), layout check 449 -> 81 (2026-12-01).
- Devices from the map's symbols (2026-12-01, page 15, checked against Ash): pad box with the fuse zig-zag = SGL_TRAN_DE
  (ELBOWS-ON when ">>" chevrons sit at it); filled black dot = SGL_TRAN_BP + SGL_LBE at R(th)(4.2,-4.4) rot th;
  plain square = SGL_BOX; FI number = SGL_OH_FI with a leader. A pad's squiggle circles are not switch ways.
  Red kVAR box + red letter on its leader = SGL_CAPBANK (Kevin 2026-12-01), custom "Autometed/Switched/Fixed":
  F = Fixed, A = Automatic, S = Switched (Ash agrees: 0036448 Fixed, 0120851 Automatic); bank 20 ft beside the line.
- Traced-text sheets (page 15, 2026-12-01): a "?" in a label means the glyph scored under 0.62 against the
  crisp-font prototypes. Fix = learn mode on that sheet, crop the contact sheet to full size, label clusters by eye
  (skip unsure ones). Kevin flagged X57?5795; after learning, page 15 read 300/360 lines (was 120).
- Cable runs: bridge a collinear gap up to 45 ft only when a cable-size label, UG dots or a box sits in it.
- Pole numbers on overview sheets (2026-12-01): labels stand 35-95 ft off their pole; reach scales with the sheet
  (up to 100 ft) and numbers go by one best assignment, not nearest-first. Trailing F on a pole number = E. On a
  vertical run the number sits beside the pole. After learning glyphs, score the reads against a known answer
  (Ash) and drop prototypes that make confident wrong digits ("?" beats a wrong number).
- Pole switch symbols (page 15, checked against Ash 2026-12-01): green X = closed (SGL_SW_CL_POLE); "| |" or a
  single bar = open (SGL_SW_PO_OPEN). Place the switch where its symbol crosses a run, not on the run nearest
  the PD circle. A cable passing through a pothead is split at tip and tail.
- Kevin 2026-12-01: green "M" circle = SGL_PRI_MTR; S-curve on a line = SGL_BLF (line broken at its +-5.4 ft).
- Kevin 2026-12-01: conduit lines must be clean, few vertices like Ash (3.3 a run, ~90 ft a segment). Simplify runs
  (Douglas-Peucker 2.5 ft, no pieces under 3 ft) before snapping blocks; never copy the traced map's wobble.
- Hops (Kevin 2026-12-01, reference polyline B1F at 28105, 17596 in singleLineTemplate.dwg): semicircle bulge 1,
  5.33 ft chord centred on the crossing, hops in a row 1.33 ft apart. Supersedes the older 4 ft hop.
- Ash (pasted into singleLineTemplate.dwg at x 33442-40114, y 13374-16631, 2026-12-01) is the style reference, not
  gospel: it was drafted by hand and has errors (conduits leaving and re-entering vaults, ...). Kevin's rules win;
  the goal is a better version of Ash. Ash is condensed, so compare device by device by label, never by coordinates.

**2026-12-07 (Kevin):**
- Conduits bend in arcs, never a chord or hook. Where the map rounds a UG run's corner, draw a tangent arc (bulge) of the map's radius. Guarded by G9 (geom.map_bends on the map geometry). Sharp corners the map draws sharp stay sharp.
- No symbol without map evidence: SGL_LBE only where the map draws an elbow. The 1-phase SGL_TRAN_BP pads get NO elbows by habit (the PDF shows none, even though Ash draws them). Guarded by G8.

**2026-12-08 (Kevin's CAD review of Lawrence), each guarded in check_geometry.py:**
- Elbows (LB-ELBOWS-ON) only where the map draws the double chevron on the pad's feed; the pad shape (S002) says nothing. Copy a block from the template sample already in the wanted visibility (TRAN_PM OFF = 77AC); never rely on a visibility edit (G8b).
- A cable crosses a tie arrow (SGL_SYM_ARR_DC) on its line, never its filled head: the hop sits a hop plus 2 ft clear of the head (head starts 18.1 ft along the 31.2 ft block, so crossings at 13.4 ft or less). If not, the arrow slides on along its axis and its lead-in line grows (Kevin 2026-12-08, OS2899 ways 1 and 3; guard G19).
- A symbol hung on a way hangs DOWN from it, attached; never turn it away to dodge a cable. A transformer (SGL_TRAN) hung on a way hangs from a short UG conduit as long as the map's stem, starting below the way's elbow (Kevin 2026-12-08, J496 leg 3; guard G4 'hung transformer stem'). A fuse the map draws at a corner of its way's cable hangs from that corner of the drawn cable, and the cable runs unbroken from the terminal (Kevin 2026-12-08, GS2898 way 1; replaces my wrong 'in line' rule; guard G4 'corner fuse', known answer on_corner). The SGL_TRAN attaches at its insertion point (no offset).
- End equipment (pad, 1-phase dot) on one conduit moves by any jog of 15 ft or less so the conduit runs straight in (P5319466, B5194230, P5122498, P5631867) (G17). A customer sub stays put: its last leg comes in level with the centre (G15).
- A conduit never enters a circle symbol; it ends on the edge facing it (P5435982) (G15).
- A cable leaves a pothead's tip straight along the pothead for 5 ft before turning (2281297E) (G16).
- Blocks of different devices never overlap; a pothead slides back along its own axis (X5177783 / 1659859E) (G14).
- A pole switch's PS circle sits 13 ft beside its switch, on the map circle's side (2029249E) (G18).
- A TAP's X crossing point sits on the conduit (G4).
- Cables crossing inside a structure box (one along, one across) meet there as one junction (Kevin 2026-12-09, Ash V5476301 / V5476300, as Ash draws it). Parallel through-pairs still pass through without a splice (M5091494). Guard G28.

## G. Other session-memory notes retired on 2026-12-17 (now in rules.md / netlist README)

### singleline-netlist-pipeline


2026-12-07: progress on the v1-v23 generator had plateaued (layout ~150, loose ~100 for 10 builds). Kevin agreed to
restructure: Read -> **Netlist** (connectivity decided once, checked as rules) -> Layout -> Draft.

- **No condensing** (Kevin): skip the condense stage entirely for now; it muddies corrections. Draw at map geometry.
- No GIS/connectivity data will ever be available (security); the PDF is the only source.
- Prototype on Lawrence (Ash p10): code in `singleline_tools/netlist/` (README there), loop `_analysis/netlist/law.sh`,
  drawn in singleLineTemplate.dwg at x 418..1300, y 26075..27723 (job RoyerTest/netlist/law_job2.json).
  Open ends 53 -> 8 with four general rules (way columns, pothead reach, poles at run ends, PS arm strokes).
- Kevin approved (2026-12-07) the QC reviewer's three netlist rules: split at every touch (spikes/empty sides -> stubs),
  symbols first / labels attach (no phantom devices), linetype per piece from the map stroke + topology constraints.
  Lawrence then: 0 check errors, one connected network; job RoyerTest/netlist/law_job3.json applied (unsaved).
  Per-job overrides live in _analysis/netlist/law_overrides.json (accepted dead-ends, customer sub).
- Second reference job "Various" (that is its real name): `Various/TD2461109_BASE MAP REQ.pdf` (15 sheets, scope is
  a grey "HIGHLIGHTED AREA OF CONSOLIDATED SINGLE LINE" box, not red clouds) + `Various/variousSingleLine.dwg`.
  Kevin boxed both references in singleLineTemplate.dwg: Ash box x 33114..40459 y 13186..16856 (handle 1453A5),
  Various box x 34546..39176 y 6871..9811 (1453A2).

**Why:** geometric patch passes kept fighting each other; connectivity errors are cheap to catch in a netlist.
**How to apply:** fix connectivity only in build_netlist rules or per-job overrides, never in drafting; run
check_netlist before drafting. See [[singleline-drafting-rules]], [[singleline-all-sheets-progress]].

### singleline-error-prevention

When QC finds errors, Kevin wants the cause made impossible, not the instances fixed: "Don't just fix them, solve how
to prevent these errors from ever occurring" (2026-12-07).

**Why:** fixes that only patch instances come back on the next sheet; every Lawrence leftover came from the pipeline
failing silently (unknown symbol dropped, half-read name kept, dictionary knowledge no stage read).

**How to apply:**
- Run `singleline_tools/netlist/gate.sh <sheet cfg>` before any apply. It runs census -> netlist -> rule checks ->
  coverage (every symbol/text in the cloud used) -> known answers (<sheet>_golden.json) and refuses a failing job.
- For every reviewer finding: first add a known-answer fact, then teach the general rule / detector / dictionary entry
  (symbol_dictionary.json, detectors.py, blocks.py), then rerun the gate. Never patch the drawing.
- Four guards: rule checks, coverage (nothing unexplained), drawn output (check_draft D1-D7: template defaults,
  pad facing, open ways, census blocks drawn, tie layers, exact radian angles), known answers.
- Tell Kevin which guard would have caught a new error, and tighten that guard. See [[singleline-netlist-pipeline]].

2026-12-07 QC4: the four guards all passed while the DRAWN geometry was bad (no hops, spikes, vaults not holding their switches, labels on lines). A fifth guard, check_geometry.py (G1-G7), now reads the job file itself. Lesson: guard the artifact that gets applied, not only the intent; and look at a CAD render before trusting a passing gate (the render caught a cable along a box edge and labels touching that the first version of the guards allowed).
2026-12-07 QC5: a guard that compares the drafter's output with the drafter's OWN intermediate data (its terminal list) proves nothing; QC4 fixes passed that way while grounds sat off the PME block. Guards must check against independent truth: block definitions (geom.TERM), drawn cables, the map. Also: a reviewer's claim about the map (QC4's "structure box at V5091497") must be checked against a map crop before it becomes a rule or known answer; that one was wrong.

### singleline-geoview-phasing

Kevin can look up a cable's real data (circuit, Phasing, length, ampacity, wire size) in SCE's GeoView circuit viewer
by clicking it on the map. There is no export or API access for us (security), so it is a question for Kevin, not a
data source. 2026-12-07: C106 (pothead 2281297E -> 1-phase dot P5631867, Lawrence) is 2-phase in GeoView. The PDF
reads 1-phase and Ash drew UG3PH, so both were wrong. Under Kevin's rule, 1- and 2-phase UG both draw UG2PH.

**How to apply:** when the PDF does not decide something (phase count most of all), never guess silently. The netlist
marks the cable `verify`, check_netlist R11 and the review sheet's "Check in GeoView" table list it, and Kevin's answer
goes into the sheet's known answers (`<sheet>_golden.json`, citing GeoView), which also clears the question. See
[[singleline-error-prevention]].

**Known SCE limitation (Kevin 2026-12-07):** a PDF exported from the circuit viewer prints 2-phase cable as a solid line
no matter how it is exported, so the PDF alone cannot give phasing and a PDF-only job would fail final QC. Kevin plans
to raise it with SCE. Until then every phase count the PDF cannot prove goes on the "Check in GeoView" list.

### singleline-roads

Roads are built like the netlist: street model (streets.py) → road rules (roads.py) → road guard (check_roads.py, RD1–RD9). As of 2026-12-07 Lawrence draft 2 is guard-clean (0 errors, 16 RD4 wobble warnings) and applied in singleLineTemplate.dwg as its own job (RoyerTest/netlist/law_roads_job.json; handles in law_roads_job.result.json, text handles need a query: colour 157 TEXT + "AT & SF RR" on MISC).

Kevin chose "fix guard errors first" over marking flaws in CAD; his own CAD review of the roads is still pending, so his specific "huge flaws" are not yet captured as road known answers (none exist yet).

Open flaw: parcel lot lines on the map are the same gray/width as street edges and can pair into false short streets (SW corner near E TRUSLOW AVE.).

**Why:** roads must follow the same prevent-don't-patch approach as the netlist [[singleline-error-prevention]].
**How to apply:** redraw = rebuild streets.py → roads.py with --erase (fresh query) → check_roads.py must show 0 errors → apply. Builder and guard share definitions (tee_ahead, lane_d); keep it that way. See [[singleline-netlist-pipeline]].

**2026-12-15 (Royer):** the parcel-line flaw is fixed at the source: a street's two edges are 4-6 page points apart, lines 9+
apart never pair (`--max-width 7.5`). Lawrence's drawn roads still have the old false pairs until redrawn. New rules: road stays
on the street's side of its cable (RD11); one straight shift for a skewed cable (7 ft at the closest, 24 at most) beats steps;
bare names are private streets = "VIA." (Ash); misread names fixed from street_names.json; every track its own RR line, all
labelled AT & SF RR as Ash does; `--neighbor` (cables to stay clear of) and `--drawn` (roads to join).

### singleline-stretch-to-fit-text


A conductor label must fit on its OWN span (e.g. "TO BE REPLACED:4A" on the main -> fuse 1096174E stub, between the
main and the fuse). When the PDF span is too short, stretch the conduit (move everything beyond it along the run);
deviating from the imported PDF length is expected (Kevin, 2026-12-14, TD2564437).

**Why:** labels that overrun onto a neighbouring device or line read wrong; the single line is schematic, so length
is free but text fit is not.
**How to apply:** span needed = longest label of the panels sharing the geometry (existing + proposed) x 2.412 ft/char
+ 3 ft clear each end, measured to the device body (BLF body half 7.6). Gate it: the TD generator
(build_td2564437.py `span_for` / MISFIT) fails the build when any along-line label is longer than its span. Where a run
carries two labels, split the run where both fit before stretching anything. See [[singleline-td-redline-panels]],
[[singleline-drafting-rules]].

### singleline-bold-removal-install-text


Any single line text containing "TO BE REPLACED" (technically a removal) or "IN:" (installed, on the proposed panel)
gets colorIndex 90 so it plots bold in the PDF (Kevin, 2026-12-14, TD2564437). That includes conductor labels, the
"TO BE REPLACED" note, legend lines ("1-TO BE REPLACED:4A", "1-IN:1/0AWCC") and kVA ("IN:75KVA"). EX: text stays normal.

**Why:** plot styles make colour 90 bold; removals and installs must stand out on the plotted PDF.
**How to apply:** set it in the text writer by rule (is_bold), not per label, and gate it: build_td2564437.py fails the
build if such text is not colour 90. Grayed-out text stays gray. See [[singleline-td-redline-panels]].

### singleline-td-redline-panels


2026-12-14 Kevin tested the skill on TD2564437 (C:\civ3dmcp\jobs\Planning\UDS\TD2564437): the source is NOT a circuit map
but an already-drafted SCE single line PDF (EXISTING + PROPOSED panels per TD, blue lines, real text for redlines) with
red planner markups. Task = redraw the red-boxed panel pair in the job folder's copy of singleLineTemplate.dwg with the
redlines applied. The netlist/circuit-map pipeline does not fit; a small per-job generator did
(TD2564437\singleline\build_td2564437.py: PDF points -> 1.25 ft/pt, template-sample copies, job erases its own last result).

Readings the QC reviewer confirmed: circle-cross = OH transformer (SGL_PO_WD_JO_IN, "DELETE XFMR SYMBOL" removes it);
GRAY OUT = colour 8; red EX:/IN: kVA and conductor text become labels; dotted main = SGL-OH3PHwN; proposed panel above
existing. Open: what "GRAY OUT" means is UNSETTLED - Kevin (2026-12-14) says it is usually code for something like the no-plot
layer, but that makes no sense for things drawn on purpose; he is asking the planner. Don't pick a method until he answers.
Also colorIndex 8 does not gray SGL pole/arrow blocks (contents not ByBlock);
RAR block shows empty "Ø SET:/GRND SET:" prompts.

See [[singleline-drafting-rules]].
