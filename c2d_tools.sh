#!/bin/bash
# c2d_tools.sh - small helpers for the C2D runs on cadpc38.
#
#   bash ~/EECS6693/c2dflow/c2d_tools.sh progress [Flow_X]   is a run going, which step, violations
#   bash ~/EECS6693/c2dflow/c2d_tools.sh save <name> [Flow_X] copy 3D results to ~/c2d_results/<design>/<name>
#   bash ~/EECS6693/c2dflow/c2d_tools.sh report [Flow_X]      key results of the latest runs (paste this)
#   bash ~/EECS6693/c2dflow/c2d_tools.sh list                 saved results
#
# Flow_X defaults to Flow_AES. Install once (from Windows PowerShell):
#   scp "$env:USERPROFILE\Downloads\c2dflow\c2d_tools.sh" nkr2122@cadpc38.ee.columbia.edu:EECS6693/c2dflow/

BASE=${BASE:-$HOME/EECS6693/c2dflow}
cmd=${1:-progress}
case "$cmd" in
    save) NAME=$2; FLOW=${3:-Flow_AES} ;;
    *)    FLOW=${2:-Flow_AES} ;;
esac
F=$BASE/$FLOW
R=$F/runs
D=${FLOW#Flow_}
P3=$R/c2d/pnr3d

newest_log() { ls -t "$1"/*.log* 2>/dev/null | grep -v "\.logv$" | head -1; }

case "$cmd" in
progress)
    [ -d "$F" ] || { echo "no $F"; exit 1; }
    ps -u "$(id -un)" -o etime,args | grep "[r]un_flow.sh" || echo "job not running"
    for r in 2d c2d; do
        [ -d "$R/$r/pnr/make" ] && echo "$r pnr steps done: $(ls "$R/$r/pnr/make" | tr '\n' ' ')"
    done
    [ -d "$P3/make" ] && echo "3d steps done: $(ls "$P3/make" | tr '\n' ' ')"
    L=$(ls -t "$R"/*/pnr/work/*.log* "$P3"/work/*.log* 2>/dev/null | grep -v "\.logv$" | head -1)
    if [ -n "$L" ]; then
        echo "current log: ${L#$F/}"
        tail -2 "$L"
        v=$(grep Totals "$L" | awk '{print $NF}' | grep -v Totals | tail -8 | tr '\n' ' ')
        [ -n "$v" ] && echo "routing violations/iteration: $v"
    fi
    ;;
save)
    [ -n "$NAME" ] || { echo "usage: bash c2d_tools.sh save <name> [Flow_X]"; exit 1; }
    [ -f "$P3/output/3d/summary.txt" ] || echo "WARNING: no 3D summary yet - is the 3D run finished?"
    if ps -u "$(id -un)" -o args | grep -q "[r]un_flow.sh"; then echo "WARNING: a run is still going"; fi
    OUT=$HOME/c2d_results/$D/$NAME
    mkdir -p "$OUT"
    cp -r "$P3/output" "$P3/report" "$OUT"/ 2>/dev/null
    cp "$R/summary.csv" "$OUT"/ 2>/dev/null
    cp "$R/c2d/c2d_settings.mk" "$OUT"/ 2>/dev/null
    for l in "$P3"/work/*.log; do [ -f "$l" ] && cp "$l" "$OUT"/; done
    echo "saved to $OUT ($(du -sh "$OUT" | cut -f1))"
    ;;
report)
    echo "== $FLOW"
    ps -u "$(id -un)" -o etime,args | grep "[r]un_flow.sh" || echo "(no run going)"
    echo "== summary.csv"; cat "$R/summary.csv" 2>/dev/null
    echo "== 3D summary"; cat "$P3/output/3d/summary.txt" 2>/dev/null
    echo "== bond settings"; grep -E "F2F_(PAD|PITCH|WIDTH|UTIL|PAD_LAYER)" "$R/c2d/c2d_settings.mk" 2>/dev/null | tr '\n' ' '; echo
    echo "== partition"; grep -E "\[bond\]|chosen|\[legal\]" "$P3/output/tier/tierize.log" 2>/dev/null
    echo "== wire cap (calibration)"; grep -h "### C2D: wire cap" "$R"/*/pnr/work/route.log* "$P3"/work/route.log 2>/dev/null | sed 's/^.*### C2D: //' | sort -u
    echo "== geometry violations"; grep -H "Total Violations" "$P3"/report/*verify* 2>/dev/null | sed "s|$P3/report/||"
    L=$(newest_log "$P3/work")
    [ -f "$P3/work/route.log" ] && { echo "== last routing violation table"; grep -B18 "Totals" "$P3/work/route.log" | tail -19; }
    echo "== layer wirelength 3D"; cat "$P3/output/3d/layer_wl.txt" 2>/dev/null
    echo "== layer wirelength C2D"; cat "$R/c2d/pnr/output/c2d_export/layer_wl.txt" 2>/dev/null
    echo "== errors in 3D logs"; for l in "$P3"/work/*.log*; do [ -f "$l" ] && case "$l" in *.logv) ;; *) echo "$(basename "$l"): $(grep -c '\*\*ERROR' "$l")";; esac; done
    ;;
list)
    ls -d "$HOME"/c2d_results/*/* 2>/dev/null || echo "nothing saved yet"
    ;;
*)
    sed -n '2,10p' "$0"
    ;;
esac
