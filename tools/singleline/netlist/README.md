# Single line pipeline v2: Read → Netlist → (Layout) → Draft

Started 2026-12-07 as a prototype on Lawrence (Ash PDF page 10). Condensing is **off** by Kevin's decision: geometry
is the map's (3 ft per reference unit) so corrections can be traced straight back to the map.

| Stage | Tool | Output | Decides |
|---|---|---|---|
| 1 Read | `glyph_reader.py`, `extract_page.py`, `auto_inventory.py` (unchanged) | `p<n>_extract / _inventory / _text.json` | strokes, symbols, text |
| 2 Netlist | `netlist/build_netlist.py` | `<sheet>_netlist.json` | **what connects to what**, linetype, labels on each cable |
| 2b Check | `netlist/check_netlist.py` | findings (exit 1 on errors) | rules as tests |
| 2c Review | `netlist/review_netlist.py` | overlay PNGs + `netlist.md` | a person checks / writes overrides |
| 3 Layout | (not yet: map geometry is used as is) | | |
| 4 Draft | `netlist/draft_netlist.py` | civil3d_entity job | block placement, terminal snapping, text |

Rule of the pipeline: **only stage 2 decides connectivity.** The drafter draws every cable from one block terminal to
another, so a loose end in the drawing can only come from an `open` end in the netlist.

## Netlist format (`*_netlist.json`)
- `devices`: id → {kind (sub, gear_switch, pme, bs_switch, box, transformer, tie, pothead, pole, pole_switch, blf, fi),
  pos (ref units), label, kind-specific fields}.
- `edges`: cable pieces {id, a, b, pts, linetype, why, labels, len_ft}. Ends `a`/`b` are
  `<device>.<terminal>` (e.g. `GS2979.way3`, `PH:1659859E.apex`, `4078772E.pole`, `X5177783.on`),
  `J<n>` (junction / tee), `E…` (leaves the sheet) or `O…` (**open: a read error**).
- `bonds`: devices at one spot (pole switch on its pole, tie arrow under a way).
- `symbol_runs`: reader strokes removed as symbols (pole-switch arms), with the reason.

## The three netlist rules (2026-12-07, from the first QC pass)
1. **Split at every touch.**
   - Ends that meet become one junction.
   - Any run passing through a junction, pole, box or pole switch is split there.
   - An A→B→A spike becomes a stub to the terminal at its tip.
   - An empty pothead or BLF side takes a stub from the run beside it.
2. **Symbols first, labels attach.**
   - Poles are the map's pole symbols; numbers attach one-to-one.
   - A leftover pole number goes to an unnamed pothead, or is recognised as a PS-circle label.
   - "Label only" P-numbers are PME pad numbers.
   - Capbanks come from red text (kVAR, letter, equipment and structure numbers).
   - A pole switch sits at its own strokes when the reader's point is more than 8 units away.
   - Fuse squiggles, ground taps and chevrons are devices attached to what they touch.
3. **Linetype per piece** (`strokes.py`), read from the map:
   - Ticks of 6 or more per 100 units = UG.
   - Dashes of 14 or more per 100 units with ink cover under 0.95 = dashed (1-phase OH).
   - Otherwise solid.

   Then the constraints:
   - Pothead apex side is UG, base side is OH.
   - Switch, vault, box and PME cables are UG.
   - JCN/CLP sizes are UG.
   - Phase count never rises downstream of the sub.
   - 1- and 2-phase UG is drawn as UG2PH.

Lawrence after the rules: 24 errors → 0. The network is one connected piece. The overrides accept 2 map dead-ends and
add 1 customer sub.

## Three guards: errors cannot pass silently (Kevin 2026-12-07: "solve how to prevent these errors")
Root cause of every leftover error: the pipeline **failed silently**.
- A symbol it did not know was simply left out.
- A half-read name went through truncated.
- The dictionary already knew SIG_CRI, PME_05/09, TRAN_PM and the customer sub, but no stage read it.

