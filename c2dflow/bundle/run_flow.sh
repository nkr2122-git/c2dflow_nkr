#!/usr/bin/env bash
#####################################################################
# run_flow.sh (top of a Flow_<DESIGN> folder): 2D, C2D and 3D for the
# design in ./input, start to finish.
#
#   ./run_flow.sh                     setup syn 2d c2d 3d results
#   ./run_flow.sh setup syn           synthesis only (check the clock first)
#   ./run_flow.sh 2d c2d 3d results   the rest
#   YES=1 ./run_flow.sh               do not stop to ask after synthesis
#
# Runs go to ./runs/2d, ./runs/c2d (+ c2d/pnr3d); logs to ./runs/logs.
# The flow itself is cu-adam-flow (this folder) + c2dflow (./c2dflow).
#####################################################################
set -eo pipefail
FLOW=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[[ -f $FLOW/input/project_setup.tcl ]] || {
    echo "STOP: no design in $FLOW/input. Make a design folder from the Flow template with:" >&2
    echo "      cd <Flow> && ./new_design.sh <NAME>      (takes ../Designs/<NAME>)" >&2
    exit 1; }
# scripts copied through Windows lose their execute bit and gain CRLF endings
find "$FLOW" -path "$FLOW/runs" -prune -o -type f \( -name '*.sh' -o -name '*.tcsh' \) -print0 |
    xargs -0 sed -i 's/\r$//'
find "$FLOW" -path "$FLOW/runs" -prune -o -type f \( -name '*.sh' -o -name '*.tcsh' \) -print0 |
    xargs -0 chmod +x 2>/dev/null || true
name=$(basename "$FLOW"); name=${name#Flow_}
if [[ -z $name || $name == "$(basename "$FLOW")" ]]; then
    name=$(awk '$1=="set" && $2=="TOPCELL" {print $3; exit}' "$FLOW/input/project_setup.tcl")
fi
stages=${*:-setup syn 2d c2d 3d results}
ADAM_FLOW=$FLOW RUNS=$FLOW/runs exec bash "$FLOW/c2dflow/scripts/run_flow.sh" "$name" $stages
