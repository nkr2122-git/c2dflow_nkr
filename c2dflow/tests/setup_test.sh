#!/usr/bin/env bash
# Checks `make setup` and the Python pnr3d steps (tier, lef3d) against real
# cu-adam-flow / cu-adam-designs checkouts, with a fake PDK built from the
# synthetic design. No Cadence tools are run.
#   usage: tests/setup_test.sh <cu-adam-flow dir> <cu-adam-designs dir>
set -euo pipefail
C="$(cd "$(dirname "$0")/.." && pwd)"
ADAM_FLOW=$(cd "${1:?cu-adam-flow dir}" && pwd); ADAM_DESIGN=$(cd "${2:?cu-adam-designs dir}" && pwd)
T=$(mktemp -d); cd "$T"
python3 "$C/tests/make_synthetic.py" > /dev/null
mkdir -p pdk/techlef_misc pdk/LEF/scaled pdk/LIB/NLDM
cp tech.lef pdk/techlef_misc/asap7_tech_4x_201209.eecs6693_prod.lef
for v in R L SL; do cp cells.lef pdk/LEF/scaled/asap7sc7p5t_28_${v}_4x_220121a.lef; done
for c in SS TT FF; do cp test.lib.gz pdk/LIB/NLDM/asap7sc7p5t_AO_RVT_${c}_nldm_211120.lib.gz; done
export PDK_DIGITAL=$T/pdk
R=$T/runs/test
make -C "$C" setup RUNS="$R" ADAM_FLOW="$ADAM_FLOW" ADAM_DESIGN="$ADAM_DESIGN"
TOP=$(awk '$1=="set" && $2=="TOPCELL" {print $3; exit}' "$R/c2d/input/project_setup.tcl")
for m in 2d c2d; do
    for p in import_pre import_post route_post; do
        [[ -f $R/$m/input/plugs/innovus/$TOP.$p.tcl ]] || { echo "missing $m plug $p"; exit 1; }
    done
done
grep -q "RC_SCALE    1.0" "$R/2d/input/plugs/c2d_settings.tcl"
grep -q "RC_SCALE    0.707" "$R/c2d/input/plugs/c2d_settings.tcl"
# fake the route_post export with the synthetic design, then run the Python 3D steps
E=$R/c2d/pnr/output/c2d_export; mkdir -p "$E"
cp c2d.def "$E/$TOP.route.def"
python3 -c "
import sys; sys.path.insert(0, '$C/py')
from defio import read_def
d = read_def('$E/$TOP.route.def')
open('$E/conn.txt', 'w').writelines(n + ' ' + ' '.join(i for i, _ in p) + '\n' for n, p in d.nets.items())"
make -C "$R/c2d/pnr3d" tier lef3d > pnr3d.log
grep -E "tier-2 cells|routing layers|F2F area" pnr3d.log
ls "$R/c2d/pnr3d/output/tier/3d.def" "$R/c2d/pnr3d/output/lef3d/tech_3d.lef" > /dev/null
echo "setup_test OK in $T"
