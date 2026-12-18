# Single line rules (current, by topic)

This file holds every rule in force. When a correction changes a rule, **edit the rule where it lives and delete what it
replaces**. Don't add a dated paragraph at the bottom. Each rule names its source (Kevin + date, or the Ash drawing) and,
where one exists, the guard that enforces it (R = check_netlist, D = check_draft, G = check_geometry, RD = check_roads).
Unsettled points are in `open-questions.md`. Measured block geometry is in `block_conventions.md`. The pipeline and its
guards are in `../netlist/README.md`. Superseded generator-era notes are in `history.md` and are not rules.

## 0. Precedence
1. Kevin's rules beat the human reference drawing (Ash). Ash was drafted by hand and has errors (conduits leaving and
   re-entering vaults, elbows on every 1-phase pad). The goal is a better Ash, not a copy.
2. The map (PDF) decides **what exists and how it connects**. Ash decides **look and feel** where Kevin has no rule.
3. A fact from Ash that disagrees with the map is rejected and kept under `rejected` in the sheet's known answers
   (P5380189 rotation).
4. Something neither decides (phase count most of all) is never guessed: it goes on the "Check in GeoView" list (§4).
   Any other Ash-vs-map disagreement no rule settles: ask Kevin.
5. Compare with Ash device by device, by label, never by coordinates.

## 1. Job setup and scope
- **Two kinds of job.** A *circuit-map job* (SCE circuit-map PDF pages with red clouds) uses the netlist pipeline. A
  *TD redline-panel job* (an already-drafted SCE single line PDF with planner redlines) uses a small per-job generator (§10).
