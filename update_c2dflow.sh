#!/bin/bash
# update_c2dflow.sh - swap a new c2dflow folder into every Flow* on cadpc38.
#
# 1. Copy the new folder from Windows (PowerShell):
#      scp -r "$env:USERPROFILE\Downloads\c2dflow\Flow_AES\c2dflow" nkr2122@cadpc38.ee.columbia.edu:EECS6693/c2dflow/c2dflow_new
# 2. Run here:
#      bash ~/EECS6693/c2dflow/update_c2dflow.sh
#
# Only Flow*/c2dflow (scripts and settings) is replaced. Flow*/runs (all results)
# is never touched. The previous version is kept as Flow*/c2dflow_old.

BASE=${BASE:-$HOME/EECS6693/c2dflow}
NEW=$BASE/c2dflow_new

cd "$BASE" || { echo "no folder $BASE"; exit 1; }
if [ ! -f "$NEW/c2d_config.mk" ]; then
    echo "No new c2dflow at $NEW"
    echo "Copy it first (from Windows PowerShell):"
    echo "  scp -r \"\$env:USERPROFILE\\Downloads\\c2dflow\\Flow_AES\\c2dflow\" nkr2122@cadpc38.ee.columbia.edu:EECS6693/c2dflow/c2dflow_new"
    exit 1
fi

# Windows copies can bring CRLF line endings and lose the execute bit
find "$NEW" -type f \( -name "*.sh" -o -name "*.tcsh" -o -name "*.tcl" -o -name "*.py" -o -name "*.mk" -o -name "Makefile" \) \
    -exec sed -i 's/\r$//' {} +
find "$NEW" -type f \( -name "*.sh" -o -name "*.tcsh" \) -exec chmod +x {} +

if ps -u "$(id -un)" -o args | grep -q "[r]un_flow.sh"; then
    echo "Note: a flow job is running. It keeps the files it already opened, but steps"
    echo "      that start after this update use the new version."
fi

n=0
for f in Flow*/; do
    f=${f%/}
    [ -d "$f/c2dflow" ] || continue
    rm -rf "$f/c2dflow_old"
    if mv "$f/c2dflow" "$f/c2dflow_old" && cp -r "$NEW" "$f/c2dflow"; then
        echo "updated $f   (runs/ untouched, previous version in $f/c2dflow_old)"
        n=$((n + 1))
    else
        echo "FAILED  $f"
    fi
done
[ "$n" -gt 0 ] || { echo "no Flow*/c2dflow found under $BASE"; exit 1; }

rm -rf "$NEW"
echo "done: $n flow(s) updated, $(find Flow_AES/c2dflow -type f 2>/dev/null | wc -l) files each"
