#!/usr/bin/env bash
# Runs the Python half of the flow on a synthetic 6k-cell design (no Cadence needed).
set -euo pipefail
P="$(cd "$(dirname "$0")/../py" && pwd)"
T=$(mktemp -d); cd "$T"
python3 "$(dirname "$P")/tests/make_synthetic.py"
echo '{"M3":{"rpersq":3.0,"cpersqdist":0.0001,"edgecap":0.00002}}' > rc.json
python3 -I "$P/make3d_lef.py" --tech tech.lef --cells cells.lef --top M7 --out lef3d --rc-json rc.json \
    --f2f-width 0.2 --f2f-pitch 0.5 --f2f-pad 0.375
grep -A6 "VIA F2F_VIA" lef3d/tech_3d.lef; grep -A5 "^LAYER F2F" lef3d/tech_3d.lef
mkdir f2f && (cd f2f && python3 -I "$(dirname "$P")/tests/f2f_test.py" "$P")
python3 -I "$P/dup_liberty.py" --out libT test.lib.gz
python3 -I "$P/tierize.py" --def c2d.def --lef cells.lef --verilog c2d.v --out tier
echo "selftest OK in $T"
