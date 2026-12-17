# Open questions for Kevin

Rules that contradict each other, or points the rules leave open. Each one stays here until Kevin answers. Then the
answer goes into `rules.md` (and a guard or known answer where it can be checked) and the question is deleted.

| # | Question | What the notes say now | Current behaviour |
| --- | --- | --- | --- |
| Q8 | **Royer's S Lemon road.** | Old gap: follows Ash (west of the cable) although the map's street is east. RD11 now keeps a road on its street's side. | Check it on the 2026-12-15 Royer roads. |
| Q9 | **Road shift limit.** | netlist README R-SHIFT: one shift covers the street when it is under 20 ft. README 2026-12-15 and roads notes: 7 ft at the closest point, 24 at most. | rules.md says 24. Which? |
| Q11 | **Duplicate guard ID.** | check_netlist uses R11 for both "linetype flips on one run" and the GeoView `verify` list. | Rename one in code (tool change: run regress.sh). |
| Q12 | **Fullerton Sub as a hub.** | Ash draws the sub as the hub where every circuit's feeder meets; ours is Lawrence alone at the map position. | Deferred by Kevin (2026-12-17) until more circuits are drawn / layout is learned. |
