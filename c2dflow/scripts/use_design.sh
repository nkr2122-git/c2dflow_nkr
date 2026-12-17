#!/usr/bin/env bash
#####################################################################
# use_design.sh: make the cu-adam-flow checkout in the current folder
# ready to run a design kept in ../designs/<NAME>.
#
#   usage:  cd ~/cu-adam-flow
#           /path/to/use_design.sh AES                 # design from ../designs/AES
#           /path/to/use_design.sh AES ~/my_designs    # or from another designs folder
#
# What it does:
#   1. checks the design folder (project_setup.tcl, every RTL and SDC file it
#      lists, user_timing_derating.tcl, metrics_filter.txt)
#   2. moves the current ./input aside (input.<old design>.<time>) and copies
#      the design into ./input
#   3. moves results of an earlier run (make stamps, syn/pnr output and
#      reports, metrics) into old_runs/<old design>_<time>/, so `make` really
#      starts from synthesis instead of thinking the steps are done
#   4. fixes Windows line endings and lost execute bits
#   5. prints the commands to run next (plain ADAM and c2dflow)
# Nothing is deleted.
#####################################################################
set -euo pipefail

name=${1:?usage: use_design.sh <DESIGN_NAME> [designs_dir]}
designs=${2:-../designs}
flow=$(pwd)
src=$(cd "$designs/$name" 2>/dev/null && pwd) || { echo "ERROR: no folder $designs/$name" >&2; exit 1; }
ts=$(date +%Y%m%d_%H%M%S)
err=0
fail() { echo "ERROR: $*" >&2; err=1; }
warn() { echo "WARNING: $*" >&2; }

# ---------------------------------------------------------------- 0. are we in cu-adam-flow?
for f in Makefile set_paths.sh syn/scripts pnr/scripts tech/tech_setup.tcl tech/mmmc.tcl; do
    [[ -e $flow/$f ]] || { echo "ERROR: $flow is not a cu-adam-flow folder (no $f). cd into it first." >&2; exit 1; }
done

# ---------------------------------------------------------------- 1. check the design
ps=$src/project_setup.tcl
[[ -f $ps ]] || { echo "ERROR: $src/project_setup.tcl missing" >&2; exit 1; }
strip_cr() { tr -d '\r' < "$1"; }
top=$(strip_cr "$ps" | awk '$1=="set" && $2=="TOPCELL" {print $3; exit}')
clk=$(strip_cr "$ps" | awk '$1=="set" && $2=="clk_name" {gsub(/"/,"",$3); print $3; exit}')
per=$(strip_cr "$ps" | awk '$1=="set" && $2=="clk_period" {print $3; exit}')
[[ -n $top ]] || fail "no 'set TOPCELL' in project_setup.tcl"

# files of a Tcl list such as: set gn::VERILOG_LIST [list "a.v" \ "b.v"]  ($TOPCELL expanded)
tcl_list() {
    strip_cr "$ps" | awk -v v="$1" '
        $1=="set" && $2==v {on=1}
        on {print; if ($0 ~ /\]/) exit}' |
        grep -o '"[^"]*"' | tr -d '"' | sed "s/\\\$TOPCELL/$top/g; s/\\\${TOPCELL}/$top/g"
}
rtl=$(tcl_list gn::VERILOG_LIST)
sdc=$(tcl_list gn::SDC_LIST)
[[ -n $rtl ]] || fail "gn::VERILOG_LIST is empty or not found"
[[ -n $sdc ]] || fail "gn::SDC_LIST is empty or not found"
for f in $rtl; do [[ -f $src/RTL/$f ]] || fail "RTL/$f is listed in gn::VERILOG_LIST but missing"; done
for f in $sdc; do [[ -f $src/SDC/$f ]] || fail "SDC/$f is listed in gn::SDC_LIST but missing"; done
[[ -f $src/SDC/user_timing_derating.tcl ]] || fail "SDC/user_timing_derating.tcl missing (copy it from any ADAM design)"
[[ -f $src/metrics/metrics_filter.txt ]] || fail "metrics/metrics_filter.txt missing (copy it from any ADAM design)"
rtl_text=$(cd "$src/RTL" && cat $rtl 2>/dev/null | tr -d '\r' || true)
if ! grep -Eq "^[[:space:]]*module[[:space:]]+$top\b" <<< "$rtl_text"; then
    fail "no 'module $top' in the listed RTL files"
