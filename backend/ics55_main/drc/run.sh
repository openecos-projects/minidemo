#!/usr/bin/env bash
# Run as its own stage after the mainline audit.
set -euo pipefail
scripts=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$scripts/../../.." && pwd)
cd "$root"
name=${1:?supply an audited mainline run name}
[[ $name =~ ^[a-zA-Z0-9_-]+$ ]]
run_root="$root/build/runs/$name"
run="$run_root/drc"
base=$(PYTHONPATH="$scripts/..:${PYTHONPATH:-}" python3 -B -c \
  'import sys; from run_layout import backend_inputs; print(backend_inputs(sys.argv[1]))' "$name")
src="$base/physical"
route="$run/route"
final="$run/metal"
: "${OPENROAD:?}" "${ICS55_PDK_ROOT:?}"
solver="$(dirname "${YOSYS:?}")/z3"
test -x "$solver"
solver_inputs=("$solver")
if [[ -f $(dirname "$solver")/../libexec/z3 ]]; then
    solver_inputs+=("$(dirname "$solver")/../libexec/z3")
fi
python3 -B -c 'import klayout.db as k, sys; sys.exit(not (__debug__ and k.__version__ == "0.30.14"))'
mkdir "$run"
exec > >(tee "$run/commands.log") 2>&1
set -x
checkpoint_inputs=$(python3 -B "$scripts/prepare.py" "$name")
mapfile -t checkpoint_files <<< "$checkpoint_inputs"
sha256sum "$scripts"/*.{py,sh,tcl} "$scripts/../run_layout.py" "$scripts/../limited.py" \
  "$(command -v python3)" "$OPENROAD" "${solver_inputs[@]}" \
  "$ICS55_PDK_ROOT/pv/DRC/ICsprout_CalDRC_55LLULP1233_REV1_0_OS.drc" \
  "$run_root"/{functional,backend,audit}/results.json "$run_root/audit/backend_audit.json" \
  "${checkpoint_files[@]}" \
  "$src"/{config.tcl,inputs.json,pre_detail.odb,routed.odb,routed.def,routed.v,results.json} \
  "$base/post_route"/{estimated.spef,sta*10.tcl,results.json} > "$run/inputs.sha256"

run_openroad() {
    local target=$1 database=$2 script=$3
    shift 3
    mkdir "$target"
    python3 "$scripts/../limited.py" -- env DRC_SCRIPTS="$scripts" DRC_CONFIG="$src/config.tcl" \
        DRC_DB="$database" DRC_OUT="$target" "$@" "$OPENROAD" -no_init -threads 8 -exit "$scripts/$script.tcl" > "$target/log" 2>&1
}
run_screen() {
    python3 "$scripts/../limited.py" -- env PYTHONPATH="${PYTHONPATH:-}" python3 -u "$scripts/$1.py" "${@:2}"
}
run_openroad "$run/lef" "$src/pre_detail.odb" dump
run_openroad "$run/strict" "$src/pre_detail.odb" rows_route
run_openroad "$run/strict/recheck" "$run/strict/routed.odb" recheck
strict="$run/strict"
report="$strict/recheck/drc.rpt"
test -f "$report"
cmp "$src/routed.v" "$strict/routed.v"
if [[ -s $report ]]; then
    python3 -B "$scripts/ripup.py" "$report" "$run/repair_nets.txt"
    python3 -B "$scripts/access.py" "$report" "$strict/routed.def" "$run/access.txt"
    test -s "$run/access.txt"
    run_openroad "$run/strict_repair" "$strict/routed.odb" rows_route \
        DRC_RIPUP="$run/repair_nets.txt" DRC_ACCESS="$run/access.txt"
    strict="$run/strict_repair"
    cmp "$src/routed.v" "$strict/routed.v"
    run_openroad "$strict/recheck" "$strict/routed.odb" recheck
    test -f "$strict/recheck/drc.rpt"
    test ! -s "$strict/recheck/drc.rpt"
fi
strict_evidence=("$run/strict"/{log,routed.odb,routed.def,routed.v,recheck/log,recheck/drc.rpt})
if [[ $strict == "$run/strict_repair" ]]; then
    strict_evidence+=("$run"/{access.txt,repair_nets.txt} "$strict"/{log,routed.odb,routed.def,routed.v,recheck/log,recheck/drc.rpt})
fi
python3 "$scripts/rows.py" "$src/routed.def" "$run/lef/from_db_1.lef" "$run"
run_openroad "$run/rows" "$strict/routed.odb" add_rows DRC_PLAN="$run/placements.txt"
run_openroad "$run/rows/recheck" "$run/rows/routed.odb" recheck
python3 "$scripts/ripup.py" "$run/rows/recheck/drc.rpt" "$run/ripup.txt"
run_openroad "$route" "$run/rows/routed.odb" rows_route DRC_RIPUP="$run/ripup.txt"
run_openroad "$route/recheck" "$route/routed.odb" recheck
test -f "$route/recheck/drc.rpt"
test ! -s "$route/recheck/drc.rpt"
mkdir "$route/sta" "$final"
for corner in '' _ff125 _ffm40 _ss125 _ssm40; do
    tag="sta${corner}_10"
    python3 -B - "$scripts" "$base" "$route" "$tag" <<'PYCODE'
import sys
from pathlib import Path
scripts, base, route, tag = sys.argv[1:]
sys.path.insert(0, scripts)
from audit import sta_script
Path(route, "sta", tag + ".tcl").write_text(sta_script(Path(base), Path(route), tag))
PYCODE
    python3 "$scripts/../limited.py" -- "$OPENROAD" -no_init -threads 8 -exit "$route/sta/$tag.tcl" > "$route/sta/$tag.log" 2>&1
done
gds="$final/rv32_soc.gds"
run_screen stream "$route/routed.def" "$run/lef/from_db.lef" "$route/rv32_soc.gds"
run_screen metal_fill "$route/rv32_soc.gds" "$route/routed.def" "$gds"
run_screen check_fill "$route/rv32_soc.gds" "$gds" "$route/routed.def" "$final/check.json"
run_screen spacing "$route/routed.def" "$gds" "$final"
run_screen geometry "$gds" "$final/geometry"
run_screen enclosure "$gds" "$final/enclosure"
density_status=0
run_screen density "$gds" "$final/density.json" || density_status=$?
test -s "$final/density.json"
status=0
run_screen gradient "$final/density.json" "$final/gradient.json" || status=$?
test -s "$final/gradient.json"
if ((density_status)); then
    echo "Density range violation. Gradient results retained alongside the failing density report."
    exit "$density_status"
fi
python3 "$scripts/audit.py" "$base" "$run/placements.txt" "$route" "$final" | tee "$run/summary.json"
sha256sum "${strict_evidence[@]}" "$run"/{placements.txt,rows.json,ripup.txt,rows/log,rows/recheck/drc.rpt,rows/recheck/log} \
  "$route"/{log,routed.odb,routed.def,routed.v,rv32_soc.gds,rv32_soc.stream.json} \
  "$route"/recheck/{log,drc.rpt} "$route"/sta/* "$final"/{rv32_soc.gds,rv32_soc.fill.json,check.json,density.json,gradient.json,spacing.json} \
  "$final"/{geometry,enclosure}/results.json "$run/summary.json" > "$run/evidence.sha256"
sha256sum -c "$run/inputs.sha256"
python3 -B "$scripts/../run_layout.py" --run "$name" --drc "$run"
exit "$status"
