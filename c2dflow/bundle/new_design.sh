#!/usr/bin/env bash
#####################################################################
# new_design.sh (top of the Flow template): make ../Flow_<NAME>, a copy of
# this folder with ../Designs/<NAME> in its input/, ready for ./run_flow.sh.
#
#   cd Flow && ./new_design.sh AES                # ../Designs/AES -> ../Flow_AES
#   ./new_design.sh LDPC /path/to/my/Designs      # designs elsewhere
#####################################################################
set -euo pipefail
FLOW=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
name=${1:?usage: ./new_design.sh <NAME> [designs_dir]}
designs=$(cd "${2:-$FLOW/../Designs}" 2>/dev/null && pwd) || { echo "STOP: no designs folder ${2:-$FLOW/../Designs}" >&2; exit 1; }
dest=$(dirname "$FLOW")/Flow_$name
[[ -d $designs/$name ]] || { echo "STOP: no $designs/$name" >&2; exit 1; }
[[ ! -e $dest ]] || { echo "STOP: $dest already exists (rename or remove it first)" >&2; exit 1; }

mkdir -p "$dest"
tar -C "$FLOW" --exclude=./runs --exclude=./old_runs --exclude='./input.*' --exclude=./make --exclude=./metrics \
    --exclude=./syn/output --exclude=./syn/report --exclude=./pnr/output --exclude=./pnr/report --exclude=./pnr/make \
    --exclude=./c2dflow/runs --exclude='*/__pycache__' -cf - . | tar -C "$dest" -xf -
find "$dest" -type f \( -name '*.sh' -o -name '*.tcsh' \) -exec sed -i 's/\r$//' {} + -exec chmod +x {} +
(cd "$dest" && bash c2dflow/scripts/use_design.sh "$name" "$designs")
echo "[new_design] $dest is ready:  cd $dest && ./run_flow.sh setup syn"
