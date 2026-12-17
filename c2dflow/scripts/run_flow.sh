#!/usr/bin/env bash
#####################################################################
# run_flow.sh: the whole c2dflow for one design, start to finish.
#
#   usage: ~/c2dflow/scripts/run_flow.sh <DESIGN> [stage ...]
#     ~/c2dflow/scripts/run_flow.sh AES                 # everything
#     ~/c2dflow/scripts/run_flow.sh AES input setup syn # stop after synthesis
#     ~/c2dflow/scripts/run_flow.sh AES 3d results      # resume later
#
#   stages (in this order, default all):
#     input    use_design.sh: ../designs/<DESIGN> -> $ADAM_FLOW/input
#     setup    runs/<design>/{2d,c2d} with the c2dflow plugs
#     syn      Genus (in the 2D run), prints the slack; asks before going on
#     2d       ADAM place & route, RC scale 1.0
#     c2d      ADAM place & route, RC scale 0.707 (same netlist as 2D)
#     3d       pnr3d: tier, lef3d, import, route, whatif
#     results  rc_compare, f2f_rc, summary.csv
#
#   environment (optional):
#     ADAM_FLOW  cu-adam-flow checkout  (default: ../cu-adam-flow next to c2dflow, else ~/cu-adam-flow)
#     DESIGNS    folder holding <DESIGN>/  (default: the first of ../Designs or ../designs
#                next to c2dflow, or ../designs next to cu-adam-flow, that has <DESIGN>)
#     RUNS       where runs/<2d,c2d> go       (default c2dflow/runs/<design>)
#     YES=1      do not stop to ask after synthesis
#
# Each stage stops the script on an error or a missing output, and prints
# any "### C2D WARNING" lines from the Innovus logs. Logs: runs/<design>/logs/
#####################################################################
set -eo pipefail

C2D=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
NAME=${1:?usage: run_flow.sh <DESIGN> [input setup syn 2d c2d 3d results]}
shift
STAGES=${*:-input setup syn 2d c2d 3d results}
# cu-adam-flow checkout: $ADAM_FLOW, else ../cu-adam-flow next to c2dflow, else ~/cu-adam-flow
if [[ -z $ADAM_FLOW ]]; then
    for d in "$C2D/../cu-adam-flow" "$C2D/../cu-adam-flow-main" "$HOME/cu-adam-flow"; do
        if [[ -f $d/set_paths.sh ]]; then ADAM_FLOW=$d; break; fi
    done
fi
[[ -n $ADAM_FLOW && -d $ADAM_FLOW ]] || { echo "STOP: cu-adam-flow not found (put it next to c2dflow or in ~, or set ADAM_FLOW=)" >&2; exit 1; }
ADAM_FLOW=$(cd "$ADAM_FLOW" && pwd)
# design folders: $DESIGNS, else ../Designs or ../designs next to c2dflow, else next to cu-adam-flow
if [[ -z $DESIGNS ]]; then
    for d in "$C2D/../Designs" "$C2D/../designs" "$ADAM_FLOW/../designs" "$ADAM_FLOW/../Designs"; do
        if [[ -d $d/$NAME ]]; then DESIGNS=$(cd "$d" && pwd); break; fi
    done
fi
RUN=$(echo "$NAME" | tr '[:upper:]' '[:lower:]')
R=${RUNS:-$C2D/runs/$RUN}
LOGS=$R/logs
TS=$(date +%Y%m%d_%H%M%S)
MK=(make -C "$C2D" DESIGN="$RUN" ADAM_FLOW="$ADAM_FLOW" ADAM_DESIGN="$ADAM_FLOW/input" RUNS="$R")

say()  { echo; echo "==== [run_flow $NAME] $*"; }
die()  { echo "==== [run_flow $NAME] STOP: $*" >&2; exit 1; }
need() { for f in "$@"; do [[ -s $f ]] || die "missing or empty: $f"; done; }
has()  { [[ " $STAGES " == *" $1 "* ]]; }
mk() {
    local tag=$1; shift
    mkdir -p "$LOGS"
    "${MK[@]}" "$@" 2>&1 | tee "$LOGS/$tag.$TS.log" || die "make $* failed (log: $LOGS/$tag.$TS.log)"
}
warnings() {
    local n
    n=$(grep -h "^### C2D WARNING" "$@" 2>/dev/null | sort -u | tee /dev/stderr | wc -l || true)
    if [[ $n -gt 0 ]]; then echo "     ^ $n C2D warning(s): the run went on; read them before trusting the numbers"; fi
}
c2d_lines() { grep -h "^### C2D" "$@" 2>/dev/null | grep -v WARNING | sort -u | head -20 || true; }

# ---------------------------------------------------------------- tools
[[ -f $ADAM_FLOW/set_paths.sh ]] || die "no $ADAM_FLOW/set_paths.sh: set ADAM_FLOW to your cu-adam-flow checkout"
# shellcheck disable=SC1091
source "$ADAM_FLOW/set_paths.sh"
for t in genus innovus python3; do command -v $t > /dev/null || die "$t not found on PATH after set_paths.sh"; done
say "design $NAME -> $R   (cu-adam-flow: $ADAM_FLOW)   stages: $STAGES"