The guards make silence impossible. `gate.sh <cfg>` runs them all and refuses to hand over a job that fails:

1. **Coverage: nothing unexplained** (`check_coverage.py`).
   - Every census symbol inside the cloud must have a netlist device of that block nearby.
   - Every reader text inside the cloud must be used by the netlist: a label, number, cable label, tie name block,
     street name or decoration.
   - Anything else is an ERROR with a crop.
2. **Known answers** (`golden_test.py`, `<sheet>_golden.json`).
   - Every fact a reviewer or Kevin confirms becomes an assertion: device attributes, connections, linetypes, the
     blocks actually drawn.
   - Add the fact **before** fixing the error. A fix that breaks an old answer fails.
3. **Learn once.** A new shape is taught in exactly one place, and every later sheet and job gets it:
   - `symbol_dictionary.json`: shape signature → block, plus `decor_text` patterns.
   - `detectors.py`: shapes that touch other symbols (⊥ ground, TAP slash, S-fuse, FI pennant and leader, ferro).
   - `blocks.py`: the one block-choice table, plus companions such as BURD → its own SGL_TRAN.

4. **What was drawn** (`check_draft.py`). The netlist guards cannot see drafting faults; the third QC found six of
   them. The drafter records every block it places, and this check fails the gate on:
   - D1 any drafter issue
   - D2 a block that keeps a template default attribute
   - D3 a pad whose feed side faces away from its cable
   - D4 an open way drawn closed
   - D5 a map symbol (census, composites included) with no drawn block
   - D6 a tie arrow or name line off the tie circuit's layer
   - D7 a dynamic angle that isn't an exact radian value

Workflow when the gate fails:
1. Read the finding.
2. Write the known answer.
3. Teach the rule, detector or dictionary entry.
4. Run the gate again.

Never patch a drawing, and never add a per-sheet special case unless it's an override with a reason.

Lawrence on 2026-12-07 (law_job.json applied):
- rule checks 0 errors
- coverage 0 unexplained (was 84 when the check first ran)
- drawn-output check 0 errors
- known answers 86/86

One fact QC3 proposed was rejected because it came from Ash and disagrees with the map (P5380189 rotation). It is kept
under `rejected` in the golden file with the reason.

