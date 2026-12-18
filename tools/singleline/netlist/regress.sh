#!/usr/bin/env bash
# Re-draft the finished sheets in a scratch folder with the current tools and show what would change. Nothing is applied.
# Each sheet keeps its own ORIGIN (staged sheets sit above the main frame, rules §1).
#   bash singleline_tools/netlist/regress.sh <scratch dir (C:/... form)> law ash ...
cd /c/civ3dmcp/jobs/Singleline; R=$1; shift; mkdir -p "$R"
for s in "$@"; do
  sed "s#^JOB=[^;]*;#JOB=$R/${s}_job.json;#; s#ERASE=\${ERASE:-}#ERASE=#; s#OUT=_analysis/netlist#OUT=$R#; s#OVERRIDES=\$OUT#OVERRIDES=_analysis/netlist#; s#GOLDEN=\$OUT#GOLDEN=_analysis/netlist#; s#\$OUT/\([a-z]*\)_netlist.json,#_analysis/netlist/\1_netlist.json,#g" _analysis/netlist/$s.cfg.sh > "$R/$s.cfg.sh"
  echo "######## $s"; bash singleline_tools/netlist/gate.sh "$R/$s.cfg.sh" 2>&1 | grep "ERROR\|FAIL\|GATE\|Error\|golden\|WARN  D1" | cut -c1-210
  python singleline_tools/netlist/diff_jobs.py RoyerTest/netlist/${s}_job.report.json "$R/${s}_job.report.json" | cut -c1-420
done