fi
if [[ -n $clk ]] && ! grep -qw "$clk" <<< "$rtl_text"; then
    warn "clock '$clk' (clk_name) does not appear in the RTL"
fi
[[ $err == 0 ]] || { echo "Design folder $src is not ready, nothing changed." >&2; exit 1; }

# ---------------------------------------------------------------- 2. design -> ./input
old=unknown
if [[ -f $flow/input/project_setup.tcl ]]; then
    old=$(strip_cr "$flow/input/project_setup.tcl" | awk '$1=="set" && $2=="TOPCELL" {print $3; exit}')
fi
if [[ -e $flow/input ]] && [[ -n $(ls -A "$flow/input" 2>/dev/null) ]]; then
    mv "$flow/input" "$flow/input.${old}.$ts"
    echo "[use_design] old input/ ($old) -> input.${old}.$ts"
fi
mkdir -p "$flow/input"            # an empty input/ (e.g. an unfetched submodule) is reused as is
cp -a "$src/." "$flow/input/"
if [[ -e $flow/input/.git ]]; then rm -rf "$flow/input/.git"; fi
mkdir -p "$flow/input/plugs/genus" "$flow/input/plugs/innovus"
echo "[use_design] $src -> $flow/input"

# ---------------------------------------------------------------- 3. park earlier results
moved=()
for d in make metrics syn/output syn/report pnr/output pnr/report pnr/make; do
    if [[ -e $flow/$d ]] && [[ -n $(ls -A "$flow/$d" 2>/dev/null) ]]; then
        mkdir -p "$flow/old_runs/${old}_$ts/$(dirname "$d")"
        mv "$flow/$d" "$flow/old_runs/${old}_$ts/$d"
        moved+=("$d")
    fi
done
if (( ${#moved[@]} )); then
    echo "[use_design] earlier results (${moved[*]}) -> old_runs/${old}_$ts/"
fi

# ---------------------------------------------------------------- 4. line endings, execute bits
find "$flow/input" -type f \( -name '*.v' -o -name '*.sv' -o -name '*.vh' -o -name '*.sdc' -o -name '*.tcl' \
     -o -name '*.txt' -o -name '*.py' -o -name '*.md' \) -exec sed -i 's/\r$//' {} +
find "$flow" -path "$flow/old_runs" -prune -o -type f \( -name '*.sh' -o -name '*.tcsh' \) -exec chmod +x {} +

# ---------------------------------------------------------------- 5. next steps
if [[ -f $flow/run_flow.sh && -d $flow/c2dflow ]]; then
    cat <<EOF

[use_design] ready: TOPCELL $top, clock '${clk:-?}' at ${per:-?} ps
  RTL: $(echo $rtl)
  SDC: $(echo $sdc)
Next, from $flow:
  ./run_flow.sh setup syn          # synthesis first: check the slack
  ./run_flow.sh 2d c2d 3d results  # then the rest
EOF
    exit 0
fi
cat <<EOF

[use_design] ready: TOPCELL $top, clock '${clk:-?}' at ${per:-?} ps
  RTL: $(echo $rtl)
  SDC: $(echo $sdc)

Plain ADAM run, from $flow:
  source ./set_paths.sh
  make run_syn                 # check the slack in syn/report/ before going on
  make run_pnr                 # or make run_pnr-route-cont

c2dflow (2D / C2D / 3D):
  source ./set_paths.sh
  cd /path/to/c2dflow
  make setup DESIGN=$name ADAM_FLOW=$flow ADAM_DESIGN=$flow/input
  make all   DESIGN=$name ADAM_FLOW=$flow ADAM_DESIGN=$flow/input
  (or put those three values in c2d_config.mk once)
EOF
