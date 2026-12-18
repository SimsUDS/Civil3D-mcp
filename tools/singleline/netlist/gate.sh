#!/usr/bin/env bash
# The single line gate: a sheet is drafted ONLY if every guard passes.
#   bash gate.sh <job config .sh>        (the config sets the variables below; see _analysis/netlist/law.cfg.sh)
# Stages: census -> netlist -> rule checks -> coverage (nothing unexplained) -> review sheet -> draft job ->
#         what was drawn (check_draft) -> drawn geometry (check_geometry) -> known answers.
# Any failing guard stops here with its findings; fix the RULE (or teach the dictionary / add a known answer), not the drawing.
set -u
source "$1"
cd /c/civ3dmcp/jobs/Singleline
T=singleline_tools; NL=$T/netlist
fail=0
python -W ignore $T/symbol_census.py "$PDF" $PAGE $OUT/${SHEET}_census.json --dict $T/symbol_dictionary.json \
  --cloud $EXTRACT --to-ref "$TOREF" > /dev/null || { echo "census failed"; exit 2; }
python -W ignore $NL/build_netlist.py $EXTRACT $INVENTORY $TEXT $OUT/${SHEET}_netlist.json --sheet "$SHEET" --circuit $CIRCUIT \
  --pdf "$PDF" --page $PAGE --to-ref "$TOREF" --symbols $SYMBOLS --census $OUT/${SHEET}_census.json \
  ${OVERRIDES:+--overrides $OVERRIDES} || { echo "netlist failed"; exit 2; }
echo "== rule checks";  python -W ignore $NL/check_netlist.py $OUT/${SHEET}_netlist.json --json $OUT/${SHEET}_checks.json ${GOLDEN:+--golden $GOLDEN} || fail=1
echo "== coverage";     python -W ignore $NL/check_coverage.py $OUT/${SHEET}_netlist.json $TEXT $OUT/${SHEET}_census.json --to-ref "$TOREF" \
                          --pdf "$PDF" --page $PAGE --crops $OUT/${SHEET}_review/unexplained --json $OUT/${SHEET}_coverage.json || fail=1
python -W ignore $NL/review_netlist.py $OUT/${SHEET}_netlist.json "$PDF" $PAGE "$TOREF" $OUT/${SHEET}_review --dpi 220 ${GOLDEN:+--golden $GOLDEN} > /dev/null
python -W ignore $NL/draft_netlist.py $OUT/${SHEET}_netlist.json $JOB --origin $ORIGIN ${ERASE:+--erase $ERASE} ${LINK:+--link} --tie-layers "$TIE_LAYERS" ${NEIGHBOR:+--neighbor $NEIGHBOR} ${ROADS:+--roads $ROADS} | tail -n +1
echo "== what was drawn"; python -W ignore $NL/check_draft.py $OUT/${SHEET}_netlist.json ${JOB%.json}.report.json $OUT/${SHEET}_census.json                           --to-ref "$TOREF" --tie-layers "$TIE_LAYERS" --json $OUT/${SHEET}_draftcheck.json || fail=1
echo "== drawn geometry"; python -W ignore $NL/check_geometry.py $OUT/${SHEET}_netlist.json $JOB --json $OUT/${SHEET}_geomcheck.json ${NEIGHBOR:+--neighbor $NEIGHBOR} ${ROADS:+--roads $ROADS} || fail=1
echo "== known answers"
if [ -f "${GOLDEN:-}" ]; then python -W ignore $NL/golden_test.py $OUT/${SHEET}_netlist.json $GOLDEN --draft-report ${JOB%.json}.report.json || fail=1
else echo "no known-answer file for this sheet yet: every reviewer finding must become one"; fi
if [ $fail = 1 ]; then echo "GATE: FAIL -- do not apply $JOB"; exit 1; fi
echo "GATE: PASS -- $JOB may be applied"
