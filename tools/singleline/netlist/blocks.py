"""Block choice for every netlist device: ONE table, decided in the netlist stage and tested, never in the drafter.

The symbol census (dictionary-labelled map shapes) wins when it has seen the device's own symbol; otherwise the rules
below. Each rule cites where it came from, so a wrong block is fixed here once for every sheet.
"""

SIMPLE = {
    "pole": "SGL_PO_WD_JO_IN", "sub": "SGL_SUB_SOURCE", "cust_sub": "SGL_SUB_CUST_PP", "box": "SGL_BOX",
    "tie": "SGL_SYM_ARR_DC", "capbank": "SGL_CAPBANK", "blf": "SGL_BLF", "fi": "SGL_OH_FI", "fuse": "SGL_TRAN_FUSED",
    "tap_tran": "SGL_TRAN", "pri_meter": "SGL_PRI_MTR", "elbow": "SGL_LBE", "cap_ground": "SGL_CAP", "sig_cri": "SGL_SIG_CRI", "ferro": "SGL_FERRO",
    "tap": "TAP", "cont": "SGL_SYM_ARR_DC",
}


def pme_block(ways, thin):
    # block_conventions.md (Ash Lawrence): 2 ways thin = PME_05, 2 ways deep = PME_01, 4-5 = PME_06, else PME_09
    if ways == 2: return "SGL_PMH_PME_05" if thin else "SGL_PMH_PME_01"
    if ways in (4, 5): return "SGL_PMH_PME_06"
    return "SGL_PMH_PME_09"


def block_of(d):
    k = d["kind"]
    if d.get("block_census"): return d["block_census"]
    if k in SIMPLE: return SIMPLE[k]
    if k == "pothead": return "SGL_PH_FUSED" if d.get("fused") else "SGL_PH"
    if k == "pole_switch": return "SGL_SW_CL_POLE" if d.get("state") == "closed" else "SGL_SW_PO_OPEN"
    if k == "gear_switch":
        n, t = d.get("ways"), d.get("type") or "RAM"
        return f"SGL_JBAR_{n}W" if t == "JBAR" else f"SGL_SW_{n}W_{t}"
    if k == "pme": return pme_block(d.get("ways"), d.get("thin"))
    if k == "transformer":
        # an A/B pad with a fuse curl under its bus is the 3-phase switched pad (Ash P5445377: SGL_TRAN_PM_SW_FUSED)
        if d.get("tkind") == "1pab" and d.get("ab") == "swf": return "SGL_TRAN_PM_SW_FUSED"
        return {"1p": "SGL_TRAN_BP", "1pab": "SGL_TRAN_PM_1PH_DEDF_NFUSED"}.get(d.get("tkind"), "SGL_TRAN_DE")
    if k == "bs_switch": return d.get("block") or "SGL_SW_3W"
    return None


# blocks that always come with a companion (Ash): (companion block, offset in the block's frame, rotation)
COMPANIONS = {
    "SGL_BURD_SW_FUSED": [("SGL_TRAN", (10.0, 0.0), 0.0)],   # its +10 end carries its own ground transformer (BS6094)
}