## Compare with a human drawing (`compare_human.py`, 2026-12-17)
A measurement, not a gate: how close a drawn sheet is to a finished human single line (Ash, Various).
- Ours = exactly what the sheet's applies made (handles from its `.result.json` files), read from a fresh drawing query.
- Device numbers (attributes, and ID text assigned to the nearest block that the number's prefix allows) register the
  two drawings with a local median shift, so a locally condensed human drawing still lines up.
- Output: score (device recall, block agreement, cable coverage, linetype agreement), `<out>.md` with every difference
  keyed (missing, extra, block, linetype, missing/extra cable, visibility, rotation, attribute, label side, position),
  `<out>.json`, and with `--png` an overlay (ours blue, human orange, items numbered).
- Sheet text (`--text <sheet page>_text.json --atlas "<all pages>_text.json"`, glyph_reader.py reads): a human
  device whose number is printed only on other map pages is another circuit's device on a shared route and leaves the
  scope, listed under "left to other sheets". A pole-switch tag (SGL_PO_SW) lends its numbers to the bare switch
  symbol it labels. Unprinted numbers and matched devices stay in. With it (2026-12-17) Royer drops Raybestos's three
  pole switches (recall 0.78 to 0.88) and Ash 4KV five devices from pages 1, 5/8, 9 and 14 (0.92 to 0.96).
- Verdicts: `<sheet>_human_triage.json` `{"<key>": {"verdict": "human|ours|neither", "note": ...}}`; decided keys are
  counted, not listed.
- First scores (Ash human, 2026-12-17): Lawrence recall 0.84, blocks 0.98, cable 0.75, linetype 0.95; Ash 4KV 0.87 / 0.98 /
  0.73 / 0.85; Royer 0.78 / 1.0 / 0.55 / 0.89. Most cable differences are around vaults and in loops, where the human
  re-laid the route rather than following the map.

## Checks (`check_netlist.py`)
- R1 open end (or accepted by override)
- R2 fold-back
- R3 two cables on one way
- R4 unconnected equipment
- R5 pothead OH/UG sides
- R6 linetype vs printed size/phase; way cables UG
- R7 islands (no sub, tie or sheet edge)
- R8 unread labels
- R9 linetype consistency: pothead sides, map stroke vs final linetype
- R10 symbol census: unattached fuses/taps/elbows, capbank leads, labels with no symbol, unplaced pole numbers, ties
  on nothing

## Overrides (per job, written from the review sheet; they win over everything inferred)
```json
{
  "drop_runs": [17],                       // reader run index that is a symbol, not cable
  "end": {"42:b": "GS2979.way3"},           // force run 42's end b onto a terminal
  "linetype": {"C57": "SGL-OH1"},           // edge id or run index -> linetype
  "drop_devices": {"BLF1": "why"},           // a device the reader made from something that is not one (Hunt: hop arcs)
  "device_on": {"FUSE1": {"on": "J637A.way2", "why": "..."}},   // re-host a hanging symbol on the terminal the map shows
  "ignore_text": [{"text": "40A", "at": [x, y], "why": "..."}]   // map text that belongs to something outside the cloud
}
```
Reading errors (a misread number, a stroke that is a symbol) belong in overrides. Drafting conventions belong in the
code as general rules.

## Run (Lawrence)
`bash _analysis/netlist/law.sh` (build + check + review sheet), then
`python singleline_tools/netlist/draft_netlist.py _analysis/netlist/law_netlist.json RoyerTest/netlist/law_jobN.json --origin 0,27000 --erase <last query>`.
Drawn in singleLineTemplate.dwg at x 418..1300, y 26075..27723.

## Guard 5: drawn geometry (QC4, 2026-12-07)
`check_geometry.py` reads the job that will be applied, not the drafter's intent. Shared definitions are in `geom.py`:
block footprints from the template extents, text boxes, crossings, the run cleaner and the label gap. The drafter
uses the same definitions to place things clear.
- G1 no crossing without a hop
- G2 no run that doubles back, no piece under 3 ft
- G3 vaults hold their equipment and internal cables, one box per V#, no cable along a box edge
- G4 hosted symbols on their terminal
- G5 every map text drawn exactly as often as the map has it
- G6 labels clear of lines, blocks and each other (0.5 ft gap)
- G7 box through-pairs drawn apart

What each QC4 finding became is in `_analysis/netlist/law_review/qc_review4.md`.

## Roads (2026-12-07, Lawrence draft 2: guard clean)
Built the same way as the netlist: a model first, then rules, then a guard. Where the builder and the guard test
the same thing they share one definition (`tee_ahead`, `lane_d`, the 2 ft parallel-cable sampling).
- `streets.py`: the street model.
  - Gray street strokes are read straight from the PDF, deduped (each is drawn twice).
  - Medial pairing: each edge sample meets its facing parallel edge, and the midpoints chain into one centreline per
    street, through intersections and round curves.
  - One street, one centreline: a medial whose corridor touches a longer street's corridor, running parallel, is a
    third edge line (median, lane line) and goes.
  - A single edge line carrying on from one edge of a two-edged street is that street continuing: it moves half the
    width onto the centreline and chains on.
  - A street never doubles back: a line is split at turns over 100 deg, and the cut pieces under 45 ft are dropped.
  - Single-line local streets stay as they are.
  - Each street gets the names the map prints on it, in Ash form.
- `roads.py`: the road rules.
  - R-SHIFT: a cable "runs along" a block where it stays parallel (|cos| > 0.96) for 8 ft or more, which is the same
    test as RD2. The road keeps 7 ft from every such cable and sits exactly 7 ft from the nearest point of the nearest
    one, so a cable skewed to the street is 7 ft off at its closest end. One shift covers the whole street when that
    works (7 ft at the closest point, 24 at most), so roads step only at intersections.
  - R-TEE:
    - Cross streets end on the moved road, including ends the map stops at a wide street's edge (within its half
      width + 6 ft).
    - Ends whose line runs into a road within 30 ft are carried onto it.
    - Stubs under 12 ft past a crossing are cut.
    - Two pieces of one street facing each other (30 ft ahead, up to 10 ft sideways) are joined.
  - R-BOW: touching blocks (within 3 ft) are one obstacle. A road bows square round it on the side with fewer
    cable crossings and parallels, then the shallower side.
  - R-CLIP: roads stop at the cloud.
  - R-NAME: one name per map label, completed (LEMON becomes N LEMON ST.; streets carry the completed name), slid to
    a clear spot.
  - R-RR: the rails become one RR centreline on MISC, bowed over vaults.

  Output is a separate job (`law_roads_job.json`), so roads redraw without touching the netlist drawing.
