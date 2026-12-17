#!/usr/bin/env bash
# Build the Flow template: a cu-adam-flow checkout with c2dflow inside.
#   usage: scripts/make_bundle.sh <cu-adam-flow checkout> <new Flow folder>
set -euo pipefail
C2D=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
adam=$(cd "${1:?usage: make_bundle.sh <cu-adam-flow> <out>}" && pwd)
out=${2:?usage: make_bundle.sh <cu-adam-flow> <out>}
[[ ! -e $out ]] || { echo "STOP: $out exists" >&2; exit 1; }
mkdir -p "$out"
tar -C "$adam" --exclude=./.git --exclude=./input --exclude=./make --exclude=./metrics \
    --exclude=./syn/output --exclude=./syn/report --exclude=./pnr/output --exclude=./pnr/report \
    --exclude=./pnr/make --exclude=./old_runs --exclude='./input.*' -cf - . | tar -C "$out" -xf -
mkdir -p "$out/input"
tar -C "$C2D" --exclude=./runs --exclude='*/__pycache__' --exclude=./bundle -cf - . | (mkdir -p "$out/c2dflow" && tar -C "$out/c2dflow" -xf -)
cp "$C2D"/bundle/run_flow.sh "$C2D"/bundle/new_design.sh "$out/"
cp "$C2D"/bundle/README.md "$out/README_c2dflow.md"
chmod +x "$out"/*.sh
echo "[make_bundle] $out = $adam + c2dflow"