# ---------------------------------------------------------------- input
if has input; then
    [[ -n $DESIGNS && -d $DESIGNS/$NAME ]] || die "no design folder $NAME (looked in ../Designs and ../designs next to $C2D and $ADAM_FLOW; set DESIGNS=)"
    say "input: $DESIGNS/$NAME -> $ADAM_FLOW/input"
    (cd "$ADAM_FLOW" && bash "$C2D/scripts/use_design.sh" "$NAME" "$DESIGNS")
fi

# ---------------------------------------------------------------- setup
if has setup; then
    say "setup"
    mk setup setup
    need "$R/2d/Makefile" "$R/c2d/Makefile" "$R/c2d/pnr3d/Makefile" "$R/tech/tech_2d_rc.lef"
fi

# ---------------------------------------------------------------- syn
if has syn; then
    say "synthesis (Genus, in the 2D run)"
    mkdir -p "$LOGS"
    (cd "$R/2d" && make run_syn) 2>&1 | tee "$LOGS/syn.$TS.log" || die "synthesis failed (log: $LOGS/syn.$TS.log)"
    TOP=$(awk '$1=="set" && $2=="TOPCELL" {print $3; exit}' "$R/2d/input/project_setup.tcl")
    need "$R/2d/syn/output/$TOP.syn.v" "$R/2d/syn/output/$TOP.syn.sdc"
    echo "---- slack in the synthesis reports:"
    grep -rhiE "slack|violat" "$R/2d/syn/report" 2>/dev/null | head -15 || echo "(no slack lines found in syn/report)"
    PER=$(awk '$1=="set" && $2=="clk_period" {print $3; exit}' "$R/2d/input/project_setup.tcl")
    echo "---- clk_period $PER ps. To change it: edit $DESIGNS/$NAME/project_setup.tcl,"
    echo "     rm -rf $R, and run this script again from 'input'."
    if [[ -t 0 && -z $YES ]] && has 2d; then
        read -r -p "Continue to place & route with this clock? [y/N] " a
        [[ $a == [yY]* ]] || die "stopped after synthesis (resume: run_flow.sh $NAME 2d c2d 3d results)"
    fi
fi

# ---------------------------------------------------------------- 2d / c2d
for m in 2d c2d; do
    has $m || continue
    say "$m place & route (ADAM run_pnr)"
    mk "$m" "run_$m"
    TOP=$(awk '$1=="set" && $2=="TOPCELL" {print $3; exit}' "$R/$m/input/project_setup.tcl")
    E=$R/$m/pnr/output/c2d_export
    need "$E/$TOP.route.v" "$E/$TOP.route.def" "$E/conn.txt" "$E/netlen.txt" "$R/$m/metrics/metrics.csv"
    [[ -s $E/$TOP.route.sdc ]] || echo "     (no $TOP.route.sdc: pnr3d will fall back to the synthesis SDC)"
    echo "---- RC corners ($m):"
    grep "^delay_corner" "$R/$m/pnr/report/c2d_rc_corners.rpt" 2>/dev/null || echo "     (no c2d_rc_corners.rpt!)"
    c2d_lines "$R/$m"/pnr/work/*.log
    warnings "$R/$m"/pnr/work/*.log
done

# ---------------------------------------------------------------- 3d
if has 3d; then
    P=$R/c2d/pnr3d
    say "3D: tier"
    mk 3d_tier run_3d-tier
    need "$P/output/tier/3d.def" "$P/output/tier/tier2_swap.tcl"
    tail -6 "$P/output/tier/tierize.log" 2>/dev/null || true
    say "3D: lef3d"
    mk 3d_lef3d run_3d-lef3d
    need "$P/output/lef3d/tech_3d.lef" "$P/output/lef3d/cells_T.lef"
    say "3D: import (Innovus)"
    mk 3d_import run_3d-import
    need "$P/output/dbs/import.db"
    c2d_lines "$P/work/import.log"
    warnings "$P/work/import.log"
    say "3D: route (Innovus)"
    mk 3d_route run_3d-route
    need "$P/output/3d/summary.txt" "$P/output/3d/netlen.txt" "$P/output/dbs/route.db"
    c2d_lines "$P/work/route.log"
    warnings "$P/work/route.log"
    cat "$P/output/3d/summary.txt"
    if grep -Eq "^export F2F_WHATIF\s*\?=\s*1" "$C2D/c2d_config.mk"; then
        say "3D: whatif (Innovus)"
        mk 3d_whatif run_3d-whatif
        grep -h "probe" "$P/work/whatif.log" 2>/dev/null | tail -8 || true
        warnings "$P/work/whatif.log"
    fi
fi

# ---------------------------------------------------------------- results
if has results; then
    say "results"
    mk compare run_compare
    if [[ -s $R/c2d/pnr3d/output/3d/f2f_nets.txt ]]; then mk f2frc run_f2frc; fi
    mk report run_report
    echo "---- $R/summary.csv"
    column -s, -t < "$R/summary.csv" 2>/dev/null || cat "$R/summary.csv"
fi
say "done ($STAGES). Logs in $LOGS"