- `check_roads.py`: the road guard.
  - RD1 names drawn
  - RD2 road on a cable, measured as the true extent of the close run. A dogleg of 14 ft or less where the cable
    crosses the road is INFO.
  - RD3 road through a block
  - RD4 wobble
  - RD5 tees hold: an end that runs into a road within 30 ft, or stops within 12 ft beside one, is an error
  - RD6 name on its road and clear
  - RD7 7 ft from the nearest cable running beside the block
  - RD8 railroad clear of vaults
  - RD9 no road doubles back

  Lawrence: 0 errors and 16 wobble warnings (`_analysis/roads/law_roads_checks.txt`). Known gap: in the
  south-west corner the map draws parcel lot lines in the same gray and width as street edges. Two lot lines can pair
  into a short false street (the diagonal north of E TRUSLOW AVE.). There is no rule for that yet.
- `review_roads.py`: renders roads, cables, blocks and names for review.

## Sheets on shared ground, and roads that join (2026-12-15, Royer beside Lawrence and Ash)
A sheet config may name the sheets drawn before it: `NEIGHBOR` (netlist + job) and `ROADS` (roads report).
- A device both sheets show is drawn once, by the first sheet. Cables end on that block, also on an open pole switch's arm.
- Between two drawn circuits there is no tie arrow: ours is not drawn, the neighbour's is erased on our first apply, the
  line continues.
- A run that leaves the sheet ends in an arrow on its own layer (`"continue"` in the overrides names the next device).
- `own_erase.py` gives the erase list for a redraw: only what that sheet's last apply made, never a window query.
- **Run `regress.sh <scratch dir> law ash royer` after any tool change.** It drafts the finished sheets in a scratch
  folder, runs their gates and prints what would change. Nothing is applied.

Rules added with guards:
- G20 a structure box is off the neighbour's cables. G29 a cable size fits on its own span, else stretch the span.
- G30 a conduit keeps the map's heading: no square step where the map runs diagonally. G31 a cable that turns inside a box
  on the map turns inside the drawn box (the box widens). G32 no road line through a label.
- Labels keep 1 ft of air where there is room, and never stand past 100 degrees.
- The template text turns about a point H/3 below its baseline: `geom.text_turn_fix` places a rotated copy where it was meant.

Roads (`streets.py` -> `roads.py` -> `check_roads.py`):
- Two street edges pair only up to 7.5 page points apart (`--max-width`). Real streets measure 4-6; parcel lines and lanes
  side by side measure 9 or more. This fixes the false short streets noted as a known gap above.
- A road stays on the street's own side of its cable (RD11). One straight shift serves a cable skewed to the street: 7 ft
  off at the closest point, 24 at most.
- `--neighbor` adds another sheet's cables to keep clear of; `--drawn` leaves another sheet's ground to its roads and joins
  them at the edge.
- A bare name is a private street ("MAGNOLIA VIA.", as Ash). Names one letter off are put right from `street_names.json`.
- Every railroad track becomes its own RR line, two rails or one.
- When cables change: roads, then the gate (labels move off the roads), then roads again.