- **Input:** SCE circuit-map PDF pages, vector drawings with no text layer. The circuit is set by the sheet's title block.
  Green and black on one sheet are the same circuit; colour means nothing for layering. Colour does not tell a sheet's
  own circuit either (Roma's sheet draws Roma black).
- **Scope:** draw only what is inside the red cloud. The "Various" job marks scope with a grey "HIGHLIGHTED AREA OF
  CONSOLIDATED SINGLE LINE" box instead. Draw every run in the cloud (Ash includes the black dashed 2.4KV SL lines).
- **The PDF is the only source.** No GIS or connectivity data will ever be available (security).
- **Template:** `singleLineTemplate.dwg`. Copy samples from its template area and draw below it. Never burst blocks
  unless necessary. Ignore
  `AI Single Line.dwg` (its blocks are burst).
- **Never save the drawing.** Kevin saves.
- **Geometry: map geometry, no condensing** (Kevin 2026-12-07: it muddies corrections). 3 ft per map point
  (`T(x,y) = ((x-150)*3, -(y-290)*3) + origin`). Keep the map's angles, bends and orientation. Condensing will come
  back, but late: it is one of the last things to learn (Kevin 2026-12-17). Don't start it until Kevin says so.
- **Layers:** symbols on `SingleLine`. Conductors are polylines on `CIRCUIT-n`, numbered to match the SGL_LEGEND order.
  Crossovers (SGL_SYM_CROSSOVER) and arrows (SGL_SYM_ARR_DC) go on the CIRCUIT-n layer of their circuit (D6).
- **Circuit numbers:** CIRCUIT-1 is the circuit the job is named for (Ash 4KV), even when another sheet comes first.
  The rest can take any number (Kevin 2026-12-17); keep one circuit one number across the job, and keep the SGL_LEGEND
  order matching. Ash's numbering, for reference: Putter 2, Berlin 3, Hunt 4, Richman 5, Royer 6, Raybestos 7,
  Lawrence 8, Roma 9, Complex 10, Harvard 11, Wealth 12.
- **Existing vs proposed** (Kevin 2026-12-17): draw EXISTING. When it is finished, copy it to empty space east of
  where EXISTING was drawn; that copy is PROPOSED.
  - If the job doesn't mention proposed, the copy is exact; any difference between the two is an error.
  - If the job mentions proposed (a proposed sketch), still make the copy, then adjust it to what the sketch demands.
  - If what the sketch demands is unclear, ask Kevin.
  - TD redline-panel jobs follow their own panel layout (§10).
- **Sheet panels:** NO-PLOT rectangles with match letters. Kevin owns them; the skill may attempt them.
- **Several sheets, one drawing (shared ground)** (Kevin 2026-12-09/15):
  - A device both sheets show is drawn once, by the sheet drawn first (Lawrence owns Fullerton Sub). The other sheet's
    cables end on that block, including an open pole switch's arm (G20).
  - A device that belongs to another circuit (e.g. GS2812 in V5091497, met by Lawrence's fused tap) is drawn by that
    circuit's own sheet, not by the first sheet that touches it. Until then ours ends on its own device (the fuse);
    when that sheet is drawn, ours ties in at its block (Kevin 2026-12-17).
  - One SGL_SUB_SOURCE per substation; every circuit's feeder leaves its circle edge. Its name is the map's "<NAME> SUB"
    beside the circle (Putter A1: GILBERT SUB, not Fullerton).
  - Between two drawn circuits there is no tie arrow; the line continues. Our arrow isn't drawn; the neighbour's is
    erased on our first apply. Two tie arrows are one device only on the same host: several ties share a far
    circuit's name (Richman's WEALTH at PD 0025 is not Ash's WEALTH at PD 0021).
  - A gear switch and vault the neighbour drew (Richman GS4613 in Ash's V5476302): no second switch or vault box; our
    way cables end on the neighbour's ways (same numbering) and turn 3 ft below that vault's floor; never along its
    edge (G20). Guards treat it as drawn (D4, D5, G3, G5).
  - A run that leaves the sheet ends in an arrow on its own layer (`"continue"` override names the next device). A run
    ends off the sheet at the red cloud, and also at the page's own purple frame line, on or past it (Complex C1).
  - A structure box stays off the neighbour's cables (G20).
- **Staging, then linking** (Kevin 2026-12-18, from Hunt on): circuits that share corridors with drawn ones (Hunt runs
  Richman's Walnut poles) are first drawn complete and alone, each in its own staging area above the main frame
  (origin 0, 27000 + 5000·k: Hunt k=1, Raybestos 2, Berlin 3, Complex 4, Harvard 5, Roma 6, Putter 7+), with no
  neighbours and no merging. When every circuit is in, one linking pass places them all into the main frame together:
  parallel corridors 7 ft apart, shared structures drawn once, crossings hopped. Lawrence, Ash, Royer and Richman stay
  in the main frame as drawn.
- **Registration of extra pages:** similarity transform onto page 1, seeded by shared symbols (sub circle, shared PS),
  checked by streets. Use the title-block scale (Richman 430/400). Overview/index sheets fit by streets with the sub as
  anchor. A full-size source map (Ash `00790.pdf`) replaces a small overview page: place it by shared labels and
  rewrite it at normal sheet size with `normalize_page.py`.

## 2. Reading the map
- **Vectors, not pixels:** `extract_page.py` (conductors, poles, boxes, triangles, label clusters, streets, cloud).
  Conductors: stroke width 1.2, green or black. Poles: blue circles. Structure boxes: black 0.48 rectangles.
  Potheads: small filled triangles. Cloud: red (0.86, 0.2, 0.15) width 2. Streets: gray 0.75. Railroads: dark (0.24,
  0.26, 0.36).
- **Text: `glyph_reader.py`, never by eye.** Every letter is an outline in one font, matched against `glyph_dict.json`.
  Check its `--review` sheet. A new sheet style (traced, stair-stepped text): learn mode, label each shape once at full
  resolution, skip (`~`) anything unsure. Then score the reads against a known answer and drop prototypes that give
  confident wrong digits: a "?" beats a wrong number.
- Look-alikes accepted in device numbers: B=8, O=0, S=5, I=1, Z=2. A pole number never ends in F (F → E). Structure boxes may be named S####### (Roma S5303584). There is no
  CS device: "CS####" is a gear switch GS#### (the reader fixes it; Hunt GS4802). J-bar names may carry a letter (J303A).
- **Symbols:** `symbol_census.py --dict symbol_dictionary.json` labels every symbol type and lists unknown ones.
  `extract_symbols.py` / `detectors.py` find fuse zig-zags, ground taps, chevrons, TAP slashes, S-fuses, FI pennants,
  ferro. Check composite and ambiguous types against Ash before trusting a count.
- **Hairline sheets** (every line 0.12): pass `--sym k`; keep symbol strokes (rings, PD/PS circles, X arms, box
  interiors, chevrons, BLF waves) out of the cables.
- **No silent drops.** Every symbol and every text in the cloud must be used by the netlist or explained (coverage guard).
  A detected symbol outside the cloud is out of scope and dropped (Richman FI07802 at PD 0069).
- Read red text too: `glyph_reader.py --fills "0,0,0;0.18,0.18,0.18;1,0,0"` (tie names are red).
- **A page drawn at another scale** (Richman 430/400) has smaller symbols with other stroke counts: label each new
  signature once in the dictionary, from the matching entry on a normal sheet.

## 3. Connectivity (the netlist decides it, nowhere else)
- Only the netlist stage decides what connects to what. Fix connectivity in `build_netlist.py` rules or per-job
  overrides, never in drafting (Kevin approved 2026-12-07).
- **Split at every touch:** ends that meet are one junction; a run through a junction, pole, box or pole switch is split
  there; an A→B→A spike is a stub to the terminal at its tip; an empty pothead or BLF side takes a stub from the run beside it.
- **Symbols first, labels attach:** poles are the map's pole symbols, numbers attach one to one; no phantom devices.
  A label left homeless takes a pole whose label can step to a free pole in reach, or a free pole up to 15% past reach
  (Putter B2 973380E, 4761478E). A number printed right over a BF number heads that BLF's stack, not a pole. 3-digit H
  pole numbers count (689H).
- A cable passing through a pothead is split at tip and tail. A run cornering at a pole is on it.
- Cables that cross inside a structure box (one along, one across) meet there as one junction (Kevin 2026-12-09, as Ash
  V5476301). Parallel through-pairs pass through without a splice (M5091494) (G28, G7).
- Map hop arcs are straightened in the netlist (hops are redrawn by rule, §5), recognised by shape; a half arc past a
  pothead tip is dropped. A tall arc over three or more lines at once (up to 12 units across) is straightened on the
  reader's runs before they are split, so its top never becomes a junction with a line it crosses (Harvard GS2812
  way 4). Two run ends that touch end to end, with nothing else there, are one stroke and join.
- Ring-marker runs: the end span past the last ring pole is a dead end. An end caught by its own pole tees into the run
  beside it. A pothead's free OH side joins the pole switch beside it. Spans swallowed by a pole switch's arms fold into
  the arm end. Potheads (search 20) are matched before ring poles (rings only within 9 with no nearer cross).
- Bridge a collinear gap (up to 45 ft) only when a cable-size label, UG dots or a box sits in it.
- **Dashes of one run join** (Richman 2026-12-18): two collinear dash ends of one colour join across up to 15 ft when a
  ring dot (filled or open) sits in the gap or on either dash, and two UG pieces across up to 12 ft (a dash gap at its
  ticks). This runs before pole switch arms are taken, so a lone dash is never read as an arm (PD 0025). Two dashed
  pieces whose free ends face each other with nothing else there join across up to 15 ft without a dot (Putter B2).
  A gap the reader hooked so no rule can see it is joined by the sheet's `join_runs` override.
- **Lines through symbols** (Putter B2 2026-12-18): a 1-phase dot a line runs straight through splits the line onto its
  feed; a pad right over an empty pothead tip is fed from it. A short stroke from a device back to itself is the
  symbol's own. An open end at elbow chevrons pointing into a box lands on that box. An island line that crosses a
  powered line where the map draws no hop joins it there (an unhopped crossing is a junction). A pothead's drop to the
  line (on from its base, or up out of its tip) is never a pole switch's arm.
- **Ends across a gap** (Putter B3 2026-12-18): an open end facing another cable's end, a BLF's side or a PME's terminal
  across up to 6 units (heading at it, or turning in at elbow chevrons) ends there; facing a BLF side that already has
  its cable it tees into that cable; facing the side of a run up to 3 units ahead it tees into the run. A span from a
  pole to an end that touches nothing, up to 90 ft with nothing near its tip, is where the map line stops (a dead end).
  A piece up to 5 units across a BLF's axis from a junction to a side that already has its cable is a leg of the
  line's hop arc. A cable that ends on a pothead from a corner another cable passes through on its way there meets
  that cable at the corner, off the pothead's axis (Ash 4925993E: junction under the pothead, stub up to its base). A
  cable folding back onto one device gives its far end to the next device's terminal (pothead tip to pad). A ground
  drawn inside an A/B pad is the pad's own. Tie arrows on one switch share its name block when theirs are unread.
- **Never delete a cable on a guess.** A 2-point stub is a leftover only if it is under 30 ft and its far end touches nothing.
- Reading errors go in the sheet's overrides (`drop_runs`, `end`, `linetype`, `text`, `continue`, `drop_devices`,
  `device_on`, `ignore_text`, `split_runs` (cut a reader run the map draws as one stroke for two cables: Harvard run 2),
  `dead_end` (the map line just stops), `add_devices` (with w/h, block, on, tkind, pass_through for a box cables only
  pass through)), each with a reason.
  Drafting conventions go in code as general rules. Never add a per-sheet special case.

## 4. Linetypes and phasing
- Linetype is read **per piece** from the map stroke (`strokes.py`): ticks ≥ 6 per 100 units = UG; dashes ≥ 14 per
  100 units with ink cover < 0.95, or ≥ 7 with cover < 0.85 (long dashes: Richman 6.6KV SL CONTROL) = dashed; else solid. Ring markers along a run = the "wN" linetypes.
- Map → linetype: solid = SGL-OH3PH; solid with rings = OH3PHwN; dashed = SGL-OH1 (never OH1PH); dashed with rings, or
  black dashed SL control = OH1PHwN; dash + ticks = UG3PH. Dashed SL that is ticked and ringed = OH1PHwN.
- Constraints: pothead apex side is UG, base side OH; switch, vault, box and PME cables are UG (even where the map draws
  them solid); JCN/CLP sizes are UG; phase count never rises downstream of the sub.
- **UG phase count from the map's ticks** (Kevin 2026-12-17): the ticks between a UG line's dashes come in groups, and
  the group size is the phase count. 1 tick = SGL-UG1, 2 ticks = SGL-UG1PH (SCE's own 2-phase linetype is mislabelled,
  so we are stuck with UG1PH, not UG2PH), 3 ticks = SGL-UG3PH. This replaces the 2026-12-07 "1-/2-phase UG = UG2PH".
  - Count only free-standing ticks: a tiny piece joined to a dash is a corner joint, not a tick (C103).
  - Groups are pooled along a UG chain through pads, boxes and junctions; the size most groups show wins (at least 2
    agreeing, 2/3 of all). A piece with no ticks of its own (a short jumper) takes its chain's count.
  - Tick evidence beats the inferred "downstream of 1-phase" cap. Without ticks the phase count is inferred and listed
    for GeoView, as before.
- One run, one linetype (R11 linetype flip, R12 linetype vs stroke): split a chain where the pattern changes; join runs of one linetype end to end.
- **Phasing:** a circuit-viewer PDF draws 2-phase cable solid, so the PDF cannot prove phase count (Kevin 2026-12-07,
  being raised with SCE). Any phase count the PDF can't prove is marked `verify` (check_netlist R13) and listed in the review sheet's
  "Check in GeoView" table. Kevin's answer goes into the sheet's known answers, citing GeoView.
- Phase labels (AØ, BCØ…) are drawn only where the map prints them, read like other text. Never inferred. A printed
  phase label sets its piece's phase count, also on a solid ringed run (CØ = SGL-OH1PHwN, Harvard C3).
- "2.4KV SL", "6.6KV SL CONTROL" and "V23" (printed under a phase label, Putter B2; Ash draws it as text) are run notes on their run, not devices.

## 5. Conductor geometry
- **Every cable ends exactly on a block terminal** (way, junction leg, PME terminal, transformer feed, pothead, pole).
  Blocks are placed from their measured terminals (`block_conventions.md`, `geom.TERM`), before the cables.
- **Clean runs** (Kevin 2026-12-01): few vertices like Ash (about 3.3 a run, 90 ft a segment). Simplify before snapping:
  Douglas-Peucker 2.5 ft, no piece under 3 ft (G2). Straight runs are a single segment so UG dots show.
- **Arcs, not chords** (Kevin 2026-12-07): where the map rounds a UG corner, draw a tangent arc of the map's radius;
  sharp corners stay sharp (G9).
- **Keep the map's heading:** no square step where the map runs diagonally (G30). Long slight-slope OH pieces stay
  sloped; an OH diagonal (15 deg or more) stays diagonal into its pole, and a conduit stays diagonal into a 1-phase dot
  (Putter B2). A detour off the run's line and back (a squared map curve) is flattened. An overhead cable whose map
  line heads off toward a pothead's tip side leaves its base square to the axis first (B3 4925993E).
- **A conduit the map draws straight is drawn straight** (Kevin 2026-12-17, P5742958): a structure box on a conduit
  leaving a pothead's tip square to the pothead sits on the DRAWN tip's line (the pothead block is longer than the map
  triangle), up to 15 ft; the run beyond it and the end equipment move with it.
- A pothead's 5 ft stub out of its tip survives run cleaning (G16).
- **No small jogs:** an in-line block (pothead, switch, transformer) under 2.5 ft off its run slides onto the line. End
  equipment (pad, 1-phase dot) on one conduit moves by any jog of 15 ft or less so the conduit runs straight in (G17).
  A customer sub stays put: its last leg comes in level with the centre (G15).
- A conduit never enters a circle symbol; it ends on the edge facing it (G15).
- No run doubles back, no cables too close or tented (G2).
- **Hops** (Kevin 2026-12-01; reference polyline B1F at 28105, 17596 in the template): every crossing gets one (G1).
  Semicircle, bulge 1, 5.33 ft chord centred on the crossed line. Either line may hop (Kevin 2026-12-17):
  - Between circuits, the circuit drawn later hops over the one already drawn (it is drawn on top, and it saves time).
  - Otherwise prefer the line running horizontally (it hops up; a vertical line hops left), if it has room (2.67 ft
    clear of its own corners).
  - A crossing under about 3 ft from an existing hop widens that hop to take both. Skip a hop whose crossing line no
  longer exists. A cable crossing a tie arrow hops its line at least a hop + 2 ft clear of the filled head (crossings at
  13.4 ft or less along the 31.2 ft block); otherwise slide the arrow along its axis (G19).
- **Two circuits on one route are drawn 7.0 ft apart** (Ash measured). The neighbour is drawn first, so ours moves:
  along a shared stretch of 100 ft or more, our line steps out square to 7 ft off it (a corner the stretch reaches moves
  instead; a terminal end never moves). A neighbour's cable that falls between two of our lines: the pair moves
  together, in order and keeping its spacing, to the side away from where the neighbour's cable goes on (Kevin
  2026-12-18, Euclid: Richman's two 6.6KV SL CONTROL lines west, Ash's 2.4KV SL 7 ft east, jog at Valencia). Short
  side-by-side bits next to a crossing stay as drawn (Royer beside Ash near (830, 26000), triaged 2026-12-17). A step
  that makes this spacing is not a G30 step.
- Draw a conductor if its final route is long enough, not its original stroke.

## 6. Devices
Block choice lives in one table (`netlist/blocks.py`); terminals and offsets in `block_conventions.md`.
- **No symbol without map evidence** (Kevin 2026-12-07, G8). E.g. SGL_LBE only where the map draws an elbow.
- **Poles:** SGL_PO_WD_JO_IN wherever the map draws the blue circled cross (and numbered rings on 2.4KV SL / OH-with-
  neutral runs, H and X numbers too); none within 15 ft of a pole switch. Numbers attach by one best assignment
  (reach scales with the sheet, 35 ft up to 100 ft on overviews). An unread number still gets the pole. Red text is never
  a pole number. On a vertical run the number goes beside the pole on the map's side.
- **Potheads (SGL_PH):** OH side at the insertion point; tip 10.5 ft along the rotation, facing the UG cable. Direction
  from the triangle (the vertex that stands apart on the conductor axis is the tip); square within 20°, else the map's tilt. A numbered
  pothead is the SGL_PH alone, no pole block (Kevin 2026-12-01, 4346518E). A cable leaves the tip straight for 5 ft
  before turning (G16). A pothead whose OH side carries a through line sits with its base on that point (G26).
  Blocks of different devices never overlap; a pothead slides back along its own axis (G14).
- **Pole switches:** X = closed (SGL_SW_CL_POLE, line broken at ±13.5 ft arm ends); "| |" or one bar = open
  (SGL_SW_PO_OPEN). On every sheet. The switch sits where its X/bars cross a run, on the DRAWN cable with that segment's
  angle (G22). Arm strokes are symbol lines, not cable.
- **PD/PS circles:** SGL_PO_SW, Visibility1 PD or PS as printed. About 13 ft beside its switch on the map circle's side,
  sliding up to 24 ft to clear lines and its own number (G18, G27). Notes (LOAD BREAK, RO, ISOLATOR) go under it, once
  per printed instance; a note the reader split on one baseline (LOAD | BREAK) is one line, and a note word may sit
  right over the number (Harvard RO over 864037E) or up to 14 units under the circle (Putter B2 LOAD BREAK). A PS/PD
  circle's pole number is never labelled again. A pole switch slides up to 3 ft along its line, its tie arrow with it,
  to give a label on the span beside it room, when its other side has room.
- **Gear switches and vaults:** laid out only by `vault_builder.py` (Ash's 41 vaults) / the netlist drafter; never by hand.
  - SGL_BOX vault round the switch(es); V# above the roof, GS# and ways inside; the block draws its own way numbers.
  - Way cables leave straight down from their terminals, in map order, and turn below the floor, nested; with a tie the
    turns are 16 ft+ below to leave room for the tie name. A way cable that runs up to a line above may exit the roof
    (Kevin 2026-12-01, GS4613 way 2).
  - A conduit never leaves a vault and re-enters it; a way-to-leg cable in the same vault stays inside (G3).
  - Match a cable only to the vault its terminal is in (x AND y). One box per V#; no cable along a box edge (G3).
  - Blocks sharing a vault stay together: junction bar top-aligned with the switch about 20.6 ft beside it (13.3 ft
    beside a 3-way BS), label right above it.
  - Tie ways are drawn open, with an SGL_SYM_ARR_DC pointing down out of the way on the tie circuit's layer and the tie
    name beside it (D4, D6). Slanted blades on the map = open.
  - Vault text never touches cables or block lettering; widen the box to fit.
  - A switch box with no GS number under a red boxed RCS note ("V5093275 / RCS1244 / POS 5", Roma) is a gear switch named
    by its RCS; the note's V# is its vault and "POS n" its position note. 6-way switches: SGL_SW_6W_RAM (ways 3.6 ft apart).
- **3-way BS (SGL_SW_3W):** cables end on T/L/R (±4.8 ft, circle edge); side cables run 9.5 ft out before turning. A
  cable end is matched to a BS by its distance to the circle's edge, not its centre (Complex BS4066 under BOX72).
- **Junction bars:** leg terminals at the measured, uneven x values in `block_conventions.md` (never an even pitch: the
  SGL_CAPs on J495 missed their legs that way), y = −5.3. Ground marks under legs are SGL_CAP r90. A chevron on a
  leg is SGL_LBE.
- **Transformers and pads:**
  - An A/B pad symbol (1-phase DEDF, or with a fuse curl) is a pass-through pad: its cable comes in at A and out at B on
    the block's two terminals. The pad lies along the axis through where its cables meet it on the map: level when they
    meet it left and right, upright when above and below (Roma; Putter A1 P5439154, 2026-12-18). The fused A/B pad's
    LB-ELBOWS visibility draws its elbows; no separate SGL_LBE.
  - Pad box with fuse zig-zag = SGL_TRAN_DE; elbows (LB-ELBOWS-ON) only where the map draws the double chevron on the
    pad's feed, never from the pad shape (Kevin 2026-12-08). Copy the template sample already in the wanted visibility;
    never rely on a visibility edit (G8b). Pad feed side faces its cable (D3). A TRAN_DE P# never crosses the elbows.
  - Filled black dot = SGL_TRAN_BP, **no elbows by habit** (Kevin 2026-12-07; Ash draws them, the map doesn't). Where
    the map does draw >> at a dot, the SGL_LBE sits at the dot's edge turned AWAY from the dot, so its chevrons lie on
    the cable pointing in (Ash P5742958 r180); it moves with the dot (Kevin 2026-12-17).
  - A pad's rotation follows the map symbol / its cable's last run, also at odd angles (P5438567 on the curved
    street: about 215 deg, not squared to 270; Kevin's triage 2026-12-17). Potheads too: square within 20 deg, else the
  map's tilt (Ash 901643E). Guard G13 (a pad is square, or more than 20 deg off square facing its own cable); known answer in law_golden.
  - Horizontal 3-phase = SGL_TRAN_PM (r90). A/B 1-phase = SGL_TRAN_PM_1PH_DEDF_NFUSED; with fuse curl =
    SGL_TRAN_PM_SW_FUSED (3-phase); W without drop dot = 1PH_2SW_NF_LPM. "Label only" P-numbers are PME pad numbers.
  - A transformer hung on a way hangs DOWN from a short UG conduit as long as the map's stem, below the way's elbow;
    never turned away to dodge a cable (G4). SGL_TRAN attaches at its insertion point.
- **PME:** type follows the terminal layout (PME4619 = PME_06, PME0223 = PME_09, PME4737 = PME_01 LB-ELBOWS-ON (Kevin 2026-12-17: Ash's RIGHT was wrong),
  PMH5981 = PME_05 r270). PME_01 deep 2-way box vs PME_05 thin. A PME_05 whose digits were not read (printed at 45
  deg) has its two ends p1 (lower on the page) and p2, matched to the block in order along its axis (PME7774).
- **Fuses, BLF, TAP:** a fuse squiggle with a BF number = SGL_BLF on the line, run broken at ±5.4 ft. The BF number in a
  stack (up to 18 units off) is the BLF's, not an unfused pothead's beside it, and its rating ("20A") is not a cable size.
  An empty BLF side next to an empty pothead side joins straight to it (Roma BLF3 / 1005365E). A BLF with no line through it
  lies along the drop from the pothead above it (Putter B1 BF00047). A pole number printed right over the BF number
  heads its stack, unless it is the pothead's own number (then the pothead heads it, Roma). Pothead with fuse
  (FD) = SGL_PH_FUSED. A fuse the map draws at a corner of a way's cable hangs from that corner of the drawn cable, and
  the cable runs unbroken from the terminal (Kevin 2026-12-08, GS2898 way 1; replaces an "in line" rule; G4). A way the
  map shows with a fuse at the terminal gets SGL_TRAN_FUSED r270. A TAP's X crossing point sits on the conduit and joins
  both runs (G4). **TAP rotation = the run's angle, 0-180** (the block carries the map's slash; run + 60 leaned it the
  wrong way. Kevin's close-up 2026-12-17).
- **Reclosers** (Putter B3 RSR 6430, as Ash drew it): an RSR circle is SGL_RSR_RAR "RSR_OPEN CONFIG. IN SERVICE"
  (block_conventions). Its line lands on the open end beside the circle; its box strokes go; a free tie arrow hangs off
  it; ratings (720A/180A) go to PHASE_VAL / GRND_VAL, its notes (LOAD BREAK, LVA N NR) and pole number are text.
- **Fault indicators:** a red LM#### pill (line monitor, LM0560A beside RCS 0560) is drawn as an SGL_OH_FI, as Ash
  does. A pole number printed right over an FI's number is its STRUCTURE_NUMBER (Berlin 1204066E over
  RFI01347); it wins over the nearest pole. "POS.n" printed under an FI's number means it sits on way n of the gear switch it points at
  (Hunt FI06009 "600A POS.1" on GS1307). SGL_OH_FI tip at the map's tip, SingleLine leader to the conduit where the map's leader lands
  (bent if the map's is). STRUCTURE_NUMBER = the pole's number, empty when that number is on a PD/PS circle.
  ADAPTABLE = FI CURRENT_RATING.
- **Capacitor banks:** red kVAR box + red letter on its leader = SGL_CAPBANK; F = Fixed, A = Automatic, S = Switched
  (visibility is spelled `Autometed/Switched/Fixed`). Bank 20 ft beside the line on the map's side (up/down side kept, max 16 ft), mirrored if right of
  the line, SingleLine leader traced on the map's red line. Exception: when the bank's lead ends a cable on the map
  (0221838), the insertion goes on that cable end, mirrored if the bank lies right, no leader.
- **Primary meter:** green "M" circle = SGL_PRI_MTR; pole → fuse → M chain, lead tip on the feeding pole, STRUCTURE_NUM =
  pole number, RCOC / FUSED under it; the 2.4KV SL network leaves the M circle.
- **Other symbols** (Ash-confirmed): "S" in triangle = SGL_SIG_CRI; quartered circle = SGL_FERRO; "C" in circle =
  SGL_SUB_CUST_PP; "T/L/R" circle = SGL_SW_3W (LTR-UP); circle with fuse curve = SGL_BURD_SW_FUSED (+ its own SGL_TRAN).
- **Substation:** one SGL_SUB_SOURCE, name beside the circle; a small square on the circle is part of the sub.
- **Structure boxes:** JBARS printed under a box's number is drawn under it (Ash X5600261). Elbows into a box sit at its
  wall on that cable. A box grown for a turn a later pass removed goes back to 8 x 6.
- **Structure boxes (layout):** sit ON their cable, widened to hold two parallel runs (G24, G7); a cable that turns inside the box
  on the map turns inside the drawn box (G31); a jog inside a box moves out; a cable end inside a box is finished. Small
  boxes 8 × 6. Box labels on the side the map shows. Through-pairs cross the box on lanes at the map's own spacing when
  it is wider than 2.5 ft (Richman V5734617: 350 JCN and 1/0 JCN 8 ft apart). A short step (up to 8 ft) just past a
  small box on a run through it goes inside the box, which grows to hold both levels 2.5 ft clear (Richman V5565002);
  not on a conduit to end equipment, which moves with its conduit instead (P5742958) (G24, G31). Cables ending in a
  small box from one side keep their map spacing (4 ft or more apart) across that side, and the box grows to hold them
  (Harvard X5091711). A box the map draws vault-size (16 ft+) grows to hold a turn just past it (Complex BOX?2).
  A UG run slanting into a box stays one sloped piece when it leans 15 deg or more, or 10 deg or more over 100 ft
  (Putter A1 C16, 11 deg for 120 ft, was squared into a 23 ft jog); shorter shallow pieces are squared.
  A step is pulled inside a box only when the run carries on square past it; a step onto a sloped piece stays
  outside (Putter B1 V5202157).
- **Ties:** pole-switch tie = SGL_SYM_ARR_DC at the arm end on the tie side, pointing away along the line, on the tie's
  layer, tie name lines (the map's red text, not its red cable size) stacked at the tip; no extra tie cable. The arm
  end is measured along the drawn switch, also on a slanted line (RCS 5861). Several tie arrows on one gear switch share
  the one name block beside them (Putter GS5700: SHANK GILBERT, 32 units off). A cable corner too close to a tie stem
  for a hop slides its short leg clear (Putter C6). "UNKNOWN",
  or a red cable size on the tie's stub (Richman 2/0 C), is the tie cable's size: read, not drawn (Ash draws none).
- **Template defaults never survive** (D2); dynamic angles are exact radians (D7).

## 7. Text and labels
- **Every map text is drawn exactly as often as the map has it** (G5), and used by the netlist (coverage).
- Line text (cable sizes, phases, street names): TEXT 3.2, centred on its own segment, 2.7 ft off the line, rotated with
  it. Horizontal runs: above. Never upside down; never past 100° (G25). Vertical runs: always on the left, reading
  up (Kevin 2026-12-17), phase labels included.
- **A label fits on its own span** (Kevin 2026-12-14, G29). If the span is too short, stretch the span (move what's beyond
  it along the run); lengths may leave the PDF's. Where a run carries two labels, split it where both fit first.
  Needed span = longest label of the panels sharing the geometry (existing + proposed) × 2.412 ft + 3 ft clear
  each end, measured to the device body (BLF body half 7.6).
- Labels keep 0.5 ft clear of lines, blocks and each other (G6), 1 ft where there is room; never on a road line (G32).
- Pole, structure and device numbers centred about 7 ft above the symbol by default; below or beside when above is
  crowded or a line is in the way, as Ash's drafter does (Kevin 2026-12-17). Neighbours alternate above/below when
  they crowd. Device labels (GS#, J#) centred over the block's ways, about 3.6 ft above the way numbers.
- Template text turns about a point H/3 below its baseline: place rotated text with `geom.text_turn_fix`.
- **Bold removal/install text** (Kevin 2026-12-14): any text containing "TO BE REPLACED" or "IN:" is colorIndex 90 (plots
  bold), set by rule in the text writer. EX: text stays normal. Grayed-out text stays gray.
- Text size: 3.2 high, 2.412 ft per character (Ash's Standard style; `geom.H`, `geom.CW`).

## 8. Roads and railroads
Model → rules → guard: `streets.py` → `roads.py` → `check_roads.py` (RD1–RD11). Builder and guard share definitions.
- Draw every street inside the cloud from the map's gray strokes (deduped: each is stroked twice), on SingleLine, colour 157.
- Two street edges pair into one centreline only up to 7.5 page points apart (real streets 4–6; parcel lines 9+).
- Where a cable runs along a street, the road is the street's own shape moved 7 ft off the cable, on the street's own
  side (RD7, RD11), even where Ash draws it on the other side (Kevin 2026-12-18: Royer S LEMON ST. stays east of
  the cable, as the map has it). One straight shift (7 ft at the closest point, 24 at most; Kevin 2026-12-18) beats steps; roads step only at
  intersections. The far edge line is dropped. Where a cable runs between two streets, keep both.
- Roads follow the street, not the cable's jogs. They bow square round blocks (RD3), stop at the cloud, never double back (RD9).
- Cross streets end on the moved road (RD5). Stubs under 12 ft past a crossing are cut.
- **Names:** colour 157, on top of their road (RD6), one per map label, Ash form with a trailing period ("S LEMON ST.",
  "E ELM AVE."). A bare name is first completed with the suffix the
  same street carries elsewhere on the sheet (LEMON → N LEMON ST.); only a name with no suffix anywhere is a private
  street ("MAGNOLIA VIA."). Per-job `--names` fixes exceptions (Royer: N LEMON in the park = LEMON VIA.). Misread names are corrected from `street_names.json`.
- **Railroads:** each track becomes one RR centreline (linetype RR) on MISC, bowed round vaults, over (clear of
  the V#) or under (clear of tie names), whichever is nearer (RD8). Labels (AT & SF RR)
  on MISC about 6.5 ft off the line. Railroads are label obstacles.
- Order when cables change: roads, then the gate (labels move off roads), then roads again.

## 9. Applying to the drawing
- **Copy template samples, never insert by name** (inserts by name come out invisible). Exception: the TAP block.
- Dynamic angles must be exact radians (`math.pi / 2`, not 1.5708), or the apply fails mid-job (D7).
- A failed apply still commits its creates and copies: re-query before rebuilding.
- Redraw = erase only what that sheet's last apply made (`own_erase.py` on its `.result.json`). Never a window query.
- The drawing query returns at most 100 vertices per polyline: never read a long cable's end from a query.
- Job polylines store colour as `colorIndex`.
- SGL_BOX grows from its lower-left corner at local (−10, −7.2); Distance2 = width, Distance1 = height.

## 10. TD redline-panel jobs (first seen TD2564437, 2026-12-14)
- Source is an already-drafted SCE single line (EXISTING + PROPOSED panels, real text) with red planner markups. Task:
  redraw the red-boxed panel pair in the job folder's copy of the template with the redlines applied.
- Per-job generator (`TD…\singleline\build_<td>.py`): PDF points → 1.25 ft/pt, template-sample copies, the job erases its
  own last result. Proposed panel above existing.
- Readings: circle-cross = OH transformer (SGL_PO_WD_JO_IN; "DELETE XFMR SYMBOL" removes it); red EX:/IN: kVA and
  conductor text become labels; dotted main = SGL-OH3PHwN. The RAR block shows empty "Ø SET:/GRND SET:" prompts. Bold and stretch rules (§7) apply and are gated.
- "GRAY OUT" (Kevin 2026-12-17, for now): make it gray, colorIndex 8, as on TD2564437. What planners really mean by
  it is still unknown. colorIndex 8 does not gray SGL pole/arrow blocks (their contents aren't ByBlock); say so in the
  report when a grayed item is one of those.

## 11. QC and learning
- **Gate before every apply:** `bash netlist/gate.sh <sheet cfg>`. It refuses a job that fails rule checks, coverage,
  drawn output (D1–D7), drawn geometry (G1–G32) or known answers.
- **After any tool change:** `bash netlist/regress.sh <scratch> law ash royer` (re-drafts finished sheets, prints what
  would change, applies nothing).
- **Learn once** (Kevin 2026-12-07, "solve how to prevent these errors"): for each finding, (1) add the known answer to
  `<sheet>_golden.json`, (2) fix the rule / detector / dictionary entry, (3) rerun the gate, (4) edit this file. Tell
  Kevin which guard would have caught it and tighten that guard.
- Guards check against independent truth (block definitions, drawn cables, the map), never the drafter's own
  intermediate data. Guard the job that gets applied, not only the intent.
- Check a reviewer's claim about the map against a map crop before it becomes a rule or known answer.
- Check any new linetype rule against Ash before keeping it.
- **Measure against a human drawing** with `netlist/compare_human.py` (device recall, block agreement, cable coverage,
  linetype agreement, plus a keyed list of differences). Kevin's triage verdicts live in `<sheet>_human_triage.json`.
  A difference marked "ours" is not reopened; "human" is owed a rule, known answer or override.
  Scope the human side by sheet text (`--text`/`--atlas`): a human device whose number the map prints only on another
  circuit's page belongs to that circuit's sheet, even on a shared route; it is left out, not triaged.
- Look at a CAD render of each spot Kevin raised before trusting a passing gate. The `singleline-qc-reviewer` agent
  reviews each finished area against Ash and the map.
