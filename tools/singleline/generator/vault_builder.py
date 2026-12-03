# Shared vault builder (2026-12-01). One place for how a gear-switch vault is laid out, measured from the 41 vaults in
# the finished Ash drawing (_analysis/ash_vaults.json), instead of each sheet's own guesses. exec()'d by page parts.
#   block      the switch block draws its own way numbers: no extra "1 2 3" text
#   GS#        left-aligned 1.5 ft left of the block's left edge... at block top + 1.5 (Ash: RAM 15.5, RAG 17.0)
#   box        block extents - 5 ft (left), + 2.5 ft (right), floor 3 ft under the switch (32 ft with a tie: the
#              arrow hangs inside), roof block top + 6.5 ft; a structure box the map draws on a line above the
#              switch (V5476302 over GS4613) is taken inside the vault rather than drawn on its own
#   V#         left-aligned at the box's left + 2.4, 1.7 ft over the roof
#   tie        SGL_SYM_ARR_DC r270 at the way terminal on the tie's layer; its name lines left-aligned 5.9 ft left
#              of the arrow, 5.8 and 10.7 ft under the floor (Ash GS6083 / HARVARD FULLERTON)
#   way cables leave through the floor and turn below it, nested so the way nearest the turn side turns first
#              (Kevin, V5091495): legs that turn inside the vault drop to floor - 6, -10, ... (tied: floor - 2 ...)
BLOCK_EXT = {"SGL_SW_2W_RAM": (0.0, 0.0, 10.8, 14.0), "SGL_SW_3W_RAM": (-3.6, 0.0, 10.8, 14.0),
             "SGL_SW_4W_RAM": (-3.6, 0.0, 14.4, 14.0), "SGL_SW_5W_RAM": (-3.6, 0.0, 18.0, 14.0),
             "SGL_SW_6W_RAM": (-3.6, 0.0, 21.6, 14.0), "SGL_SW_3W_RAG": (0.0, -0.9, 19.0, 15.2),
             "SGL_SW_4W_RAG": (0.0, -0.9, 22.8, 15.2), "SGL_SW_5W_RAG": (0.0, -0.9, 26.6, 15.2)}   # measured (query extents)
def _left_text(s, x_left, y_base, layer=SL, color=None):
    """Ash positions are left-aligned on the baseline; tx() centres"""
    tx(s, x_left + CW * len(s) / 2, y_base + 1.6, layer=layer, color=color)
def compose_vault(block, ins_pt, terms, ties, gs_name=None, v_name=None, include_rect=None, floor_y=None, draw_box=True):
    """Draw the switch's vault box, its labels and tie arrows. ties: {way: (layer, [name lines])}.
    Returns the vault rectangle (x0, y0, x1, y1) in drawing-local feet."""
    ex = BLOCK_EXT.get(block, (-3.6, 0.0, 14.4, 14.0))
    bx0, by0, bx1, by1 = ins_pt[0] + ex[0], ins_pt[1] + ex[1], ins_pt[0] + ex[2], ins_pt[1] + ex[3]
    x0, x1 = bx0 - 5.0, bx1 + 2.5
    y0 = ins_pt[1] - (32.0 if ties else 3.0)
    if floor_y is not None: y0 = min(y0, floor_y)       # a cable that stays inside the vault sets its floor
    y1 = by1 + 6.5
    if include_rect:                                     # the vault's own box on a line above the switch
        rx0, ry0, rx1, ry1 = include_rect
        x0, x1, y1 = min(x0, rx0 - 3.0), max(x1, rx1 + 3.0), max(y1, ry1 + 3.0)
    if draw_box: ins("SGL_BOX", x0 + 10.0, y0 + 7.2, dyn={"Distance1": round(y1 - y0, 3), "Distance2": round(x1 - x0, 3)})
    if gs_name: _left_text(gs_name, bx0 + 1.5 if ex[0] < 0 else bx0 + 0.7, by1 + 1.5)
    if v_name: _left_text(v_name, x0 + 2.4, y1 + 1.7)
    labelled = set()
    for k, (layer, words) in sorted(ties.items()):
        t = terms[k]
        try: DRAWN_ARROWS
        except NameError: globals()["DRAWN_ARROWS"] = []
        # one tie arrow per way: ways are 3.6 ft apart, so only an arrow on this very way counts (GS4856 lost 2 of 4)
        if any(math.dist(t, q) < 1.5 for q in DRAWN_ARROWS): continue
        DRAWN_ARROWS.append(t)
        ins("SGL_SYM_ARR_DC", *t, rot=270, layer=layer)
        TIE_SEGS.append((t, (t[0], t[1] - 31.2)))
        words = list(dict.fromkeys(words))               # "SHADOW / SHADOW" -> one line each
        key = (layer, tuple(words))
        if key in labelled: continue                     # ways tying to the same circuit share one two-line name
        labelled.add(key)
        for j, w in enumerate(words): _left_text(w, t[0] - 5.9, y0 - 5.8 - 4.9 * j, layer=layer)
    return (x0, y0, x1, y1)
def lower_way_legs(rect, drops, tied, keep=()):
    """drops: [(ci, end, terminal)] of the cables joined to this vault's ways. A leg that turns inside the vault (or
    less than 4 ft under its floor) is lowered under the floor, nested; the leg's far end keeps its place and a
    vertical jog joins it back (no diagonals). Works on the global CH."""
    x0, y0, x1, y1 = rect
    legs = []
    for ci, end, t in drops:
        if ci in keep: continue                         # runs to the vault's own box on the line: stays inside
        seq = CH[ci] if end == 0 else CH[ci][::-1]
        j = 0
        while j + 1 < len(seq) and abs(seq[j + 1][0] - t[0]) < 0.01: j += 1
        if j + 1 >= len(seq) or seq[j][1] > t[1] + 0.5: continue
        if seq[j][1] <= y0 - 4: continue
        k = j
        while k + 1 < len(seq) and abs(seq[k + 1][1] - seq[k][1]) < 0.05 * abs(seq[k + 1][0] - seq[k][0]) + 0.6: k += 1
        if k == j: continue
        legs.append((seq[k][0] < seq[j][0], t[0], ci, end, j, k))
    moved = 0
    for go_left in (True, False):
        grp = sorted([g for g in legs if g[0] == go_left], key=lambda g: g[1], reverse=not go_left)
        for rank, (_gl, _x, ci, end, j, k) in enumerate(grp):
            seq = CH[ci] if end == 0 else CH[ci][::-1]
            y_new = y0 - (2.0 if tied else 6.0) - 4 * rank
            seq = seq[:j] + [(p[0], y_new) for p in seq[j:k]] + [(seq[k][0], y_new)] + seq[k:]
            CH[ci] = seq if end == 0 else seq[::-1]; moved += 1
    return moved
